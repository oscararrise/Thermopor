from decimal import Decimal
from django.test import TestCase
from django.core.exceptions import ValidationError
from django.utils import timezone
from .models import CustomUser,City,Customer,Seller,Product,InventoryBalance,InventoryMovement
from .services import save_order,transition,record_production,stock_plan,save_invoice,suggest_price
class OperationsTest(TestCase):
    def setUp(self):
        self.user=CustomUser.objects.create_user(is_superuser=True, username="operator",password="test-secret")
        self.city=City.objects.create(name="Cali",department="Valle")
        self.seller=Seller.objects.create(name="Vendedor")
        self.customer=Customer.objects.create(name="Demo",identification="00001",address="Demo",city=self.city,seller=self.seller,created_by=self.user)
        self.product=Product.objects.create(name="Producto",list_price=Decimal("3852"),vat_rate=19)
        self.data=dict(customer=self.customer,delivery_address="Demo",delivery_city=self.city,phone="",contact="",seller=self.seller,purchase_order="",notes="",includes_vat=True,remittance_mode="BRANDED")
    def order(self,n=100):
        return save_order(self.data,[dict(product=self.product,packages=0,quantity=n,unit_price=Decimal("3852"))],self.user)
    def produce(self,n=100):
        return record_production(dict(product=self.product,quantity=n,date=timezone.localdate(),shift=1,notes=""),self.user)
    def advance(self,o,target,reason=""):
        return transition(o.pk,target,self.user,o.version,reason)
    def test_end_to_end(self):
        o=self.order()
        self.assertEqual(o.total,Decimal("458388.00"))
        o=self.advance(o,"PRODUCTION")
        self.assertEqual(stock_plan()[0]["pending"],100)
        with self.assertRaises(ValidationError):
            self.advance(o,"DISPATCH")
        self.produce()
        o=self.advance(o,"DISPATCH")
        self.assertEqual(InventoryBalance.objects.get().reserved,100)
        self.assertEqual(InventoryBalance.objects.get().physical,100)
        o=self.advance(o,"BILLING")
        self.assertEqual(InventoryBalance.objects.get().physical,0)
        self.assertEqual(InventoryMovement.objects.filter(kind="DISPATCH").count(),1)
        with self.assertRaises(ValidationError):
            self.advance(o,"INVOICED")
        save_invoice(o.pk,dict(number="FV-2-001",date=timezone.localdate(),notes=""),self.user)
        o.refresh_from_db()
        self.assertEqual(self.advance(o,"INVOICED").status,"INVOICED")
    def test_cancel_and_duplicate(self):
        self.produce()
        with self.assertRaises(ValidationError):
            self.produce()
        o=self.advance(self.advance(self.order(),"PRODUCTION"),"DISPATCH")
        self.advance(o,"CANCELLED","Cliente canceló")
        self.assertEqual(InventoryBalance.objects.get().reserved,0)
        self.assertEqual(InventoryBalance.objects.get().physical,100)
    def test_stale_and_skip(self):
        o=self.order()
        with self.assertRaises(ValidationError):
            self.advance(o,"BILLING")
        self.advance(o,"PRODUCTION")
        with self.assertRaises(ValidationError):
            self.advance(o,"PRODUCTION")
    def test_price_snapshot(self):
        o=self.order()
        self.product.list_price=5000
        self.product.save()
        self.assertEqual(suggest_price(self.customer,self.product),Decimal("3852"))
        self.assertEqual(o.items.get().unit_price,Decimal("3852"))
    def test_competing_reservations(self):
        self.produce()
        a=self.advance(self.order(60),"PRODUCTION")
        b=self.advance(self.order(60),"PRODUCTION")
        self.advance(a,"DISPATCH")
        with self.assertRaises(ValidationError):
            self.advance(b,"DISPATCH")
        self.assertEqual(InventoryBalance.objects.get().reserved,60)
