from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from . import models as m
from .reports import REPORTS, data, report_context


class AdministrativeReportsTests(TestCase):
    def setUp(self):
        self.user=m.CustomUser.objects.create_user(is_superuser=True, username="manager")
        self.client.force_login(self.user,backend="django.contrib.auth.backends.ModelBackend")
        self.city=m.City.objects.create(name="Cali",department="Valle")
        self.seller=m.Seller.objects.create(name="Vendedor")
        self.customer=m.Customer.objects.create(name="Cliente",identification="001",address="Calle 1",city=self.city,seller=self.seller,created_by=self.user)
        self.prod=m.Product.objects.create(name="Panel A",list_price=100,vat_rate=0)
        self.other=m.Product.objects.create(name="Panel B",list_price=200,vat_rate=0)
        self.today=timezone.localdate()
        self.warehouse=m.Warehouse.objects.create(name="Principal")
        self.next_number=1

    def order(self,status,days_ago=0,products=None):
        products=products or [(self.prod,1,100)]
        net=sum(quantity*price for _,quantity,price in products)
        order=m.Order.objects.create(number=self.next_number,customer=self.customer,customer_identification=self.customer.identification,
            customer_name=self.customer.name,delivery_address=self.customer.address,delivery_city=self.city,seller=self.seller,
            status=status,subtotal=net,vat=0,total=net,created_by=self.user,updated_by=self.user)
        self.next_number+=1
        m.Order.objects.filter(pk=order.pk).update(created_at=timezone.now()-timedelta(days=days_ago))
        order.refresh_from_db()
        for product,quantity,price in products:
            m.OrderItem.objects.create(order=order,product=product,product_code=str(product.code),product_name=product.name,
                quantity=quantity,unit_price=price,subtotal=quantity*price,vat=0,total=quantity*price)
        if status=="INVOICED":
            m.InvoiceReference.objects.create(order=order,number=f"F-{order.number}",date=self.today-timedelta(days=days_ago),user=self.user)
        return order

    def metric(self,result,label):
        return next(item["value"] for item in result["metrics"] if item["label"]==label)

    def test_dashboard_is_default_and_filters_apply_with_inventory_scope(self):
        self.order("INVOICED",products=[(self.prod,3,100),(self.other,1,200)])
        self.order("INVOICED",days_ago=40,products=[(self.prod,1,100)])
        stock=m.InventoryBalance.objects.create(warehouse=self.warehouse,product=self.prod,physical=20,reserved=5)
        m.InventoryBalance.objects.create(warehouse=self.warehouse,product=self.other,physical=100,reserved=0)
        response=self.client.get(reverse("reports"),{"quick":"month","product":self.prod.pk})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.context["kind"],"overview")
        self.assertEqual(len(REPORTS),3)
        groups={group["key"]:group["analysis"] for group in response.context["groups"]}
        self.assertEqual(self.metric(groups["invoice"],"Venta neta facturada"),Decimal("300"))
        self.assertEqual(self.metric(groups["invoice"],"Facturas"),1)
        self.assertEqual(self.metric(groups["plan"],"Unidades disponibles"),15)
        self.assertEqual(self.metric(groups["dispatch"],"Pedidos recibidos"),1)
        self.assertContains(response,"Dashboard general")
        self.assertContains(response,"Descargar Excel")

    def test_overview_export_has_numeric_kpis_and_effective_filters(self):
        self.order("INVOICED")
        response=self.client.get(reverse("reports"),{"report":"overview","quick":"today","export":"xlsx"})
        self.assertEqual(response.status_code,200)
        wb=load_workbook(BytesIO(response.content))
        self.assertEqual(wb.sheetnames,["Resumen administrativo","Comercial","Inventario","Logística","Ventas mensuales","Prioridades","Estados","Filtros"])
        self.assertEqual(wb["Comercial"]["B2"].value,100)
        self.assertEqual(wb["Comercial"]["B2"].number_format,'"$" #,##0.00')
        self.assertEqual(wb["Ventas mensuales"]["C2"].value,100)
        self.assertIn("Fecha inicial",[r[0] for r in wb["Filtros"].values])
        self.assertIn("Fecha final",[r[0] for r in wb["Filtros"].values])

    def test_commercial_rankings_and_product_filter_do_not_duplicate_invoice(self):
        self.order("INVOICED",products=[(self.prod,1,100),(self.prod,2,100),(self.other,2,200)])
        self.order("CANCELLED",products=[(self.prod,9,100)])
        result=report_context("invoice",{"product":self.prod},[])
        self.assertEqual(self.metric(result,"Venta neta facturada"),Decimal("300"))
        self.assertEqual(self.metric(result,"Facturas"),1)
        self.assertEqual(result["sections"][1]["rows"][0][2],Decimal("300"))
        self.assertEqual(result["sections"][2]["rows"][0][1],3)
        self.assertEqual(result["sections"][2]["rows"][0][4],Decimal("100.0"))

    def test_inventory_coverage_is_per_product_not_global_stock(self):
        m.InventoryBalance.objects.create(warehouse=self.warehouse,product=self.prod,physical=2,reserved=0)
        m.InventoryBalance.objects.create(warehouse=self.warehouse,product=self.other,physical=1000,reserved=0)
        self.order("PRODUCTION",products=[(self.prod,10,100)])
        rows=data("plan",{})[1]
        result=report_context("plan",{},rows)
        self.assertEqual(self.metric(result,"Unidades por fabricar"),8)
        self.assertEqual(self.metric(result,"Demanda cubierta"),Decimal("20.0"))
        self.assertEqual(result["sections"][0]["rows"][0][0],self.prod.name)

    def test_delivery_metrics_use_valid_dates_and_exclude_missing_schedules(self):
        shipped=self.order("INVOICED",days_ago=6)
        m.Dispatch.objects.create(order=shipped,planned_date=self.today-timedelta(days=3),actual_date=self.today-timedelta(days=3),
            delivered_date=self.today-timedelta(days=1),delivered_by=self.user,user=self.user)
        late=self.order("DISPATCH",days_ago=7)
        m.Dispatch.objects.create(order=late,planned_date=self.today-timedelta(days=2),user=self.user)
        missing=self.order("DISPATCH",days_ago=1)
        m.Dispatch.objects.create(order=missing,user=self.user)
        result=report_context("dispatch",{},data("dispatch",{})[1])
        self.assertEqual(self.metric(result,"Despachos atrasados"),1)
        self.assertEqual(self.metric(result,"Despachos sin fecha"),1)
        self.assertEqual(self.metric(result,"Despacho a tiempo"),Decimal("100.0"))
        self.assertEqual(self.metric(result,"Promedio pedido → despacho"),Decimal("3.0"))
        self.assertEqual(self.metric(result,"Promedio pedido → entrega"),Decimal("5.0"))
        self.assertEqual(result["sections"][1]["rows"][0][0],late.number)

    def test_report_invalid_filter_and_unknown_report(self):
        response=self.client.get(reverse("reports"),{"start":"2026-12-31","end":"2026-12-01"})
        self.assertFalse(response.context["valid"])
        self.assertContains(response,"La fecha inicial es posterior")
        self.assertEqual(self.client.get(reverse("reports"),{"report":"pareto"}).status_code,404)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("reports"),{"export":"xlsx"}).status_code,302)
