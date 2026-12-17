from io import BytesIO

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Case, Sum, When
from django.db.models.functions import TruncMonth, TruncYear
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from .catalog import ProductChoice, product_key
from .models import InventoryBalance, AuditLog, Product, ProductionRecord
from .reports import export_response, format_sheet
from .services import correct_production


MONTHS = "Enero Febrero Marzo Abril Mayo Junio Julio Agosto Septiembre Octubre Noviembre Diciembre".split()
GROUPS = [("shift", "Día y turno"), ("day", "Día"), ("month", "Mes"), ("year", "Año")]


class Filters(forms.Form):
    year = forms.IntegerField(label="Año", min_value=1, max_value=9999, required=False)
    month = forms.TypedChoiceField(label="Mes", choices=[("", "Todos"), *enumerate(MONTHS, 1)],
                                   coerce=int, required=False)
    date = forms.DateField(label="Día exacto", required=False,
                           widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    shift = forms.TypedChoiceField(label="Turno", choices=[("", "Todos"), (1, "Turno 1"), (2, "Turno 2")],
                                   coerce=int, required=False)
    product = ProductChoice(label="Producto", queryset=Product.objects.all(), required=False, empty_label="Todos")
    group = forms.ChoiceField(label="Agrupar por", choices=GROUPS, required=False)

    def clean(self):
        data = super().clean()
        day = data.get("date")
        if day and ((data.get("year") and data["year"] != day.year)
                    or (data.get("month") and data["month"] != day.month)):
            raise forms.ValidationError("El día debe coincidir con el mes y el año seleccionados.")
        return data


class Correction(forms.Form):
    expected_quantity = forms.IntegerField(widget=forms.HiddenInput)
    quantity = forms.IntegerField(label="Cantidad total corregida", min_value=0, max_value=2147483647,
                                  help_text="Escribe el conteo final del turno, no la diferencia.")
    reason = forms.CharField(label="Motivo de la corrección", max_length=500,
                             widget=forms.Textarea(attrs={"rows": 3}))


def grouped_rows(records, group):
    fields = ["date"]
    if group == "shift":
        fields.append("shift")
    elif group in ("month", "year"):
        truncate = TruncMonth if group == "month" else TruncYear
        records = records.annotate(period=truncate("date"))
        fields = ["period"]
    return records.values(*fields).annotate(units=Sum("quantity")).order_by(
        "-" + fields[0], *fields[1:]
    )


def period_label(row, group):
    if group == "year":
        return str(row["period"].year)
    if group == "month":
        return row["period"].strftime("%Y-%m")
    return row["date"].strftime("%d/%m/%Y")


def ordered_detail(records):
    # Apply the same product order before pagination and within each shift in Excel.
    products = sorted(Product.objects.only("name"), key=product_key)
    if len(products) < 2:
        return records
    rank = Case(*(When(product_id=p.pk, then=i) for i, p in enumerate(products)), default=len(products))
    return records.order_by("-date", "shift", rank, "pk")


def download(records, group, total):
    book = Workbook()
    for index, (key, label) in enumerate(GROUPS):
        sheet = book.active if not index else book.create_sheet()
        sheet.title = label
        sheet.append([label] + (["Turno"] if key == "shift" else []) + ["Unidades"])
        for row in grouped_rows(records, key).iterator():
            shift = [row["shift"]] if key == "shift" else []
            sheet.append([period_label(row, key), *shift, row["units"]])
        format_sheet(sheet)
        sheet.append(["Total"] + ([None] if key == "shift" else []) + [total])
        sheet.column_dimensions["A"].width = 22
    book.active = [key for key, _ in GROUPS].index(group)
    detail = book.create_sheet("Detalle")
    detail.append(["Fecha", "Turno", "Producto", "Unidades", "Registrado por", "Observaciones"])
    for index, item in enumerate(ordered_detail(records).iterator(chunk_size=1000), 2):
        detail.append([item.date, item.shift, None, item.quantity])
        detail.cell(index, 1).number_format = "dd/mm/yyyy"
        for col, value in [(3, item.product.name), (5, str(item.user)), (6, item.notes)]:
            cell = detail.cell(index, col)
            cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
            cell.data_type = "s"
    format_sheet(detail)
    for col, width in [("C", 44), ("E", 26), ("F", 52)]:
        detail.column_dimensions[col].width = width
    out = BytesIO()
    book.save(out)
    response = export_response(out.getvalue(), "produccion")
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
def production_report(request):
    form = Filters(request.GET)
    context = {"form": form}
    if form.is_valid():
        filters = form.cleaned_data
        group = filters.get("group") or "shift"
        query = {key: filters[key] for key in ("date", "shift", "product") if filters.get(key)}
        for key in ("year", "month"):
            if filters.get(key):
                query["date__" + key] = filters[key]
        records = ProductionRecord.objects.filter(**query).select_related("product", "user").order_by(
            "-date", "shift", "pk"
        )
        total = records.aggregate(total=Sum("quantity"))["total"] or 0
        if request.GET.get("export") == "xlsx":
            return download(records, group, total)
        summary = Paginator(grouped_rows(records, group), 12).get_page(request.GET.get("summary"))
        for row in summary:
            row["label"] = period_label(row, group)
        context.update(total=total, group=group, summary=summary,
                       page=Paginator(ordered_detail(records), 25).get_page(request.GET.get("page")))
    return render(request, "production_report.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def production_correct(request, pk):
    record = get_object_or_404(ProductionRecord.objects.select_related("product", "user"), pk=pk)
    def stock():
        return InventoryBalance.objects.filter(
            product_id=record.product_id, warehouse__name="Principal"
        ).values_list("physical", "reserved").first() or (0, 0)

    form = Correction(request.POST if request.method == "POST" else None,
                      initial={"expected_quantity": record.quantity, "quantity": record.quantity})
    if request.method == "POST" and form.is_valid():
        try:
            expected = None
            if "physical" in request.POST or "reserved" in request.POST:
                try:
                    expected = (int(request.POST["physical"]), int(request.POST["reserved"]))
                except (KeyError, ValueError):
                    raise ValidationError("Recarga la página para consultar los saldos.")
            delta = correct_production(pk, user=request.user, expected_stock=expected, **form.cleaned_data)
        except IntegrityError:
            # A rolling deployment may still have the old positive-only constraint.
            if form.cleaned_data["quantity"] != 0:
                raise
            form.add_error("quantity", "No se pudo guardar el cero. Verifica con administración la migración de producción.")
        except ValidationError as error:
            record.refresh_from_db()
            if record.quantity != form.cleaned_data["expected_quantity"]:
                form = Correction(initial={"expected_quantity": record.quantity, "quantity": record.quantity})
                messages.error(request, "El conteo cambió. Revisa la cantidad actual antes de corregir.")
            else:
                form.add_error(None, " ".join(error.messages))
        else:
            messages.success(request, f"Producción corregida. Cambio en inventario: {delta:+d} unidades.")
            query = request.GET.urlencode()
            return redirect(reverse("production_report") + ("?" + query if query else "") + "#detalle")
    history = AuditLog.objects.filter(entity="productionrecord", entity_id=str(pk),
                                      action="production.correct").select_related("user").order_by("-pk")
    physical, reserved = stock()
    return render(request, "production_correct.html", {
        "record": record, "form": form, "history": history, "physical": physical,
        "reserved": reserved, "available": physical - reserved,
    })
