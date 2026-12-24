from django import forms
from .catalog import ProductChoice, product_key
import uuid
from django.forms import formset_factory
from django.db.models import Q
from .models import Customer, City, Seller, Product, Order, OrderItem, ProductionRecord, Dispatch, InvoiceReference, DeliveryAddress

def model_form(model, fields):
    return forms.modelform_factory(model, fields=fields)

class MasterForm(forms.ModelForm):
    # Include inactive records. Compare only within the relevant directory.
    def clean(self):
        data = super().clean()
        model = self._meta.model
        keys, message = {
            Customer: (("identification",), "Ya existe un cliente con este NIT o cédula."),
            Seller: (("name",), "Ya existe un vendedor con este nombre."),
            City: (("name", "department"), "Ya existe la ciudad con ese departamento."),
            DeliveryAddress: (("address",), "Ya existe esta dirección para el cliente en esa ciudad."),
        }[model]
        if not all(data.get(key) for key in keys):
            return data
        records = model.objects.exclude(pk=self.instance.pk)
        if model is DeliveryAddress:
            if not data.get("customer") or not data.get("city"):
                return data
            records = records.filter(customer=data["customer"], city=data["city"])

        def normalized(values):
            if model is Customer:
                return "".join(values[0].split()).replace(".", "").replace("-", "").casefold()
            return tuple(" ".join(value.split()).casefold() for value in values)

        target = normalized([data[key] for key in keys])
        if not target:
            self.add_error(keys[0], "Ingresa un NIT o cédula válido.")
        elif any(normalized(row) == target for row in records.values_list(*keys).iterator()):
            self.add_error(keys[0], message)
        return data


def assignable_sellers(current_id=None):
    from .access import SELLER
    allowed = Q(active=True, user__is_active=True, user__groups__name=SELLER)
    if current_id:
        allowed |= Q(pk=current_id)
    return Seller.objects.filter(allowed).distinct().order_by("name", "pk")


class CustomerForm(MasterForm):
    class Meta:
        model=Customer
        fields=("identification","name","address","city","phone","contact","seller","active")
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["seller"].queryset = assignable_sellers(self.instance.seller_id)
        if self.instance.pk:
            self.fields["identification"].disabled=True
ProductForm=model_form(Product,("name","list_price","vat_rate","active"))
SellerForm=forms.modelform_factory(Seller,form=MasterForm,fields=("name","user","active"))
class CityForm(MasterForm):
    class Meta:
        model=City
        fields=("name","department","active")
AddressForm=forms.modelform_factory(DeliveryAddress,form=MasterForm,fields=("customer","address","city","phone","contact","active"))
class OrderForm(forms.ModelForm):
    version=forms.IntegerField(required=False,widget=forms.HiddenInput)
    request_key=forms.UUIDField(required=False,widget=forms.HiddenInput)
    class Meta:
        model=Order
        fields=("customer","delivery_address","delivery_city","phone","contact","seller","purchase_order","notes","includes_vat","remittance_mode")
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.instance.pk:
            self.initial["version"]=self.instance.version
            if self.instance.status=="PRODUCTION":
                self.fields["customer"].disabled=True
        else:
            self.fields["customer"].queryset=Customer.objects.filter(active=True)
            self.initial["request_key"]=uuid.uuid4()
        for field, model, message in (
            ("seller", Seller, "Selecciona un vendedor activo."),
            ("delivery_city", City, "Selecciona una ciudad activa."),
        ):
            allowed = Q(active=True)
            if self.instance.pk:
                # Existing orders may retain their original assignment after deactivation.
                allowed |= Q(pk=getattr(self.instance, field + "_id"))
            self.fields[field].queryset = model.objects.filter(allowed).order_by("name", "pk")
            self.fields[field].error_messages["invalid_choice"] = message
        self.fields["notes"].widget=forms.Textarea(attrs={"rows":2})
LineForm=forms.modelform_factory(OrderItem, fields=("product","quantity","unit_price"), field_classes={"product": ProductChoice})
class SellerLineForm(LineForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.filter(active=True)
        self.fields["unit_price"].widget.attrs["readonly"] = True


Lines=formset_factory(LineForm,extra=1,min_num=1,validate_min=True,max_num=100,validate_max=True,can_delete=True)
class ProductionForm(forms.ModelForm):
    quantity = forms.IntegerField(min_value=1, max_value=2147483647, label="Cantidad buena")
    class Meta:
        model=ProductionRecord
        field_classes={"product": ProductChoice}
        fields=("date","shift","product","quantity","notes")
        widgets={"date":forms.DateInput(attrs={"type":"date"},format="%Y-%m-%d")}
class DispatchForm(forms.ModelForm):
    class Meta:
        model=Dispatch
        fields=("driver","driver_id_number","phone","plate","tracking_number","planned_date","freight_total","freight_thermopor","notes")
        widgets={"planned_date":forms.DateInput(attrs={"type":"date"},format="%Y-%m-%d")}
    def __init__(self,*args,late=False,**kwargs):
        super().__init__(*args,**kwargs)
        if not late:
            for field in ("freight_total", "freight_thermopor"):
                self.fields[field].required = False
                self.fields[field].min_value = 0
                self.fields[field].widget.attrs["min"] = 0
            items = self.instance.order.items.all() if self.instance.order_id else []
            for item in sorted(items, key=product_key):
                self.fields[f"packages_{item.pk}"] = forms.IntegerField(
                    label=f"Paquetes · {item.product_name}", min_value=0, max_value=2147483647,
                    initial=item.packages, required=False)
        if late:
            for field in ("planned_date","freight_total","freight_thermopor"):
                self.fields[field].disabled=True
    def clean(self):
        data = super().clean()
        for key in ("freight_total", "freight_thermopor"):
            if key in data and data[key] is None:
                data[key] = 0
        return data


class InvoiceForm(forms.ModelForm):
    class Meta:
        model=InvoiceReference
        fields=("number","date","notes")
        widgets={"date":forms.DateInput(attrs={"type":"date"},format="%Y-%m-%d")}
class AdjustmentForm(forms.Form):
    product=ProductChoice(queryset=Product.objects.all())
    quantity=forms.IntegerField(label="Cantidad (+ entrada / - salida)")
    kind=forms.ChoiceField(choices=[("INITIAL","Inicial"),("ADJUSTMENT","Ajuste"),("RETURN","Devolución")])
    reason=forms.CharField(label="Motivo")
    request_key=forms.UUIDField(widget=forms.HiddenInput)
class DeliveryForm(forms.Form):
    delivered_date = forms.DateField(label="Fecha real de entrega", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))

LABELS={"tracking_number":"Número de guía / seguimiento","identification":"NIT / cédula","name":"Nombre","address":"Dirección","city":"Ciudad","phone":"Teléfono","contact":"Contacto","seller":"Vendedor","active":"Activo","list_price":"Precio sin IVA","vat_rate":"IVA (%)","user":"Usuario vinculado","department":"Departamento","customer":"Cliente","delivery_address":"Dirección de entrega","delivery_city":"Ciudad de entrega","purchase_order":"Orden de compra","notes":"Observaciones","includes_vat":"Aplicar IVA según condición fiscal","remittance_mode":"Formato de remisión","product":"Producto","packages":"Paquetes","quantity":"Cantidad","unit_price":"Precio unitario","date":"Fecha","shift":"Turno","driver":"Conductor","driver_id_number":"Cédula conductor","plate":"Placa","planned_date":"Fecha prevista de despacho","freight_total":"Flete total a pagar","freight_thermopor":"Flete Thermopor","number":"Número de factura"}
def translate(form):
    for name,field in form.fields.items():
        if name in LABELS:
            field.label=LABELS[name]
    return form

