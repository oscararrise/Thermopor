from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from .models import (
    City,
    Customer,
    CustomUser,
    Dispatch,
    InventoryBalance,
    InvoiceReference,
    Order,
    OrderItem,
    OrderStatusHistory,
    Product,
    ProductionRecord,
    Seller,
)


class AnalyticsTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(is_superuser=True, username="analytics-user", password="test-pass")
        self.city = City.objects.create(name="Cali", department="Valle")
        self.seller = Seller.objects.create(name="Vendedor")
        self.customer = Customer.objects.create(
            identification="00123",
            name="Cliente de prueba",
            address="Calle 1",
            city=self.city,
            seller=self.seller,
            created_by=self.user,
        )
        self.product = Product.objects.create(name="Panel A", list_price=100, vat_rate=19)
        self.second_product = Product.objects.create(name="Panel B", list_price=50, vat_rate=0)
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")
        self.next_number = 1

    def make_order(self, status="INVOICED", invoice_date=None, includes_vat=True, lines=None):
        lines = lines or [(self.product, Decimal("100.00"), 10)]
        subtotal = sum((price for _, price, _ in lines), Decimal(0))
        vat = sum(
            (price * product.vat_rate / Decimal(100) for product, price, _ in lines),
            Decimal(0),
        ) if includes_vat else Decimal(0)
        order = Order.objects.create(
            number=self.next_number,
            customer=self.customer,
            customer_identification=self.customer.identification,
            customer_name=self.customer.name,
            delivery_address=self.customer.address,
            delivery_city=self.city,
            seller=self.seller,
            includes_vat=includes_vat,
            status=status,
            subtotal=subtotal,
            vat=vat,
            total=subtotal + vat,
            created_by=self.user,
            updated_by=self.user,
        )
        self.next_number += 1
        for product, price, quantity in lines:
            line_vat = (
                price * product.vat_rate / Decimal(100)
                if includes_vat
                else Decimal(0)
            )
            OrderItem.objects.create(
                order=order,
                product=product,
                product_code=str(product.code),
                product_name=product.name,
                quantity=quantity,
                unit_price=price,
                vat_rate=product.vat_rate,
                subtotal=price,
                vat=line_vat,
                total=price + line_vat,
            )
        if status == "INVOICED":
            InvoiceReference.objects.create(
                order=order,
                number=f"FV-{order.number}",
                date=invoice_date or timezone.localdate(),
                user=self.user,
            )
        return order

    def card(self, response, label):
        return next(card for card in response.context["cards"] if card["label"] == label)

    def chart(self, response, title):
        return next(chart for chart in response.context["charts"] if chart["title"] == title)

    def test_invoiced_sales_use_lines_and_exclude_cancelled_orders(self):
        self.make_order(
            lines=[
                (self.product, Decimal("100.00"), 10),
                (self.second_product, Decimal("50.00"), 5),
            ]
        )
        self.make_order(
            status="CANCELLED",
            lines=[(self.product, Decimal("900.00"), 90)],
        )
        today = timezone.localdate()
        response = self.client.get(
            reverse("analytics"),
            {"start": today.isoformat(), "end": today.isoformat()},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.card(response, "Ventas facturadas antes de IVA")["value"], "$ 150,00")
        self.assertEqual(self.card(response, "Pedidos recibidos")["value"], "2")
        self.assertEqual(self.card(response, "Pedidos anulados")["value"], "1")
        self.assertEqual(self.card(response, "Ticket promedio facturado")["value"], "$ 150,00")
        status_chart = self.chart(response, "Participación de pedidos recibidos por estado")
        self.assertEqual(status_chart["kind"], "doughnut")
        vat_chart = self.chart(response, "Operaciones facturadas con y sin IVA")
        self.assertEqual(vat_chart["kind"], "doughnut")
        self.assertEqual(sum(vat_chart["values"]), 150)
        seller_chart = self.chart(response, "Participación de ventas por vendedor")
        self.assertEqual(seller_chart["kind"], "doughnut")
        self.assertEqual(sum(seller_chart["values"]), 150)
        self.assertAlmostEqual(
            sum(segment["percent"] for segment in vat_chart["pie_segments"]),
            100,
        )
        self.assertContains(response, "chart-donut")
        sales_rank = self.chart(response, "Ventas por vendedor")
        self.assertEqual(sales_rank["axis"], "y")

    def test_combined_filters_and_comparison_to_equivalent_period(self):
        today = timezone.localdate()
        self.make_order(
            invoice_date=today,
            lines=[
                (self.product, Decimal("100.00"), 10),
                (self.second_product, Decimal("50.00"), 5),
            ],
        )
        self.make_order(
            invoice_date=today - timedelta(days=1),
            lines=[(self.product, Decimal("50.00"), 5)],
        )
        response = self.client.get(
            reverse("analytics"),
            {
                "start": today.isoformat(),
                "end": today.isoformat(),
                "customer": self.customer.pk,
                "seller": self.seller.pk,
                "city": self.city.pk,
                "product": self.product.pk,
                "vat": "1",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.card(response, "Ventas facturadas antes de IVA")["value"], "$ 100,00")
        self.assertEqual(
            self.card(response, "Variación frente al periodo anterior")["value"],
            "+100,0 %",
        )

    def test_pareto_uses_all_sales_as_its_denominator(self):
        self.make_order(lines=[(self.product, Decimal("80.00"), 8)])
        other_customer = Customer.objects.create(
            identification="00456",
            name="Segundo cliente",
            address="Carrera 2",
            city=self.city,
            seller=self.seller,
            created_by=self.user,
        )
        second_order = self.make_order(lines=[(self.product, Decimal("20.00"), 2)])
        Order.objects.filter(pk=second_order.pk).update(
            customer=other_customer,
            customer_identification=other_customer.identification,
            customer_name=other_customer.name,
        )
        response = self.client.get(reverse("analytics"))
        pareto = next(
            chart for chart in response.context["charts"]
            if chart["title"].startswith("Pareto de clientes")
        )
        self.assertEqual(pareto["datasets"][0]["values"], [80.0, 100.0])
        self.assertEqual(
            self.card(response, "Clientes para alcanzar 80% de ventas")["value"],
            "1 / 2",
        )

    def test_quick_ranges_period_without_rows_and_zero_division(self):
        response = self.client.get(reverse("analytics"), {"quick": "7d"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.card(response, "Ticket promedio facturado")["value"], "$ 0,00")
        self.assertEqual(
            self.card(response, "Variación frente al periodo anterior")["value"],
            "0,0 %",
        )
        self.assertTrue(response.context["form"].is_valid())
        self.assertEqual(
            response.context["form"].cleaned_data["start"],
            timezone.localdate() - timedelta(days=6),
        )

    def test_dashboard_groups_prioritize_manager_kpis_and_keep_filtered_exports(self):
        today = timezone.localdate()
        self.make_order(invoice_date=today)
        params = {"start": today.isoformat(), "end": today.isoformat()}
        commercial = self.client.get(reverse("analytics"), params)
        self.assertEqual(
            [card["label"] for card in commercial.context["primary_cards"]],
            [
                "Ventas facturadas antes de IVA",
                "Pedidos recibidos",
                "Ticket promedio facturado",
                "Variación frente al periodo anterior",
            ],
        )
        self.assertIn(f"start={today.isoformat()}", commercial.context["export_url"])
        self.assertIn("report=invoice", commercial.context["export_url"])
        self.assertIn("export=xlsx", commercial.context["export_url"])
        self.assertEqual(
            [group["title"] for group in commercial.context["chart_groups"]],
            [
                "Tendencias y evolución",
                "Distribución y participación",
                "Desempeño y prioridades",
            ],
        )
        operations = self.client.get(reverse("operations_analytics"), params)
        self.assertEqual(
            [card["label"] for card in operations.context["primary_cards"]],
            [
                "Producción del periodo",
                "Despachos del periodo",
                "Inventario físico actual",
                "Neto por fabricar",
            ],
        )
        self.assertIn("report=dispatch", operations.context["export_url"])
        self.assertContains(commercial, "Refinar análisis")
        self.assertContains(operations, "Distribución y participación")

    def test_operational_inventory_production_and_dispatch_metrics(self):
        today = timezone.localdate()
        order = self.make_order(
            status="PRODUCTION",
            lines=[(self.product, Decimal("100.00"), 20)],
        )
        InventoryBalance.objects.create(
            warehouse_id=self._warehouse().pk,
            product=self.product,
            physical=8,
            reserved=3,
        )
        ProductionRecord.objects.create(
            date=today,
            shift=2,
            product=self.product,
            quantity=12,
            user=self.user,
        )
        response = self.client.get(
            reverse("operations_analytics"),
            {"start": today.isoformat(), "end": today.isoformat(), "shift": "2", "granularity": "week"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.card(response, "Producción del periodo")["value"], "12")
        self.assertEqual(self.card(response, "Inventario físico actual")["value"], "8")
        self.assertEqual(self.card(response, "Inventario comprometido")["value"], "3")
        self.assertEqual(self.card(response, "Inventario libre")["value"], "5")
        self.assertEqual(self.card(response, "Neto por fabricar")["value"], "15")
        self.assertEqual(self.card(response, "Pedidos con faltante de inventario")["value"], "1")
        stock_chart = self.chart(response, "Composición del inventario físico")
        self.assertEqual(stock_chart["kind"], "doughnut")
        self.assertEqual(stock_chart["values"], [5, 3])
        comparison_chart = self.chart(response, "Demanda, disponible y pendiente por producto")
        self.assertEqual(len(comparison_chart["datasets"]), 3)
        self.assertEqual(comparison_chart["datasets"][0]["values"], [20])
        self.assertEqual(comparison_chart["datasets"][1]["values"], [5])
        self.assertEqual(comparison_chart["datasets"][2]["values"], [15])
        self.assertTrue(order.pk)

    def test_zero_inventory_is_not_rendered_as_a_composition_chart(self):
        response = self.client.get(reverse("operations_analytics"))
        stock_chart = self.chart(response, "Composición del inventario físico")
        self.assertEqual(stock_chart["values"], [0, 0])
        self.assertFalse(stock_chart["has_data"])
        self.assertContains(response, "Sin valores para representar")

    def test_logistics_freight_is_counted_once_per_order(self):
        today = timezone.localdate()
        order = self.make_order(
            status="INVOICED",
            invoice_date=today,
            lines=[
                (self.product, Decimal("100.00"), 10),
                (self.second_product, Decimal("50.00"), 5),
            ],
        )
        Dispatch.objects.create(
            order=order,
            actual_date=today,
            freight_total=Decimal("2500.00"),
            freight_thermopor=Decimal("1500.00"),
            user=self.user,
        )
        response = self.client.get(
            reverse("analytics"), {"start": today.isoformat(), "end": today.isoformat()}
        )
        self.assertIn("$ 2.500,00 / $ 1.500,00", self.card(response, "Flete total / THERMOPOR")["value"])
        operations = self.client.get(
            reverse("operations_analytics"),
            {"start": today.isoformat(), "end": today.isoformat()},
        )
        self.assertEqual(self.card(operations, "Despachos del periodo")["value"], "15")

    def test_cycle_time_uses_status_history_and_invoice_date(self):
        order = self.make_order()
        Order.objects.filter(pk=order.pk).update(created_at=timezone.now() - timedelta(days=4))
        OrderStatusHistory.objects.create(
            order=order,
            previous="BILLING",
            current="INVOICED",
            user=self.user,
        )
        response = self.client.get(reverse("operations_analytics"))
        cycle_card = self.card(response, "Ciclo promedio / mediano")
        self.assertIn("4.0 / 4.0 días", cycle_card["value"])

    def test_invoice_export_has_summary_detail_filters_and_cop_format(self):
        self.make_order(
            lines=[
                (self.product, Decimal("100.00"), 10),
                (self.second_product, Decimal("50.00"), 5),
            ]
        )
        response = self.client.get(
            reverse("reports"), {"report": "invoice", "export": "xlsx"}
        )
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content))
        self.assertEqual(workbook.sheetnames, ["Resumen", "Detalle", "Filtros", "Totales", "Indicadores", "Ventas mensuales", "Clientes", "Productos", "Vendedores"])
        self.assertEqual(workbook["Resumen"]["A2"].value, "Generado")
        self.assertEqual(workbook["Detalle"]["A1"].value, "Pedido")
        self.assertEqual(workbook["Detalle"]["F2"].number_format, '"$" #,##0.00')
        self.assertEqual(workbook["Detalle"].auto_filter.ref, "A1:H2")
        filtered = self.client.get(
            reverse("reports"),
            {"report": "invoice", "export": "xlsx", "product": self.second_product.pk},
        )
        detail = load_workbook(BytesIO(filtered.content))["Detalle"]
        self.assertEqual(detail.max_column, 10)
        self.assertEqual(detail["F2"].value, "Panel B")
        self.assertEqual(detail["H2"].value, Decimal("50.00"))
        removed = self.client.get(reverse("reports"), {"report": "executive", "export": "xlsx"})
        self.assertEqual(removed.status_code, 404)

    def test_overdue_and_service_time_use_real_dates(self):
        from .operations import service_times, alert_filters
        today=timezone.localdate()
        overdue=self.make_order(status="DISPATCH")
        Dispatch.objects.create(order=overdue,planned_date=today-timedelta(days=2),user=self.user)
        unscheduled=self.make_order(status="DISPATCH")
        Dispatch.objects.create(order=unscheduled,user=self.user)
        due_today=self.make_order(status="DISPATCH")
        Dispatch.objects.create(order=due_today,planned_date=today,user=self.user)
        delivered=self.make_order(lines=[(self.product,Decimal("100"),1),(self.product,Decimal("100"),2),(self.second_product,Decimal("50"),1)])
        Order.objects.filter(pk=delivered.pk).update(created_at=timezone.now()-timedelta(days=5))
        Dispatch.objects.create(order=delivered,actual_date=today-timedelta(days=3),delivered_date=today,user=self.user,delivered_by=self.user)
        in_transit=self.make_order()
        Order.objects.filter(pk=in_transit.pk).update(created_at=timezone.now()-timedelta(days=4))
        Dispatch.objects.create(order=in_transit,actual_date=today-timedelta(days=1),user=self.user)
        filters={key: condition for key,_,condition in alert_filters(today)}
        self.assertEqual(list(Order.objects.filter(filters["overdue"])),[overdue])
        self.assertEqual(list(Order.objects.filter(filters["unscheduled"])),[unscheduled])
        self.assertEqual(list(Order.objects.filter(filters["delivered"])),[delivered])
        self.assertEqual(list(Order.objects.filter(filters["in_transit"])),[in_transit])
        customers,products=service_times(Order.objects.all())
        self.assertEqual(customers[0][1:],[2,Decimal("2.5"),1,Decimal("5.0")])
        self.assertEqual(products[0][1:],[2,Decimal("2.5"),1,Decimal("5.0")])
        self.assertEqual(products[1][1:],[1,Decimal("2.0"),1,Decimal("5.0")])
        response=self.client.get(reverse("operations_analytics"))
        self.assertContains(response,"Tiempo promedio de atención por artículo")
        self.assertContains(response,"2,5")
        self.assertContains(self.client.get(reverse("orders"),{"alert":"overdue"}),"Despacho atrasado")

    def test_pareto_of_products_uses_all_sales_and_not_top_ten_total(self):
        from .operations import pareto_rows
        rows=pareto_rows([("A",Decimal("70")),("B",Decimal("20")),("C",Decimal("10"))])
        self.assertEqual(rows[1][2:],[Decimal("20.0"),Decimal("90.0")])
        self.assertEqual(rows[-1][-1],Decimal("100.0"))

    def test_analytics_requires_authentication(self):
        self.client.logout()
        response = self.client.get(reverse("analytics"))
        self.assertEqual(response.status_code, 302)

    @staticmethod
    def _warehouse():
        from .models import Warehouse

        return Warehouse.objects.get_or_create(name="Principal")[0]
