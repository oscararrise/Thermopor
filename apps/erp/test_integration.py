from decimal import Decimal
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from .models import (
    City,
    Customer,
    CustomUser,
    FreightApplication,
    InventoryMovement,
    Order,
    Product,
    Seller,
)
from .receivables import preview
from .services import (
    record_production,
    save_dispatch,
    save_invoice,
    save_order,
    transition,
)


class IntegrationTests(TestCase):
    def setUp(self):
        self.user=CustomUser.objects.create_user(username="integration",password="example-strong-password")
        self.city=City.objects.create(name="Cali",department="Valle")
        self.seller=Seller.objects.create(name="Demo vendedor")
        self.customer=Customer.objects.create(identification="00001",name="Demo cliente",address="Demo",city=self.city,seller=self.seller,created_by=self.user)
        self.product=Product.objects.create(name="Demo producto",list_price=5000,vat_rate=19)
        self.client.force_login(self.user,backend="django.contrib.auth.backends.ModelBackend")
    def new_order(self):
        return save_order(dict(customer=self.customer,delivery_address="Demo",delivery_city=self.city,phone="",contact="",seller=self.seller,purchase_order="",notes="",includes_vat=True,remittance_mode="BRANDED"),[dict(product=self.product,packages=1,quantity=10,unit_price=Decimal("5000"))],self.user)
    def test_new_order_layout_and_active_choices(self):
        seller = Seller.objects.create(name="Comercial anterior", active=False)
        city = City.objects.create(name="Ciudad anterior", department="Valle", active=False)
        response = self.client.get(reverse("order_new"))
        html = response.content.decode()
        self.assertLess(html.index("<h2>Productos</h2>"), html.index("<h2>Transporte y factura</h2>"))
        self.assertLess(html.index("<h2>Transporte y factura</h2>"), html.index("Guardar pedido"))
        form = response.context["form"]
        for field, kind, active, inactive in (
            ("seller", "vendedores", self.seller, seller),
            ("delivery_city", "ciudades", self.city, city),
        ):
            self.assertContains(response, f'href="{reverse("master", args=[kind])}" target="_blank"')
            self.assertIn(active, form.fields[field].queryset)
            self.assertNotIn(inactive, form.fields[field].queryset)
            self.assertContains(response, f'id="{field}-notice"')

    def test_existing_order_keeps_inactive_assignments(self):
        order = self.new_order()
        Seller.objects.filter(pk=self.seller.pk).update(active=False)
        City.objects.filter(pk=self.city.pk).update(active=False)
        response = self.client.get(reverse("order", args=[order.pk]))
        form = response.context["form"]
        self.assertIn(self.seller, form.fields["seller"].queryset)
        self.assertIn(self.city, form.fields["delivery_city"].queryset)

    def advance(self,o,state):
        o.refresh_from_db()
        return transition(o.pk,state,self.user,o.version)
    def invoiced(self):
        o=self.new_order()
        record_production(dict(date=timezone.localdate(),shift=1,product=self.product,quantity=10,notes=""),self.user)
        o=self.advance(o,"PRODUCTION")
        o=self.advance(o,"DISPATCH")
        save_dispatch(o.pk,dict(freight_total=Decimal("1500"),freight_thermopor=Decimal("1000")),self.user)
        o=self.advance(o,"BILLING")
        save_invoice(o.pk,dict(number="FV-2-001",date=timezone.localdate(),notes=""),self.user)
        return self.advance(o,"INVOICED")
    def excel(self,rows):
        wb=Workbook()
        ws=wb.active
        ws.append(["Identificación","Documento","Total cartera"])
        for r in rows: ws.append(r)
        out=BytesIO()
        wb.save(out)
        return out.getvalue()
    def upload(self,raw):
        return SimpleUploadedFile("cartera.xlsx",raw,content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    def test_pages_and_exports(self):
        for name in ("dashboard","orders","order_new","production","plan","inventory","reports","reconcile","analytics","operations_analytics","audit_log"):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code,200)
        for kind in ("clientes","productos","vendedores","ciudades","direcciones"):
            self.assertEqual(self.client.get(reverse("master",args=[kind])).status_code,200)
        for report in ("invoice","plan","dispatch"):
            response=self.client.get(reverse("reports"),{"report":report,"export":"xlsx"})
            self.assertEqual(response.status_code,200,report)
            expected={"invoice":["Ventas mensuales","Clientes","Productos","Vendedores"],"plan":["Prioridades","Sin demanda actual"],"dispatch":["Estados","Excepciones","Servicio por cliente","Servicio por producto"]}[report]
            self.assertEqual(load_workbook(BytesIO(response.content)).sheetnames,["Resumen","Detalle","Filtros","Totales","Indicadores"]+expected)
    def test_delivery_is_independent_of_invoice_and_inventory(self):
        from datetime import timedelta
        from django.core.exceptions import ValidationError
        from .models import Dispatch, AuditLog
        from .services import confirm_delivery
        o=self.invoiced()
        today=timezone.localdate()
        self.assertIsNone(o.dispatch.delivered_date)
        movement_count=InventoryMovement.objects.count()
        with self.assertRaises(ValidationError):
            confirm_delivery(o.pk,today+timedelta(days=1),self.user,o.version)
        with self.assertRaises(ValidationError):
            confirm_delivery(o.pk,today-timedelta(days=1),self.user,o.version)
        with self.assertRaises(ValidationError):
            confirm_delivery(o.pk,today,self.user,o.version-1)
        save_dispatch(o.pk,{"tracking_number":"000123-A"},self.user,o.version)
        o.refresh_from_db()
        self.assertContains(self.client.get(reverse("order",args=[o.pk])),"Marcar como entregado")
        response=self.client.post(reverse("delivery",args=[o.pk]),{"version":o.version,"delivered_date":today.isoformat()})
        self.assertEqual(response.status_code,302)
        o.refresh_from_db()
        delivery=Dispatch.objects.get(order=o)
        self.assertEqual(delivery.delivered_date,today)
        self.assertEqual(delivery.delivered_by,self.user)
        self.assertEqual(delivery.tracking_number,"000123-A")
        self.assertEqual(o.status,"INVOICED")
        self.assertEqual(InventoryMovement.objects.count(),movement_count)
        self.assertTrue(AuditLog.objects.filter(action="dispatch.delivered",user=self.user).exists())
        with self.assertRaises(ValidationError):
            confirm_delivery(o.pk,today,self.user,o.version)
        self.assertContains(self.client.get(reverse("orders"),{"alert":"delivered","q":"000123-A"}),"000123-A")
        self.assertContains(self.client.get(reverse("order",args=[o.pk])),"Entrega confirmada")
        self.assertNotContains(self.client.get(reverse("orders"),{"alert":"in_transit"}),"000123-A")
        self.assertContains(self.client.get(reverse("remittance",args=[o.pk])),"000123-A")

    def test_delivery_while_pending_billing_does_not_prevent_invoice(self):
        from .services import confirm_delivery
        from django.core.exceptions import ValidationError
        from .models import Dispatch
        o=self.new_order()
        today=timezone.localdate()
        record_production(dict(date=today,shift=1,product=self.product,quantity=10,notes=""),self.user)
        o=self.advance(o,"PRODUCTION")
        o=self.advance(o,"DISPATCH")
        o=self.advance(o,"BILLING")
        confirm_delivery(o.pk,today,self.user,o.version)
        o.refresh_from_db()
        with self.assertRaises(ValidationError):
            transition(o.pk,"CANCELLED",self.user,o.version,"No procede")
        save_invoice(o.pk,dict(number="FV-DEL-1",date=today,notes=""),self.user,o.version)
        o=self.advance(o,"INVOICED")
        self.assertEqual(Dispatch.objects.get(order=o).delivered_date,today)
        self.assertEqual(o.status,"INVOICED")

    def test_delivery_before_dispatch_is_rejected(self):
        from .services import confirm_delivery
        from django.core.exceptions import ValidationError
        o=self.new_order()
        with self.assertRaises(ValidationError):
            confirm_delivery(o.pk,timezone.localdate(),self.user,o.version)

    def test_only_three_reports_and_money_format(self):
        from .reports import REPORTS
        from .templatetags.erp_format import cop
        self.assertEqual(set(REPORTS),{"invoice","plan","dispatch"})
        self.assertEqual(cop(Decimal("1234567.89")),"$ 1.234.567,89")
        self.assertEqual(cop(Decimal("1000")),"$ 1.000,00")
        self.assertEqual(cop(None),"—")
        self.assertEqual(self.client.get(reverse("reports"),{"report":"pareto"}).status_code,404)
        o=self.invoiced()
        self.assertContains(self.client.get(reverse("orders")),"$ 59.500,00")
        response=self.client.get(reverse("reports"),{"report":"dispatch","export":"xlsx"})
        sheet=load_workbook(BytesIO(response.content))["Detalle"]
        self.assertEqual(sheet["D2"].value,"En tránsito / sin confirmación")
        self.assertEqual(sheet["O2"].value,59500)
        self.assertEqual(sheet["O2"].number_format,'"$" #,##0.00')

    def test_order_form_and_auth(self):
        url=reverse("order_new")
        data={"customer":self.customer.pk,"delivery_address":"Demo","delivery_city":self.city.pk,"seller":self.seller.pk,"includes_vat":"on","remittance_mode":"BRANDED","lines-TOTAL_FORMS":1,"lines-INITIAL_FORMS":0,"lines-MIN_NUM_FORMS":1,"lines-MAX_NUM_FORMS":100,"lines-0-product":self.product.pk,"lines-0-packages":1,"lines-0-quantity":10,"lines-0-unit_price":"5000"}
        response=self.client.post(url,data)
        self.assertEqual(response.status_code,302)
        order=Order.objects.get()
        self.assertEqual(order.total,Decimal("59500"))
        self.assertEqual(self.client.get(reverse("order",args=[order.pk])).status_code,200)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code,302)
    def test_receivable_preview_and_export(self):
        self.invoiced()
        raw=self.excel([("00001","FV-2-001",5000),("00001","FV-2-999",2000)])
        header,rows=preview(raw)
        self.assertTrue(rows[0]["eligible"])
        self.assertFalse(rows[1]["eligible"])
        response=self.client.post(reverse("reconcile"),{"action":"preview","file":self.upload(raw)})
        self.assertEqual(response.status_code,200)
        token=response.context["token"]
        response=self.client.post(reverse("reconcile"),{"action":"export","file":self.upload(raw),"token":token,"confirm":[2]})
        self.assertEqual(response.status_code,200)
        self.assertIn("spreadsheetml",response["Content-Type"])
        self.assertEqual(FreightApplication.objects.count(),1)
        output=load_workbook(BytesIO(response.content))
        self.assertEqual(output.active.cell(2,8).value,4000)
        self.assertFalse(preview(raw)[1][0]["eligible"])
    def test_duplicate_negative_and_mismatch(self):
        self.invoiced()
        for rows in [[("00001","FV-2-001",5000),("00001","FV-2-001",5000)],[("00001","FV-2-001",-1)],[("00002","FV-2-001",5000)]]:
            self.assertTrue(all(not r["eligible"] for r in preview(self.excel(rows))[1]))
    def test_remittance_read_only(self):
        o=self.invoiced()
        count=InventoryMovement.objects.count()
        self.assertContains(self.client.get(reverse("remittance",args=[o.pk])),"logo2.webp")
        self.client.get(reverse("remittance",args=[o.pk]))
        self.assertEqual(InventoryMovement.objects.count(),count)

    def test_production_batch_and_duplicate(self):
        payload={"date":timezone.localdate().isoformat(),"shift":1,"production-TOTAL_FORMS":1,"production-INITIAL_FORMS":0,"production-MIN_NUM_FORMS":1,"production-MAX_NUM_FORMS":100,"production-0-product":self.product.pk,"production-0-quantity":10}
        self.assertEqual(self.client.post(reverse("production"),payload).status_code,302)
        self.assertEqual(InventoryMovement.objects.filter(kind="PRODUCTION").count(),1)
        self.assertEqual(self.client.post(reverse("production"),payload).status_code,200)
        self.assertEqual(InventoryMovement.objects.filter(kind="PRODUCTION").count(),1)
    def test_order_retry_token(self):
        from uuid import uuid4
        key=uuid4()
        data=dict(customer=self.customer,delivery_address="Demo",delivery_city=self.city,phone="",contact="",seller=self.seller,purchase_order="",notes="",includes_vat=True,remittance_mode="BRANDED")
        rows=[dict(product=self.product,packages=1,quantity=10,unit_price=Decimal("5000"))]
        a=save_order(data,rows,self.user,request_key=key)
        b=save_order(data,rows,self.user,request_key=key)
        self.assertEqual(a.pk,b.pk)
        self.assertEqual(Order.objects.count(),1)

    def test_order_creation_metadata_and_stage_fields(self):
        response=self.client.get(reverse("order_new"))
        self.assertContains(response, timezone.localdate().strftime("%d/%m/%Y"))
        self.assertContains(response, "Por asignar")
        self.assertContains(response, 'id="customer-search"')
        self.assertContains(response, 'id="locked-driver" type="text" disabled')
        self.assertContains(response, 'id="locked-invoice" type="text" disabled')
        self.assertContains(response, 'class="line-total"')
        order=self.new_order()
        self.assertEqual(order.status,"ORDER")
        response=self.client.get(reverse("order",args=[order.pk]))
        self.assertContains(response, f'<output id="order-number">{order.number}</output>', html=True)
        self.assertContains(response, 'id="locked-invoice" type="text" disabled')
        order=self.advance(order,"PRODUCTION")
        response=self.client.get(reverse("order",args=[order.pk]))
        self.assertNotContains(response, 'id="customer-search"')
        self.assertContains(response, 'id="locked-driver" type="text" disabled')
        record_production(dict(date=timezone.localdate(),shift=1,product=self.product,quantity=10,notes=""),self.user)
        order=self.advance(order,"DISPATCH")
        response=self.client.get(reverse("order",args=[order.pk]))
        self.assertNotContains(response, 'id="locked-driver"')
        self.assertContains(response, 'name="driver"')
        self.assertContains(response, 'id="locked-invoice" type="text" disabled')
        order=self.advance(order,"BILLING")
        response=self.client.get(reverse("order",args=[order.pk]))
        self.assertNotContains(response, 'id="locked-invoice"')
        self.assertContains(response, 'name="number"')

    def test_numeric_catalog_and_download(self):
        names = ["Nevera 1 LT", "Nevera 3 LTS", "Nevera 5 LTS", "Nevera 10 LTS",
                 "Nevera 100 LTS", "DEMO-TP26 Thermogel 150 g", "Thermogel 250 g",
                 "Gel 300", "Thermogel 500 G", "Thermogel 1 kg"]
        for name in reversed(names):
            Product.objects.create(name=name, list_price=100)
        url = reverse("master", args=["productos"])
        response = self.client.get(url)
        self.assertEqual([item.name for item in response.context["page"]][:len(names)], names)
        book = load_workbook(BytesIO(self.client.get(url, {"export": "xlsx"}).content))
        self.assertEqual([cell.value for cell in book.active["A"][1:1 + len(names)]], names)
        page = self.client.get(reverse("order_new"))
        choices = page.context["lines"].forms[0].fields["product"].choices
        self.assertEqual([label for value, label in choices if value][:len(names)], names)
        self.assertNotContains(page, "lines-0-packages")

    def test_packages_zero_freight_and_remittance(self):
        order = self.new_order()
        self.assertEqual(order.items.get().packages, 0)
        record_production(dict(date=timezone.localdate(), shift=1, product=self.product, quantity=10, notes=""), self.user)
        order = self.advance(self.advance(order, "PRODUCTION"), "DISPATCH")
        key = f"packages_{order.items.get().pk}"
        data = {"version": order.version, "driver": "Transportador prueba", key: 3,
                "freight_total": "0", "freight_thermopor": "0"}
        self.client.post(reverse("dispatch", args=[order.pk]), data)
        order.refresh_from_db()
        self.assertEqual(order.items.get().packages, 3)
        self.assertEqual((order.dispatch.freight_total, order.dispatch.freight_thermopor), (0, 0))
        response = self.client.get(reverse("remittance", args=[order.pk]))
        for value in ("321-7605507", "316-4821394", "Fecha del pedido", "Transportador prueba", "Excel"):
            self.assertContains(response, value)
        self.assertNotContains(response, "5242029")
        response = self.client.get(reverse("order", args=[order.pk]), {"export": "xlsx"})
        book = load_workbook(BytesIO(response.content))
        self.assertEqual(book["Productos"]["B2"].value, 3)
        self.assertEqual(book["Productos"]["C2"].value, 10)

    def test_reversal_and_repeat_dispatch(self):
        from .models import InventoryBalance
        from .services import confirm_delivery
        from django.core.exceptions import ValidationError

        order = self.invoiced()
        confirm_delivery(order.pk, timezone.localdate(), self.user, order.version)
        order.refresh_from_db()
        order = transition(order.pk, "BILLING", self.user, order.version, "Corregir")
        self.assertEqual(order.invoice.number, "FV-2-001")
        self.assertEqual(InventoryBalance.objects.get().physical, 0)
        url = reverse("change_state", args=[order.pk])
        data = {"target": "DISPATCH", "version": order.version, "reason": "Mercancía devuelta"}
        self.client.post(url, data)
        order.refresh_from_db()
        self.assertEqual(order.status, "BILLING")
        self.client.post(url, {**data, "stock_confirmed": "1"})
        order.refresh_from_db()
        self.assertEqual(order.status, "DISPATCH")
        self.assertIsNone(order.dispatch.delivered_date)
        self.assertIsNone(order.dispatch.actual_date)
        with self.assertRaises(ValidationError):
            transition(order.pk, "BILLING", self.user, data["version"])
        for _ in range(2):
            balance = InventoryBalance.objects.get()
            self.assertEqual((balance.physical, balance.reserved), (10, 10))
            order = self.advance(order, "BILLING")
            balance.refresh_from_db()
            self.assertEqual((balance.physical, balance.reserved), (0, 0))
            order = transition(order.pk, "DISPATCH", self.user, order.version, "Devolución")
        for state in ("PRODUCTION", "ORDER"):
            order = transition(order.pk, state, self.user, order.version, "Corregir pedido")
            balance.refresh_from_db()
            self.assertEqual((balance.physical, balance.reserved), (10, 0))

    def test_plan_and_inventory_excel(self):
        for name in ("Thermogel 1 kg", "Thermogel 500 g", "Nevera 10 litros", "Nevera 3 LT", "=2+2"):
            Product.objects.create(name=name, list_price=100)
        record_production(dict(date=timezone.localdate(), shift=1, product=self.product,
                               quantity=6, notes=""), self.user)
        self.advance(self.new_order(), "PRODUCTION")
        for route, slug in (("plan", "plan-produccion"), ("inventory", "inventario")):
            with self.subTest(route=route):
                url = reverse(route)
                page = self.client.get(url)
                self.assertContains(page, 'href="?export=xlsx"')
                rows = page.context["rows"]
                response = self.client.get(url, {"export": "xlsx"})
                self.assertIn(f"thermopor-{slug}-", response["Content-Disposition"])
                sheet = load_workbook(BytesIO(response.content)).active
                self.assertEqual(sheet.title, page.context["title"])
                self.assertIn("Generado el", sheet["A2"].value)
                self.assertEqual(sheet.freeze_panes, "B4")
                self.assertEqual(sheet.auto_filter.ref, f"A3:F{3 + len(rows)}")
                self.assertEqual([cell.value for cell in sheet["A"][3:7]],
                                 ["Nevera 3 LT", "Nevera 10 litros", "Thermogel 500 g", "Thermogel 1 kg"])
                for index, row in enumerate(rows, 4):
                    self.assertEqual(sheet.cell(index, 1).data_type, "s")
                    self.assertEqual([cell.value for cell in sheet[index]], [
                        row["product"].name, row["required"], row["physical"],
                        row["reserved"], row["available"], row["pending"]])
                    self.assertEqual(sheet.cell(index, 2).number_format, "#,##0")
                    if row["product"] == self.product:
                        self.assertEqual(sheet.cell(index, 6).value, 4)
        self.client.logout()
        for route in ("plan", "inventory"):
            self.assertEqual(self.client.get(reverse(route), {"export": "xlsx"}).status_code, 302)
