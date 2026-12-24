"""Informes de consulta. No cambian pedidos, saldos ni documentos."""
from calendar import monthrange
from collections import defaultdict
from datetime import date
from decimal import Decimal
from io import BytesIO

from django import forms
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from . import models as m
from .monthly_sales import sequence
from .reports import export_response
from .services import audit
from .templatetags.erp_format import cop, grouped

MONTHS = "Ene Feb Mar Abr May Jun Jul Ago Sep Oct Nov Dic".split()
ZERO = Decimal("0.00")
TITLES = {
    "freight": "Liquidación de fletes",
    "production": "Pedidos para producción",
    "lookup": "Pedidos por cliente, OC y factura",
    "states": "Pedidos por estados",
    "invoices": "Consecutivo de facturas",
    "clients": "Ventas por cliente",
    "vat": "Ventas con y sin IVA",
    "units": "Unidades vendidas por producto",
    "sellers": "Ventas por vendedor",
}
HELP = {
    "freight": "Una fila por producto. Fecha de salida real o, si está pendiente, fecha prevista o de pedido. La remisión usa el número del pedido. Los pendientes no acreditan un flete realizado.",
    "production": "Solo pedidos en Para producción. Fecha de creación y ciudad de entrega.",
    "lookup": "Una fila por producto. La búsqueda de OC y factura admite texto parcial. El período corresponde a la fecha del pedido.",
    "states": "Valor antes de IVA por ciudad de entrega y cliente. Sin filtro de estado se muestran pedidos pendientes, desde Pedido hasta Para facturar.",
    "invoices": "Una fila por factura externa, ordenada por su número original. Solo pedidos facturados en el mes seleccionado.",
    "clients": "Ventas antes de IVA por cliente y mes de factura.",
    "vat": "Ventas antes de IVA por mes, separadas según la opción de IVA guardada en el pedido.",
    "units": "Unidades facturadas por producto y mes. No se cuentan paquetes.",
    "sellers": "Ventas antes de IVA por vendedor y mes de factura.",
}
ANNUAL = {"clients", "vat", "units", "sellers"}
OPEN = ("ORDER", "PRODUCTION", "DISPATCH", "BILLING")


def normalized(value):
    return " ".join(value.split()).casefold()


class Filters(forms.Form):
    def __init__(self, params, kind):
        super().__init__(params)
        self.kind = kind
        self.carriers = defaultdict(list)
        if kind == "freight":
            names = m.Dispatch.objects.exclude(driver="").order_by("driver").values_list("driver", flat=True).distinct()
            for name in names:
                if normalized(name):
                    self.carriers[normalized(name)].append(name)
            options = [(k, " ".join(self.carriers[k][0].split())) for k in sorted(self.carriers)]
            self.fields["carrier"] = forms.ChoiceField(label="Transportador", required=False,
                                                        choices=[("", "Todos")] + options)
        if kind in ("production", "states"):
            self.fields["city"] = forms.ModelChoiceField(label="Ciudad de entrega", required=False,
                queryset=m.City.objects.order_by("name", "department"), empty_label="Todas")
        if kind in ("lookup", "states"):
            self.fields["customer"] = forms.CharField(label="Cliente o NIT", required=False, max_length=200)
            self.fields["state"] = forms.ChoiceField(label="Estado", required=False, choices=[
                ("", "Pendientes" if kind == "states" else "Todos"), *m.STATUS_CHOICES])
        if kind == "lookup":
            self.fields["oc"] = forms.CharField(label="Orden de compra", required=False, max_length=100)
            self.fields["invoice"] = forms.CharField(label="Factura", required=False, max_length=100)
        if kind in ANNUAL:
            self.fields["year"] = forms.IntegerField(label="Año de factura", min_value=1900, max_value=9998)
            self.fields["end_year"] = forms.IntegerField(label="Hasta el año (opcional)", required=False,
                                                          min_value=1900, max_value=9998)
        else:
            self.fields["month"] = forms.DateField(label="Mes de factura" if kind == "invoices" else "Mes",
                input_formats=["%Y-%m"], required=kind == "invoices",
                widget=forms.DateInput(format="%Y-%m", attrs={"type": "month"}))
            if kind != "invoices":
                for name, label in (("start", "Desde"), ("end", "Hasta")):
                    self.fields[name] = forms.DateField(label=label, required=False,
                        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        if self.kind in ANNUAL:
            first = data["year"]
            last = data.get("end_year") or first
            if not 0 <= last-first < 10:
                raise forms.ValidationError("Selecciona de uno a diez años en orden ascendente.")
            data.update(start=date(first, 1, 1), end=date(last, 12, 31))
        elif data.get("month"):
            if data.get("start") or data.get("end"):
                raise forms.ValidationError("Elige un mes o un rango de fechas, no ambos.")
            day = data["month"]
            data.update(start=day, end=day.replace(day=monthrange(day.year, day.month)[1]))
        elif data.get("start") and data.get("end") and data["start"] > data["end"]:
            raise forms.ValidationError("La fecha inicial debe ser anterior o igual a la final.")
        return data


def orders_for(kind, form):
    d = form.cleaned_data
    qs = m.Order.objects.all()
    field = "created_at__date"
    if kind in ANNUAL or kind == "invoices":
        qs = qs.filter(status="INVOICED", invoice__isnull=False)
        field = "invoice__date"
    elif kind == "freight":
        qs = qs.filter(status__in=["DISPATCH", "BILLING", "INVOICED"]).annotate(
            freight_day=Coalesce("dispatch__actual_date", "dispatch__planned_date", TruncDate("created_at")))
        field = "freight_day"
        if d.get("carrier"):
            qs = qs.filter(dispatch__driver__in=form.carriers[d["carrier"]])
    elif kind == "production":
        qs = qs.filter(status="PRODUCTION")
    elif d.get("state"):
        qs = qs.filter(status=d["state"])
    elif kind == "states":
        qs = qs.filter(status__in=OPEN)
    if d.get("customer"):
        qs = qs.filter(Q(customer_name__icontains=d["customer"]) |
                       Q(customer_identification__icontains=d["customer"]))
    if d.get("city"):
        qs = qs.filter(delivery_city=d["city"])
    if d.get("oc"):
        qs = qs.filter(purchase_order__icontains=d["oc"])
    if d.get("invoice"):
        qs = qs.filter(invoice__number__icontains=d["invoice"])
    for param, op in (("start", "gte"), ("end", "lte")):
        if d.get(param):
            qs = qs.filter(**{field+"__"+op: d[param]})
    return qs


def total_row(rows, width, cols):
    result = ["Total"] + [""] * (width-1)
    for col in cols:
        result[col] = sum((row[col] for row in rows), 0)
    return result


def detail(kind, qs):
    if kind == "invoices":
        headers = ["Factura", "Cliente", "Fecha factura", "Pedido", "Antes de IVA COP"]
        rows = [[o.invoice.number, o.customer_name, o.invoice.date, str(o.number), o.subtotal]
                for o in sorted(qs.select_related("invoice"), key=sequence)]
        return headers, rows, total_row(rows, len(headers), [4])
    headers = {
        "freight": ["Transportador", "Fecha", "Tipo de fecha", "Cliente", "Pedido", "Remisión",
                    "Producto", "Cantidad", "Paquetes", "Estado"],
        "production": ["Pedido", "Fecha", "Cliente", "Ciudad", "Producto", "Cantidad"],
        "lookup": ["Pedido", "Fecha", "NIT", "Cliente", "OC", "Estado", "Observaciones",
                   "Fecha factura", "Factura", "Producto", "Cantidad"],
    }[kind]
    rows = []
    qs = qs.select_related("dispatch", "invoice", "delivery_city").prefetch_related("items")
    for o in qs.order_by("freight_day" if kind == "freight" else "created_at", "number").iterator(chunk_size=300):
        number, day = str(o.number), timezone.localdate(o.created_at)
        if kind == "freight":
            dispatch = getattr(o, "dispatch", None)
            source = ("Salida" if dispatch and dispatch.actual_date else
                      "Prevista" if dispatch and dispatch.planned_date else "Pedido")
            base = [getattr(dispatch, "driver", "") or "Sin asignar", o.freight_day, source,
                    o.customer_name, number, number]
        elif kind == "production":
            base = [number, day, o.customer_name, o.delivery_city.name]
        else:
            invoice = getattr(o, "invoice", None)
            base = [number, day, o.customer_identification, o.customer_name, o.purchase_order,
                    o.get_status_display(), o.notes, getattr(invoice, "date", ""), getattr(invoice, "number", "")]
        for item in o.items.all():
            row = [*base, item.product_name, item.quantity]
            if kind == "freight":
                row.extend([item.packages, o.get_status_display()])
            rows.append(row)
    return headers, rows, total_row(rows, len(headers), [7, 8] if kind == "freight" else [-1])


def matrix(kind, qs, data):
    if kind == "states":
        codes = [data["state"]] if data.get("state") else OPEN
        headers = ["Ciudad", "Cliente", *[dict(m.STATUS_CHOICES)[s] for s in codes], "Total COP"]
        values = defaultdict(lambda: [ZERO] * len(codes))
        names = {}
        for o in qs.select_related("delivery_city").order_by("created_at", "number"):
            key = (str(o.delivery_city), o.customer_id)
            names[o.customer_id] = o.customer_name
            values[key][codes.index(o.status)] += o.subtotal
        rows = [[city, names[cid], *cells, sum(cells)] for (city, cid), cells in values.items()]
        rows.sort(key=lambda r: (r[0], r[1]))
        return headers, rows, total_row(rows, len(headers), range(2, len(headers)))

    years = range(data["start"].year, data["end"].year + 1)
    labels = {}
    amounts = defaultdict(lambda: defaultdict(lambda: 0 if kind == "units" else ZERO))
    if kind == "units":
        lines = m.OrderItem.objects.filter(order__in=qs).values(
            "product_id", "product_name", "order__invoice__date").annotate(units=Sum("quantity"))
        for line in lines.order_by("order__invoice__date"):
            key, stamp = line["product_id"], line["order__invoice__date"]
            labels[key] = line["product_name"]
            amounts[key][stamp.year, stamp.month] += line["units"]
    else:
        if kind == "vat":
            labels = {True: "Con IVA", False: "Sin IVA"}
        for o in qs.select_related("seller", "invoice").order_by("invoice__date", "pk").iterator():
            stamp = o.invoice.date
            if kind == "clients":
                key = o.customer_id
                labels[key] = f"{o.customer_name} · {o.customer_identification}"
            elif kind == "sellers":
                key = o.seller_id
                labels[key] = o.seller.name
            else:
                key = o.includes_vat
            amounts[key][stamp.year, stamp.month] += o.subtotal

    if kind == "sellers":
        keys = sorted(labels, key=labels.get)
        headers = ["Mes", *[labels[k] for k in keys], "Total COP"]
        rows = []
        for y in years:
            for month in range(1, 13):
                cells = [amounts[k][y, month] for k in keys]
                rows.append([f"{MONTHS[month-1]} {y}", *cells, sum(cells, ZERO)])
        return headers, rows, total_row(rows, len(headers), range(1, len(headers)))

    headers = [{"clients":"Cliente · NIT", "vat":"Pedidos", "units":"Producto"}[kind]]
    for y in years:
        headers.extend(f"{month} {y}" for month in MONTHS)
        if len(years) > 1 and kind != "vat":
            headers.append(f"Total {y}")
    headers.append("Total unidades" if kind == "units" else "Total COP")
    rows = []
    for key in sorted(labels, key=labels.get):
        row = [labels[key]]
        overall = 0
        for y in years:
            cells = [amounts[key][y, month] for month in range(1, 13)]
            row.extend(cells)
            overall += sum(cells)
            if len(years) > 1 and kind != "vat":
                row.append(sum(cells))
        rows.append([*row, overall])
    return headers, rows, total_row(rows, len(headers), range(1, len(headers)))


def excel(kind, filters, headers, rows, total):
    book = Workbook()
    sheet = book.active
    sheet.title = "Reporte"
    def write(index, row, style=None):
        for col, value in enumerate(row, 1):
            cell = sheet.cell(index, col)
            if isinstance(value, str):
                cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
                cell.data_type = "s"
            else:
                cell.value = value
                if isinstance(value, Decimal):
                    cell.number_format = '"$" #,##0.00'
                elif isinstance(value, date):
                    cell.number_format = "dd/mm/yyyy"
                elif isinstance(value, int):
                    cell.number_format = "#,##0"
            if style:
                cell.font = Font(bold=True, color="FFFFFF" if style == "header" else "123455")
                if style == "header":
                    cell.fill = PatternFill("solid", fgColor="155BA3")
    write(1, [TITLES[kind]], "title")
    write(2, [filters or "Todos los registros aplicables"])
    write(3, headers, "header")
    for col, header in enumerate(headers, 1):
        sheet.column_dimensions[get_column_letter(col)].width = (38 if header in
            ("Producto", "Cliente", "Cliente · NIT", "Transportador", "Observaciones") else max(20, len(header)+4))
    for index, row in enumerate(rows, 4):
        write(index, row)
    write(len(rows)+4, total, "total")
    sheet.freeze_panes = "B4"
    sheet.auto_filter.ref = f"A3:{get_column_letter(len(headers))}{len(rows)+3}"
    if kind == "vat":
        chart = BarChart()
        chart.type, chart.grouping, chart.overlap = "col", "stacked", 100
        chart.title = "Ventas antes de IVA (COP)"
        chart.add_data(Reference(sheet, min_col=1, max_col=len(headers)-1, min_row=4, max_row=5),
                       titles_from_data=True, from_rows=True)
        chart.set_categories(Reference(sheet, min_col=2, max_col=len(headers)-1, min_row=3, max_row=3))
        sheet.add_chart(chart, "B9")
    out = BytesIO()
    book.save(out)
    return export_response(out.getvalue(), "operacion-" + kind)


def formatted(row):
    return [cop(v) if isinstance(v, Decimal) else grouped(v) if isinstance(v, int)
            else v.strftime("%d/%m/%Y") if isinstance(v, date) else v for v in row]


def operations(request):
    kind = request.GET.get("view", "")
    context = {"links": TITLES.items(), "kind": kind}
    template = "operations_reports.html"
    if not kind:
        return render(request, template, context)
    if kind not in TITLES:
        raise Http404
    today = timezone.localdate()
    params = request.GET.copy()
    if kind in ANNUAL:
        params.setdefault("year", str(today.year))
    if kind == "invoices":
        params.setdefault("month", today.strftime("%Y-%m"))
    form = Filters(params, kind)
    context.update(title=TITLES[kind], description=HELP[kind], form=form,
                   annual=kind in ANNUAL, date_range=kind not in ANNUAL and kind != "invoices")
    if form.is_valid():
        qs = orders_for(kind, form)
        headers, rows, total = (matrix(kind, qs, form.cleaned_data)
                                if kind in ANNUAL or kind == "states" else detail(kind, qs))
        if params.get("export") == "xlsx":
            filters = " · ".join(f"{field.label}: {form.cleaned_data[name]}" for name, field in form.fields.items()
                                 if form.cleaned_data.get(name))
            response = excel(kind, filters, headers, rows, total)
            audit(request.user, "reports.export", request.user, {"reports": [kind], "rows": len(rows)})
            return response
        if kind == "vat":
            peak = max(total[1:-1], default=ZERO) or 1
            context["bars"] = [(label, int(1000*a/peak), int(1000*b/peak), cop(a+b))
                               for label, a, b in zip(headers[1:-1], rows[0][1:-1], rows[1][1:-1])]
        page = Paginator(rows, 50).get_page(params.get("page"))
        context.update(headers=headers, rows=[formatted(r) for r in page], total=formatted(total), page=page)
    return render(request, template, context)
