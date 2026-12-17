from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction, IntegrityError
from django.forms import formset_factory
from django.shortcuts import render, redirect
from django.utils import timezone
from .catalog import ProductChoice
from .models import Product
from .services import record_production

class Header(forms.Form):
    date=forms.DateField(label="Fecha",initial=timezone.localdate,widget=forms.DateInput(attrs={"type":"date"},format="%Y-%m-%d"))
    shift=forms.TypedChoiceField(label="Turno",choices=[(1,"Turno 1"),(2,"Turno 2")],coerce=int)

class Row(forms.Form):
    product=ProductChoice(label="Producto",queryset=Product.objects.filter(active=True).order_by("name"))
    quantity=forms.IntegerField(label="Cantidad buena",min_value=1)
    notes=forms.CharField(label="Observaciones",required=False,max_length=1000)

Rows=formset_factory(Row,extra=1,min_num=1,validate_min=True,max_num=100,validate_max=True,can_delete=True)

@login_required
def production_batch(request):
    data=request.POST if request.method=="POST" else None
    form=Header(data)
    rows=Rows(data,prefix="production")
    if request.method=="POST" and form.is_valid() and rows.is_valid():
        entries=[r for r in rows.cleaned_data if r and not r.get("DELETE")]
        products=[r["product"].pk for r in entries]
        if len(set(products))!=len(products):
            messages.error(request,"Consolide la cantidad por producto y turno.")
        else:
            try:
                with transaction.atomic():
                    for row in sorted(entries,key=lambda r:r["product"].pk):
                        record_production(dict(form.cleaned_data,product=row["product"],quantity=row["quantity"],notes=row["notes"]),request.user)
                messages.success(request,f"Se registraron {len(entries)} productos. Inventario actualizado.")
                return redirect("production")
            except (ValidationError,IntegrityError) as exc:
                messages.error(request,"; ".join(exc.messages) if isinstance(exc,ValidationError) else "Registro duplicado. No se guardó el lote.")
    return render(request,"production_batch.html",dict(form=form,rows=rows))
