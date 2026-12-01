from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import CustomUser, Sequence, City, Product, Seller, Customer, Order, AuditLog, InventoryMovement, InventoryBalance, OrderStatusHistory, Dispatch, InvoiceReference, FreightApplication
from django.core.exceptions import ValidationError
admin.site.site_header="Thermopor ERP | Administración técnica"
admin.site.register(CustomUser,UserAdmin)
@admin.register(Sequence)
class SequenceAdmin(admin.ModelAdmin):
    list_display=("name","next_value")
    def has_delete_permission(self,request,obj=None):
        return False
    def save_model(self,request,obj,form,change):
        from django.db.models import Max
        latest=Order.objects.aggregate(n=Max("number"))["n"] or 0
        if obj.name=="order" and obj.next_value<=latest:
            raise ValidationError("El consecutivo debe superar al último pedido.")
        super().save_model(request,obj,form,change)
class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self,request):
        return False
    def has_change_permission(self,request,obj=None):
        return False
    def has_delete_permission(self,request,obj=None):
        return False
for model in (City,Product,Seller,Customer,Order,AuditLog,InventoryMovement,InventoryBalance,OrderStatusHistory,Dispatch,InvoiceReference,FreightApplication):
    admin.site.register(model,ReadOnlyAdmin)
