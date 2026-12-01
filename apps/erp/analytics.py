from datetime import timedelta
from decimal import Decimal
from django.contrib.auth.decorators import login_required
from django.db.models import Sum, Count
from django.db.models.functions import TruncMonth
from django.shortcuts import render
from django.utils import timezone
from django.core.paginator import Paginator
from .models import Order, OrderItem, ProductionRecord, AuditLog, STATUS_CHOICES
from .services import stock_plan
from .reports import Filter

def chart(title, rows, currency=False, kind="bar"):
    rows=list(rows)
    maximum=max([abs(x[1]) for x in rows]+[1])
    return dict(title=title,currency=currency,kind=kind,rows=[dict(label=str(label),value=value,maximum=maximum) for label,value in rows],
                labels=[str(x[0]) for x in rows],values=[float(x[1]) for x in rows])

@login_required
def analytics(request, operational=False):
    form=Filter(request.GET)
    charts=[]
    cards=[]
    if form.is_valid():
        d=form.cleaned_data
        qs=Order.objects.all()
        for key,field in (("customer","customer"),("seller","seller"),("city","delivery_city"),("mode","remittance_mode"),("state","status")):
            if d.get(key): qs=qs.filter(**{field:d[key]})
        if d.get("product"): qs=qs.filter(items__product=d["product"]).distinct()
        order_qs=qs
        if d.get("start"): order_qs=order_qs.filter(created_at__date__gte=d["start"])
        if d.get("end"): order_qs=order_qs.filter(created_at__date__lte=d["end"])
        if operational:
            plan=stock_plan()
            if d.get("product"): plan=[r for r in plan if r["product"]==d["product"]]
            production=ProductionRecord.objects.all()
            if d.get("product"): production=production.filter(product=d["product"])
            if d.get("start"): production=production.filter(date__gte=d["start"])
            else: production=production.filter(date__gte=timezone.localdate()-timedelta(days=29))
            if d.get("end"): production=production.filter(date__lte=d["end"])
            cards=[("Inventario físico",sum(r["physical"] for r in plan)),("Unidades reservadas",sum(r["reserved"] for r in plan)),("Disponibles",sum(r["available"] for r in plan)),("Pendientes de producir",sum(r["pending"] for r in plan))]
            charts=[
                chart("Faltantes por producto",[(r["product"].name,r["pending"]) for r in sorted(plan,key=lambda r:r["pending"],reverse=True)[:10] if r["pending"]]),
                chart("Inventario comprometido",[(r["product"].name,r["reserved"]) for r in sorted(plan,key=lambda r:r["reserved"],reverse=True)[:10] if r["reserved"]]),
                chart("Producción diaria",[(x[0].isoformat(),x[1]) for x in production.values("date").annotate(n=Sum("quantity")).order_by("date").values_list("date","n")],kind="line"),
                chart("Producción por turno",[(f"Turno {x[0]}",x[1]) for x in production.values("shift").annotate(n=Sum("quantity")).order_by("shift").values_list("shift","n")]),
            ]
        else:
            sales=qs.filter(status="INVOICED")
            if d.get("start"): sales=sales.filter(invoice__date__gte=d["start"])
            if d.get("end"): sales=sales.filter(invoice__date__lte=d["end"])
            lines=OrderItem.objects.filter(order__in=sales)
            if d.get("product"): lines=lines.filter(product=d["product"])
            monthly=lines.annotate(month=TruncMonth("order__invoice__date")).values("month").annotate(n=Sum("subtotal")).order_by("month").values_list("month","n")
            labels=dict(STATUS_CHOICES)
            cards=[("Pedidos registrados",order_qs.count()),("Pedidos facturados",sales.count()),("Ventas antes de IVA",lines.aggregate(n=Sum("subtotal"))["n"] or 0),("Unidades facturadas",lines.aggregate(n=Sum("quantity"))["n"] or 0)]
            charts=[
                chart("Ventas mensuales antes de IVA",[(m.strftime("%Y-%m"),v) for m,v in monthly],True,"line"),
                chart("Pedidos por estado",[(labels[k],v) for k,v in order_qs.values("status").annotate(n=Count("pk",distinct=True)).order_by("status").values_list("status","n")]),
                chart("Ventas por vendedor",lines.values("order__seller__name").annotate(n=Sum("subtotal")).order_by("-n").values_list("order__seller__name","n")[:10],True),
                chart("Principales clientes",lines.values("order__customer_name").annotate(n=Sum("subtotal")).order_by("-n").values_list("order__customer_name","n")[:10],True),
                chart("Productos más vendidos",lines.values("product_name").annotate(n=Sum("quantity")).order_by("-n").values_list("product_name","n")[:10]),
            ]
    return render(request,"analytics.html",dict(form=form,charts=charts,cards=cards,operational=operational))

@login_required
def operations_analytics(request):
    return analytics(request,operational=True)

@login_required
def audit_log(request):
    qs=AuditLog.objects.select_related("user").order_by("-created_at")
    q=request.GET.get("q","").strip()
    if q:
        from django.db.models import Q
        qs=qs.filter(Q(action__icontains=q)|Q(entity__icontains=q)|Q(user__username__icontains=q))
    return render(request,"audit.html",dict(page=Paginator(qs,40).get_page(request.GET.get("page")),q=q))
