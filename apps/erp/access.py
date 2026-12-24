"""One business role per account. Unknown routes and ambiguous roles fail closed."""
from django.contrib import messages
from django.contrib.auth import logout
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.deprecation import MiddlewareMixin

from .models import AccountControl, Seller

SELLER, PROD, SALES, MANAGER = "Vendedor", "Producción", "Ventas", "Gerencia"
ROLES = (SELLER, PROD, SALES, MANAGER)
BASE = {"dashboard", "orders", "order_new", "order", "price", "customer_defaults", "customer_choices"}
OPERATIONS = BASE | {"change_state", "invoice_state", "dispatch", "delivery", "remittance", "inventory", "plan",
                     "reports", "management_reports", "production_report", "analytics", "operations_analytics"}
COMMERCIAL = OPERATIONS | {"customer_new", "invoice", "reconcile", "master", "master_edit", "cancel"}
PERMISSIONS = {
    SELLER: BASE | {"customer_new"},
    PROD: OPERATIONS | {"production", "production_single", "production_correct"},
    SALES: COMMERCIAL,
    MANAGER: COMMERCIAL | {"production_correct", "adjust", "audit_log", "accounts", "account_new",
                           "account_edit", "profiles"},
}


def role_for(user):
    if not user.is_authenticated or not user.is_active:
        return None
    if user.is_superuser:
        return "Técnico"
    roles = list(user.groups.filter(name__in=ROLES).values_list("name", flat=True))
    return roles[0] if len(roles) == 1 else None


def require(user, action):
    role = role_for(user)
    if role != "Técnico" and action not in PERMISSIONS.get(role, set()):
        raise PermissionDenied
    return role


def assigned_seller(user):
    seller = Seller.objects.filter(user=user, active=True).first()
    if not seller:
        raise PermissionDenied("Falta un vendedor activo vinculado a esta cuenta.")
    return seller


class BusinessAccess(MiddlewareMixin):
    def process_view(self, request, view, args, kwargs):
        user = request.user
        if not user.is_authenticated:
            return None
        match = request.resolver_match
        action = match.url_name
        if action in ("logout", "erp_admin_logout"):
            return None
        if match.app_name == "admin":
            if not user.is_superuser:
                raise PermissionDenied
            return None
        control = AccountControl.objects.filter(user=user).first()
        if control and control.expires_at and control.expires_at <= timezone.now():
            logout(request)
            messages.error(request, "La cuenta temporal venció.")
            return redirect("login")
        if action in ("login", "password_change", "password_change_done"):
            return None
        if control and control.must_change:
            return redirect("password_change")
        role = role_for(user)
        if not role:
            return render(request, "access_pending.html", status=403)
        request.business_role = role
        allowed = PERMISSIONS.get(role, set())
        request.rights = {name: True for name in allowed}
        if user.is_superuser:
            request.rights = dict.fromkeys(set.union(*PERMISSIONS.values()), True)
        if not request.rights.get(action):
            raise PermissionDenied
        if role == SELLER:
            request.agent = assigned_seller(user)
        if action == "change_state":
            target = request.POST.get("target")
            if target == "CANCELLED":
                require(user, "cancel")
            if target == "INVOICED":
                require(user, "invoice_state")
        return None
