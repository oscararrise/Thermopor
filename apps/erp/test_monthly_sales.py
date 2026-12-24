from datetime import date
from io import BytesIO

from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from . import models as m
from .access import SALES, PROD


class MonthlySalesTests(TestCase):
    def setUp(self):
        self.user = m.CustomUser.objects.create_user(username="monthly")
        self.user.groups.add(Group.objects.get(name=SALES))
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")
        self.url = reverse("management_reports")
        city = m.City.objects.create(name="Cali", department="Valle")
        seller = m.Seller.objects.create(name="Prueba")
        customer = m.Customer.objects.create(identification="001", name="Cliente", address="Calle",
                                             city=city, seller=seller, created_by=self.user)
        for i, (number, day, flag, vat, status) in enumerate([
            ("FV-10", date(2024, 2, 1), True, 19, "INVOICED"),
            ("FV-2", date(2024, 2, 29), False, 0, "INVOICED"),
            ("FV-003", date(2024, 2, 10), True, 0, "INVOICED"),
            ("FV-11", date(2024, 3, 1), True, 19, "INVOICED"),
            ("FV-12", date(2024, 2, 10), True, 19, "BILLING"),
        ], 1):
            order = m.Order.objects.create(number=i, customer=customer, customer_name=customer.name,
                customer_identification="001", delivery_address="Calle", delivery_city=city,
                seller=seller, created_by=self.user, updated_by=self.user, status=status,
                includes_vat=flag, subtotal=100, vat=vat, total=100+vat)
            m.InvoiceReference.objects.create(order=order, number=number, date=day, user=self.user)

    def test_sales_and_sequence(self):
        for key in ("monthly_sales", "monthly_invoices"):
            params = {"report": key, "month": "2024-02"}
            response = self.client.get(self.url, params)
            self.assertContains(response, "Descargar Excel")
            self.assertEqual(response.context["count"], 3)
            xlsx = self.client.get(self.url, {**params, "export": "xlsx"})
            sheet = load_workbook(BytesIO(xlsx.content)).active
            rows = list(sheet.values)[2:]
            self.assertEqual(rows[-1][-3:], (300, 19, 319))
            if key == "monthly_sales":
                self.assertEqual(rows[:-1], [("Con IVA", 2, 200, 19, 219), ("Sin IVA", 1, 100, 0, 100)])
            else:
                self.assertEqual([r[0] for r in rows[:-1]], ["FV-2", "FV-003", "FV-10"])
                self.assertNotContains(response, "FV-12")
            empty = self.client.get(self.url, {"report": key, "month": "2025-02"})
            self.assertEqual(empty.context["count"], 0)
        self.user.groups.set([Group.objects.get(name=PROD)])
        self.assertEqual(self.client.get(self.url, params).status_code, 403)
