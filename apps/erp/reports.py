from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django import forms
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import models as m
from . import services as s


class Filter(forms.Form):
    start=forms.DateField(required=False,label="Desde",widget=forms.DateInput(attrs={"type":"date"}))
    end=forms.DateField(required=False,label="Hasta",widget=forms.DateInput(attrs={"type":"date"}))
    quick=forms.ChoiceField(required=False,label="Rango rápido",choices=[
        ("","Personalizado"),("today","Hoy"),("7d","Últimos 7 días"),
        ("30d","Últimos 30 días"),("month","Este mes"),("last_month","Mes anterior"),("ytd","Año actual"),
    ])
    customer=forms.ModelChoiceField(queryset=m.Customer.objects.order_by("name"),required=False,label="Cliente")
    seller=forms.ModelChoiceField(queryset=m.Seller.objects.order_by("name"),required=False,label="Vendedor")
    product=forms.ModelChoiceField(queryset=m.Product.objects.order_by("name"),required=False,label="Producto")
    city=forms.ModelChoiceField(queryset=m.City.objects.order_by("name"),required=False,label="Ciudad")
    state=forms.ChoiceField(choices=[("","Todos")]+m.STATUS_CHOICES,required=False,label="Estado")
    mode=forms.ChoiceField(choices=[("","Todas"),("BRANDED","Membrete"),("CASH","CONTADO")],required=False,label="Modalidad")
    vat=forms.ChoiceField(choices=[("","Todos"),("1","Con IVA"),("0","Sin IVA")],required=False,label="Tratamiento de IVA")
    shift=forms.ChoiceField(choices=[("","Todos"),("1","Turno 1"),("2","Turno 2")],required=False,label="Turno")
    carrier=forms.ChoiceField(required=False,label="Transportador / conductor")
    granularity=forms.ChoiceField(choices=[("day","Diaria"),("week","Semanal"),("month","Mensual")],required=False,label="Granularidad",initial="month")

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        carriers=m.Dispatch.objects.exclude(driver="").order_by("driver").values_list("driver","driver").distinct()
        self.fields["carrier"].choices=[("","Todos")]+list(carriers)

    def clean(self):
        d=super().clean()
        today=timezone.localdate()
        quick=d.get("quick")
        if quick=="today":
            d["start"]=d["end"]=today
        elif quick in ("7d","30d"):
            d["start"]=today-timedelta(days=6 if quick=="7d" else 29)
            d["end"]=today
        elif quick=="month":
            d["start"]=today.replace(day=1)
            d["end"]=today
        elif quick=="last_month":
            last_day=today.replace(day=1)-timedelta(days=1)
            d["start"]=last_day.replace(day=1)
            d["end"]=last_day
        elif quick=="ytd":
            d["start"]=today.replace(month=1,day=1)
            d["end"]=today
        if d.get("start") and d.get("end") and d["start"]>d["end"]:
            raise forms.ValidationError("La fecha inicial es posterior a la final.")
        return d

def filtered_orders(queryset,d,date_field="created_at__date"):
    for key,field in (("customer","customer"),("seller","seller"),("city","delivery_city"),("state","status"),("mode","remittance_mode"),("carrier","dispatch__driver")):
        if d.get(key):
            queryset=queryset.filter(**{field:d[key]})
    if d.get("vat") in ("0","1"):
        queryset=queryset.filter(includes_vat=d["vat"]=="1")
    if d.get("product"):
        queryset=queryset.filter(items__product=d["product"]).distinct()
    if d.get("start"):
        queryset=queryset.filter(**{date_field+"__gte":d["start"]})
    if d.get("end"):
        queryset=queryset.filter(**{date_field+"__lte":d["end"]})
    return queryset

REPORTS={
    "executive":"Resumen ejecutivo",
    "plan":"Plan de producción",
    "stock":"Inventario disponible",
    "pending":"Saldo pendiente de producir",
    "client":"Ventas por cliente y mes (antes de IVA)",
    "seller":"Ventas por vendedor (antes de IVA)",
    "city":"Ventas por ciudad (antes de IVA)",
    "product":"Ventas por producto (antes de IVA)",
    "pareto":"Pareto de clientes",
    "invoice":"Facturación",
    "state":"Importes antes de IVA por estado",
    "clientstate":"Pedidos por cliente y estado",
    "month":"Ventas mensuales por modalidad (antes de IVA)",
    "shift":"Producción por turno",
    "movement":"Movimientos de inventario",
    "throughput":"Producción frente a despachos",
    "dispatch":"Historial de despachos",
    "freight":"Fletes por despacho",
    "cancel":"Pedidos anulados",
    "incomplete":"Transporte incompleto",
}
FILTER_LABELS={
    "start":"Fecha inicial",
    "end":"Fecha final",
    "quick":"Rango rápido",
    "customer":"Cliente",
    "seller":"Vendedor",
    "product":"Producto",
    "city":"Ciudad",
    "state":"Estado",
    "mode":"Modalidad",
    "vat":"Tratamiento de IVA",
    "shift":"Turno",
    "carrier":"Transportador / conductor",
    "granularity":"Granularidad",
}
def data(kind,d):
    sales=kind in ("client","seller","city","product","pareto","month","invoice","executive")
    datefield="invoice__date" if sales else "created_at__date"
    if kind in ("dispatch","incomplete","freight"):
        datefield="dispatch__actual_date"
    qs=filtered_orders(m.Order.objects.all(),d,datefield)
    if kind in ("plan","stock","pending"):
        rows=s.stock_plan()
        if d.get("product"):
            rows=[r for r in rows if r["product"]==d["product"]]
        if kind=="pending": rows=[r for r in rows if r["pending"]>0]
        return ["Producto","Físico","Reservado","Disponible","Demanda","Pendiente"],[[r["product"].name,r["physical"],r["reserved"],r["available"],r["required"],r["pending"]] for r in rows]
    if kind=="throughput":
        production=m.ProductionRecord.objects.all()
        if d.get("start"): production=production.filter(date__gte=d["start"])
        if d.get("end"): production=production.filter(date__lte=d["end"])
        if d.get("product"): production=production.filter(product=d["product"])
        if d.get("shift"): production=production.filter(shift=d["shift"])
        production_rows=[
            (date,"Producción",product,units,f"Turno {shift}")
            for date,shift,product,units in production.values("date","shift","product__name")
            .annotate(units=Sum("quantity"))
            .order_by("date","shift","product__name")
            .values_list("date","shift","product__name","units")
        ]
        dispatched=filtered_orders(
            m.Order.objects.filter(status__in=("BILLING","INVOICED")),
            d,
            "dispatch__actual_date",
        ).filter(dispatch__actual_date__isnull=False)
        dispatch_lines=m.OrderItem.objects.filter(order__in=dispatched)
        if d.get("product"): dispatch_lines=dispatch_lines.filter(product=d["product"])
        dispatch_rows=[
            (date,"Despacho",product,units,"—")
            for date,product,units in dispatch_lines.values("order__dispatch__actual_date","product_name")
            .annotate(units=Sum("quantity"))
            .order_by("order__dispatch__actual_date","product_name")
            .values_list("order__dispatch__actual_date","product_name","units")
        ]
        return ["Fecha","Tipo","Producto","Unidades","Turno"],sorted(production_rows+dispatch_rows)
    if kind in ("shift","movement"):
        field="date" if kind=="shift" else "created_at__date"
        q=m.ProductionRecord.objects.all() if kind=="shift" else m.InventoryMovement.objects.all()
        if d.get("start"): q=q.filter(**{field+"__gte":d["start"]})
        if d.get("end"): q=q.filter(**{field+"__lte":d["end"]})
        if d.get("product"): q=q.filter(product=d["product"])
        if kind=="shift" and d.get("shift"): q=q.filter(shift=d["shift"])
        if kind=="shift":
            return ["Fecha","Turno","Producto","Unidades"],list(q.values("date","shift","product__name").annotate(units=Sum("quantity")).order_by("date","shift","product__name").values_list("date","shift","product__name","units"))
        return ["Fecha","Producto","Movimiento","Cantidad","Referencia","Motivo"],[(x.created_at.date(),x.product.name,x.kind,x.quantity,x.reference,x.reason) for x in q.select_related("product").order_by("-created_at")]
    if sales:
        qs=qs.filter(status="INVOICED")
        lines=m.OrderItem.objects.filter(order__in=qs)
        if d.get("product"): lines=lines.filter(product=d["product"])
        if kind=="executive":
            orders=qs.aggregate(n=Count("pk"),sales=Sum("subtotal")) if not d.get("product") else {
                "n":qs.count(),"sales":lines.aggregate(value=Sum("subtotal"))["value"]
            }
            net=orders["sales"] or Decimal(0)
            canceled=filtered_orders(m.Order.objects.filter(status="CANCELLED"),d).count()
            pending_orders=filtered_orders(m.Order.objects.filter(status="BILLING"),d)
            pending_lines=m.OrderItem.objects.filter(order__in=pending_orders)
            if d.get("product"):
                pending_lines=pending_lines.filter(product=d["product"])
            pending=pending_lines.aggregate(value=Sum("subtotal"))["value"] if d.get("product") else pending_orders.aggregate(value=Sum("subtotal"))["value"]
            pending=pending or Decimal(0)
            return ["Indicador","Valor"],[
                ("Ventas facturadas antes de IVA COP",net),
                ("Pedidos facturados",orders["n"]),
                ("Ticket promedio COP",net/orders["n"] if orders["n"] else Decimal(0)),
                ("Pedidos anulados",canceled),
                ("Pendiente de facturación COP",pending),
            ]
        if kind=="client":
            rows=lines.annotate(month=TruncMonth("order__invoice__date")).values("order__customer_identification","order__customer_name","month").annotate(value=Sum("subtotal")).order_by("month","order__customer_name")
            return ["NIT","Cliente","Mes","Venta neta COP"],[(r["order__customer_identification"],r["order__customer_name"],r["month"],r["value"]) for r in rows]
        if kind=="seller":
            return ["Vendedor","Venta neta COP"],list(lines.values("order__seller__name").annotate(value=Sum("subtotal")).order_by("-value").values_list("order__seller__name","value"))
        if kind=="city":
            return ["Ciudad","Venta neta COP"],list(lines.values("order__delivery_city__name").annotate(value=Sum("subtotal")).order_by("-value").values_list("order__delivery_city__name","value"))
        if kind=="product":
            return ["Producto","Unidades","Venta neta COP"],list(lines.values("product_name").annotate(units=Sum("quantity"),value=Sum("subtotal")).order_by("-value").values_list("product_name","units","value"))
        if kind=="pareto":
            customer_sales=list(
                lines.values("order__customer_identification","order__customer_name")
                .annotate(value=Sum("subtotal"))
                .order_by("-value","order__customer_name")
                .values_list("order__customer_identification","order__customer_name","value")
            )
            total=sum((value for _,_,value in customer_sales),Decimal(0))
            cumulative=Decimal(0)
            rows=[]
            for identification,name,value in customer_sales:
                cumulative+=value
                share=(cumulative*Decimal(100)/total).quantize(Decimal("0.1")) if total else Decimal(0)
                rows.append((identification,name,value,share,"Sí" if cumulative>=total*Decimal("0.8") and total else "No"))
            return ["NIT","Cliente","Venta neta COP","Participación acumulada %","Alcanza 80%"],rows
        if kind=="invoice":
            if d.get("product"):
                return ["Pedido","Factura","Fecha de factura","Cliente","Vendedor","Producto","Unidades","Subtotal línea COP","IVA línea COP","Total línea COP"],list(
                    lines.order_by("-order__invoice__date").values_list(
                        "order__number","order__invoice__number","order__invoice__date",
                        "order__customer_name","order__seller__name","product_name",
                        "quantity","subtotal","vat","total",
                    )
                )
            return ["Pedido","Factura","Fecha de factura","Cliente","Vendedor","Subtotal COP","IVA COP","Total COP"],list(qs.order_by("-invoice__date").values_list("number","invoice__number","invoice__date","customer_name","seller__name","subtotal","vat","total"))
        return ["Mes","Modalidad","Venta neta COP"],list(lines.annotate(month=TruncMonth("order__invoice__date")).values("month","order__remittance_mode").annotate(value=Sum("subtotal")).order_by("month").values_list("month","order__remittance_mode","value"))
    if kind=="state":
        lines=m.OrderItem.objects.filter(order__in=qs)
        if d.get("product"): lines=lines.filter(product=d["product"])
        return ["Estado","Valor antes de IVA COP"],list(lines.values("order__status").annotate(value=Sum("subtotal")).order_by("order__status").values_list("order__status","value"))
    if kind=="clientstate":
        return ["NIT","Cliente","Estado","Pedidos"],list(qs.values("customer_identification","customer_name","status").annotate(n=Count("pk",distinct=True)).order_by("customer_name","status").values_list("customer_identification","customer_name","status","n"))
    if kind in ("dispatch","incomplete","freight"):
        qs=qs.filter(dispatch__isnull=False,status__in=["DISPATCH","BILLING","INVOICED"])
        if kind=="incomplete":
            qs=qs.filter(Q(dispatch__driver="")|Q(dispatch__phone="")|Q(dispatch__plate="")|Q(dispatch__driver_id_number=""))
        if kind=="freight":
            return ["Remisión","Cliente","Fecha efectiva","Flete total COP","Flete Thermopor COP"],list(qs.order_by("-created_at").values_list("number","customer_name","dispatch__actual_date","dispatch__freight_total","dispatch__freight_thermopor"))
        return ["Remisión","Cliente","Fecha efectiva","Conductor","Placa","Flete total COP","Flete Thermopor COP"],list(qs.order_by("-created_at").values_list("number","customer_name","dispatch__actual_date","dispatch__driver","dispatch__plate","dispatch__freight_total","dispatch__freight_thermopor"))
    if kind=="cancel":
        qs=qs.filter(status="CANCELLED")
    return ["Pedido","Cliente","Estado","Subtotal COP","Total COP"],list(qs.order_by("-created_at").values_list("number","customer_name","status","subtotal","total"))

def format_sheet(ws):
    ws.freeze_panes="A2"
    ws.auto_filter.ref=ws.dimensions
    for c in ws[1]:
        c.fill=PatternFill("solid",fgColor="155BA3")
        c.font=Font(color="FFFFFF",bold=True)
        c.alignment=Alignment(wrap_text=True,vertical="center")
        ws.column_dimensions[get_column_letter(c.column)].width=max(15,min(36,len(str(c.value))+4))
    ws.row_dimensions[1].height=30

def workbook(headers,rows,filters,report="Reporte"):
    wb=Workbook()
    summary=wb.active
    summary.title="Resumen"
    summary.append(["THERMOPOR · "+report])
    summary.append(["Generado",timezone.localtime().strftime("%Y-%m-%d %H:%M %Z")])
    summary.append(["Filas de detalle",len(rows)])
    summary.append(["Filtros aplicados",sum(bool(value) for value in filters.values())])
    summary.column_dimensions["A"].width=32
    summary.column_dimensions["B"].width=40
    summary["A1"].font=Font(color="FFFFFF",bold=True,size=14)
    summary["A1"].fill=PatternFill("solid",fgColor="142B45")
    summary.merge_cells("A1:B1")
    summary["A2"].font=Font(bold=True)
    summary["A3"].font=Font(bold=True)
    summary["A4"].font=Font(bold=True)
    summary.append([])
    summary.append(["Totales del detalle","Valor"])
    summary["A6"].fill=PatternFill("solid",fgColor="155BA3")
    summary["B6"].fill=PatternFill("solid",fgColor="155BA3")
    summary["A6"].font=Font(color="FFFFFF",bold=True)
    summary["B6"].font=Font(color="FFFFFF",bold=True)
    for index,header in enumerate(headers):
        values=[row[index] for row in rows if isinstance(row[index],(int,Decimal)) and not isinstance(row[index],bool)]
        if values and ("COP" in str(header) or header in ("Unidades","Pedidos","Cantidad","Físico","Reservado","Disponible","Demanda","Pendiente")):
            summary.append([header,sum(values,0)])
            summary.cell(summary.max_row,2).number_format='"COP" #,##0.00' if "COP" in str(header) else '#,##0'
    if report=="Resumen ejecutivo":
        summary.append([])
        summary.append(["Indicador ejecutivo","Valor"])
        header_row=summary.max_row
        for cell in summary[header_row]:
            cell.fill=PatternFill("solid",fgColor="155BA3")
            cell.font=Font(color="FFFFFF",bold=True)
        for label,value in rows:
            summary.append([label,value])
            if isinstance(value,Decimal) and "COP" in str(label):
                summary.cell(summary.max_row,2).number_format='"COP" #,##0.00'
    summary.freeze_panes="A7"
    ws=wb.create_sheet("Detalle")
    ws.append(headers)
    for values in rows:
        ws.append(list(values))
        for c in ws[ws.max_row]:
            if isinstance(c.value,str):
                c.data_type="s"
    for index,header in enumerate(headers,1):
        for row in ws.iter_rows(min_row=2,min_col=index,max_col=index):
            cell=row[0]
            if isinstance(cell.value,(int,Decimal)) and "COP" in str(header):
                cell.number_format='"COP" #,##0.00'
            elif isinstance(cell.value,(int,Decimal)):
                cell.number_format='#,##0.00' if isinstance(cell.value,Decimal) else '#,##0'
    format_sheet(ws)
    metadata=wb.create_sheet("Filtros")
    metadata.append(["Filtro","Valor"])
    for k,v in filters.items():
        if v:
            metadata.append([FILTER_LABELS.get(k,k),str(v)])
            metadata.cell(metadata.max_row,2).data_type="s"
    format_sheet(metadata)
    totals=wb.create_sheet("Totales")
    totals.append(["Columna","Total"])
    for i,header in enumerate(headers):
        if "COP" in header or header in ("Unidades","Pedidos","Cantidad","Físico","Reservado","Disponible","Demanda","Pendiente"):
            values=[r[i] for r in rows if isinstance(r[i],(int,Decimal))]
            totals.append([header,sum(values,0)])
            totals.cell(totals.max_row,2).number_format='#,##0.00' if "COP" in header else '#,##0'
    format_sheet(totals)
    out=BytesIO()
    wb.save(out)
    return out.getvalue()

@login_required
def reports(request):
    kind=request.GET.get("report","plan")
    if kind not in REPORTS: kind="plan"
    form=Filter(request.GET)
    headers,rows=[],[]
    if form.is_valid():
        headers,rows=data(kind,form.cleaned_data)
        if request.GET.get("export")=="xlsx":
            response=HttpResponse(workbook(headers,rows,form.cleaned_data,REPORTS[kind]),content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            response["Content-Disposition"]=f'attachment; filename="thermopor-{kind}.xlsx"'
            return response
    return render(request,"reports.html",{"form":form,"kind":kind,"reports":REPORTS.items(),"title":REPORTS[kind],"headers":headers,"rows":rows[:500],"count":len(rows)})
