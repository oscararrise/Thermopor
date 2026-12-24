"""Consultas mensuales de facturación. Siempre usan los importes registrados."""
import re
from calendar import monthrange
from decimal import Decimal
from io import BytesIO

from django import forms
from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .access import require
from .models import Order
from .reports import export_response
from .services import audit
from .templatetags.erp_format import cop

TITLES = {"monthly_sales": "Ventas del mes con y sin IVA",
          "monthly_invoices": "Consecutivo de facturas por mes"}
ZERO = Decimal("0.00")


class Period(forms.Form):
    month = forms.DateField(label="Mes de factura", input_formats=["%Y-%m"],
                            widget=forms.DateInput(format="%Y-%m", attrs={"type": "month"}))


def sequence(order):
    number = order.invoice.number
    # FV-2 precede FV-10, sin alterar prefijos ni ceros del documento.
    parts = re.split(r"([0-9]+)", number.casefold())
    return tuple(int(v) if i % 2 else v for i, v in enumerate(parts)), number


def report_rows(orders, key):
    totals = [sum((getattr(o, field) for o in orders), ZERO) for field in ("subtotal", "vat", "total")]
    amounts = ["Base COP", "IVA COP", "Total facturado COP"]
    if key == "monthly_sales":
        rows = []
        for flag, label in ((True, "Con IVA"), (False, "Sin IVA")):
            group = [o for o in orders if o.includes_vat == flag]
            rows.append([label, len(group), sum((o.subtotal for o in group), ZERO),
                         sum((o.vat for o in group), ZERO), sum((o.total for o in group), ZERO)])
        return ["Pedidos", "Facturas", *amounts], rows, ["Total", len(orders), *totals]
    rows = [[o.invoice.number, o.invoice.date, str(o.number), o.customer_name,
             "Con IVA" if o.includes_vat else "Sin IVA", o.subtotal, o.vat, o.total]
            for o in sorted(orders, key=sequence)]
    return (["Factura", "Fecha", "Pedido", "Cliente", "Tratamiento", *amounts], rows,
            [f"Facturas: {len(rows)}", "", "", "", "", *totals])


def workbook(title, period, headers, rows, total):
    book = Workbook()
    ws = book.active
    ws.title = "Ventas" if len(headers) == 5 else "Facturas"
    ws.append([f"{title} · {period}"])
    ws["A1"].font = Font(bold=True, size=14, color="0D2544")
    ws.append(headers)
    for cell in ws[2]:
        cell.fill = PatternFill("solid", fgColor="155BA3")
        cell.font = Font(bold=True, color="FFFFFF")
        ws.column_dimensions[get_column_letter(cell.column)].width = 38 if cell.value == "Cliente" else 24
    ws.freeze_panes = "B3"
    for index, values in enumerate([*rows, total], 3):
        ws.append([ILLEGAL_CHARACTERS_RE.sub("", x) if isinstance(x, str) else x for x in values])
        for cell, value in zip(ws[index], values):
            if isinstance(value, str):
                cell.data_type = "s"
            elif isinstance(value, Decimal):
                cell.number_format = '"$" #,##0.00'
            elif cell.is_date:
                cell.number_format = "dd/mm/yyyy"
            if values is total:
                cell.font = Font(bold=True, color="0D2544")
    if rows:
        ws.auto_filter.ref = f"A2:{get_column_letter(len(headers))}{len(rows)+2}"
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def monthly_report(request, key):
    require(request.user, "invoice")
    form = Period({"month": request.GET.get("month", timezone.localdate().strftime("%Y-%m"))})
    ctx = {"form": form, "title": TITLES[key], "key": key}
    if form.is_valid():
        start = form.cleaned_data["month"]
        end = start.replace(day=monthrange(start.year, start.month)[1])
        period = start.strftime("%Y-%m")
        orders = list(Order.objects.filter(status="INVOICED", invoice__date__range=(start, end))
                      .select_related("invoice"))
        headers, rows, total = report_rows(orders, key)
        if request.GET.get("export") == "xlsx":
            data = workbook(TITLES[key], period, headers, rows, total)
            audit(request.user, "reports.export", request.user,
                  {"reports": [key], "month": period, "orders": len(orders)})
            return export_response(data, f"{key}-{period}")
        page = Paginator(rows, 50).get_page(request.GET.get("page"))
        def display(row):
            return [cop(x) if isinstance(x, Decimal) else x for x in row]
        ctx.update(period=period, headers=headers, page=page, rows=[display(r) for r in page],
                   total=display(total), count=len(orders))
    return render(request, "monthly_sales.html", ctx)
