"""Operational metrics: dispatch dates and actual delivery are distinct."""
from collections import defaultdict
from decimal import Decimal
from django.db.models import Q
from django.utils import timezone
from .models import OrderItem

ALERTS = [
    ("overdue", "Despachos atrasados"),
    ("unscheduled", "Despachos sin fecha"),
    ("in_transit", "En tránsito / entrega pendiente"),
    ("missing_tracking", "Despachados sin guía"),
    ("delivered", "Entregados"),
]

def alert_filters(today=None):
    today = today or timezone.localdate()
    shipped = Q(status__in=("BILLING", "INVOICED"), dispatch__actual_date__isnull=False)
    return [
        (*ALERTS[0], Q(status="DISPATCH", dispatch__planned_date__lt=today)),
        (*ALERTS[1], Q(status="DISPATCH", dispatch__planned_date__isnull=True)),
        (*ALERTS[2], shipped & Q(dispatch__delivered_date__isnull=True)),
        (*ALERTS[3], shipped & Q(dispatch__tracking_number="")),
        (*ALERTS[4], shipped & Q(dispatch__delivered_date__isnull=False)),
    ]

def delivery_state(order, today=None):
    today = today or timezone.localdate()
    dispatch = getattr(order, "dispatch", None)
    if order.status == "CANCELLED":
        return "Anulado"
    if dispatch and dispatch.delivered_date:
        return "Entregado"
    if dispatch and dispatch.actual_date:
        return "En tránsito / sin confirmación"
    if order.status == "DISPATCH":
        if not dispatch or not dispatch.planned_date:
            return "Sin fecha programada"
        if dispatch.planned_date < today:
            return "Despacho atrasado"
        return "Despacho programado"
    if order.status in ("BILLING", "INVOICED"):
        return "Sin despacho registrado"
    return "Pendiente de despacho"

def service_times(orders, product=None):
    """One observation per order/customer or order/product, in calendar days."""
    eligible = orders.filter(status__in=("BILLING", "INVOICED"), dispatch__actual_date__isnull=False)
    lines = OrderItem.objects.filter(order__in=eligible)
    if product:
        lines = lines.filter(product=product)
    by_order = {}
    customers = defaultdict(list)
    products = defaultdict(list)
    for pk, customer_id, name, created, shipped, delivered in eligible.values_list(
        "pk", "customer_id", "customer__name", "created_at", "dispatch__actual_date", "dispatch__delivered_date"
    ):
        created_date = timezone.localdate(created)
        if shipped < created_date:
            continue
        days_dispatch = (shipped-created_date).days
        days_delivery = (delivered-created_date).days if delivered and delivered >= shipped else None
        by_order[pk] = (days_dispatch, days_delivery)
        customers[(customer_id, name)].append(by_order[pk])
    for pk, product_id, name in lines.order_by().values_list("order_id", "product_id", "product__name").distinct():
        if pk in by_order:
            products[(product_id, name)].append(by_order[pk])
    def rows(group):
        result = []
        for (_, name), times in sorted(group.items(), key=lambda item: (-len(item[1]), item[0][1])):
            delivered = [value for _, value in times if value is not None]
            avg = lambda values: (Decimal(sum(values))/len(values)).quantize(Decimal("0.1")) if values else None
            result.append([name, len(times), avg([value for value, _ in times]), len(delivered), avg(delivered)])
        return result
    return rows(customers), rows(products)


def pareto_rows(ranked):
    ranked = list(ranked)
    total = sum((value for _, value in ranked), Decimal(0))
    cumulative = Decimal(0)
    rows = []
    for name, value in ranked:
        cumulative += value
        share = (value*100/total).quantize(Decimal("0.1")) if total else Decimal(0)
        accumulated = (cumulative*100/total).quantize(Decimal("0.1")) if total else Decimal(0)
        rows.append([name, value, share, accumulated])
    return rows
