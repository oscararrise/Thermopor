from collections import Counter
from django.core.exceptions import PermissionDenied
from .access import require, assigned_seller, SELLER
from .catalog import product_key
import json
from django.core.serializers.json import DjangoJSONEncoder
from django.forms.models import model_to_dict
from decimal import Decimal, ROUND_HALF_UP
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone
from .models import (AuditLog, Customer, Dispatch, InventoryBalance, InventoryMovement,
    InventoryReservation, InvoiceReference, Order, OrderItem, OrderStatusHistory,
    Product, ProductionRecord, Sequence, Warehouse)

def money(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def snapshot(obj,exclude=()):
    fields=[f.name for f in obj._meta.concrete_fields if f.name not in exclude]
    # No credential hashes, tokens or secret values enter the audit log.
    return json.loads(json.dumps(model_to_dict(obj,fields=fields),cls=DjangoJSONEncoder,default=str))

def order_snapshot(order):
    return {"header":snapshot(order,("creation_key",)),"items":[snapshot(item) for item in order.items.all().order_by("pk")]}

def audit(user, action, obj, details=None):
    AuditLog.objects.create(user=user, action=action, entity=obj._meta.model_name,
                            entity_id=str(obj.pk), details=json.loads(json.dumps(details or {},cls=DjangoJSONEncoder,default=str)))

def lock_balance(product_id):
    Product.objects.select_for_update().get(pk=product_id)
    warehouse, _ = Warehouse.objects.get_or_create(name="Principal")
    obj, _ = InventoryBalance.objects.get_or_create(warehouse=warehouse, product_id=product_id)
    return InventoryBalance.objects.select_for_update().get(pk=obj.pk)

def movement(balance, quantity, kind, user, reference, reason=""):
    if not quantity or balance.physical + quantity < balance.reserved:
        raise ValidationError("Movimiento incompatible con existencias o reservas.")
    InventoryMovement.objects.create(warehouse=balance.warehouse, product=balance.product,
        quantity=quantity, kind=kind, user=user, reference=reference, reason=reason)
    balance.physical += quantity
    balance.save(update_fields=["physical"])

@transaction.atomic
def record_production(data, user):
    require(user, "production")
    product = data["product"]
    if data["quantity"] < 1:
        raise ValidationError("El registro inicial debe tener al menos una unidad.")
    if not product.active or data["date"] > timezone.localdate():
        raise ValidationError("Producto inactivo o fecha futura.")
    balance = lock_balance(product.pk)
    obj = ProductionRecord(user=user, **data)
    obj.full_clean()
    obj.save()
    movement(balance, obj.quantity, "PRODUCTION", user, f"production:{obj.pk}")
    audit(user, "production.record", obj)
    return obj

@transaction.atomic
def correct_production(record_id, quantity, expected_quantity, reason, user, expected_stock=None):
    require(user, "production_correct")
    from uuid import uuid4

    record = ProductionRecord.objects.select_for_update().get(pk=record_id)
    if record.quantity != expected_quantity:
        raise ValidationError("Otro usuario cambió el conteo. Revisa la cantidad actual y vuelve a intentarlo.")
    reason = reason.strip()
    if not reason:
        raise ValidationError("Indica el motivo de la corrección.")
    delta = quantity - record.quantity
    if not delta:
        raise ValidationError("La cantidad es igual a la registrada.")
    balance = lock_balance(record.product_id)
    physical_before = balance.physical
    if expected_stock is not None and expected_stock != (balance.physical, balance.reserved):
        raise ValidationError("El inventario cambió. Revisa los nuevos saldos antes de confirmar.")
    if balance.physical + delta < balance.reserved:
        raise ValidationError(
            f"No puedes descontar {-delta} unidades. Solo hay "
            f"{balance.physical - balance.reserved} disponibles sin reservar."
        )
    record.quantity = quantity
    record.full_clean()
    record.save(update_fields=["quantity"])
    reference = f"production-correction:{record.pk}:{uuid4()}"
    movement(balance, delta, "PRODUCTION_FIX", user, reference, reason)
    audit(user, "production.correct", record, {
        "date": record.date.isoformat(), "shift": record.shift, "product": record.product_id,
        "before": expected_quantity, "after": quantity, "delta": delta,
        "reason": reason, "movement": reference,
        "physical_before": physical_before, "physical_after": balance.physical, "reserved": balance.reserved,
    })
    return delta


@transaction.atomic
def adjust_stock(product, quantity, kind, reason, user, request_key):
    require(user, "adjust")
    if kind not in ("INITIAL","ADJUSTMENT","RETURN") or not reason.strip():
        raise ValidationError("Tipo o motivo inválido.")
    if kind in ("INITIAL","RETURN") and quantity <= 0:
        raise ValidationError("La entrada debe ser positiva.")
    balance = lock_balance(product.pk)
    key = f"manual:{request_key}"
    previous = InventoryMovement.objects.filter(reference=key).first()
    if previous:
        if (previous.product_id,previous.quantity,previous.kind,previous.user_id)!=(product.pk,quantity,kind,user.pk):
            raise ValidationError("Identificador reutilizado.")
        return previous
    if kind=="INITIAL" and InventoryMovement.objects.filter(product=product,warehouse=balance.warehouse).exists():
        raise ValidationError("El producto ya tiene movimientos.")
    movement(balance,quantity,kind,user,key,reason)
    obj=InventoryMovement.objects.get(reference=key)
    audit(user,"inventory.adjust",obj)
    return obj

def suggest_price(customer, product, exclude_order=None, seller=None):
    qs=OrderItem.objects.filter(order__customer=customer,product=product).exclude(order__status="CANCELLED")
    if seller:
        qs = qs.filter(order__seller=seller)
    if exclude_order:
        qs=qs.exclude(order_id=exclude_order)
    price=qs.order_by("-order__created_at","-pk").values_list("unit_price",flat=True).first()
    return product.list_price if price is None else price

@transaction.atomic
def save_order(data, rows, user, order_id=None, expected_version=None, request_key=None):
    role = require(user, "order" if order_id else "order_new")
    agent = None
    if role == SELLER:
        agent = assigned_seller(user)
        if data["seller"].pk != agent.pk:
            raise PermissionDenied
        if not Customer.objects.select_for_update().filter(
                pk=data["customer"].pk, seller=agent, active=True).exists():
            raise PermissionDenied
    before=None
    if not rows:
        raise ValidationError("Agregue al menos un producto.")
    customer=data["customer"]
    if not order_id:
        if not customer.active:
            raise ValidationError("Cliente inactivo.")
        seq,_=Sequence.objects.get_or_create(name="order")
        seq=Sequence.objects.select_for_update().get(pk=seq.pk)
        if request_key:
            previous=Order.objects.filter(creation_key=request_key).first()
            if previous:
                if agent and previous.seller_id != agent.pk:
                    raise PermissionDenied
                if previous.created_by_id!=user.pk:
                    raise ValidationError("Identificador de solicitud inválido.")
                return previous
        order=Order(number=seq.next_value,created_by=user,updated_by=user,creation_key=request_key)
        Sequence.objects.filter(pk=seq.pk).update(next_value=F("next_value")+1)
    else:
        order=Order.objects.select_for_update().get(pk=order_id)
        if agent and (order.seller_id != agent.pk or order.status != "ORDER"):
            raise PermissionDenied
        if expected_version!=order.version:
            raise ValidationError("El pedido cambió. Recargue.")
        if order.status not in ("ORDER","PRODUCTION"):
            raise ValidationError("Información comercial bloqueada.")
        if order.status=="PRODUCTION" and order.customer_id!=customer.pk:
            raise ValidationError("Cliente bloqueado en producción.")
        if order.customer_id!=customer.pk and not customer.active:
            raise ValidationError("Cliente inactivo.")
        before=order_snapshot(order)
    if not data["seller"].active and (not order.pk or order.seller_id!=data["seller"].pk):
        raise ValidationError("Vendedor inactivo.")
    if not data["delivery_city"].active and (not order.pk or order.delivery_city_id!=data["delivery_city"].pk):
        raise ValidationError("Ciudad inactiva.")
    old={x.product_id:x for x in order.items.all()} if order.pk else {}
    same_customer = order.pk and order.customer_id == customer.pk
    if not same_customer:
        order.customer_identification=customer.identification
        order.customer_name=customer.name
    for field in ("customer","delivery_address","delivery_city","phone","contact","seller","purchase_order","notes","includes_vat","remittance_mode"):
        setattr(order,field,data[field])
    order.updated_by=user
    order.version+=1
    order.subtotal=order.vat=order.total=Decimal(0)
    lines=[]
    seen=set()
    for row in rows:
        p=row["product"]
        if p.pk in seen:
            raise ValidationError("Consolide las filas del mismo producto.")
        seen.add(p.pk)
        prior=old.get(p.pk)
        if not p.active and not prior:
            raise ValidationError("Producto inactivo.")
        price=row["unit_price"]
        if agent:
            if not p.active:
                raise ValidationError("Producto inactivo.")
            expected = (prior.unit_price if prior and same_customer else
                        suggest_price(customer, p, exclude_order=order_id, seller=agent))
            if price != expected:
                raise ValidationError("El precio cambió. Vuelve a seleccionar el producto.")
        rate=prior.vat_rate if prior else p.vat_rate
        subtotal=money(price*row["quantity"])
        vat=money(subtotal*rate/100) if order.includes_vat else Decimal(0)
        line=OrderItem(order=order,product=p,product_code=prior.product_code if prior else str(p.code),
            product_name=prior.product_name if prior else p.name,quantity=row["quantity"],packages=prior.packages if prior and prior.quantity == row["quantity"] else 0,
            unit_price=price,vat_rate=rate,subtotal=subtotal,vat=vat,total=subtotal+vat)
        line.full_clean(exclude=["order"])
        lines.append(line)
        order.subtotal+=subtotal
        order.vat+=vat
    order.total=order.subtotal+order.vat
    order.full_clean()
    is_new=not order.pk
    order.save()
    order.items.all().delete()
    for line in lines:
        line.order=order
    OrderItem.objects.bulk_create(lines)
    if is_new:
        OrderStatusHistory.objects.create(order=order,previous="",current=order.status,user=user)
    audit(user,"order.create" if is_new else "order.edit",order,{"version":order.version,"before":before,"after":order_snapshot(order)})
    return order

NEXT={"ORDER":"PRODUCTION","PRODUCTION":"DISPATCH","DISPATCH":"BILLING","BILLING":"INVOICED"}
BACK={target: source for source, target in NEXT.items()}


def undo_dispatch(order, user, reason, reserve):
    dispatch = Dispatch.objects.select_for_update().filter(order=order).first()
    if not dispatch or not dispatch.actual_date or order.reservations.filter(active=True).exists():
        raise ValidationError("No hay un despacho efectivo para revertir o ya existen reservas.")
    # Include original (unversioned) dispatches and every subsequent reversal.
    prefix = f"dispatch:{order.pk}:"
    net = Counter()
    for product_id, quantity in InventoryMovement.objects.filter(
        reference__startswith=prefix, kind__in=["DISPATCH", "DISPATCH_RETURN"],
        warehouse__name="Principal"
    ).values_list("product_id", "quantity"):
        net[product_id] -= quantity
    demand = Counter()
    for item in order.items.all():
        demand[item.product_id] += item.quantity
    if not demand or net != demand:
        raise ValidationError("El despacho no coincide con los movimientos de inventario. Revise el historial.")
    for product_id, quantity in sorted(demand.items()):
        balance = lock_balance(product_id)
        movement(balance, quantity, "DISPATCH_RETURN", user,
                 f"{prefix}{product_id}:return:{order.version}", reason)
        if reserve:
            balance.reserved += quantity
            balance.save(update_fields=["reserved"])
            InventoryReservation.objects.create(order=order, product_id=product_id,
                                                warehouse=balance.warehouse, quantity=quantity)
    before = snapshot(dispatch)
    dispatch.actual_date = dispatch.delivered_date = dispatch.delivered_by = None
    dispatch.save(update_fields=["actual_date", "delivered_date", "delivered_by"])
    audit(user, "dispatch.reverse", dispatch, {"before": before, "reason": reason})


@transaction.atomic
def transition(order_id,target,user,expected_version,reason=""):
    order=Order.objects.select_for_update().get(pk=order_id)
    require(user, "change_state")
    if target == "CANCELLED":
        require(user, "cancel")
    if target == "INVOICED" or order.status == "INVOICED":
        require(user, "invoice_state")
    previous=order.status
    if expected_version!=order.version:
        raise ValidationError("El pedido cambió. Recargue.")
    backwards=BACK.get(previous)==target
    cancel=target=="CANCELLED" and previous in ("ORDER","PRODUCTION","DISPATCH","BILLING")
    if not target or (NEXT.get(previous)!=target and not backwards and not cancel):
        raise ValidationError("Transición no permitida.")
    if cancel and Dispatch.objects.filter(order=order, delivered_date__isnull=False).exists():
        raise ValidationError("No se puede anular un pedido con entrega confirmada.")
    if (backwards or cancel) and not reason.strip():
        raise ValidationError("Indique el motivo.")
    if previous == "BILLING" and (backwards or cancel):
        undo_dispatch(order, user, reason, reserve=backwards)
    if previous=="PRODUCTION" and target=="DISPATCH":
        demand=Counter()
        for item in order.items.all():
            demand[item.product_id]+=item.quantity
        if not demand:
            raise ValidationError("Pedido vacío.")
        for product_id,count in sorted(demand.items()):
            balance=lock_balance(product_id)
            if balance.physical-balance.reserved<count:
                raise ValidationError(f"Inventario insuficiente: {balance.product}.")
            balance.reserved+=count
            balance.save(update_fields=["reserved"])
            InventoryReservation.objects.create(order=order,product_id=product_id,warehouse=balance.warehouse,quantity=count)
        Dispatch.objects.get_or_create(order=order,defaults={"user":user})
    if previous=="DISPATCH":
        reservations=list(order.reservations.filter(active=True).order_by("product_id"))
        if target=="BILLING" and not reservations:
            raise ValidationError("No hay reservas.")
        for reservation in reservations:
            balance=lock_balance(reservation.product_id)
            if balance.reserved<reservation.quantity:
                raise ValidationError("Reserva inconsistente.")
            balance.reserved-=reservation.quantity
            balance.save(update_fields=["reserved"])
            if target=="BILLING":
                movement(balance,-reservation.quantity,"DISPATCH",user,f"dispatch:{order.pk}:{reservation.product_id}:out:{order.version}")
            reservation.active=False
            reservation.save(update_fields=["active"])
        if target=="BILLING":
            dispatch=order.dispatch
            dispatch.actual_date=timezone.localdate()
            dispatch.user=user
            dispatch.save(update_fields=["actual_date","user"])
    if target=="INVOICED" and not InvoiceReference.objects.filter(order=order).exists():
        raise ValidationError("Registre la factura externa antes de cerrar.")
    order.status=target
    order.updated_by=user
    order.version+=1
    order.save(update_fields=["status","updated_by","version","updated_at"])
    OrderStatusHistory.objects.create(order=order,previous=previous,current=target,user=user,reason=reason)
    audit(user,"order.transition",order,{"from":previous,"to":target,"reason":reason})
    return order

@transaction.atomic
def save_dispatch(order_id,data,user,expected_version=None):
    require(user, "dispatch")
    order=Order.objects.select_for_update().get(pk=order_id)
    if order.status not in ("DISPATCH","BILLING","INVOICED"):
        raise ValidationError("Transporte bloqueado.")
    if expected_version is not None and order.version!=expected_version:
        raise ValidationError("El pedido cambió. Recargue.")
    obj=Dispatch.objects.get(order=order)
    before=snapshot(obj)
    allowed=("driver","driver_id_number","phone","plate","tracking_number","notes")
    if order.status=="DISPATCH":
        allowed+=("planned_date","freight_total","freight_thermopor")
        changes = {}
        for item in order.items.select_for_update().order_by("pk"):
            packages = data.get(f"packages_{item.pk}")
            if packages is not None and packages != item.packages:
                changes[str(item.pk)] = {"before": item.packages, "after": packages}
                item.packages = packages
                item.full_clean()
                item.save(update_fields=["packages"])
        if changes:
            audit(user, "dispatch.packages", obj, changes)
    for k,v in data.items():
        if k in allowed:
            setattr(obj,k,v)
    obj.user=user
    obj.full_clean()
    obj.save()
    order.version+=1
    order.updated_by=user
    order.save(update_fields=["version","updated_by","updated_at"])
    audit(user,"dispatch.edit",obj,{"before":before,"after":snapshot(obj)})
    return obj

@transaction.atomic
def confirm_delivery(order_id, delivered_date, user, expected_version):
    require(user, "delivery")
    order = Order.objects.select_for_update().get(pk=order_id)
    if order.version != expected_version:
        raise ValidationError("El pedido cambió. Recargue.")
    dispatch = Dispatch.objects.filter(order=order).first()
    if order.status not in ("BILLING", "INVOICED") or not dispatch or not dispatch.actual_date:
        raise ValidationError("Primero registre el despacho efectivo.")
    if dispatch.delivered_date:
        raise ValidationError("La entrega ya fue confirmada.")
    if not dispatch.actual_date <= delivered_date <= timezone.localdate():
        raise ValidationError("La entrega debe estar entre el despacho efectivo y hoy.")
    dispatch.delivered_date = delivered_date
    dispatch.delivered_by = user
    dispatch.save(update_fields=["delivered_date", "delivered_by"])
    order.version += 1
    order.updated_by = user
    order.save(update_fields=["version", "updated_by", "updated_at"])
    audit(user, "dispatch.delivered", dispatch, {"date": delivered_date.isoformat()})
    return dispatch

@transaction.atomic
def save_invoice(order_id,data,user,expected_version=None):
    require(user, "invoice")
    order=Order.objects.select_for_update().get(pk=order_id)
    if order.status!="BILLING":
        raise ValidationError("Facturación bloqueada.")
    if expected_version is not None and order.version!=expected_version:
        raise ValidationError("El pedido cambió. Recargue.")
    if data["date"]>timezone.localdate():
        raise ValidationError("La fecha de factura no puede ser futura.")
    obj=InvoiceReference.objects.filter(order=order).first() or InvoiceReference(order=order,user=user)
    before=snapshot(obj) if obj.pk else None
    for k in ("number","date","notes"):
        setattr(obj,k,data[k])
    obj.user=user
    obj.full_clean()
    obj.save()
    order.version+=1
    order.updated_by=user
    order.save(update_fields=["version","updated_by","updated_at"])
    audit(user,"invoice.reference",obj,{"before":before,"after":snapshot(obj)})
    return obj

def stock_plan():
    demand=dict(OrderItem.objects.filter(order__status="PRODUCTION").values("product_id").annotate(n=Sum("quantity")).values_list("product_id","n"))
    balances={x.product_id:x for x in InventoryBalance.objects.filter(warehouse__name="Principal")}
    result=[]
    for product in sorted(Product.objects.all(), key=product_key):
        b=balances.get(product.pk)
        physical=b.physical if b else 0
        reserved=b.reserved if b else 0
        required=demand.get(product.pk,0)
        available=physical-reserved
        result.append(dict(product=product,physical=physical,reserved=reserved,available=available,required=required,pending=max(0,required-available)))
    return result

