from django.core.management.base import BaseCommand
from apps.erp.models import City, Seller, Product, Warehouse, Sequence
class Command(BaseCommand):
    help="Crea catálogos iniciales y datos sintéticos."
    def handle(self,*args,**kwargs):
        Warehouse.objects.get_or_create(name="Principal")
        Sequence.objects.get_or_create(name="order")
        for city,department in [("Cali","Valle del Cauca"),("Bogotá","Bogotá D.C."),("Pereira","Risaralda"),("Pasto","Nariño")]:
            City.objects.get_or_create(name=city,department=department)
        Seller.objects.get_or_create(name="DEMO - vendedor")
        Product.objects.get_or_create(name="DEMO - contenedor",defaults={"list_price":5000,"vat_rate":19})
        self.stdout.write(self.style.SUCCESS("Catálogos inicializados"))
