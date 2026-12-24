from collections import defaultdict
from datetime import date
from decimal import Decimal
from io import BytesIO

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from . import models as m
from .access import require
from .catalog import ProductChoice
from .reports import export_response, filtered_orders
from .services import audit, stock_plan
from .templatetags.erp_format import cop, grouped

CATALOG = {
    "plan": ("Plan de producción", "Inventario actual y faltantes por producto. Solo aplica el filtro de producto."),
    "clients": ("Ventas por cliente y mes", "Subtotal facturado por cliente y mes de factura."),
    "sellers": ("Ventas por vendedor", "Venta neta, clientes, facturas, promedio y participación por vendedor."),
    "states": ("Valores por estado", "Subtotales sin IVA según la fecha de creación. Anulados fuera del total vigente."),
    "orders": ("Pedidos por cliente", "Cantidad o valor sin IVA por cliente y estado según la fecha de creación."),
    "vat": ("Ventas con y sin IVA", "Ventas netas por mes de factura, según el tratamiento de IVA del pedido."),
}
SHEETS = {"plan": "Producción", "clients": "Clientes", "sellers": "Vendedores",
          "states": "Estados", "orders": "Pedidos", "vat": "IVA"}
MONTHS = "Ene Feb Mar Abr May Jun Jul Ago Sep Oct Nov Dic".split()
ZERO = Decimal("0.00")


class Filters(forms.Form):
    year = forms.IntegerField(label="Año", required=False, min_value=1900, max_value=9998)
    start = forms.DateField(label="Desde", required=False, widget=forms.DateInput(attrs={"type":"date"}))
    end = forms.DateField(label="Hasta", required=False, widget=forms.DateInput(attrs={"type":"date"}))
    customer = forms.ModelChoiceField(label="Cliente", queryset=m.Customer.objects.order_by("name"), required=False)
    seller = forms.ModelChoiceField(label="Vendedor", queryset=m.Seller.objects.order_by("name"), required=False)
    city = forms.ModelChoiceField(label="Ciudad", queryset=m.City.objects.order_by("name"), required=False)
    product = ProductChoice(label="Producto", queryset=m.Product.objects.all(), required=False)
    states = forms.MultipleChoiceField(label="Estados de pedido", choices=m.STATUS_CHOICES,
                                       widget=forms.CheckboxSelectMultiple, required=False)
    measure = forms.ChoiceField(label="Pedidos por cliente", required=False,
                                choices=[("count", "Cantidad"), ("net", "Valor antes de IVA")])

    def clean(self):
        d = super().clean()
        if d.get("year"):
            d["start"] = max(d.get("start") or date.min, date(d["year"], 1, 1))
            d["end"] = min(d.get("end") or date.max, date(d["year"], 12, 31))
        if d.get("start") and d.get("end") and d["start"] > d["end"]:
            raise forms.ValidationError("El rango de fechas no coincide con el año o está invertido.")
        return d


def transactions(d, sales):
    orders = m.Order.objects.all()
    if sales:
        orders = orders.filter(status="INVOICED", invoice__isnull=False)
    elif d.get("states"):
        orders = orders.filter(status__in=d["states"])
    orders = filtered_orders(orders, d, "invoice__date" if sales else "created_at__date")
    lines = m.OrderItem.objects.filter(order__in=orders)
    if d.get("product"):
        lines = lines.filter(product=d["product"])
    return list(lines.order_by("order__number", "pk").values_list(
        "order_id", "order__number", "order__created_at", "order__invoice__date", "order__invoice__number",
        "order__customer_id", "order__customer_name", "order__customer_identification",
        "order__seller_id", "order__seller__name", "order__status", "order__includes_vat",
        "product_name", "quantity", "subtotal", "vat", "total", "pk", named=True))


def summarize(lines, d, sales):
    clients, agents, states, orders, vat = {}, {}, {}, {}, {}
    months = set()
    if d.get("start") and d.get("end"):
        day = d["start"].replace(day=1)
        while day <= d["end"] and len(months) < 120:
            months.add((day.year, day.month))
            day = date(day.year + int(day.month == 12), day.month % 12 + 1, 1)
    for x in lines:
        cid, sid, state = x.order__customer_id, x.order__seller_id, x.order__status
        label = f"{x.order__customer_name} · {x.order__customer_identification}"
        if sales:
            stamp = x.order__invoice__date
            key = (stamp.year, stamp.month)
            months.add(key)
            clients.setdefault(cid, (label, defaultdict(Decimal)))[1][key] += x.subtotal
            agent = agents.setdefault(sid, [x.order__seller__name, set(), set(), ZERO, defaultdict(Decimal)])
            agent[1].add(cid)
            agent[2].add(x.order_id)
            agent[3] += x.subtotal
            agent[4][key] += x.subtotal
            vat.setdefault(key, [ZERO, ZERO])[0 if x.order__includes_vat else 1] += x.subtotal
        else:
            group = states.setdefault(state, [set(), ZERO])
            group[0].add(x.order_id)
            group[1] += x.subtotal
            by_state = orders.setdefault(cid, (label, defaultdict(lambda: [set(), ZERO])))[1]
            by_state[state][0].add(x.order_id)
            by_state[state][1] += x.subtotal
    if sales:
        periods = sorted(months)
        labels = [f"{MONTHS[m-1]} {y}" for y, m in periods]
        customer_rows = [[label, *[values[k] for k in periods], sum(values.values(), ZERO)]
                         for label, values in sorted(clients.values(), key=lambda v: v[0])]
        net = sum((a[3] for a in agents.values()), ZERO)
        seller_rows = [[name, len(customers), len(ids), amount, amount / len(ids),
                        amount / net if net else ZERO, *[monthly[k] for k in periods]]
                       for name, customers, ids, amount, monthly in sorted(agents.values(), key=lambda a: -a[3])]
        vat_rows = [[label, *vat.get(k, [ZERO, ZERO]), sum(vat.get(k, []), ZERO)] for label, k in zip(labels, periods)]
        totals = [row[3] for row in vat_rows]
        n = len({line.order_id for line in lines})
        return {
            "clients": (["Cliente · NIT", *labels, "Total COP"], customer_rows, ["Total", *totals, net]),
            "sellers": (["Vendedor", "Clientes", "Facturas", "Venta neta COP", "Promedio COP", "Participación", *labels],
                        seller_rows, ["Total", len(clients), n, net, net / n if n else ZERO, Decimal(1) if net else ZERO, *totals]),
            "vat": (["Mes", "Con IVA · base COP", "Sin IVA · base COP", "Venta neta COP"], vat_rows,
                    ["Total", sum((r[1] for r in vat_rows), ZERO), sum((r[2] for r in vat_rows), ZERO), net]),
        }
    codes = [(code, label) for code, label in m.STATUS_CHOICES if not d.get("states") or code in d["states"]]
    state_rows, order_rows = [], []
    amount = d.get("measure") == "net"
    for code, label in codes:
        ids, value = states.get(code, (set(), ZERO))
        state_rows.append([label, len(ids), value])
    for label, buckets in sorted(orders.values(), key=lambda v: v[0]):
        cells = [buckets[c][1] if amount else len(buckets[c][0]) for c, _ in codes]
        order_rows.append([label, *cells, sum(v for v, (c, _) in zip(cells, codes) if c != "CANCELLED")])
    valid = [row for row, (code, _) in zip(state_rows, codes) if code != "CANCELLED"]
    return {
        "states": (["Estado", "Pedidos", "Valor antes de IVA COP"], state_rows,
                   ["Total vigente", sum(r[1] for r in valid), sum((r[2] for r in valid), ZERO)]),
        "orders": (["Cliente · NIT", *[label for _, label in codes], "Vigentes COP" if amount else "Vigentes"],
                   order_rows, ["Total", *[r[2 if amount else 1] for r in state_rows], sum(r[-1] for r in order_rows)]),
    }


def build(d, keys):
    tables, detail = {}, {}
    if "plan" in keys:
        stock = [[r["product"].name, r["required"], r["physical"], r["reserved"], r["available"], r["pending"]]
                 for r in stock_plan() if not d.get("product") or r["product"] == d["product"]]
        tables["plan"] = (["Producto", "Requerido", "Físico", "Reservado", "Disponible", "Por producir"],
                          stock, ["Total", *[sum(r[i] for r in stock) for i in range(1, 6)]])
    for sales, required in [(False, {"states", "orders"}), (True, {"clients", "sellers", "vat"})]:
        if required.intersection(keys):
            lines = transactions(d, sales)
            tables.update(summarize(lines, d, sales))
            for line in lines:
                entry = detail.setdefault((line.order_id, line.product_name, line.pk), [line, False, False])
                entry[1 + int(sales)] = True
    return tables, detail


def display(row, headers):
    for value, header in zip(row, headers):
        if header == "Participación":
            yield f"{value:.2%}"
        elif isinstance(value, Decimal):
            yield cop(value)
        elif isinstance(value, int):
            yield grouped(value)
        else:
            yield value


def export_tables(tables, keys, detail, d):
    book = Workbook()
    book.remove(book.active)
    generated = timezone.localtime().strftime("%d/%m/%Y %H:%M")
    labels = Filters.base_fields
    applied = " · ".join(f"{labels[k].label}: {v}" for k, v in d.items() if v and k in labels)

    def write(title, headers, rows, total=None):
        ws = book.create_sheet(title)
        ws.append([f"THERMOPOR   /   {title}    ·    {generated}"])
        ws.append([ILLEGAL_CHARACTERS_RE.sub("", applied or "Todos los registros")])
        ws["A2"].data_type = "s"
        ws["A1"].font = Font(size=14, bold=True, color="0D2544")
        ws.row_dimensions[1].height = 24
        ws.append(headers)
        for i, cell in enumerate(ws[3], 1):
            cell.fill = PatternFill("solid", fgColor="155BA3")
            cell.font = Font(bold=True, color="FFFFFF")
            ws.column_dimensions[get_column_letter(i)].width = 42 if i == 1 else max(20, len(cell.value) + 6)
        ws.freeze_panes = "B4"
        count = 3
        def put(values, bold=False):
            nonlocal count
            count += 1
            for col, value in enumerate(values, 1):
                cell = ws.cell(count, col)
                if isinstance(value, str):
                    cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
                    cell.data_type = "s"
                else:
                    cell.value = value
                    if isinstance(value, Decimal):
                        cell.number_format = '0.00%' if headers[col-1] == "Participación" else '"$" #,##0.00'
                    elif isinstance(value, date):
                        cell.number_format = "dd/mm/yyyy"
                    elif isinstance(value, int):
                        cell.number_format = "#,##0"
                if bold:
                    cell.font = Font(bold=True, color="0D2544")
        for row in rows:
            put(row)
        ws.auto_filter.ref = f"A3:{get_column_letter(len(headers))}{count}"
        if total:
            put(total, True)

    for key in keys:
        write(SHEETS[key], *tables[key])
    if set(keys) != {"plan"}:
        statuses = dict(m.STATUS_CHOICES)
        write("Detalle", ["Producto", "Pedido", "Fecha pedido", "Factura", "Fecha factura", "Cliente", "NIT",
                          "Vendedor", "Estado", "Tratamiento", "Cantidad", "Base COP", "IVA COP", "Total COP",
                          "En pedidos", "En ventas"],
              ([x.product_name, str(x.order__number), timezone.localdate(x.order__created_at),
                x.order__invoice__number, x.order__invoice__date, x.order__customer_name,
                x.order__customer_identification, x.order__seller__name, statuses[x.order__status],
                "Con IVA" if x.order__includes_vat else "Sin IVA", x.quantity, x.subtotal, x.vat, x.total,
                "Sí" if orders else "No", "Sí" if sales else "No"] for x, orders, sales in detail.values()))
    out = BytesIO()
    book.save(out)
    response = export_response(out.getvalue(), "gestion-" + (keys[0] if len(keys) == 1 else "consolidado"))
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@never_cache
def management_reports(request):
    require(request.user, "management_reports")
    key = request.GET.get("report", "")
    if key == "operations":
        from .operations_reports import operations
        return operations(request)
    if key in ("monthly_sales", "monthly_invoices"):
        from .monthly_sales import monthly_report
        return monthly_report(request, key)
    if key and key not in CATALOG:
        raise Http404
    form = Filters(request.GET)
    context = {"catalog": CATALOG.items(), "form": form, "key": key}
    export = request.GET.get("export")
    if key:
        context.update(title=CATALOG[key][0], description=CATALOG[key][1])
    if form.is_valid() and (key or export):
        keys = list(CATALOG) if export == "all" or not key else [key]
        tables, detail = build(form.cleaned_data, keys)
        if export in ("xlsx", "all"):
            response = export_tables(tables, keys, detail, form.cleaned_data)
            audit(request.user, "reports.export", request.user, {"reports": keys, "lines": len(detail)})
            return response
        if key:
            headers, rows, total = tables[key]
            page = Paginator(rows, 50).get_page(request.GET.get("page"))
            context.update(headers=headers, page=page, visible=[list(display(r, headers)) for r in page],
                           total=list(display(total, headers)))
    return render(request, "management_reports.html", context)
