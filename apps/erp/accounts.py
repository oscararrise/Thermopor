from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.views import PasswordChangeView
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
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
    profile = forms.ChoiceField(label="Perfil", choices=[(x, x) for x in ROLES])
    seller = forms.ModelChoiceField(label="Vendedor vinculado", required=False, queryset=Seller.objects.none())
    temporary = forms.CharField(label="Contraseña temporal", required=False, strip=False, max_length=128,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    class Meta:
        model = CustomUser
        fields = ("username", "first_name", "last_name", "email", "profile", "seller", "is_active", "temporary")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        account = self.instance
        available = Seller.objects.filter(active=True)
        self.fields["temporary"].required = not account.pk
        self.fields["profile"].choices = [("", "Seleccionar perfil")] + list(self.fields["profile"].choices)
        if account.pk:
            self.fields["username"].disabled = True
            self.initial["profile"] = role_for(account)
            self.initial["seller"] = Seller.objects.filter(user=account).first()
            self.fields["temporary"].help_text = "Déjala vacía para conservar la contraseña actual."
        self.fields["seller"].queryset = available.filter(Q(user=None) | Q(user_id=account.pk)).order_by("name")

    def clean(self):
        data = super().clean()
        if data.get("profile") == SELLER and not data.get("seller") and data.get("is_active"):
            self.add_error("seller", "Selecciona un vendedor activo sin otra cuenta vinculada.")
        if data.get("profile") != SELLER and data.get("seller"):
            self.add_error("seller", "Este vínculo solo se admite para el perfil Vendedor.")
        if data.get("temporary"):
            validate_password(data["temporary"], self.instance)
        return data


@login_required
def accounts(request):
    users = CustomUser.objects.filter(is_staff=False, is_superuser=False).order_by("username")
    for user in users:
        user.business_profile = role_for(user) or "Sin perfil"
    return render(request, "accounts.html", {"accounts": users})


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
    form = AccountForm(request.POST if request.method == "POST" else None, instance=account)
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
                seller = form.cleaned_data.get("seller")
                Seller.objects.filter(user=account).exclude(pk=getattr(seller, "pk", None)).update(user=None)
                if seller:
                    linked = Seller.objects.filter(pk=seller.pk, active=True).filter(
                        Q(user=None) | Q(user=account)).update(user=account)
                    if not linked:
                        raise ValidationError("El vendedor ya está vinculado. Recarga la página.")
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
    return render(request, "account_form.html", {"form": form, "history": history, "editing": bool(pk)})
