import uuid
import unicodedata
from django.core.exceptions import ValidationError
from django.db import connection, models, transaction
from django.core.validators import MinValueValidator, MaxValueValidator
STATUS_CHOICES=[('ORDER','Pedido'),('PRODUCTION','Para producción'),('DISPATCH','Para despachar'),('BILLING','Para facturar'),('INVOICED','Facturado'),('CANCELLED','Anulado')]
from django.contrib.auth.models import AbstractUser

class CustomUser(AbstractUser):
    pass

class AccountControl(models.Model):
    user = models.OneToOneField("erp.CustomUser", on_delete=models.CASCADE, related_name="access_control")
    must_change = models.BooleanField(default=True)
    expires_at = models.DateTimeField(null=True, blank=True)


class City(models.Model):
    name = models.CharField(max_length=100)
    department = models.CharField(max_length=100)
    active = models.BooleanField(default=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['name','department'],name='city_unique')]
    def __str__(self):
        return self.name+' / '+self.department

class Seller(models.Model):
    code = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    name = models.CharField(max_length=150)
    user = models.OneToOneField("erp.CustomUser", on_delete=models.PROTECT, null=True, blank=True)
    active = models.BooleanField(default=True)
    def __str__(self):
        return self.name

class Customer(models.Model):
    identification = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=250)
    city = models.ForeignKey("erp.City", on_delete=models.PROTECT)
    phone = models.CharField(max_length=40, blank=True)
    contact = models.CharField(max_length=150, blank=True)
    seller = models.ForeignKey("erp.Seller", on_delete=models.PROTECT)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey("erp.CustomUser", on_delete=models.PROTECT)
    def __str__(self):
        return self.name+' · '+self.identification

class DeliveryAddress(models.Model):
    customer = models.ForeignKey("erp.Customer", on_delete=models.PROTECT, related_name='addresses')
    address = models.CharField(max_length=250)
    city = models.ForeignKey("erp.City", on_delete=models.PROTECT)
    phone = models.CharField(max_length=40, blank=True)
    contact = models.CharField(max_length=150, blank=True)
    active = models.BooleanField(default=True)
    def __str__(self):
        return self.address

class Product(models.Model):
    code = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    name = models.CharField(max_length=200)
    list_price = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(0)])
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0, validators=[MinValueValidator(0),MaxValueValidator(100)])
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(list_price__gte=0,vat_rate__gte=0,vat_rate__lte=100),name='product_valid')]
    @staticmethod
    def name_key(value):
        value = unicodedata.normalize("NFKC", value or "")
        value = value.replace("\u200b", "").replace("\ufeff", "")
        return " ".join(value.split()).casefold()

    def clean(self):
        super().clean()
        key = self.name_key(self.name)
        if not key:
            raise ValidationError({"name": "Ingresa el nombre del producto."})
        others = Product.objects.exclude(pk=self.pk).values_list("name", flat=True)
        if any(self.name_key(name) == key for name in others.iterator()):
            raise ValidationError({"name": "Ya existe un producto con este nombre. Revisa también los inactivos."})

    @transaction.atomic
    def save(self, *args, **kwargs):
        # Use the same transaction lock as the directory, including for direct ORM saves.
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ["erp.master.productos"])
        self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name

class Warehouse(models.Model):
    name = models.CharField(max_length=100, unique=True)
    def __str__(self):
        return self.name

class Sequence(models.Model):
    name = models.CharField(max_length=40, unique=True)
    next_value = models.PositiveBigIntegerField(default=1)
    def __str__(self):
        return self.name

class Order(models.Model):
    creation_key = models.UUIDField(null=True,blank=True,unique=True,editable=False)
    number = models.PositiveBigIntegerField(unique=True,editable=False)
    customer = models.ForeignKey("erp.Customer", on_delete=models.PROTECT)
    customer_identification = models.CharField(max_length=40)
    customer_name = models.CharField(max_length=200)
    delivery_address = models.CharField(max_length=250)
    delivery_city = models.ForeignKey("erp.City", on_delete=models.PROTECT)
    phone = models.CharField(max_length=40, blank=True)
    contact = models.CharField(max_length=150, blank=True)
    seller = models.ForeignKey("erp.Seller", on_delete=models.PROTECT)
    purchase_order = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    includes_vat = models.BooleanField(default=True)
    remittance_mode = models.CharField(max_length=12, choices=[('BRANDED','Membrete'),('CASH','CONTADO')],default='BRANDED')
    status = models.CharField(max_length=16, choices=STATUS_CHOICES,default='ORDER',db_index=True)
    subtotal = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    vat = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey("erp.CustomUser", on_delete=models.PROTECT, related_name='created_orders')
    updated_by = models.ForeignKey("erp.CustomUser", on_delete=models.PROTECT, related_name='updated_orders')
    version = models.PositiveIntegerField(default=0)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(subtotal__gte=0,vat__gte=0,total__gte=0),name='order_nonnegative')]
    def __str__(self):
        return str(self.number)

class OrderItem(models.Model):
    order = models.ForeignKey("erp.Order", on_delete=models.PROTECT, related_name='items')
    product = models.ForeignKey("erp.Product", on_delete=models.PROTECT)
    product_code = models.CharField(max_length=40)
    product_name = models.CharField(max_length=200)
    packages = models.PositiveIntegerField(default=0)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(0)])
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0, validators=[MinValueValidator(0),MaxValueValidator(100)])
    subtotal = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    vat = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(quantity__gt=0,unit_price__gte=0,vat_rate__gte=0,vat_rate__lte=100),name='item_valid')]
    def __str__(self):
        return self.product_name

class OrderStatusHistory(models.Model):
    order = models.ForeignKey("erp.Order", on_delete=models.PROTECT, related_name='history')
    previous = models.CharField(max_length=16, blank=True)
    current = models.CharField(max_length=16)
    user = models.ForeignKey("erp.CustomUser", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    reason = models.TextField(blank=True)
    def __str__(self):
        return self.current

class InventoryBalance(models.Model):
    warehouse = models.ForeignKey("erp.Warehouse", on_delete=models.PROTECT)
    product = models.ForeignKey("erp.Product", on_delete=models.PROTECT)
    physical = models.PositiveBigIntegerField(default=0)
    reserved = models.PositiveBigIntegerField(default=0)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['warehouse','product'],name='balance_unique'),models.CheckConstraint(condition=models.Q(physical__gte=models.F('reserved')),name='balance_valid')]
    def __str__(self):
        return str(self.product)

class InventoryReservation(models.Model):
    order = models.ForeignKey("erp.Order", on_delete=models.PROTECT, related_name='reservations')
    product = models.ForeignKey("erp.Product", on_delete=models.PROTECT)
    warehouse = models.ForeignKey("erp.Warehouse", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['order','product','warehouse'],condition=models.Q(active=True),name='reservation_unique'),models.CheckConstraint(condition=models.Q(quantity__gt=0),name='reservation_positive')]
    def __str__(self):
        return str(self.order)

class InventoryMovement(models.Model):
    warehouse = models.ForeignKey("erp.Warehouse", on_delete=models.PROTECT)
    product = models.ForeignKey("erp.Product", on_delete=models.PROTECT)
    kind = models.CharField(max_length=16)
    quantity = models.BigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey("erp.CustomUser", on_delete=models.PROTECT)
    reference = models.CharField(max_length=120, unique=True)
    reason = models.TextField(blank=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=~models.Q(quantity=0),name='movement_nonzero')]
    def __str__(self):
        return self.reference

class ProductionRecord(models.Model):
    date = models.DateField()
    shift = models.PositiveSmallIntegerField(choices=[(1,'Turno 1'),(2,'Turno 2')])
    product = models.ForeignKey("erp.Product", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(0)])
    notes = models.TextField(blank=True)
    user = models.ForeignKey("erp.CustomUser", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['date','shift','product'],name='production_unique'),models.CheckConstraint(condition=models.Q(quantity__gte=0,shift__in=[1,2]),name='production_valid')]
    def __str__(self):
        return str(self.product)

class Dispatch(models.Model):
    order = models.OneToOneField("erp.Order", on_delete=models.PROTECT, related_name='dispatch')
    driver = models.CharField(max_length=150, blank=True)
    driver_id_number = models.CharField(max_length=40, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    plate = models.CharField(max_length=20, blank=True)
    planned_date = models.DateField(null=True,blank=True)
    actual_date = models.DateField(null=True,blank=True)
    tracking_number = models.CharField(max_length=100, blank=True)
    delivered_date = models.DateField(null=True, blank=True)
    delivered_by = models.ForeignKey("erp.CustomUser", on_delete=models.PROTECT, null=True, blank=True, related_name="confirmed_deliveries")
    freight_total = models.DecimalField(max_digits=16, decimal_places=2, default=0,validators=[MinValueValidator(0)])
    freight_thermopor = models.DecimalField(max_digits=16, decimal_places=2, default=0,validators=[MinValueValidator(0)])
    notes = models.TextField(blank=True)
    user = models.ForeignKey("erp.CustomUser", on_delete=models.PROTECT)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(freight_total__gte=0,freight_thermopor__gte=0),name='freight_valid')]
    def __str__(self):
        return str(self.order)

class InvoiceReference(models.Model):
    order = models.OneToOneField("erp.Order", on_delete=models.PROTECT, related_name='invoice')
    number = models.CharField(max_length=100, unique=True)
    date = models.DateField()
    user = models.ForeignKey("erp.CustomUser", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)
    def __str__(self):
        return self.number

class ReceivableImportBatch(models.Model):
    digest = models.CharField(max_length=64)
    user = models.ForeignKey("erp.CustomUser", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    def __str__(self):
        return self.digest

class ReconciliationIssue(models.Model):
    batch = models.ForeignKey("erp.ReceivableImportBatch", on_delete=models.PROTECT)
    row_number = models.PositiveIntegerField()
    document = models.CharField(max_length=100, blank=True)
    reason = models.TextField(blank=True)
    resolved = models.BooleanField(default=False)
    def __str__(self):
        return self.reason

class FreightApplication(models.Model):
    order = models.OneToOneField("erp.Order", on_delete=models.PROTECT)
    batch = models.ForeignKey("erp.ReceivableImportBatch", on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    user = models.ForeignKey("erp.CustomUser", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    def __str__(self):
        return str(self.order)

class AuditLog(models.Model):
    user = models.ForeignKey("erp.CustomUser", on_delete=models.PROTECT)
    action = models.CharField(max_length=80)
    entity = models.CharField(max_length=80)
    entity_id = models.CharField(max_length=80)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    def __str__(self):
        return self.action
