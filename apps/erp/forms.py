from django import forms
import uuid
from django.forms import formset_factory
from .models import Customer, City, Seller, Product, Order, OrderItem, ProductionRecord, Dispatch, InvoiceReference, DeliveryAddress

def model_form(model, fields):
    return forms.modelform_factory(model, fields=fields)
class CustomerForm(forms.ModelForm):
    class Meta:
        model=Customer
        fields=("identification","name","address","city","phone","contact","seller","active")
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.instance.pk:
            self.fields["identification"].disabled=True
ProductForm=model_form(Product,("name","list_price","vat_rate","active"))
SellerForm=model_form(Seller,("name","user","active"))
class CityForm(forms.ModelForm):
    class Meta:
        model=City
        fields=("name","department","active")
    def clean(self):
        data=super().clean()
        name=data.get("name","").strip()
        department=data.get("department","").strip()
        if name and department and City.objects.filter(name__iexact=name,department__iexact=department).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ya existe la ciudad con ese departamento.")
        return data
AddressForm=model_form(DeliveryAddress,("customer","address","city","phone","contact","active"))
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
        self.fields["notes"].widget=forms.Textarea(attrs={"rows":2})
LineForm=model_form(OrderItem,("product","packages","quantity","unit_price"))
Lines=formset_factory(LineForm,extra=1,min_num=1,validate_min=True,max_num=100,validate_max=True,can_delete=True)
class ProductionForm(forms.ModelForm):
    class Meta:
        model=ProductionRecord
        fields=("date","shift","product","quantity","notes")
        widgets={"date":forms.DateInput(attrs={"type":"date"},format="%Y-%m-%d")}
class DispatchForm(forms.ModelForm):
    class Meta:
        model=Dispatch
        fields=("driver","driver_id_number","phone","plate","tracking_number","planned_date","freight_total","freight_thermopor","notes")
        widgets={"planned_date":forms.DateInput(attrs={"type":"date"},format="%Y-%m-%d")}
    def __init__(self,*args,late=False,**kwargs):
        super().__init__(*args,**kwargs)
        if late:
            for field in ("planned_date","freight_total","freight_thermopor"):
                self.fields[field].disabled=True
class InvoiceForm(forms.ModelForm):
    class Meta:
        model=InvoiceReference
        fields=("number","date","notes")
        widgets={"date":forms.DateInput(attrs={"type":"date"},format="%Y-%m-%d")}
class AdjustmentForm(forms.Form):
    product=forms.ModelChoiceField(queryset=Product.objects.all())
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
