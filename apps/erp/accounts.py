from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.views import PasswordChangeView
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.debug import sensitive_post_parameters

from .access import ROLES, SELLER, role_for, require
from .models import CustomUser, AccountControl, Seller, AuditLog
from .services import audit


class PasswordChange(PasswordChangeView):
    @transaction.atomic
    def form_valid(self, form):
        response = super().form_valid(form)
        AccountControl.objects.filter(user=self.request.user).update(must_change=False)
        audit(self.request.user, "account.password_changed", self.request.user)
        return response


class AccountForm(forms.ModelForm):
    profile = forms.ChoiceField(label="Rol", choices=[("", "Selecciona un rol")] + [(x, x) for x in ROLES])
    temporary = forms.CharField(label="Contraseña", strip=False, max_length=128,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    class Meta:
        model = CustomUser
        fields = ("username", "profile", "temporary", "is_active")

    def __init__(self, *args, pending=None, **kwargs):
        super().__init__(*args, **kwargs)
        account = self.instance
        self.fields["username"].label = "Usuario"
        self.fields["username"].help_text = ""
        if account.pk:
            self.fields["username"].disabled = True
            self.initial["profile"] = next(iter(account.groups.filter(name__in=ROLES)
                                                .values_list("name", flat=True)), "")
            self.fields["temporary"].required = False
            self.fields["temporary"].help_text = "Déjala vacía para conservar la actual."
            self.fields["is_active"].help_text = ""
        else:
            self.fields.pop("is_active")
            if pending:
                self.initial["profile"] = SELLER
                self.fields["profile"].disabled = True

    def clean(self):
        data = super().clean()
        if data.get("temporary"):
            validate_password(data["temporary"], self.instance)
        return data


def sync_seller(account, profile, pending):
    # Keep the same commercial identity through deactivation and role changes.
    seller = Seller.objects.select_for_update().filter(user=account).first()
    if profile != SELLER:
        if seller:
            Seller.objects.filter(pk=seller.pk).update(active=False)
        return
    if pending:
        if not Seller.objects.filter(pk=pending.pk, active=True, user=None).update(user=account):
            raise ValidationError("Este vendedor ya tiene cuenta. Actualiza Usuarios.")
        return
    if seller:
        seller.active = account.is_active
        seller.save(update_fields=["active"])
        return
    name = account.get_full_name() or " ".join(account.username.replace(".", " ").replace("_", " ").split()).title()
    name = name or account.username
    if len(name) > 150:
        raise ValidationError("El nombre comercial supera los 150 caracteres.")
    if Seller.objects.filter(name__iexact=name).exists():
        raise ValidationError("Ese vendedor ya existe. Revisa Usuarios antes de crear otra cuenta.")
    Seller.objects.create(user=account, name=name, active=account.is_active)


@login_required
def accounts(request):
    users = CustomUser.objects.filter(is_staff=False, is_superuser=False).select_related("seller").prefetch_related("groups").order_by("username")
    for user in users:
        roles = [g.name for g in user.groups.all() if g.name in ROLES]
        user.business_profile = roles[0] if len(roles) == 1 else "Sin perfil"
        user.display_name = user.seller.name if user.business_profile == SELLER and hasattr(user, "seller") else user.get_full_name()
    return render(request, "accounts.html", {
        "accounts": users,
        "pending": Seller.objects.filter(active=True, user=None).order_by("name"),
    })


@login_required
def profiles(request):
    return render(request, "profiles.html")


def access_state(account):
    return {"profile": role_for(account) if account.is_active else list(
        account.groups.filter(name__in=ROLES).values_list("name", flat=True)),
        "active": account.is_active, "seller": Seller.objects.filter(user=account).values_list("pk", flat=True).first()}


@login_required
@sensitive_post_parameters("temporary")
@transaction.atomic
def account_edit(request, pk=None):
    require(request.user, "account_edit")
    if request.user.pk == pk:
        raise PermissionDenied
    account = get_object_or_404(CustomUser.objects.select_for_update(), pk=pk, is_superuser=False,
                                is_staff=False) if pk else CustomUser()
    before = access_state(account) if pk else None
    pending = None
    if not pk and "alta" in request.GET:
        try:
            pending = get_object_or_404(Seller, code=request.GET["alta"], active=True, user=None)
        except ValidationError:
            raise PermissionDenied
        account.first_name = pending.name
    form = AccountForm(request.POST if request.method == "POST" else None, instance=account, pending=pending)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                account = form.save(commit=False)
                password = form.cleaned_data["temporary"]
                if password:
                    validate_password(password, account)
                    account.set_password(password)
                account.save()
                account.groups.remove(*Group.objects.filter(name__in=ROLES))
                account.groups.add(Group.objects.get(name=form.cleaned_data["profile"]))
                if password:
                    AccountControl.objects.update_or_create(user=account, defaults={"must_change": True})
                sync_seller(account, form.cleaned_data["profile"], pending)
                audit(request.user, "account.edit" if pk else "account.create", account, {
                    "before": before, "after": access_state(account), "password_reset": bool(password)})
        except IntegrityError:
            form.add_error(None, "La cuenta o el vendedor ya están vinculados.")
        except ValidationError as exc:
            form.add_error(None, " ".join(exc.messages))
        else:
            messages.success(request, "Cuenta guardada.")
            return redirect("accounts")
    history = AuditLog.objects.filter(entity="customuser", entity_id=str(pk),
                                      action__startswith="account.").select_related("user").order_by("-pk")[:30] if pk else []
    return render(request, "account_form.html", {"pending": pending, "form": form, "history": history, "editing": bool(pk)})

