from datetime import timedelta
from decimal import Decimal
from statistics import median

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Max, Q, Sum
from django.db.models.functions import TruncDay, TruncMonth, TruncWeek
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from .models import (
    STATUS_CHOICES,
    AuditLog,
    Customer,
    Dispatch,
    Order,
    OrderItem,
    OrderStatusHistory,
    ProductionRecord,
)
from .reports import Filter, filtered_orders
from .services import stock_plan
from .operations import alert_filters, service_times, pareto_rows as build_pareto_rows
from .templatetags.erp_format import cop


def chart(title, rows, currency=False, kind="bar", report=None, href="", axis="x"):
    rows = list(rows)
    maximum = max([abs(float(value)) for _, value in rows] + [1])
    result = {
        "title": title,
        "currency": currency,
        "kind": kind,
        "report": report,
        "href": href,
        "axis": axis,
        "has_data": any(value is not None and value != 0 for _, value in rows),
        "rows": [
            {"label": str(label), "value": value, "maximum": maximum}
            for label, value in rows
        ],
        "labels": [str(label) for label, _ in rows],
        "values": [float(value) for _, value in rows],
        "datasets": [{"label": title, "values": [float(value) for _, value in rows]}],
    }
    if kind in ("pie", "doughnut") and rows:
        colors = ["#155ba3", "#16836d", "#d27b16", "#7652a3", "#0891b2", "#be4563", "#6c8c42"]
        total = sum((Decimal(str(value or 0)) for _, value in rows), Decimal(0))
        angle = Decimal(0)
        segments = []
        stops = []
        if total:
            for index, (label, value) in enumerate(rows):
                share = Decimal(str(value or 0)) * Decimal(100) / total
                end = angle + share
                color = colors[index % len(colors)]
                segments.append(
                    {
                        "label": str(label),
                        "value": value,
                        "percent": float(share),
                        "color": color,
                    }
                )
                stops.append(f"{color} {angle:.3f}% {end:.3f}%")
                angle = end
        result["pie_segments"] = segments
        result["donut_style"] = f"conic-gradient({', '.join(stops)})" if stops else ""
        result["donut_total"] = total
    return result


def chart_series(title, labels, datasets, kind="line", report=None, href=""):
    values = datasets[0]["values"] if datasets else []
    rows = list(zip(labels, values))
    result = chart(title, rows, kind=kind, report=report, href=href)
    result["labels"] = [str(label) for label in labels]
    result["datasets"] = [
        {"label": item["label"], "values": [float(value) for value in item["values"]]}
        for item in datasets
    ]
    result["fallback_datasets"] = [
        {
            "label": item["label"],
            "rows": [
                {
                    "label": str(label),
                    "value": value,
                    "maximum": max([abs(float(row)) for row in item["values"]] + [1]),
                }
                for label, value in zip(labels, item["values"])
            ],
        }
        for item in datasets
    ]
    return result


def _format_count(value):
    return f"{int(value):,}".replace(",", ".")


def _format_money(value):
    return cop(value or 0)


def _subtotal_total(orders, filters):
    if filters.get("product"):
        return (
            OrderItem.objects.filter(order__in=orders, product=filters["product"])
            .aggregate(value=Sum("subtotal"))["value"]
            or Decimal(0)
        )
    return orders.aggregate(value=Sum("subtotal"))["value"] or Decimal(0)


def _delta(current, previous):
    if not previous:
        return "Sin base comparable" if current else "0,0 %"
    change = (current - previous) * Decimal(100) / previous
    formatted = f"{change:+.1f}".replace(".", ",")
    return f"{formatted} %"


def _filter_url(request, report, overrides=None):
    report = {
        "executive":"invoice","client":"invoice","seller":"invoice","city":"invoice","product":"invoice","pareto":"invoice","month":"invoice",
        "stock":"plan","pending":"plan","clientstate":"dispatch","state":"dispatch","cancel":"dispatch","freight":"dispatch","incomplete":"dispatch","throughput":"dispatch"
    }.get(report, report)
    if report not in ("invoice","plan","dispatch"):
        return ""
    from .reports import REPORT_FILTERS
    params = request.GET.copy()
    for key in list(params):
        if key not in REPORT_FILTERS[report]:
            params.pop(key)
    params["report"] = report
    for key, value in (overrides or {}).items():
        params[key] = value
    return f"{reverse('reports')}?{params.urlencode()}"


def _dashboard_chart_groups(charts):
    trend = [
        item
        for item in charts
        if item["kind"] == "line" and not item["title"].startswith("Pareto")
    ]
    distribution = [item for item in charts if item["kind"] in ("pie", "doughnut", "polarArea")]
    comparisons = [
        item
        for item in charts
        if (
            item["kind"] not in ("line", "pie", "doughnut", "polarArea")
            or item["title"].startswith("Pareto")
        )
    ]
    if len(trend) == 1:
        trend[0]["layout"] = "full"
    elif trend:
        trend[0]["layout"] = "featured"
        for item in trend[1:]:
            item["layout"] = "compact"
    for item in distribution:
        item["layout"] = "compact"
    for item in comparisons:
        item["layout"] = "regular"
    groups = []
    for title, items in (
        ("Tendencias y evolución", trend),
        ("Distribución y participación", distribution),
        ("Desempeño y prioridades", comparisons),
    ):
        if items:
            groups.append({"title": title, "charts": items})
    return groups


def _dashboard_primary_cards(cards, operational):
    labels = (
        (
            "Producción del periodo",
            "Despachos del periodo",
            "Inventario físico actual",
            "Neto por fabricar",
        )
        if operational
        else (
            "Ventas facturadas antes de IVA",
            "Pedidos recibidos",
            "Ticket promedio facturado",
            "Variación frente al periodo anterior",
        )
    )
    by_label = {item["label"]: item for item in cards}
    primary = [by_label[label] for label in labels if label in by_label]
    primary_labels = set(labels)
    return primary, [item for item in cards if item["label"] not in primary_labels]


def _period_label(date_value, granularity):
    if granularity == "day":
        return date_value.strftime("%d %b %Y")
    if granularity == "week":
        iso_date = date_value.isocalendar()
        return f"Sem. {iso_date.week} · {iso_date.year}"
    return date_value.strftime("%Y-%m")


def _analytics_context(request, operational, form):
    filters = form.cleaned_data
    order_qs = filtered_orders(Order.objects.all(), filters, "created_at__date")
    charts = []
    cards = []
    tables = []

    if operational:
        plan = stock_plan()
        if filters.get("product"):
            plan = [row for row in plan if row["product"].pk == filters["product"].pk]
        production = ProductionRecord.objects.all()
        if filters.get("product"):
            production = production.filter(product=filters["product"])
        if filters.get("shift"):
            production = production.filter(shift=filters["shift"])
        if filters.get("start"):
            production = production.filter(date__gte=filters["start"])
        if filters.get("end"):
            production = production.filter(date__lte=filters["end"])

        truncation = {
            "day": TruncDay,
            "week": TruncWeek,
            "month": TruncMonth,
        }[filters.get("granularity") or "month"]
        production_by_date = list(
            production.annotate(period=truncation("date"))
            .values("period")
            .annotate(units=Sum("quantity"))
            .order_by("period")
            .values_list("period", "units")
        )
        production_total = production.aggregate(value=Sum("quantity"))["value"] or 0
        production_products = list(
            production.values("product__name")
            .annotate(units=Sum("quantity"))
            .order_by("-units")
            .values_list("product__name", "units")[:10]
        )
        shifts = list(
            production.values("shift")
            .annotate(units=Sum("quantity"))
            .order_by("shift")
            .values_list("shift", "units")
        )

        dispatch_orders = filtered_orders(
            Order.objects.filter(status__in=("BILLING", "INVOICED")),
            filters,
            "dispatch__actual_date",
        ).filter(dispatch__actual_date__isnull=False)
        dispatch_lines = OrderItem.objects.filter(order__in=dispatch_orders)
        if filters.get("product"):
            dispatch_lines = dispatch_lines.filter(product=filters["product"])
        dispatched_total = dispatch_lines.aggregate(value=Sum("quantity"))["value"] or 0
        dispatched_by_date = dict(
            dispatch_lines.annotate(period=truncation("order__dispatch__actual_date"))
            .values("period")
            .annotate(units=Sum("quantity"))
            .order_by()
            .values_list("period", "units")
        )
        production_dates = {
            date_value.date() if hasattr(date_value, "date") else date_value
            for date_value, _ in production_by_date
        }
        dispatch_dates = {
            date_value.date() if hasattr(date_value, "date") else date_value
            for date_value in dispatched_by_date
        }
        dates = sorted(production_dates | dispatch_dates)
        granularity = filters.get("granularity") or "month"
        charts = [
            chart_series(
                "Producción frente a despachos",
                [_period_label(date_value, granularity) for date_value in dates],
                [
                    {
                        "label": "Producido",
                        "values": [
                            sum(
                                value
                                for period, value in production_by_date
                                if (period.date() if hasattr(period, "date") else period)
                                == date_value
                            )
                            for date_value in dates
                        ],
                    },
                    {
                        "label": "Despachado",
                        "values": [
                            sum(
                                value
                                for period, value in dispatched_by_date.items()
                                if (period.date() if hasattr(period, "date") else period)
                                == date_value
                            )
                            for date_value in dates
                        ],
                    },
                ],
                report="throughput",

            ),
            chart("Producción por producto", production_products, axis="y"),
            chart(
                "Producción por turno",
                [(f"Turno {shift}", quantity) for shift, quantity in shifts],
            ),
        ]

        state_counts = list(
            order_qs.values("status")
            .annotate(orders=Count("pk", distinct=True))
            .order_by("status")
            .values_list("status", "orders")
        )
        state_labels = dict(STATUS_CHOICES)
        charts.append(
            chart(
                "Distribución de pedidos por estado",
                [(state_labels[key], count) for key, count in state_counts],
                kind="doughnut",
                report="clientstate",
                href=_filter_url(request, "clientstate"),
            )
        )
        inventory_reserved = sum(row["reserved"] for row in plan)
        inventory_free = sum(row["available"] for row in plan)
        priority_products = sorted(
            (item for item in plan if item["required"] or item["available"]),
            key=lambda item: (item["required"], item["pending"]),
            reverse=True,
        )[:8]
        charts.extend(
            [
                chart(
                    "Composición del inventario físico",
                    [("Libre", inventory_free), ("Comprometido", inventory_reserved)],
                    kind="doughnut",
                    report="stock",
                    href=_filter_url(request, "stock"),
                ),
                chart_series(
                    "Demanda, disponible y pendiente por producto",
                    [row["product"].name for row in priority_products],
                    [
                        {
                            "label": "Demanda",
                            "values": [row["required"] for row in priority_products],
                        },
                        {
                            "label": "Disponible",
                            "values": [row["available"] for row in priority_products],
                        },
                        {
                            "label": "Por fabricar",
                            "values": [row["pending"] for row in priority_products],
                        },
                    ],
                    kind="bar",
                    report="pending",
                    href=_filter_url(request, "pending"),
                ),
                chart(
                    "Participación de la producción por turno",
                    [(f"Turno {shift}", quantity) for shift, quantity in shifts],
                    kind="doughnut",
                    report="shift",

                ),
            ]
        )

        current_orders = list(order_qs.values("pk", "status", "created_at"))
        history = {}
        if current_orders:
            order_ids = [row["pk"] for row in current_orders]
            for order_id, state, created_at in OrderStatusHistory.objects.filter(
                order_id__in=order_ids
            ).values_list("order_id", "current", "created_at"):
                key = (order_id, state)
                history[key] = max(created_at, history.get(key, created_at))
        now = timezone.now()
        ages_by_state = {}
        for row in current_orders:
            entered = history.get((row["pk"], row["status"]), row["created_at"])
            age_days = max(0, (now - entered).total_seconds() / 86400)
            ages_by_state.setdefault(row["status"], []).append(age_days)
        age_rows = [
            (
                state_labels.get(state, state),
                Decimal(str(median(ages))).quantize(Decimal("0.1")),
            )
            for state, ages in sorted(ages_by_state.items())
        ]
        charts.append(chart("Antigüedad mediana por estado (días)", age_rows, axis="y"))

        invoiced = filtered_orders(
            Order.objects.filter(status="INVOICED"), filters, "invoice__date"
        )
        invoice_history = dict(
            OrderStatusHistory.objects.filter(order__in=invoiced, current="INVOICED")
            .values("order_id")
            .annotate(completed=Max("created_at"))
            .values_list("order_id", "completed")
        )
        elapsed = []
        for order_id, created_at in invoiced.values_list("pk", "created_at"):
            completed = invoice_history.get(order_id)
            if completed and completed >= created_at:
                elapsed.append((completed - created_at).total_seconds() / 86400)
        average_cycle = (
            Decimal(str(sum(elapsed) / len(elapsed))).quantize(Decimal("0.1"))
            if elapsed
            else None
        )
        median_cycle = (
            Decimal(str(median(elapsed))).quantize(Decimal("0.1")) if elapsed else None
        )

        production_order_items = OrderItem.objects.filter(order__in=order_qs.filter(status="PRODUCTION"))
        if filters.get("product"):
            production_order_items = production_order_items.filter(product=filters["product"])
        short_products = [row["product"].pk for row in plan if row["pending"] > 0]
        blocked_order_ids = {
            order_id for order_id in production_order_items.filter(
                product_id__in=short_products
            ).values_list("order_id", flat=True).distinct()
        }
        logistical_orders = order_qs.filter(
            status__in=("DISPATCH", "BILLING", "INVOICED"), dispatch__isnull=False
        ).filter(
            Q(dispatch__driver="")
            | Q(dispatch__driver_id_number="")
            | Q(dispatch__phone="")
            | Q(dispatch__plate="")
        )
        pending_dispatch = order_qs.filter(status="DISPATCH").count()
        pending_billing = order_qs.filter(status="BILLING")
        pending_production = sorted(plan, key=lambda row: row["pending"], reverse=True)
        pending_production = [row for row in pending_production if row["pending"]][:10]
        tables = [
            {
                "title": "Productos pendientes de fabricar",
                "headers": ["Producto", "Demanda", "Disponible", "Neto por fabricar"],
                "href": _filter_url(request, "pending"),
                "rows": [
                    [
                        row["product"].name,
                        row["required"],
                        row["available"],
                        row["pending"],
                    ]
                    for row in pending_production
                ],
            }
        ]
        cards = [
            {"label": "Producción del periodo", "value": _format_count(production_total), "help": "Unidades registradas por fecha y turno."},
            {"label": "Despachos del periodo", "value": _format_count(dispatched_total), "help": "Unidades asociadas a despachos efectivos según fecha del despacho."},
            {"label": "Inventario físico actual", "value": _format_count(sum(row["physical"] for row in plan)), "help": "Saldo físico vigente; no es una reconstrucción histórica."},
            {"label": "Inventario comprometido", "value": _format_count(sum(row["reserved"] for row in plan)), "help": "Unidades reservadas para despachos."},
            {"label": "Inventario libre", "value": _format_count(sum(row["available"] for row in plan)), "help": "Físico menos reservado."},
            {"label": "Demanda para producción", "value": _format_count(sum(row["required"] for row in plan)), "help": "Unidades de pedidos en estado Para producción."},
            {"label": "Neto por fabricar", "value": _format_count(sum(row["pending"] for row in plan)), "help": "Máximo entre demanda menos inventario libre, por producto."},
            {"label": "Pedidos con faltante de inventario", "value": _format_count(len(blocked_order_ids)), "help": "Estimación por producto; el sistema no asigna faltantes a pedidos."},
            {"label": "Pendientes de despacho", "value": _format_count(pending_dispatch), "help": "Pedidos actualmente en estado Para despachar."},
            {"label": "Pendientes de facturación", "value": _format_count(pending_billing.count()), "help": _format_money(_subtotal_total(pending_billing, filters))},
            {"label": "Ciclo promedio / mediano", "value": f"{average_cycle if average_cycle is not None else '—'} / {median_cycle if median_cycle is not None else '—'} días", "help": "Desde creación del pedido hasta el registro de estado Facturado."},
            {"label": "Alertas logísticas", "value": _format_count(logistical_orders.count()), "help": "Falta conductor, identificación, teléfono o placa."},
        ]
        for key, label, condition in alert_filters():
            cards.append({"label": label, "value": _format_count(order_qs.filter(condition).count()),
                "help": "Según los pedidos y filtros seleccionados."})
        by_customer, by_product = service_times(order_qs, filters.get("product"))
        for title, rows in (("Tiempo promedio de atención por cliente", by_customer),
                            ("Tiempo promedio de atención por artículo", by_product)):
            tables.append({"title": title, "headers": ["Nombre","Pedidos despachados","Prom. pedido → despacho (días)","Entregas confirmadas","Prom. pedido → entrega (días)"], "rows": rows})
        primary_cards, supporting_cards = _dashboard_primary_cards(cards, operational=True)
        return {
            "cards": cards,
            "primary_cards": primary_cards,
            "supporting_cards": supporting_cards,
            "charts": charts,
            "chart_groups": _dashboard_chart_groups(charts),
            "tables": tables,
            "operational": True,
            "form": form,
            "filters": filters,
        }

    sales = filtered_orders(Order.objects.filter(status="INVOICED"), filters, "invoice__date")
    sales_lines = OrderItem.objects.filter(order__in=sales)
    if filters.get("product"):
        sales_lines = sales_lines.filter(product=filters["product"])
    sales_total = sales_lines.aggregate(value=Sum("subtotal"))["value"] or Decimal(0)
    invoiced_count = sales.count()
    average_ticket = sales_total / invoiced_count if invoiced_count else Decimal(0)

    comparison = None
    if filters.get("start") and filters.get("end"):
        days = (filters["end"] - filters["start"]).days + 1
        prior_filters = dict(filters)
        prior_filters["start"] = filters["start"] - timedelta(days=days)
        prior_filters["end"] = filters["start"] - timedelta(days=1)
        prior_sales = filtered_orders(
            Order.objects.filter(status="INVOICED"), prior_filters, "invoice__date"
        )
        prior_lines = OrderItem.objects.filter(order__in=prior_sales)
        if filters.get("product"):
            prior_lines = prior_lines.filter(product=filters["product"])
        prior_total = prior_lines.aggregate(value=Sum("subtotal"))["value"] or Decimal(0)
        comparison = _delta(sales_total, prior_total)

    active_customers = sales.values("customer_id").distinct().count()
    recurring_customers = (
        sales.values("customer_id")
        .annotate(order_count=Count("pk", distinct=True))
        .filter(order_count__gt=1)
        .count()
    )
    new_customers = Customer.objects.all()
    if filters.get("customer"):
        new_customers = new_customers.filter(pk=filters["customer"].pk)
    if filters.get("seller"):
        new_customers = new_customers.filter(seller=filters["seller"])
    if filters.get("city"):
        new_customers = new_customers.filter(city=filters["city"])
    if filters.get("start"):
        new_customers = new_customers.filter(created_at__date__gte=filters["start"])
    if filters.get("end"):
        new_customers = new_customers.filter(created_at__date__lte=filters["end"])

    granularity = filters.get("granularity") or "month"
    truncation = {"day": TruncDay, "week": TruncWeek, "month": TruncMonth}[granularity]
    granularity_label = {"day": "diaria", "week": "semanal", "month": "mensual"}[granularity]
    trend = (
        sales_lines.annotate(period=truncation("order__invoice__date"))
        .values("period")
        .annotate(value=Sum("subtotal"))
        .order_by("period")
        .values_list("period", "value")
    )
    charts.append(
        chart(
            f"Ventas facturadas · vista {granularity_label}",
            [(_period_label(period.date() if hasattr(period, "date") else period, granularity), value) for period, value in trend],
            True,
            "line",
            "invoice",
            _filter_url(request, "invoice"),
        )
    )

    state_counts = list(
        order_qs.values("status")
        .annotate(orders=Count("pk", distinct=True))
        .order_by("status")
        .values_list("status", "orders")
    )
    state_labels = dict(STATUS_CHOICES)
    charts.append(
    chart(
        "Participación de pedidos recibidos por estado",
        [(state_labels[state], count) for state, count in state_counts],
        kind="doughnut",
        report="clientstate",
        href=_filter_url(request, "clientstate"),
    )
    )

    sales_by_seller = list(
        sales_lines.values("order__seller__name")
        .annotate(value=Sum("subtotal"))
        .order_by("-value")
        .values_list("order__seller__name", "value")[:10]
    )
    sales_by_city = list(
        sales_lines.values("order__delivery_city__name")
        .annotate(value=Sum("subtotal"))
        .order_by("-value")
        .values_list("order__delivery_city__name", "value")[:10]
    )
    all_sales_by_customer = list(
        sales_lines.values("order__customer_id","order__customer__name")
        .annotate(value=Sum("subtotal"))
        .order_by("-value","order__customer_id")
        .values_list("order__customer__name", "value")
    )
    sales_by_customer = all_sales_by_customer[:10]
    products = list(
        sales_lines.values("product_name")
        .annotate(value=Sum("subtotal"), units=Sum("quantity"))
        .order_by("-value")
        .values_list("product_name", "value", "units")[:10]
    )
    charts.extend(
        [
            chart("Ventas por vendedor", sales_by_seller, True, report="seller", href=_filter_url(request, "seller"), axis="y"),
            chart("Ventas por ciudad", sales_by_city, True, report="city", href=_filter_url(request, "city"), axis="y"),
            chart("Top 10 clientes", sales_by_customer, True, report="client", href=_filter_url(request, "client"), axis="y"),
            chart("Ventas por producto antes de IVA", [(name, value) for name, value, _ in products], True, report="product", href=_filter_url(request, "product"), axis="y"),
            chart("Unidades facturadas por producto", list(sales_lines.values("product_name").annotate(units=Sum("quantity")).order_by("-units").values_list("product_name", "units")[:10]), report="product", href=_filter_url(request, "product"), axis="y"),
        ]
    )
    seller_share = list(
        sales_lines.values("order__seller__name")
        .annotate(value=Sum("subtotal"))
        .order_by("-value")
        .values_list("order__seller__name", "value")
    )
    if len(seller_share) > 5:
        seller_share = seller_share[:5] + [
            ("Otros vendedores", sum((value for _, value in seller_share[5:]), Decimal(0)))
        ]
    charts.append(
        chart(
            "Participación de ventas por vendedor",
            seller_share,
            True,
            kind="doughnut",
            report="seller",
            href=_filter_url(request, "seller"),
        )
    )
    cumulative = Decimal(0)
    pareto_rows = []
    for (name, value) in sales_by_customer:
        cumulative += value
        pareto_rows.append((name, float(cumulative * 100 / sales_total) if sales_total else 0))
    running_sales = Decimal(0)
    pareto_customer_count = 0
    for customer_index, (_, customer_sales) in enumerate(all_sales_by_customer, 1):
        running_sales += customer_sales
        if sales_total and running_sales >= sales_total * Decimal("0.8"):
            pareto_customer_count = customer_index
            break
    charts.append(
        chart_series(
            "Pareto de clientes · participación acumulada (referencia 80%)",
            [name for name, _ in pareto_rows],
            [
                {"label": "Participación acumulada", "values": [value for _, value in pareto_rows]},
                {"label": "Referencia Pareto 80%", "values": [80 for _ in pareto_rows]},
            ],
            report="pareto",
            href=_filter_url(request, "pareto"),
        )
    )

    vat_rows = list(
        sales_lines.values("order__includes_vat")
        .annotate(value=Sum("subtotal"), orders=Count("order_id", distinct=True))
        .order_by("order__includes_vat")
        .values_list("order__includes_vat", "value")
    )
    charts.append(
        chart(
            "Operaciones facturadas con y sin IVA",
            [("Con IVA" if has_vat else "Sin IVA", value or Decimal(0)) for has_vat, value in vat_rows],
            True,
            "doughnut",
            report="invoice",
            href=_filter_url(request, "invoice"),
        )
    )
    price_history = list(
        sales_lines.values("order__invoice__date", "product_name", "unit_price")
        .annotate(operations=Count("pk"))
        .order_by("-order__invoice__date", "product_name", "unit_price")[:30]
    )
    price_history.reverse()
    charts.append(
        chart(
            "Precios históricos facturados · valor unitario",
            [
                (f"{row['order__invoice__date']} · {row['product_name']}", row["unit_price"])
                for row in price_history
            ],
            True,
            "line",
            "product",
            _filter_url(request, "product"),
        )
    )

    canceled = order_qs.filter(status="CANCELLED").count()
    pending_invoice = order_qs.filter(status="BILLING")
    pending_invoice_value = _subtotal_total(pending_invoice, filters)
    received_orders = order_qs.count()

    freight_orders = filtered_orders(
        Order.objects.all(), filters, "dispatch__actual_date"
    ).filter(dispatch__isnull=False)
    freight = Dispatch.objects.filter(order__in=freight_orders).aggregate(
        total=Sum("freight_total"), thermopor=Sum("freight_thermopor")
    )
    cards = [
        {"label": "Ventas facturadas antes de IVA", "value": _format_money(sales_total), "help": "Por fecha de factura; no representa recaudo.", "href": _filter_url(request, "invoice")},
        {"label": "Pedidos recibidos", "value": _format_count(received_orders), "help": "Por fecha de creación; incluye todos los estados.", "href": _filter_url(request, "clientstate")},
        {"label": "Ticket promedio facturado", "value": _format_money(average_ticket), "help": "Ventas netas facturadas / pedidos facturados."},
        {"label": "Variación frente al periodo anterior", "value": comparison or "Seleccione fechas para comparar", "help": "Compara intervalos de igual duración; no calcula si falta periodo."},
        {"label": "Clientes nuevos registrados", "value": _format_count(new_customers.count()), "help": "Fecha de alta del maestro de clientes; no implica una venta."},
        {"label": "Clientes activos / recurrentes", "value": f"{_format_count(active_customers)} / {_format_count(recurring_customers)}", "help": "Activos con factura en el periodo; recurrentes con más de una factura."},
        {"label": "Clientes para alcanzar 80% de ventas", "value": f"{_format_count(pareto_customer_count)} / {_format_count(len(all_sales_by_customer))}" if sales_total else "—", "help": "Menor cantidad de clientes ordenados por ventas que alcanza el 80% acumulado."},
        {"label": "Pedidos anulados", "value": _format_count(canceled), "help": "No se incluyen en ventas facturadas.", "href": _filter_url(request, "cancel", {"state": "CANCELLED"})},
        {"label": "Pendiente de facturación", "value": _format_money(pending_invoice_value), "help": "Subtotal de pedidos en estado Para facturar; no es venta facturada.", "href": _filter_url(request, "state", {"state": "BILLING"})},
        {"label": "Flete total / THERMOPOR", "value": f"{_format_money(freight['total'])} / {_format_money(freight['thermopor'])}", "help": "Fletes de despachos por fecha efectiva; se suma una vez por pedido.", "href": _filter_url(request, "freight")},
    ]
    vat_breakdown = list(
        sales_lines.values("order__includes_vat")
        .annotate(orders=Count("order_id", distinct=True), net=Sum("subtotal"))
        .order_by("order__includes_vat")
    )
    tables = [
        {
            "title": "Distribución de operaciones por tratamiento de IVA",
            "headers": ["Operación", "Pedidos facturados", "Ventas antes de IVA COP"],
            "href": _filter_url(request, "invoice"),
            "rows": [
                [
                    "Con IVA" if row["order__includes_vat"] else "Sin IVA",
                    row["orders"],
                    row["net"] or Decimal(0),
                ]
                for row in vat_breakdown
            ],
        }
    ]
    ranked_products = sales_lines.values("product_id","product__name").annotate(value=Sum("subtotal")).order_by("-value","product_id").values_list("product__name","value")
    for title, ranked in (("Pareto de clientes · top 10", all_sales_by_customer),
                          ("Pareto de artículos · top 10", ranked_products)):
        rows = build_pareto_rows(ranked)
        tables.append({"title": title, "headers":["Nombre","Venta neta COP","Participación %","Acumulado %"],"rows":rows[:10],"href":_filter_url(request,"invoice")})
        if "artículos" in title:
            charts.append(chart_series("Pareto de artículos · participación acumulada (referencia 80%)",
                [row[0] for row in rows[:10]],
                [{"label":"Participación acumulada","values":[row[3] for row in rows[:10]]},{"label":"Referencia Pareto 80%","values":[80 for row in rows[:10]]}]))
    primary_cards, supporting_cards = _dashboard_primary_cards(cards, operational=False)
    return {
        "cards": cards,
        "primary_cards": primary_cards,
        "supporting_cards": supporting_cards,
        "charts": charts,
        "chart_groups": _dashboard_chart_groups(charts),
        "tables": tables,
        "operational": False,
        "form": form,
        "filters": filters,
    }


@login_required
def analytics(request, operational=False):
    form = Filter(request.GET)
    context = _analytics_context(request, operational, form) if form.is_valid() else {
        "cards": [],
        "primary_cards": [],
        "supporting_cards": [],
        "charts": [],
        "chart_groups": [],
        "tables": [],
        "operational": operational,
        "form": form,
        "filters": {},
    }
    report_kind = "dispatch" if operational else "invoice"
    report_url = _filter_url(request, report_kind)
    context["report_url"] = report_url
    context["export_url"] = f"{report_url}&export=xlsx"
    return render(request, "analytics.html", context)


@login_required
def operations_analytics(request):
    return analytics(request, operational=True)


@login_required
def audit_log(request):
    qs = AuditLog.objects.select_related("user").order_by("-created_at")
    q = request.GET.get("q", "").strip()
    if q:
        from django.db.models import Q

        qs = qs.filter(Q(action__icontains=q) | Q(entity__icontains=q) | Q(user__username__icontains=q))
    return render(request, "audit.html", {"page": Paginator(qs, 40).get_page(request.GET.get("page")), "q": q})
