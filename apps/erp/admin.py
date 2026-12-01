from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import CustomUser, Sequence, City, Product, Seller, Customer, Order, AuditLog, InventoryMovement, InventoryBalance, OrderStatusHistory, Dispatch, InvoiceReference, FreightApplication
from django import forms
from django.core.exceptions import ValidationError
admin.site.site_header="Thermopor ERP | Administración técnica"
admin.site.register(CustomUser,UserAdmin)
class SequenceForm(forms.ModelForm):
    class Meta:
        model=Sequence
        fields=("name","next_value")
    def clean(self):
        data=super().clean()
        from django.db.models import Max
        latest=Order.objects.aggregate(n=Max("number"))["n"] or 0
        if data.get("name")=="order" and data.get("next_value",0)<=latest:
            self.add_error("next_value","El consecutivo debe superar al último pedido.")
        return data
@admin.register(Sequence)
class SequenceAdmin(admin.ModelAdmin):
    form=SequenceForm
    list_display=("name","next_value")
    def has_delete_permission(self,request,obj=None):
        return False
class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self,request):
        return False
    def has_change_permission(self,request,obj=None):
        return False
    def has_delete_permission(self,request,obj=None):
        return False
for model in (City,Product,Seller,Customer,Order,AuditLog,InventoryMovement,InventoryBalance,OrderStatusHistory,Dispatch,InvoiceReference,FreightApplication):
    admin.site.register(model,ReadOnlyAdmin)
