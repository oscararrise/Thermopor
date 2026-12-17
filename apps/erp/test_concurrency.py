from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from django.db import connection, close_old_connections
from django.test import TransactionTestCase
from django.core.exceptions import ValidationError
from django.utils import timezone
from .models import CustomUser, City, Seller, Customer, Product, Order, InventoryBalance
from .services import save_order, transition, record_production

@skipUnless(connection.vendor=="postgresql","Los bloqueos de fila se prueban en PostgreSQL.")
class ReservationConcurrencyTest(TransactionTestCase):
    def test_two_orders_cannot_reserve_same_stock(self):
        user=CustomUser.objects.create_user(is_superuser=True, username="concurrent",password="test-only-password")
        city=City.objects.create(name="Cali",department="Valle")
        seller=Seller.objects.create(name="Demo")
        customer=Customer.objects.create(identification="DEMO-CONCURRENT",name="Demo",address="Demo",city=city,seller=seller,created_by=user)
        product=Product.objects.create(name="Producto",list_price=1000,vat_rate=19)
        record_production(dict(product=product,date=timezone.localdate(),shift=1,quantity=100,notes=""),user)
        data=dict(customer=customer,delivery_address="Demo",delivery_city=city,phone="",contact="",seller=seller,purchase_order="",notes="",includes_vat=True,remittance_mode="BRANDED")
        rows=[dict(product=product,packages=1,quantity=60,unit_price=Decimal("1000"))]
        orders=[]
        for _ in range(2):
            order=save_order(data,rows,user)
            orders.append(transition(order.pk,"PRODUCTION",user,order.version).pk)
        barrier=Barrier(2)
        def reserve(pk):
            close_old_connections()
            try:
                actor=CustomUser.objects.get(pk=user.pk)
                order=Order.objects.get(pk=pk)
                barrier.wait(timeout=10)
                try:
                    transition(order.pk,"DISPATCH",actor,order.version)
                    return True
                except ValidationError:
                    return False
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(reserve,orders))
        self.assertEqual(sorted(results),[False,True])
        self.assertEqual(InventoryBalance.objects.get(product=product).reserved,60)
        self.assertEqual(Order.objects.filter(status="DISPATCH").count(),1)
