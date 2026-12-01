from django.core.management.base import BaseCommand, CommandError
from django.db.models import Sum
from apps.erp.models import InventoryBalance, InventoryMovement, InventoryReservation
class Command(BaseCommand):
    help="Compara saldos y reservas con sus fuentes; no modifica datos."
    def handle(self,*args,**kwargs):
        errors=0
        keys=set(InventoryBalance.objects.values_list("warehouse_id","product_id"))
        keys.update(InventoryMovement.objects.values_list("warehouse_id","product_id"))
        keys.update(InventoryReservation.objects.filter(active=True).values_list("warehouse_id","product_id"))
        for warehouse,product in sorted(keys):
            balance=InventoryBalance.objects.filter(warehouse_id=warehouse,product_id=product).first()
            physical=InventoryMovement.objects.filter(warehouse_id=warehouse,product_id=product).aggregate(n=Sum("quantity"))["n"] or 0
            reserved=InventoryReservation.objects.filter(warehouse_id=warehouse,product_id=product,active=True).aggregate(n=Sum("quantity"))["n"] or 0
            if not balance or (physical,reserved)!=(balance.physical,balance.reserved):
                self.stderr.write(f"Descuadre: bodega {warehouse}, producto {product}, libro {physical}/{reserved}.")
                errors+=1
        if errors:
            raise CommandError(f"{errors} diferencias. No se realizaron modificaciones.")
        self.stdout.write(self.style.SUCCESS("Inventario reconciliado."))
