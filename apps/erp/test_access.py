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

    def test_seller_month_links(self):
        from datetime import timedelta
        self.login(SELLER)
        month = timezone.localdate().replace(day=1)
        old = s.save_order(self.data, [self.row], self.users[SALES])
        m.Order.objects.filter(pk=old.pk).update(created_at=timezone.now()-timedelta(days=40))
        other = m.Seller.objects.create(name="Otra zona")
        s.save_order(dict(self.data, seller=other), [self.row], self.users[SALES])
        home = self.client.get(reverse("dashboard"))
        for state, label, count in home.context["cards"]:
            link = f'{reverse("orders")}?state={state}&amp;month={month:%Y-%m}'
            self.assertContains(home, link)
            page = self.client.get(reverse("orders"), {"state": state, "month": month.strftime("%Y-%m")})
            ids = [item.pk for item in page.context["page"]]
            self.assertEqual(len(ids), count)
            self.assertEqual(ids, [self.order.pk] if state == "ORDER" else [])
        self.assertEqual(self.client.get(reverse("orders")).context["page"].paginator.count, 2)

    def test_order_summary_all_roles(self):
        extra = m.Product.objects.create(name="Caja adicional", list_price=50, vat_rate=19)
        order = s.save_order(dict(self.data, purchase_order="OC-235", notes="Entregar en recepción"),
            [self.row, dict(self.row, product=extra, quantity=3, unit_price=Decimal(50))], self.users[SALES])
        url = reverse("order", args=[order.pk])
        for role in ROLES:
            self.login(role)
            for status, _ in m.STATUS_CHOICES:
                with self.subTest(role=role, status=status):
                    m.Order.objects.filter(pk=order.pk).update(status=status)
                    page = self.client.get(url)
                    self.assertContains(page, 'aria-label="Detalle del pedido"', count=1)
                    self.assertContains(page, "OC-235")
                    self.assertContains(page, "Entregar en recepción")
                    self.assertContains(page, "2 referencias · 5 unidades")
                    self.assertContains(page, "<strong>Caja adicional</strong>")
                    self.assertContains(page, "<strong>Panel</strong>")
                    self.assertContains(page, "$ 416,50")
        self.login(SELLER)
        free = s.save_order(dict(self.data, includes_vat=False), [self.row], self.users[SALES])
        page = self.client.get(reverse("order", args=[free.pk]))
        self.assertContains(page, "Sin IVA")
        self.assertNotContains(page, "19%")
        self.assertContains(page, "Total del pedido (COP)</dt><dd>$ 200,00")

    def test_seller_directory_and_creation(self):
        self.login(SELLER)
        other = m.Seller.objects.create(name="Zona externa")
        customer = self.data["customer"]
        customer.seller = other
        customer.save()
        form = self.client.get(reverse("order_new")).context["form"]
        self.assertIn(customer, form.fields["customer"].queryset)
        self.assertContains(self.client.get(reverse("customer_choices")), "Cliente")
        defaults = self.client.get(reverse("customer_defaults", args=[customer.pk])).json()
        self.assertEqual(defaults["seller"], self.seller.pk)
        order = s.save_order(self.data, [self.row], self.users[SELLER])
        self.assertEqual(order.seller_id, self.seller.pk)
        customer.refresh_from_db()
        self.assertEqual(customer.seller_id, other.pk)
        url = reverse("customer_new")
        data = {"new-name":"Cliente nuevo", "new-identification":"12.345-6",
                "new-address":"Calle 5", "new-city":customer.city_id, "new-seller":other.pk}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 201)
        new = m.Customer.objects.get(pk=response.json()["id"])
        self.assertTrue(new.active)
        self.assertEqual(new.seller_id, self.seller.pk)
        self.assertEqual(new.created_by, self.users[SELLER])
        self.assertEqual(self.client.post(url, {**data, "new-identification":"123456"}).status_code, 400)
        self.assertEqual(self.client.get(reverse("master", args=["clientes"])).status_code, 403)
        new.active = False
        new.save()
        self.assertNotIn(new, self.client.get(reverse("order_new")).context["form"].fields["customer"].queryset)
        self.assertEqual(self.client.get(reverse("customer_defaults", args=[new.pk])).status_code, 404)
        self.login(PROD)
        self.assertEqual(self.client.post(url, data).status_code, 403)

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
        for role, target in [(SELLER, "PRODUCTION"), (PROD, "CANCELLED"), (SELLER, "INVOICED")]:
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

    def test_production_round_trip(self):
        self.login(PROD)
        actor = self.users[PROD]
        order = self.order
        detail = reverse("order", args=[order.pk])
        change = reverse("change_state", args=[order.pk])
        s.record_production(dict(date=timezone.localdate(), shift=1, product=self.row["product"],
                                 quantity=2, notes=""), actor)

        def move(target, expected=None, **extra):
            response = self.client.post(change, dict(target=target, version=order.version, **extra))
            self.assertRedirects(response, detail)
            order.refresh_from_db()
            self.assertEqual(order.status, expected or target)

        for state in ("PRODUCTION", "DISPATCH", "BILLING"):
            move(state)
        self.assertContains(self.client.get(detail), "debe registrar la factura externa")
        move("INVOICED", expected="BILLING")
        self.assertEqual(self.client.post(reverse("invoice", args=[order.pk])).status_code, 403)
        s.save_invoice(order.pk, dict(number="FV-TEST-7", date=timezone.localdate(), notes=""),
                       self.users[SALES], order.version)
        order.refresh_from_db()
        response = self.client.get(detail)
        self.assertContains(response, 'name="target" value="INVOICED"')
        self.assertNotContains(response, "Guardar factura")
        move("INVOICED")
        self.assertContains(self.client.get(detail), "Regresar a Para facturar")
        move("BILLING", expected="INVOICED")
        move("BILLING", reason="Corrección")
        move("DISPATCH", expected="BILLING", reason="Falta confirmar")
        move("DISPATCH", reason="Reintegro", stock_confirmed="1")
        move("PRODUCTION", reason="Revisión")
        move("ORDER", reason="Corrección")
        self.assertEqual(order.invoice.number, "FV-TEST-7")
        self.assertFalse(order.reservations.filter(active=True).exists())
        self.assertEqual(order.history.filter(user=actor).count(), 8)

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


    def test_simple_user_creation_and_role_changes(self):
        self.login(MANAGER)
        url = reverse("account_new")
        self.assertEqual(list(self.client.get(url).context["form"].fields),
                         ["username", "profile", "temporary"])
        response = self.client.post(url, {"username": "ana.diaz", "profile": SELLER,
                                          "temporary": "Bambu!73902Azul"})
        self.assertRedirects(response, reverse("accounts"))
        user = m.CustomUser.objects.get(username="ana.diaz")
        self.assertTrue(user.is_active and user.check_password("Bambu!73902Azul"))
        seller = m.Seller.objects.get(user=user, active=True)
        self.assertEqual(seller.name, "Ana Diaz")
        for profile, active in [(SALES, True), (SELLER, False), (SELLER, True)]:
            data = {"profile": profile}
            if active:
                data["is_active"] = "on"
            self.assertRedirects(self.client.post(reverse("account_edit", args=[user.pk]), data),
                                 reverse("accounts"))
            seller.refresh_from_db()
            self.assertEqual(seller.active, active and profile == SELLER)
            self.assertEqual(seller.user_id, user.pk)

    def test_existing_seller_activation(self):
        self.login(MANAGER)
        self.seller.user = None
        self.seller.save()
        url = reverse("account_new") + "?alta=" + str(self.seller.code)
        data = {"username": "zona", "temporary": "Bambu!73902Azul", "profile": MANAGER}
        self.assertRedirects(self.client.post(url, data), reverse("accounts"))
        self.seller.refresh_from_db()
        self.assertEqual(self.seller.user.username, "zona")
        self.assertTrue(self.seller.user.groups.filter(name=SELLER).exists())
        self.assertEqual(self.order.seller_id, self.seller.pk)
        self.assertEqual(self.client.post(url, data).status_code, 404)

    def test_edit_own_initial_order(self):
        self.login(SELLER)
        detail = reverse("order", args=[self.order.pk])
        url = detail + "?editar=1"
        self.assertContains(self.client.get(detail), "Editar pedido")
        self.assertContains(self.client.get(url), "Guardar cambios")
        data = {"customer": self.data["customer"].pk, "delivery_address": "Calle 20",
                "delivery_city": self.data["delivery_city"].pk, "remittance_mode": "BRANDED",
                "version": self.order.version, "includes_vat": "on", "lines-TOTAL_FORMS": 1,
                "lines-INITIAL_FORMS": 1, "lines-0-product": self.row["product"].pk,
                "lines-0-quantity": 3, "lines-0-unit_price": 100}
        self.assertRedirects(self.client.post(url, data), detail)
        self.order.refresh_from_db()
        self.assertEqual(self.order.total, 357)
        self.assertEqual(self.order.delivery_address, "Calle 20")
        self.assertTrue(m.AuditLog.objects.filter(action="order.edit").exists())
        self.order.status = "PRODUCTION"
        self.order.save()
        self.assertNotContains(self.client.get(detail), "Editar pedido")
        self.assertEqual(self.client.post(url, data).status_code, 403)
        with self.assertRaises(PermissionDenied):
            s.save_order(self.data, [self.row], self.users[SELLER], self.order.pk, self.order.version)
