from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django import forms
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, Http404
from django.shortcuts import render
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import models as m
from . import services as s
from .operations import delivery_state
from .templatetags.erp_format import report_value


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
    "invoice":"Ventas y facturación",
    "plan":"Inventario y plan de producción",
    "dispatch":"Seguimiento de pedidos y entregas",
}
REPORT_FILTERS={
    "invoice": {"start","end","quick","customer","seller","product","city","mode","vat"},
    "plan": {"product"},
    "dispatch": {"start","end","quick","customer","seller","product","city","state","mode","vat","carrier"},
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
    if kind == "plan":
        rows=s.stock_plan()
        if d.get("product"):
            rows=[r for r in rows if r["product"]==d["product"]]
        return ["Producto","Físico","Reservado","Disponible","Demanda","Pendiente"], [[r["product"].name,r["physical"],r["reserved"],r["available"],r["required"],r["pending"]] for r in rows]
    if kind == "invoice":
        qs=filtered_orders(m.Order.objects.filter(status="INVOICED"),d,"invoice__date")
        if d.get("product"):
            lines=m.OrderItem.objects.filter(order__in=qs,product=d["product"])
            return ["Pedido","Factura","Fecha de factura","Cliente","Vendedor","Producto","Unidades","Subtotal línea COP","IVA línea COP","Total línea COP"],list(
                lines.order_by("-order__invoice__date","pk").values_list("order__number","order__invoice__number","order__invoice__date","order__customer_name","order__seller__name","product_name","quantity","subtotal","vat","total")
            )
        return ["Pedido","Factura","Fecha de factura","Cliente","Vendedor","Subtotal COP","IVA COP","Total COP"],list(qs.order_by("-invoice__date","pk").values_list("number","invoice__number","invoice__date","customer_name","seller__name","subtotal","vat","total"))
    if kind == "dispatch":
        qs=filtered_orders(m.Order.objects.all(),d).select_related("dispatch","seller")
        today=timezone.localdate()
        rows=[]
        for order in qs.order_by("-created_at","pk"):
            dispatch=getattr(order,"dispatch",None)
            planned=getattr(dispatch,"planned_date",None)
            actual=getattr(dispatch,"actual_date",None)
            delivered=getattr(dispatch,"delivered_date",None)
            overdue=(today-planned).days if order.status=="DISPATCH" and planned and planned<today else 0
            rows.append([order.number,order.customer_name,order.get_status_display(),delivery_state(order,today),timezone.localdate(order.created_at),planned,actual,delivered,overdue,getattr(dispatch,"tracking_number",""),getattr(dispatch,"driver",""),getattr(dispatch,"plate",""),getattr(dispatch,"freight_total",None),getattr(dispatch,"freight_thermopor",None),order.total])
        return ["Pedido","Cliente","Estado comercial","Estado logístico","Fecha pedido","Despacho previsto","Despacho efectivo","Entrega real","Días de atraso despacho","Guía","Conductor","Placa","Flete total COP","Flete Thermopor COP","Total pedido COP"],rows
    raise ValueError("Reporte no disponible")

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
            summary.cell(summary.max_row,2).number_format='"$" #,##0.00' if "COP" in str(header) else '#,##0'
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
                cell.number_format='"$" #,##0.00'
            elif isinstance(cell.value,(int,Decimal)) and header not in ("Pedido","Factura","NIT","Guía"):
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
            totals.cell(totals.max_row,2).number_format='"$" #,##0.00' if "COP" in header else '#,##0'
    format_sheet(totals)
    out=BytesIO()
    wb.save(out)
    return out.getvalue()

@login_required
def reports(request):
    kind=request.GET.get("report","plan")
    if kind not in REPORTS:
        raise Http404("Reporte no disponible")
    form=Filter(request.GET)
    for field in list(form.fields):
        if field not in REPORT_FILTERS[kind]:
            del form.fields[field]
    headers,rows=[],[]
    if form.is_valid():
        headers,rows=data(kind,form.cleaned_data)
        if request.GET.get("export")=="xlsx":
            response=HttpResponse(workbook(headers,rows,form.cleaned_data,REPORTS[kind]),content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            response["Content-Disposition"]=f'attachment; filename="thermopor-{kind}.xlsx"'
            return response
    return render(request,"reports.html",{"form":form,"kind":kind,"reports":REPORTS.items(),"title":REPORTS[kind],"headers":headers,"rows":[[report_value(value,header) for value,header in zip(row,headers)] for row in rows[:500]],"count":len(rows)})
