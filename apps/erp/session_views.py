from django.contrib.auth.views import LogoutView
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.csrf import csrf_failure as default_csrf_failure


class SignOut(LogoutView):
    http_method_names = ["get", "head", "post", "options"]

    def get_success_url(self):
        # Always return to the ERP login, including from Django admin.
        return reverse("login")

    def get(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("login")
        return render(request, "registration/confirm_logout.html")


def csrf_failure(request, reason=""):
    # A second tab can still hold the previous session's form token.
    match = request.resolver_match
    if match and getattr(match.func, "view_class", None) is SignOut:
        return redirect("logout" if request.user.is_authenticated else "login")
    return default_csrf_failure(request, reason=reason)
