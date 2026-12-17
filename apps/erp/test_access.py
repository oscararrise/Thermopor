from decimal import Decimal
from io import BytesIO

from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from . import models as m, services as s
from .access import ROLES, SELLER, PROD, SALES, MANAGER
from .management_reports import CATALOG, build


class AccessTests(TestCase):
    def setUp(self):
        self.users = {}
        for i, role in enumerate(ROLES):
            u = m.CustomUser.objects.create_user(username=f"user{i}", password="test-only-secret")
            u.groups.add(Group.objects.get(name=role))
            self.users[role] = u
        self.seller = m.Seller.objects.create(name="Zona", user=self.users[SELLER])
        city = m.City.objects.create(name="Cali", department="Valle")
        customer = m.Customer.objects.create(identification="081", name="Cliente", address="Calle",
                    city=city, seller=self.seller, created_by=self.users[SALES])
        product = m.Product.objects.create(name="Panel", list_price=100, vat_rate=19)
        self.data = dict(customer=customer, delivery_address="Calle", delivery_city=city, phone="", contact="",
                         seller=self.seller, purchase_order="", notes="", includes_vat=True, remittance_mode="BRANDED")
        self.row = dict(product=product, packages=0, quantity=2, unit_price=Decimal(100))
        self.order = s.save_order(self.data, [self.row], self.users[SALES])

    def login(self, role):
        self.client.force_login(self.users[role], backend="django.contrib.auth.backends.ModelBackend")

    def test_scope(self):
        self.login(SELLER)
        for name in ("dashboard", "orders", "order_new"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        url = reverse("order", args=[self.order.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertEqual(self.client.get(reverse("management_reports"), {"export":"all"}).status_code, 403)
        other = m.Seller.objects.create(name="Otra zona")
        self.order.seller = other
        self.order.save()
        self.assertEqual(self.client.get(url).status_code, 404)
        with self.assertRaises(PermissionDenied):
            s.save_order(dict(self.data, seller=other), [self.row], self.users[SELLER])
        with self.assertRaises(ValidationError):
            s.save_order(self.data, [dict(self.row, unit_price=1)], self.users[SELLER])
        self.assertEqual(s.save_order(self.data, [self.row], self.users[SELLER]).seller, self.seller)

    def test_business_rules(self):
        for role, target in [(SELLER, "PRODUCTION"), (PROD, "CANCELLED"), (PROD, "INVOICED")]:
            with self.assertRaises(PermissionDenied):
                s.transition(self.order.pk, target, self.users[role], self.order.version)
        for role in (SELLER, SALES, MANAGER):
            with self.assertRaises(PermissionDenied):
                s.record_production({}, self.users[role])
        for role, forbidden in [(SELLER, ["inventory","analytics","reports","production"]),
                                (PROD, ["reconcile","accounts","adjust"]),
                                (SALES, ["production","accounts","adjust","audit_log"])]:
            self.login(role)
            for name in forbidden:
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)
        self.login(PROD)
        self.assertEqual(self.client.get(reverse("production")).status_code, 200)
        self.login(MANAGER)
        for name in ("accounts", "account_new", "profiles"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertEqual(self.client.get(reverse("account_edit", args=[self.users[MANAGER].pk])).status_code, 403)

    def test_account_controls(self):
        u = self.users[SALES]
        self.login(SALES)
        control = m.AccountControl.objects.create(user=u)
        self.assertRedirects(self.client.get("/"), reverse("password_change"))
        password = "DifferentPass!4629"
        self.client.post(reverse("password_change"), dict(old_password="test-only-secret",
                         new_password1=password, new_password2=password))
        control.refresh_from_db()
        self.assertFalse(control.must_change)
        u.groups.clear()
        self.assertEqual(self.client.get("/").status_code, 403)
        control.expires_at = timezone.now()
        control.save()
        self.assertEqual(self.client.get("/").url, reverse("login"))

    def test_reports(self):
        self.login(PROD)
        self.order.status = "INVOICED"
        self.order.save()
        m.InvoiceReference.objects.create(order=self.order, number="FA1", date=timezone.localdate(),
                                          user=self.users[SALES])
        url = reverse("management_reports")
        for key in CATALOG:
            self.assertEqual(self.client.get(url, {"report":key}).status_code, 200)
        tables, detail = build({}, list(CATALOG))
        self.assertEqual(tables["clients"][2][-1], 200)
        self.assertEqual(len(detail), 1)
        book = load_workbook(BytesIO(self.client.get(url, {"export":"all"}).content))
        self.assertEqual(len(book.sheetnames), 7)
        self.assertEqual(book["Detalle"].cell(4, 12).value, 200)
