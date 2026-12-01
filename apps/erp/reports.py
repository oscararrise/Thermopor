from io import BytesIO
from decimal import Decimal
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum, Q
from django.db.models.functions import TruncMonth
from django.http import HttpResponse
from django.shortcuts import render
from django import forms
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from . import models as m, services as s

class Filter(forms.Form):
    start=forms.DateField(required=False,label="Desde",widget=forms.DateInput(attrs={"type":"date"}))
    end=forms.DateField(required=False,label="Hasta",widget=forms.DateInput(attrs={"type":"date"}))
    customer=forms.ModelChoiceField(queryset=m.Customer.objects.all(),required=False,label="Cliente")
    seller=forms.ModelChoiceField(queryset=m.Seller.objects.all(),required=False,label="Vendedor")
    product=forms.ModelChoiceField(queryset=m.Product.objects.all(),required=False,label="Producto")
    city=forms.ModelChoiceField(queryset=m.City.objects.all(),required=False,label="Ciudad")
    state=forms.ChoiceField(choices=[("","Todos")]+m.STATUS_CHOICES,required=False,label="Estado")
    mode=forms.ChoiceField(choices=[("","Todas"),("BRANDED","Membrete"),("CASH","CONTADO")],required=False,label="Modalidad")
    def clean(self):
        d=super().clean()
        if d.get("start") and d.get("end") and d["start"]>d["end"]:
            raise forms.ValidationError("La fecha inicial es posterior a la final.")
        return d

REPORTS={
    "plan":"Plan de producción",
    "stock":"Inventario disponible",
    "pending":"Saldo pendiente de producir",
    "client":"Ventas por cliente y mes (antes de IVA)",
    "seller":"Ventas por vendedor (antes de IVA)",
    "state":"Importes antes de IVA por estado",
    "clientstate":"Pedidos por cliente y estado",
    "month":"Ventas mensuales por modalidad (antes de IVA)",
    "shift":"Producción por turno",
    "movement":"Movimientos de inventario",
    "dispatch":"Historial de despachos",
    "freight":"Fletes por despacho",
    "cancel":"Pedidos anulados",
    "incomplete":"Transporte incompleto",
}
def data(kind,d):
    qs=m.Order.objects.all()
    for key,field in (("customer","customer"),("seller","seller"),("city","delivery_city"),("state","status"),("mode","remittance_mode")):
        if d.get(key):
            qs=qs.filter(**{field:d[key]})
    if d.get("product"):
        qs=qs.filter(items__product=d["product"]).distinct()
    if kind in ("plan","stock","pending"):
        rows=s.stock_plan()
        if d.get("product"):
            rows=[r for r in rows if r["product"]==d["product"]]
        if kind=="pending": rows=[r for r in rows if r["pending"]>0]
        return ["Producto","Físico","Reservado","Disponible","Demanda","Pendiente"],[[r["product"].name,r["physical"],r["reserved"],r["available"],r["required"],r["pending"]] for r in rows]
    if kind in ("shift","movement"):
        field="date" if kind=="shift" else "created_at__date"
        q=m.ProductionRecord.objects.all() if kind=="shift" else m.InventoryMovement.objects.all()
        if d.get("start"): q=q.filter(**{field+"__gte":d["start"]})
        if d.get("end"): q=q.filter(**{field+"__lte":d["end"]})
        if d.get("product"): q=q.filter(product=d["product"])
        if kind=="shift":
            return ["Fecha","Turno","Producto","Unidades"],list(q.values("date","shift","product__name").annotate(units=Sum("quantity")).order_by("date","shift","product__name").values_list("date","shift","product__name","units"))
        return ["Fecha","Producto","Movimiento","Cantidad","Referencia","Motivo"],[(x.created_at.date(),x.product.name,x.kind,x.quantity,x.reference,x.reason) for x in q.select_related("product").order_by("-created_at")]
    sales=kind in ("client","seller","month")
    datefield="invoice__date" if sales else "created_at__date"
    if kind in ("dispatch","incomplete","freight"):
        datefield="dispatch__actual_date"
    if d.get("start"): qs=qs.filter(**{datefield+"__gte":d["start"]})
    if d.get("end"): qs=qs.filter(**{datefield+"__lte":d["end"]})
    if sales:
        qs=qs.filter(status="INVOICED")
        # Use line amounts for product-specific sales, not full order totals.
        lines=m.OrderItem.objects.filter(order__in=qs)
        if d.get("product"): lines=lines.filter(product=d["product"])
        if kind=="client":
            rows=lines.annotate(month=TruncMonth("order__invoice__date")).values("order__customer_identification","order__customer_name","month").annotate(value=Sum("subtotal")).order_by("month","order__customer_name")
            return ["NIT","Cliente","Mes","Venta neta COP"],[(r["order__customer_identification"],r["order__customer_name"],r["month"],r["value"]) for r in rows]
        if kind=="seller":
            return ["Vendedor","Venta neta COP"],list(lines.values("order__seller__name").annotate(value=Sum("subtotal")).order_by("-value").values_list("order__seller__name","value"))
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

def workbook(headers,rows,filters):
    wb=Workbook()
    ws=wb.active
    ws.title="Reporte"
    ws.append(headers)
    for values in rows:
        ws.append(list(values))
        for c in ws[ws.max_row]:
            if isinstance(c.value,str):
                c.data_type="s"
            if isinstance(c.value,Decimal):
                c.number_format='#,##0.00'
    format_sheet(ws)
    metadata=wb.create_sheet("Filtros")
    metadata.append(["Filtro","Valor"])
    for k,v in filters.items():
        if v:
            metadata.append([k,str(v)])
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
            response=HttpResponse(workbook(headers,rows,form.cleaned_data),content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            response["Content-Disposition"]=f'attachment; filename="thermopor-{kind}.xlsx"'
            return response
    return render(request,"reports.html",dict(form=form,kind=kind,reports=REPORTS.items(),title=REPORTS[kind],headers=headers,rows=rows[:500],count=len(rows)))
