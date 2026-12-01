from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import path
from django.views.generic import TemplateView
from django.contrib.auth.mixins import LoginRequiredMixin
class Dashboard(LoginRequiredMixin,TemplateView):
    template_name="dashboard.html"
urlpatterns=[path("admin/",admin.site.urls),path("login/",auth.LoginView.as_view(),name="login"),path("logout/",auth.LogoutView.as_view(),name="logout"),path("",Dashboard.as_view(),name="dashboard")]
