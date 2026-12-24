from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import path
from apps.erp import views as v, accounts
from apps.erp.management_reports import management_reports
from apps.erp.reports import reports
from apps.erp.production_views import production_batch
from apps.erp.production_report import production_report, production_correct
from apps.erp.receivable_views import reconcile
from apps.erp.analytics import analytics, operations_analytics, audit_log
from apps.erp.session_views import SignOut

urlpatterns=[
    path("admin/logout/", SignOut.as_view(), name="erp_admin_logout"),
    path("admin/",admin.site.urls),
    path("login/",auth.LoginView.as_view(),name="login"),
    path("logout/",SignOut.as_view(),name="logout"),
    path("password/",accounts.PasswordChange.as_view(),name="password_change"),
    path("password/done/",auth.PasswordChangeDoneView.as_view(),name="password_change_done"),
    path("",v.dashboard,name="dashboard"),
    path("maestros/<str:kind>/",v.master,name="master"),
    path("maestros/<str:kind>/<int:pk>/",v.master,name="master_edit"),
    path("pedidos/",v.orders,name="orders"),
    path("pedidos/nuevo/",v.order,name="order_new"),
    path("pedidos/<int:pk>/",v.order,name="order"),
    path("pedidos/<int:pk>/estado/",v.change_state,name="change_state"),
    path("pedidos/<int:pk>/transporte/",v.dispatch,name="dispatch"),
    path("pedidos/<int:pk>/entrega/",v.delivery,name="delivery"),
    path("pedidos/<int:pk>/factura/",v.invoice,name="invoice"),
    path("pedidos/<int:pk>/remision/",v.remittance,name="remittance"),
    path("datos/clientes/", v.customer_choices, name="customer_choices"),
    path("clientes/nuevo/", v.customer_new, name="customer_new"),
    path("datos/cliente/<int:pk>/",v.customer_defaults,name="customer_defaults"),
    path("datos/precio/",v.price,name="price"),
    path("produccion/",production_batch,name="production"),
    path("produccion/reporte/", production_report, name="production_report"),
    path("produccion/<int:pk>/corregir/", production_correct, name="production_correct"),
    path("produccion/individual/",v.production,name="production_single"),
    path("plan/",v.plan,name="plan"),
    path("inventario/",v.inventory,name="inventory"),
    path("inventario/ajuste/",v.adjust,name="adjust"),
    path("usuarios/", accounts.accounts, name="accounts"),
    path("usuarios/nuevo/", accounts.account_edit, name="account_new"),
    path("usuarios/<int:pk>/", accounts.account_edit, name="account_edit"),
    path("perfiles/", accounts.profiles, name="profiles"),
    path("reportes/gestion/", management_reports, name="management_reports"),
    path("reportes/",reports,name="reports"),
    path("cartera/",reconcile,name="reconcile"),
    path("analytics/comercial/",analytics,name="analytics"),
    path("analytics/operaciones/",operations_analytics,name="operations_analytics"),
    path("auditoria/",audit_log,name="audit_log"),
]
