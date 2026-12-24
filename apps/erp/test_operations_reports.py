from datetime import date
from io import BytesIO

from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from . import models as m
from .access import PROD, SELLER
from .operations_reports import TITLES


class OperationsReportsTests(TestCase):
    def setUp(self):
        self.user = m.CustomUser.objects.create_user(username="operations")
        self.user.groups.add(Group.objects.get(name=PROD))
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")
        self.url = reverse("management_reports")
        self.city = m.City.objects.create(name="Cali", department="Valle")
        self.other = m.City.objects.create(name="Pasto", department="Nariño")
        seller = m.Seller.objects.create(name="Equipo")
        customer = m.Customer.objects.create(identification="001", name="Cliente ABC", address="Calle",
                                             city=self.city, seller=seller, created_by=self.user)
        product = m.Product.objects.create(name="Caja", list_price=100, vat_rate=19)
        for i, state in enumerate(["PRODUCTION", "DISPATCH", "INVOICED", "INVOICED", "BILLING"], 1):
            order = m.Order.objects.create(number=i, customer=customer, customer_name=customer.name,
                customer_identification="001", delivery_address="Calle", delivery_city=self.city,
                seller=seller, created_by=self.user, updated_by=self.user, status=state,
                purchase_order=f"BC-{i}", notes="=1+1", includes_vat=i != 4, subtotal=200,
                vat=0 if i == 4 else 38, total=200 if i == 4 else 238)
            m.OrderItem.objects.create(order=order, product=product, product_code=str(product.code),
                product_name=product.name, quantity=2, packages=1, unit_price=100,
                vat_rate=19, subtotal=200, vat=order.vat, total=order.total)
            if i >= 3:
                m.InvoiceReference.objects.create(order=order, number=f"FV-{13-i}", date=date(2026, 4, i),
                                                  user=self.user)
            if i in (2, 3):
                m.Dispatch.objects.create(order=order, driver="Luis  Ruiz" if i == 2 else "LUIS RUIZ",
                    user=self.user, planned_date=date(2026, 4, 2), actual_date=date(2026, 4, 3) if i == 3 else None)
        self.seller = seller

    def query(self, kind, **params):
        return self.client.get(self.url, {"report":"operations", "view":kind, **params})

    def sheet(self, kind, **params):
        response = self.query(kind, export="xlsx", **params)
        self.assertEqual(response.status_code, 200)
        return load_workbook(BytesIO(response.content)).active

    def test_roles_and_pages(self):
        self.assertContains(self.query(""), "Liquidación de fletes")
        for kind in TITLES:
            with self.subTest(kind=kind):
                self.assertContains(self.query(kind), "Descargar Excel")
        self.user.groups.set([Group.objects.get(name=SELLER)])
        self.seller.user = self.user
        self.seller.save()
        self.assertEqual(self.query("freight", export="xlsx").status_code, 403)

    def test_operations(self):
        rows = list(self.sheet("freight", carrier="luis ruiz", month="2026-04").values)
        self.assertEqual([r[2] for r in rows[3:-1]], ["Prevista", "Salida"])
        self.assertEqual(rows[-1][7:9], (4, 2))
        self.assertEqual(rows[3][4:6], ("2", "2"))
        limited = self.sheet("freight", start="2026-04-03", end="2026-04-03", carrier="luis ruiz")
        self.assertEqual(limited["E4"].value, "3")
        self.assertEqual(self.sheet("production", city=self.city.pk)["F4"].value, 2)
        self.assertEqual(self.query("production", city=self.other.pk).context["rows"], [])
        lookup = self.sheet("lookup", customer="001", oc="BC-3", invoice="fv-10", state="INVOICED")
        self.assertEqual(lookup["A4"].value, "3")
        self.assertEqual(lookup["G4"].data_type, "s")
        self.assertEqual(self.sheet("states")["G4"].value, 600)
        self.assertContains(self.query("lookup", start="2026-05-01", end="2026-04-30"), "fecha inicial")

    def test_sales(self):
        rows = list(self.sheet("invoices", month="2026-04").values)
        self.assertEqual([r[0] for r in rows[3:-1]], ["FV-9", "FV-10"])
        self.assertEqual(rows[-1][-1], 400)
        self.assertEqual(self.sheet("clients", year=2026)["E4"].value, 400)
        self.assertEqual(self.sheet("units", year=2026)["E4"].value, 4)
        self.assertEqual(self.sheet("sellers", year=2026)["B7"].value, 400)
        vat = self.sheet("vat", year=2026)
        self.assertEqual([vat["E4"].value, vat["E5"].value], [200, 200])
        self.assertEqual(len(vat._charts), 1)
        self.assertEqual(self.sheet("units", year=2025, end_year=2026)["AB4"].value, 4)
