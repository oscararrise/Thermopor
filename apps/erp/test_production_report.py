from datetime import date
from io import BytesIO

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from .models import AuditLog, CustomUser, InventoryBalance, InventoryMovement, Product, ProductionRecord
from .services import correct_production, record_production


class ProductionReportTest(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(is_superuser=True, username="turno")
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")
        self.product = Product.objects.create(name="Nevera 5 LTS", list_price=100)
        self.entry = self.produce(date(2024, 3, 2), 1, 100)
        self.edit = reverse("production_correct", args=[self.entry.pk])
        self.report = reverse("production_report")

    def produce(self, day, shift, quantity):
        return record_production(dict(date=day, shift=shift, product=self.product,
                                      quantity=quantity, notes="=1+1"), self.user)

    def test_edit_audit_and_replay(self):
        self.assertContains(self.client.get(self.report), self.edit)
        self.assertContains(self.client.get(self.edit), "Cantidad total corregida")
        data = {"expected_quantity": 100, "quantity": 96, "reason": "Reconteo"}
        self.assertEqual(self.client.post(self.edit, data).status_code, 302)
        self.assertContains(self.client.post(self.edit, data), "El conteo cambió")
        self.assertEqual(ProductionRecord.objects.get().quantity, 96)
        self.assertEqual(InventoryBalance.objects.get().physical, 96)
        self.assertEqual(InventoryMovement.objects.get(kind="PRODUCTION_FIX").quantity, -4)
        log = AuditLog.objects.get(action="production.correct")
        self.assertEqual((log.details["before"], log.details["after"], log.user), (100, 96, self.user))
        self.assertContains(self.client.get(self.edit), "Reconteo")
        self.assertEqual(correct_production(self.entry.pk, 105, 96, "Nuevo conteo", self.user), 9)
        self.assertEqual(InventoryBalance.objects.get().physical, 105)
        self.assertEqual(self.client.get(self.report).context["total"], 105)
        with self.assertRaises(ValidationError):
            self.produce(self.entry.date, 1, 10)

    def test_reservations_stale_and_invalid(self):
        InventoryBalance.objects.update(reserved=90)
        for quantity, expected, reason in [(89, 100, "Error"), (101, 99, "Anterior"),
                                           (95, 100, " "), (100, 100, "Igual")]:
            with self.assertRaises(ValidationError):
                correct_production(self.entry.pk, quantity, expected, reason, self.user)
        self.assertEqual(ProductionRecord.objects.get().quantity, 100)
        self.assertEqual(InventoryMovement.objects.count(), 1)
        self.assertFalse(AuditLog.objects.filter(action="production.correct").exists())
        self.client.logout()
        self.assertEqual(self.client.get(self.report).status_code, 302)
        self.assertEqual(self.client.post(self.edit, {}).status_code, 302)

    def test_periods_and_excel(self):
        self.produce(date(2024, 3, 2), 2, 15)
        self.produce(date(2024, 4, 1), 1, 25)
        self.produce(date(2023, 3, 2), 1, 10)
        for group, expected in [("shift", 4), ("day", 3), ("month", 3), ("year", 2)]:
            response = self.client.get(self.report, {"group": group})
            self.assertEqual(len(response.context["summary"]), expected)
            self.assertEqual(response.context["total"], 150)
        query = {"year": 2024, "month": 3, "product": self.product.pk}
        self.assertEqual(self.client.get(self.report, query).context["total"], 115)
        self.assertEqual(self.client.get(self.report, {"date": "2024-03-02", "shift": 2}).context["total"], 15)
        response = self.client.get(self.report, {**query, "export": "xlsx", "group": "month"})
        book = load_workbook(BytesIO(response.content))
        self.assertEqual(book.sheetnames, ["Día y turno", "Día", "Mes", "Año", "Detalle"])
        self.assertEqual(book["Mes"]["B2"].value, 115)
        self.assertEqual(book["Detalle"].max_row, 3)
        self.assertEqual(book["Detalle"]["F2"].data_type, "s")

    def test_correct_to_zero_then_restore(self):
        response = self.client.get(self.edit)
        self.assertContains(response, 'id="new-available"')
        self.assertEqual(response.context["physical"], 100)
        self.assertEqual(response.context["available"], 100)
        data = {"expected_quantity": 100, "physical": 100, "reserved": 0,
                "quantity": 0, "reason": "Conteo duplicado en papel"}
        self.assertEqual(self.client.post(self.edit, data).status_code, 302)
        self.assertEqual(ProductionRecord.objects.get().quantity, 0)
        self.assertEqual(InventoryBalance.objects.get().physical, 0)
        self.assertEqual(self.client.get(self.report).context["total"], 0)
        log = AuditLog.objects.get(action="production.correct")
        self.assertEqual((log.details["physical_before"], log.details["physical_after"]), (100, 0))
        self.assertEqual(correct_production(self.entry.pk, 25, 0, "Reconteo", self.user), 25)
        self.assertEqual(InventoryBalance.objects.get().physical, 25)
        with self.assertRaises(ValidationError):
            self.produce(self.entry.date, 2, 0)
        with self.assertRaises(ValidationError):
            correct_production(self.entry.pk, -1, 25, "Inválido", self.user)

    def test_changed_or_reserved_stock_blocks_zero(self):
        InventoryBalance.objects.update(reserved=15)
        data = {"expected_quantity": 100, "physical": 100, "reserved": 0,
                "quantity": 0, "reason": "Reconteo"}
        self.assertContains(self.client.post(self.edit, data), "El inventario cambió")
        self.assertContains(self.client.post(self.edit, {**data, "reserved": 15}), "Solo hay 85")
        self.assertEqual(InventoryBalance.objects.get().physical, 100)
        self.assertEqual(ProductionRecord.objects.get().quantity, 100)
        self.assertEqual(InventoryMovement.objects.count(), 1)
