from decimal import Decimal
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from apps.erp.models import City, Seller, Product, Warehouse, Sequence, CustomUser, Customer, Order, InventoryMovement
from apps.erp.services import save_order, adjust_stock, transition
class Command(BaseCommand):
    help="Inicializa catálogos y datos sintéticos. Nunca sobrescribe registros existentes."
    def add_arguments(self,parser):
        parser.add_argument("--username")
        parser.add_argument("--with-orders",action="store_true")
    @transaction.atomic
    def handle(self,*args,**options):
        Warehouse.objects.get_or_create(name="Principal")
        Sequence.objects.get_or_create(name="order")
        for city,department in [("Cali","Valle del Cauca"),("Bogotá","Bogotá D.C."),("Pereira","Risaralda"),("Pasto","Nariño"),("Medellín","Antioquia"),("Barranquilla","Atlántico"),("Popayán","Cauca"),("Ipiales","Nariño"),("Tumaco","Nariño"),("Buenaventura","Valle del Cauca")]:
            City.objects.get_or_create(name=city,department=department)
        seller,_=Seller.objects.get_or_create(name="DEMO - vendedor")
        product,_=Product.objects.get_or_create(name="DEMO - contenedor",defaults={"list_price":5000,"vat_rate":19})
        if options["with_orders"]:
            if not options["username"]:
                raise CommandError("Indique --username de un usuario existente.")
            user=CustomUser.objects.filter(username=options["username"],is_active=True).first()
            if not user:
                raise CommandError("Usuario inexistente o inactivo.")
            city=City.objects.get(name="Cali",department="Valle del Cauca")
            customer,_=Customer.objects.get_or_create(identification="DEMO-0001",defaults=dict(name="DEMO - cliente ficticio",address="Dirección sintética",city=city,seller=seller,created_by=user))
            if not customer.name.startswith("DEMO -"):
                raise CommandError("Identificación demo en uso.")
            if not InventoryMovement.objects.filter(product=product).exists():
                adjust_stock(product,300,"INITIAL","Datos sintéticos",user,"demo-initial-v1")
            data=dict(customer=customer,delivery_address=customer.address,delivery_city=customer.city,phone="",contact="",seller=seller,purchase_order="",notes="Datos ficticios de demostración",includes_vat=True,remittance_mode="BRANDED")
            for i,target in enumerate(["ORDER","PRODUCTION","DISPATCH"],1):
                key=f"DEMO-ORDER-{i:02}"
                if Order.objects.filter(customer=customer,purchase_order=key).exists():
                    continue
                order=save_order(dict(data,purchase_order=key),[dict(product=product,packages=1,quantity=20,unit_price=Decimal("5000"))],user)
                if target in ("PRODUCTION","DISPATCH"):
                    order=transition(order.pk,"PRODUCTION",user,order.version)
                if target=="DISPATCH":
                    transition(order.pk,"DISPATCH",user,order.version)
        self.stdout.write(self.style.SUCCESS("Catálogos inicializados"))
