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
from .catalog import ProductChoice, product_key
from . import services as s
from .operations import delivery_state
from .templatetags.erp_format import report_value, grouped, cop
from . import report_analysis as analysis


class Filter(forms.Form):
    start=forms.DateField(required=False,label="Desde",widget=forms.DateInput(attrs={"type":"date"}))
    end=forms.DateField(required=False,label="Hasta",widget=forms.DateInput(attrs={"type":"date"}))
    quick=forms.ChoiceField(required=False,label="Rango rápido",choices=[
        ("","Personalizado"),("today","Hoy"),("7d","Últimos 7 días"),
        ("30d","Últimos 30 días"),("month","Este mes"),("last_month","Mes anterior"),("ytd","Año actual"),
    ])
    customer=forms.ModelChoiceField(queryset=m.Customer.objects.order_by("name"),required=False,label="Cliente")
    seller=forms.ModelChoiceField(queryset=m.Seller.objects.order_by("name"),required=False,label="Vendedor")
    product=ProductChoice(queryset=m.Product.objects.all(),required=False,label="Producto")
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
    "invoice":"Gestión comercial y clientes",
    "plan":"Inventario y planeación de producción",
    "dispatch":"Cumplimiento de pedidos y entregas",
}
REPORT_CATALOG={
    "invoice":{"description":"Ventas netas, facturación, concentración de clientes y productos, desempeño por vendedor.","category":"Comercial","icon":"chart-no-axes-combined.svg"},
    "plan":{"description":"Existencias disponibles, reservas y faltantes por fabricar para priorizar producción.","category":"Inventario","icon":"package.svg"},
    "dispatch":{"description":"Estado de pedidos, puntualidad de despacho, atrasos y tiempos reales de atención.","category":"Logística","icon":"truck.svg"},
}
OVERVIEW_FILTERS={"start","end","quick","customer","seller","product","city"}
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
        qs=filtered_orders(m.Order.objects.filter(status="INVOICED",invoice__isnull=False),d,"invoice__date")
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

def write_rows(ws,headers,rows):
    ws.append(headers)
    for row in rows:
        ws.append(list(row))
        for cell,header in zip(ws[ws.max_row],headers):
            if isinstance(cell.value,str):
                cell.data_type="s"
            elif isinstance(cell.value,(int,Decimal)) and not isinstance(cell.value,bool):
                if "COP" in header:
                    cell.number_format='"$" #,##0.00'
                elif header not in ("Pedido","Factura","NIT","Guía"):
                    cell.number_format='#,##0.00' if isinstance(cell.value,Decimal) else '#,##0'
            elif hasattr(cell.value,"strftime"):
                cell.number_format="dd/mm/yyyy"
    format_sheet(ws)

def write_metrics(ws,metrics,include_area=False):
    headers=["Indicador","Valor","Unidad","Definición"]
    if include_area:
        headers.insert(0,"Área")
    rows=[]
    for item in metrics:
        row=[item["label"],item["value"],item["unit"],item["note"]]
        if include_area:
            row.insert(0,item["area"])
        rows.append(row)
    write_rows(ws,headers,rows)
    value_column=3 if include_area else 2
    for index,item in enumerate(metrics,2):
        ws.cell(index,value_column).number_format='"$" #,##0.00' if item["unit"]=="COP" else ('0.0"%"' if item["unit"]=="%" else '#,##0.00' if item["unit"]=="días" else '#,##0')
    ws.column_dimensions[get_column_letter(value_column-1)].width=38
    ws.column_dimensions[get_column_letter(value_column+2)].width=70

def overview_workbook(groups,filters):
    wb=Workbook()
    summary=wb.active;summary.title="Resumen administrativo"
    metrics=[dict(metric,area=group["category"]) for group in groups for metric in group["analysis"]["metrics"]]
    write_metrics(summary,metrics,include_area=True)
    for group in groups:
        ws=wb.create_sheet(group["category"])
        write_metrics(ws,group["analysis"]["metrics"])
        ws.append([])
        ws.append([group["analysis"]["note"]])
    for group in groups:
        # Keep the overview workbook useful beyond the headline KPIs.
        wanted={"invoice":"Ventas mensuales","plan":"Prioridades","dispatch":"Estados"}[group["key"]]
        table=next(table for table in group["analysis"]["sections"] if table["sheet"]==wanted)
        ws=wb.create_sheet(wanted)
        write_rows(ws,table["headers"],table["rows"])
    metadata=wb.create_sheet("Filtros")
    write_rows(metadata,["Filtro","Valor"],[["Generado",timezone.localtime().strftime("%Y-%m-%d %H:%M %Z")]]+[[FILTER_LABELS.get(k,k),str(v)] for k,v in filters.items() if v]+[["Inventario","Saldo actual; solo se aplica el filtro de producto."]])
    out=BytesIO();wb.save(out);return out.getvalue()

def workbook(headers,rows,filters,report="Reporte",report_analysis=None):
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
    write_rows(ws,headers,rows)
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
    if report_analysis:
        metrics=wb.create_sheet("Indicadores")
        write_metrics(metrics,report_analysis["metrics"])
        metrics.append([])
        metrics.append([report_analysis["note"]])
        for table in report_analysis["sections"]:
            ws=wb.create_sheet(table["sheet"])
            write_rows(ws,table["headers"],table["rows"])
    out=BytesIO()
    wb.save(out)
    return out.getvalue()

def report_context(kind,filters,rows):
    if kind=="invoice":
        return analysis.commercial(filters)
    if kind=="plan":
        return analysis.inventory(rows)
    return analysis.logistics(filters,rows)

def chart_groups(specs):
    # Reuse the existing chart renderer without importing analytics at module load.
    from .analytics import chart
    return [{"title":"Análisis visual","charts":[chart(**spec) for spec in specs]}] if specs else []

def display_metric(item):
    value=item["value"]
    if item["unit"]=="COP":
        formatted=cop(value)
    elif value is None:
        formatted="—"
    else:
        formatted=str(grouped(value))+((" %" if item["unit"]=="%" else " días") if item["unit"] in ("%","días") else "")
    return dict(item,formatted=formatted)

def display_rows(headers,rows):
    return [[report_value(value,header) for value,header in zip(row,headers)] for row in rows]

# Column labels, widths and values follow the directory tables.
MASTER_EXPORTS = {
    "clientes": (
        ("Cliente", "NIT / cédula", "Ciudad", "Departamento", "Contacto", "Teléfono", "Vendedor"),
        (40, 22, 26, 24, 30, 22, 30),
        lambda x: (x.name, x.identification, x.city.name, x.city.department, x.contact, x.phone, x.seller.name),
    ),
    "productos": (
        ("Producto", "Código", "Precio lista (COP)", "IVA"),
        (46, 42, 24, 15),
        lambda x: (x.name, str(x.code), x.list_price, x.vat_rate / Decimal("100")),
    ),
    "vendedores": (
        ("Vendedor", "Usuario asociado"), (36, 36),
        lambda x: (x.name, str(x.user) if x.user_id else ""),
    ),
    "ciudades": (
        ("Ciudad", "Departamento"), (32, 32),
        lambda x: (x.name, x.department),
    ),
    "direcciones": (
        ("Dirección", "Cliente", "Ciudad", "Contacto", "Teléfono"),
        (48, 40, 26, 30, 22),
        lambda x: (x.address, x.customer.name, x.city.name, x.contact, x.phone),
    ),
}


def master_export(kind, title, records):
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    headers, widths, values = MASTER_EXPORTS[kind]
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title
    sheet.append((*headers, "Estado"))
    entries = records.iterator(chunk_size=1000)
    if kind == "productos":
        entries = sorted(entries, key=product_key)
    for row, item in enumerate(entries, start=2):
        for col, value in enumerate((*values(item), "Activo" if item.active else "Inactivo"), start=1):
            cell = sheet.cell(row, col)
            if isinstance(value, str):
                cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
                cell.data_type = "s"  # Preserve identifiers and never evaluate user text as a formula.
            else:
                cell.value = value
                if kind == "productos":
                    cell.number_format = '0.00%' if col == 4 else '"$" #,##0.00'
    format_sheet(sheet)
    for col, width in enumerate((*widths, 16), start=1):
        sheet.column_dimensions[get_column_letter(col)].width = width
    buffer = BytesIO()
    workbook.save(buffer)
    response = export_response(buffer.getvalue(), kind)
    response["Cache-Control"] = "private, no-store"
    return response


def stock_export(rows, title, slug):
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    generated = timezone.localtime()
    book = Workbook()
    sheet = book.active
    sheet.title = title
    sheet.merge_cells("A1:F1")
    sheet["A1"] = title
    sheet["A1"].font = Font(bold=True, size=15, color="0D2544")
    sheet.row_dimensions[1].height = 26
    sheet.merge_cells("A2:F2")
    sheet["A2"] = generated.strftime("Generado el %d/%m/%Y a las %H:%M %Z")
    sheet["A2"].font = Font(italic=True, color="475569")
    sheet.append(["Producto", "Requerido", "Físico", "Reservado", "Disponible", "Pendiente producir"])
    for cell, width in zip(sheet[3], (48, 16, 16, 16, 16, 24)):
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="155BA3")
        cell.alignment = Alignment(vertical="center")
        sheet.column_dimensions[cell.column_letter].width = width
    sheet.row_dimensions[3].height = 25
    fields = ("required", "physical", "reserved", "available", "pending")
    for index, row in enumerate(rows, start=4):
        name = sheet.cell(index, 1)
        name.value = ILLEGAL_CHARACTERS_RE.sub("", row["product"].name)
        name.data_type = "s"
        for col, field in enumerate(fields, start=2):
            cell = sheet.cell(index, col, row[field])
            cell.number_format = "#,##0"
            if field == "pending" and row[field] > 0:
                cell.font = Font(color="B42318", bold=True)
    sheet.freeze_panes = "B4"
    sheet.auto_filter.ref = f"A3:F{sheet.max_row}"
    buffer = BytesIO()
    book.save(buffer)
    response = export_response(buffer.getvalue(), f"{slug}-{generated:%Y-%m-%d}")
    response["Cache-Control"] = "private, no-store"
    return response


def order_export(order, items):
    book = Workbook()
    sheet = book.active
    sheet.title = "Productos"
    headers = ["Producto", "Paquetes", "Cantidad", "Valor unitario (COP)", "IVA (%)",
               "Antes de IVA (COP)", "IVA (COP)", "Total (COP)"]
    rows = [(x.product_name, x.packages, x.quantity, x.unit_price,
             x.vat_rate / 100 if order.includes_vat else Decimal(0),
             x.subtotal, x.vat, x.total) for x in items]
    write_rows(sheet, headers, rows)
    sheet.column_dimensions["A"].width = 48
    for cell in sheet["E"][1:]:
        cell.number_format = "0.00%"
    sheet.append(["Total", sum(i.packages for i in items), sum(i.quantity for i in items),
                  None, None, order.subtotal, order.vat, order.total])
    for cell in sheet[sheet.max_row]:
        cell.font = Font(bold=True)
        if cell.column >= 6:
            cell.number_format = '"$" #,##0.00'
    details = book.create_sheet("Pedido")
    fields = [("Pedido", str(order.number)), ("Fecha del pedido", timezone.template_localtime(order.created_at).strftime("%d/%m/%Y")),
              ("Estado", order.get_status_display()), ("Cliente", order.customer_name),
              ("NIT", order.customer_identification), ("Dirección", order.delivery_address),
              ("Ciudad", str(order.delivery_city)), ("Contacto", order.contact), ("Teléfono", order.phone),
              ("OC", order.purchase_order), ("Observaciones", order.notes)]
    dispatch = getattr(order, "dispatch", None)
    if dispatch and order.status in ("DISPATCH", "BILLING", "INVOICED"):
        fields.extend([("Transportador", dispatch.driver), ("Celular", dispatch.phone),
                       ("Placa", dispatch.plate), ("Guía", dispatch.tracking_number),
                       ("Flete total (COP)", dispatch.freight_total),
                       ("Flete Thermopor (COP)", dispatch.freight_thermopor)])
    write_rows(details, ["Campo", "Valor"], fields)
    details.column_dimensions["A"].width = 30
    details.column_dimensions["B"].width = 55
    buffer = BytesIO()
    book.save(buffer)
    response = export_response(buffer.getvalue(), f"pedido-{order.number}")
    response["Cache-Control"] = "private, no-store"
    return response


def export_response(content,kind):
    response=HttpResponse(content,content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"]=f'attachment; filename="thermopor-{kind}.xlsx"'
    return response

@login_required
def reports(request):
    kind=request.GET.get("report","overview")
    if kind!="overview" and kind not in REPORTS:
        raise Http404("Reporte no disponible")
    allowed=OVERVIEW_FILTERS if kind=="overview" else REPORT_FILTERS[kind]
    form=Filter(request.GET)
    for field in list(form.fields):
        if field not in allowed:
            del form.fields[field]
    catalog=[]
    from django.http import QueryDict
    for key,name in REPORTS.items():
        params=QueryDict(mutable=True)
        for field in REPORT_FILTERS[key]:
            if request.GET.get(field):
                params[field]=request.GET[field]
        params["report"]=key
        catalog.append({"key":key,"name":name,**REPORT_CATALOG[key],"url":"?"+params.urlencode()})
    general_params=QueryDict(mutable=True)
    for key in OVERVIEW_FILTERS:
        if request.GET.get(key):
            general_params[key]=request.GET[key]
    context={"form":form,"kind":kind,"reports":catalog,"title":REPORTS.get(kind,"Centro de reportes administrativos"),"overview_url":"?"+general_params.urlencode(),"valid":False}
    if not form.is_valid():
        return render(request,"reports.html",context)
    filters=form.cleaned_data
    context.update(valid=True,filters=filters)
    if kind=="overview":
        groups=[]
        for card in catalog:
            key=card["key"]
            scoped={field:value for field,value in filters.items() if field in REPORT_FILTERS[key]}
            # Only stock is needed for inventory. Sales aggregate directly without materializing invoice details.
            rows=data(key,scoped)[1] if key!="invoice" else []
            result=report_context(key,scoped,rows)
            indices={"invoice":(0,2,3,4),"plan":(1,2,4,5),"dispatch":(1,2,3,5)}[key]
            groups.append({**card,"analysis":result,
                "metrics":[display_metric(result["metrics"][index]) for index in indices]})
        if request.GET.get("export")=="xlsx":
            return export_response(overview_workbook(groups,filters),"dashboard-administrativo")
        context["groups"]=groups
        context["chart_groups"]=chart_groups([group["analysis"]["charts"][0] for group in groups])
        for chart in context["chart_groups"][0]["charts"]:
            chart["layout"]="compact"
    else:
        headers,rows=data(kind,filters)
        result=report_context(kind,filters,rows)
        if request.GET.get("export")=="xlsx":
            return export_response(workbook(headers,rows,filters,REPORTS[kind],result),kind)
        sections=[dict(table,rows=display_rows(table["headers"],table["rows"][:10]),count=len(table["rows"])) for table in result["sections"]]
        context.update(headers=headers,rows=display_rows(headers,rows[:500]),count=len(rows),metrics=[display_metric(item) for item in result["metrics"]],sections=sections,note=result["note"],chart_groups=chart_groups(result["charts"]))
    return render(request,"reports.html",context)
