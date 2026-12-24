import uuid
from datetime import date
from collections import Counter
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, connection, transaction
from django.db.models import Case, Count, F, Sum, Q, Value, When
from django.db.models.functions import Lower, Replace, Trim
from django.http import JsonResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from . import forms as f, models as m, services as s
from .reports import master_export, order_export, stock_export
from .catalog import product_key
from .operations import ALERTS, alert_filters, delivery_state

MASTER={"clientes":(m.Customer,f.CustomerForm,"Clientes"),"productos":(m.Product,f.ProductForm,"Productos"),"vendedores":(m.Seller,f.SellerForm,"Vendedores"),"ciudades":(m.City,f.CityForm,"Ciudades"),"direcciones":(m.DeliveryAddress,f.AddressForm,"Direcciones")}
def show_error(request,error):
    messages.error(request,"; ".join(error.messages) if isinstance(error,ValidationError) else "Conflicto de datos. Verifique y vuelva a intentar.")

@login_required
def dashboard(request):
    if hasattr(request, "agent"):
        own = m.Order.objects.filter(seller=request.agent)
        month = timezone.localdate().replace(day=1)
        monthly = own.filter(created_at__year=month.year, created_at__month=month.month)
        totals = {r["status"]: r["n"] for r in monthly.values("status").annotate(n=Count("pk"))}
        return render(request, "seller_home.html", {
            "seller_month": month,
            "month_count": sum(totals.values()),
            "cards": [(code, label, totals.get(code, 0)) for code, label in m.STATUS_CHOICES],
            "recent": own.order_by("-created_at")[:10],
        })
    orders=m.Order.objects.all()
    counts={x["status"]:x["n"] for x in orders.values("status").annotate(n=Count("pk"))}
    plan=s.stock_plan()
    month=timezone.localdate().replace(day=1)
    cards=[("Pedidos activos",sum(counts.get(x,0) for x in s.NEXT),"orders"),("Para producción",counts.get("PRODUCTION",0),"plan"),("Para despachar",counts.get("DISPATCH",0),"orders"),("Para facturar",counts.get("BILLING",0),"orders"),("Ventas netas facturadas del mes (COP)",orders.filter(status="INVOICED",invoice__date__gte=month,invoice__date__lte=timezone.localdate()).aggregate(v=Sum("subtotal"))["v"] or 0,"orders"),("Valor de pedidos activos (COP)",orders.filter(status__in=s.NEXT.keys()).aggregate(v=Sum("total"))["v"] or 0,"orders"),("Pedidos facturados",counts.get("INVOICED",0),"orders"),("Unidades por producir",sum(x["pending"] for x in plan),"plan"),("Producción hoy",m.ProductionRecord.objects.filter(date=timezone.localdate()).aggregate(v=Sum("quantity"))["v"] or 0,"production"),("Productos con faltantes",sum(x["pending"]>0 for x in plan),"plan")]
    from .analytics import chart
    from django.db.models.functions import TruncMonth
    from datetime import timedelta
    today=timezone.localdate()
    sales=m.OrderItem.objects.filter(order__status="INVOICED")
    daily=m.ProductionRecord.objects.filter(date__gte=today-timedelta(days=29),date__lte=today)
    labels=dict(m.STATUS_CHOICES)
    charts=[
        chart("Pedidos por estado",[(labels[k],n) for k,n in counts.items()]),
        chart("Ventas mensuales antes de IVA",[(d.strftime("%Y-%m"),v) for d,v in sales.annotate(month=TruncMonth("order__invoice__date")).values("month").annotate(n=Sum("subtotal")).order_by("month").values_list("month","n")],True,"line"),
        chart("Ventas por vendedor",sales.values("order__seller__name").annotate(n=Sum("subtotal")).order_by("-n").values_list("order__seller__name","n")[:8],True),
        chart("Principales clientes",sales.values("order__customer_name").annotate(n=Sum("subtotal")).order_by("-n").values_list("order__customer_name","n")[:8],True),
        chart("Productos más vendidos",sales.values("product_name").annotate(n=Sum("quantity")).order_by("-n").values_list("product_name","n")[:8]),
        chart("Producción diaria · 30 días",[(d.isoformat(),n) for d,n in daily.values("date").annotate(n=Sum("quantity")).order_by("date").values_list("date","n")],kind="line"),
        chart("Inventario comprometido",[(r["product"].name,r["reserved"]) for r in sorted(plan,key=lambda r:r["reserved"],reverse=True)[:8] if r["reserved"]]),
    ]
    priority=[
        ("Pedidos pendientes",counts.get("ORDER",0),"order","Por confirmar",reverse("orders")+"?state=ORDER"),
        ("Para producción",counts.get("PRODUCTION",0),"production","En planificación",reverse("plan")),
        ("Para despachar",counts.get("DISPATCH",0),"dispatch","Con inventario reservado",reverse("orders")+"?state=DISPATCH"),
        ("Para facturar",counts.get("BILLING",0),"billing","Despachados sin cierre",reverse("orders")+"?state=BILLING"),
    ]
    alerts = [(label, orders.filter(condition).count(), reverse("orders")+"?alert="+key, key) for key, label, condition in alert_filters(today)]
    return render(request,"dashboard.html",{"cards":cards,"secondary_cards":cards[:1]+cards[4:],"priority":priority,"charts":charts,
        "alerts":alerts,"orders":orders.select_related("seller","dispatch").order_by("-created_at")[:6],"today":today,
        "shortages":sum(x["pending"]>0 for x in plan),"units_pending":sum(x["pending"] for x in plan)})

@login_required
@transaction.atomic
def master(request,kind,pk=None):
    if kind == "vendedores":
        if request.method != "GET":
            raise PermissionDenied
        if request.GET.get("export") != "xlsx":
            return redirect("accounts" if request.rights.get("accounts") else "dashboard")
    if kind not in MASTER:
        raise Http404
    model,cls,title=MASTER[kind]
    # Serialize submissions to each directory until validation and save finish.
    if request.method == "POST" and connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ["erp.master." + kind])
    if pk is not None or request.GET.get("new") or request.method=="POST":
        instance=get_object_or_404(model,pk=pk) if pk else None
        form=f.translate(cls(request.POST if request.method=="POST" else None,instance=instance))
        if request.method=="POST" and form.is_valid():
            try:
                with transaction.atomic():
                    previous=s.snapshot(model.objects.select_for_update().get(pk=pk)) if pk else None
                    obj=form.save(commit=False)
                    if model==m.Customer and not pk:
                        obj.created_by=request.user
                    obj.full_clean()
                    obj.save()
                    s.audit(request.user,"master.edit" if pk else "master.create",obj,{"before":previous,"after":s.snapshot(obj)})
                messages.success(request,"Registro guardado.")
                return redirect("master",kind=kind)
            except (ValidationError,IntegrityError,ValueError) as error:
                show_error(request,error)
        return render(request,"form.html",{"title":title,"kind":kind,"form":form,"back":reverse("master",kwargs={"kind":kind})})
    qs=model.objects.all().order_by("name" if kind!="direcciones" else "address","pk")
    related={"clientes":("city","seller"),"direcciones":("customer","city"),"vendedores":("user",)}
    if kind in related:
        qs=qs.select_related(*related[kind])
    if request.GET.get("export") == "xlsx":
        return master_export(kind, title, qs)
    counts=qs.aggregate(total=Count("pk"),enabled_count=Count("pk",filter=Q(active=True)))
    counts={"total":counts["total"],"active":counts["enabled_count"],"inactive":counts["total"]-counts["enabled_count"]}
    q=request.GET.get("q","").strip()
    if q:
        if model==m.Customer:
            qs=qs.filter(Q(name__icontains=q)|Q(identification__icontains=q)|Q(city__name__icontains=q)|Q(seller__name__icontains=q))
        elif model==m.DeliveryAddress:
            qs=qs.filter(Q(address__icontains=q)|Q(customer__name__icontains=q)|Q(city__name__icontains=q))
        else:
            qs=qs.filter(name__icontains=q)
    active=request.GET.get("active","")
    if active in ("1","0"):
        qs=qs.filter(active=active=="1")
    duplicates_only = kind == "productos" and request.GET.get("duplicates") == "1"
    duplicate_groups = 0
    if kind == "productos":
        names = Counter(m.Product.name_key(name) for name in model.objects.values_list("name", flat=True))
        duplicate_groups = sum(count > 1 for count in names.values())
        products = []
        for product in qs:
            product.match_count = names[m.Product.name_key(product.name)]
            if not duplicates_only or product.match_count > 1:
                products.append(product)
        qs = sorted(products, key=product_key)
    return render(request,"master.html",{"duplicates_only": duplicates_only, "duplicate_groups": duplicate_groups,"title":title,"kind":kind,"page":Paginator(qs,25).get_page(request.GET.get("page")),"q":q,"active":active,"counts":counts})

ORDER_HEADERS = (("cliente", "Cliente"), ("vendedor", "Vendedor"),
                 ("fecha", "Fecha"), ("estado", "Estado comercial"))


def order_sort_key(column):
    if column == "fecha":
        return F("created_at")
    if column == "estado":
        return Case(*(When(status=code, then=Value(label)) for code, label in m.STATUS_CHOICES))
    name = Lower(Trim("customer_name" if column == "cliente" else "seller__name"))
    # SQLite lower() only handles ASCII. Fold both cases for Spanish names.
    for accented, plain in zip("áéíóúüÁÉÍÓÚÜ", "aeiouuaeiouu"):
        name = Replace(name, Value(accented), Value(plain))
    return name


@login_required
def orders(request):
    qs=m.Order.objects.select_related("seller","dispatch")
    seller_month = None
    if hasattr(request, "agent"):
        qs = qs.filter(seller=request.agent)
        if request.GET.get("month"):
            try:
                seller_month = date.fromisoformat(request.GET["month"] + "-01")
                if seller_month.year < 1900 or seller_month.year > 9998:
                    raise ValueError
            except ValueError:
                raise Http404("Mes inválido.")
            qs = qs.filter(created_at__year=seller_month.year, created_at__month=seller_month.month)
    state=request.GET.get("state","")
    q=request.GET.get("q","")
    if state in dict(m.STATUS_CHOICES):
        qs=qs.filter(status=state)
    alert=request.GET.get("alert","")
    today=timezone.localdate()
    conditions={key: condition for key, _, condition in alert_filters(today)}
    if alert in conditions:
        qs=qs.filter(conditions[alert])
    if q:
        query=Q(customer_name__icontains=q)|Q(customer_identification__icontains=q)|Q(dispatch__tracking_number__icontains=q)
        if q.isdecimal() and len(q)<=18:
            query|=Q(number=int(q))
        qs=qs.filter(query)
    sort = request.GET.get("sort", "-fecha")
    if sort.removeprefix("-") not in dict(ORDER_HEADERS):
        sort = "-fecha"
    column = sort.removeprefix("-")
    key = order_sort_key(column)
    qs = qs.order_by(key.desc() if sort.startswith("-") else key.asc(), "-number")
    headers = [
        (label, "-" + field if sort == field else field,
         "ascending" if sort == field else "descending" if column == field else "")
        for field, label in ORDER_HEADERS
    ]
    page=Paginator(qs,25).get_page(request.GET.get("page"))
    for entry in page:
        entry.delivery_status=delivery_state(entry,today)
        entry.overdue_days=(today-entry.dispatch.planned_date).days if entry.delivery_status=="Despacho atrasado" else 0
    return render(request,"orders.html",{"order_headers":headers,"order_sort":sort,"seller_month":seller_month,"page":page,"states":m.STATUS_CHOICES,"state":state,"q":q,"alert":alert,"alerts":ALERTS})

@login_required
def order(request,pk=None):
    agent = getattr(request, "agent", None)
    obj = None
    if pk:
        scope = {"seller": agent} if agent else {}
        obj = get_object_or_404(m.Order, pk=pk, **scope)
    items = sorted(obj.items.all(), key=product_key) if obj else []
    summary = {"items": items, "units": sum(i.quantity for i in items),
               "packages": sum(i.packages for i in items)}
    if agent and obj:
        editing = request.GET.get("editar") == "1" and obj.status == "ORDER"
        if "export" in request.GET or (request.method != "GET" and not editing):
            raise PermissionDenied
        if not editing:
            return render(request, "seller_detail.html", {
                "order": obj, **summary})
    if obj and request.method == "GET" and request.GET.get("export") == "xlsx":
        return order_export(obj, items)
    editable=not obj or obj.status in ("ORDER","PRODUCTION")
    form=lines=None
    if editable and request.rights.get("customer_new") and (not obj or obj.status == "ORDER"):
        summary["new_customer"] = customer_form(request)
    if editable:
        form=f.translate(f.OrderForm(request.POST if request.method=="POST" else None,instance=obj))
        if agent:
            form.fields["customer"].queryset = m.Customer.objects.filter(active=True).order_by("name", "pk")
            form.fields["seller"].queryset = m.Seller.objects.filter(pk=agent.pk)
            form.initial["seller"] = agent.pk
            form.fields["seller"].disabled = True
        initial=[dict(product=i.product_id, quantity=i.quantity, unit_price=i.unit_price) for i in items]
        lines=f.Lines(request.POST if request.method=="POST" else None,initial=initial,prefix="lines")
        if agent:
            lines.form = f.SellerLineForm
        for line in lines:
            f.translate(line)
        if request.method=="POST" and form.is_valid() and lines.is_valid():
            try:
                result=s.save_order(form.cleaned_data,[r for r in lines.cleaned_data if r and not r.get("DELETE")],request.user,pk,form.cleaned_data.get("version"),form.cleaned_data.get("request_key"))
                messages.success(request,"Pedido guardado.")
                return redirect("order",pk=result.pk)
            except (ValidationError,IntegrityError,ValueError) as error:
                show_error(request,error)
    elif request.method=="POST":
        messages.error(request,"Información comercial bloqueada.")
    if obj and editable and request.method == "POST":
        # ModelForm validation can overwrite the instance with unsaved values.
        obj = get_object_or_404(m.Order, pk=pk, **scope)
    if agent and obj:
        return render(request, "order.html", {"order": obj, "form": form, "lines": lines,
                                               **summary, "states": m.STATUS_CHOICES})
    dispatch_form=invoice_form=delivery_form=None
    dispatch_obj=getattr(obj,"dispatch",None)
    if dispatch_obj and obj.status in ("DISPATCH","BILLING","INVOICED"):
        dispatch_form=f.translate(f.DispatchForm(instance=dispatch_obj,late=obj.status!="DISPATCH"))
    if dispatch_obj and obj.status in ("BILLING","INVOICED") and dispatch_obj.actual_date and not dispatch_obj.delivered_date:
        delivery_form=f.DeliveryForm(initial={"delivered_date":timezone.localdate()})
    if obj and obj.status=="BILLING" and request.rights.get("invoice"):
        invoice_form=f.translate(f.InvoiceForm(instance=m.InvoiceReference.objects.filter(order=obj).first()))
    can_close = (obj and obj.status == "BILLING" and request.rights.get("invoice_state")
                 and hasattr(obj, "invoice"))
    labels=dict(m.STATUS_CHOICES)
    return render(request,"order.html",{**summary,"back_label":labels.get(s.BACK.get(obj.status)) if obj else None,"order":obj,"form":form,"lines":lines,"dispatch_form":dispatch_form,"delivery_form":delivery_form,"delivery_status":delivery_state(obj) if obj else "","invoice_form":invoice_form,"next":s.NEXT.get(obj.status) if obj and (obj.status != "BILLING" or invoice_form or can_close) else None,"next_label":labels.get(s.NEXT.get(obj.status)) if obj else None,"back_state":s.BACK.get(obj.status) if obj and (obj.status != "INVOICED" or request.rights.get("invoice_state")) else None,"cancel":request.rights.get("cancel") and obj and obj.status in ("ORDER","PRODUCTION","DISPATCH","BILLING") and not getattr(getattr(obj,"dispatch",None),"delivered_date",None),"states":m.STATUS_CHOICES})

@login_required
@require_POST
def change_state(request,pk):
    order = get_object_or_404(m.Order,pk=pk)
    if (order.status == "BILLING" and request.POST.get("target") in ("DISPATCH", "CANCELLED")
            and not request.POST.get("stock_confirmed")):
        messages.error(request, "Confirma que toda la mercancía está en bodega antes de reintegrarla.")
        return redirect("order", pk=pk)
    try:
        s.transition(pk,request.POST.get("target"),request.user,int(request.POST.get("version","-1")),request.POST.get("reason",""))
        messages.success(request,"Estado actualizado.")
    except (ValidationError,IntegrityError,ValueError) as error:
        show_error(request,error)
    return redirect("order",pk=pk)

@login_required
@require_POST
def dispatch(request,pk):
    obj=get_object_or_404(m.Order,pk=pk)
    if obj.status not in ("DISPATCH","BILLING","INVOICED") or not getattr(obj,"dispatch",None):
        messages.error(request,"Transporte bloqueado o sin registro de despacho.")
        return redirect("order",pk=pk)
    form=f.DispatchForm(request.POST,instance=obj.dispatch,late=obj.status!="DISPATCH")
    if form.is_valid():
        try:
            s.save_dispatch(pk,form.cleaned_data,request.user,int(request.POST.get("version","-1")))
            messages.success(request,"Transporte guardado.")
        except (ValidationError,IntegrityError,ValueError) as error:
            show_error(request,error)
    else:
        messages.error(request,form.errors.as_text())
    return redirect("order",pk=pk)

@login_required
@require_POST
def delivery(request,pk):
    get_object_or_404(m.Order,pk=pk)
    form=f.DeliveryForm(request.POST)
    if form.is_valid():
        try:
            s.confirm_delivery(pk,form.cleaned_data["delivered_date"],request.user,int(request.POST.get("version","-1")))
            messages.success(request,"Entrega confirmada.")
        except (ValidationError,IntegrityError,ValueError) as error:
            show_error(request,error)
    else:
        messages.error(request,form.errors.as_text())
    return redirect("order",pk=pk)

@login_required
@require_POST
def invoice(request,pk):
    obj=get_object_or_404(m.Order,pk=pk)
    form=f.InvoiceForm(request.POST,instance=m.InvoiceReference.objects.filter(order=obj).first())
    if form.is_valid():
        try:
            s.save_invoice(pk,form.cleaned_data,request.user,int(request.POST.get("version","-1")))
            messages.success(request,"Factura registrada.")
        except (ValidationError,IntegrityError,ValueError) as error:
            show_error(request,error)
    else:
        messages.error(request,form.errors.as_text())
    return redirect("order",pk=pk)

def customer_form(request, data=None):
    agent = getattr(request, "agent", None)
    instance = m.Customer(active=True)
    if agent:
        instance.seller = agent
    form = f.translate(f.CustomerForm(data, instance=instance, prefix="new"))
    form.fields.pop("active")
    if agent:
        form.fields.pop("seller")
    form.fields["city"].queryset = m.City.objects.filter(active=True).order_by("name", "department")
    return form


@login_required
@require_POST
@transaction.atomic
def customer_new(request):
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ["erp.master.clientes"])
    form = customer_form(request, request.POST)
    if form.is_valid():
        try:
            with transaction.atomic():
                customer = form.save(commit=False)
                customer.created_by = request.user
                customer.full_clean()
                customer.save()
                s.audit(request.user, "master.create", customer, {"before": None, "after": s.snapshot(customer)})
        except (ValidationError, IntegrityError):
            form.add_error(None, "Revisa los datos. Es posible que el cliente ya exista.")
        else:
            return JsonResponse({"id": customer.pk, "label": str(customer)}, status=201)
    return JsonResponse({"errors": list(form.errors.values())}, status=400)


@login_required
def customer_choices(request):
    customers = m.Customer.objects.order_by("name", "pk").only("name", "identification", "active")
    response = JsonResponse({"customers": [[c.pk, str(c), c.active] for c in customers]})
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
def customer_defaults(request,pk):
    c=get_object_or_404(m.Customer,pk=pk,active=True)
    seller_id = request.agent.pk if hasattr(request, "agent") else c.seller_id
    return JsonResponse(dict(address=c.address,city=c.city_id,phone=c.phone,contact=c.contact,seller=seller_id,identification=c.identification,addresses=list(c.addresses.filter(active=True).values("id","address","city_id","phone","contact"))))
@login_required
def price(request):
    try:
        customer=int(request.GET.get("customer",""))
        product=int(request.GET.get("product",""))
    except ValueError:
        return JsonResponse({"error":"Selección inválida"},status=400)
    agent = getattr(request, "agent", None)
    c=get_object_or_404(m.Customer,pk=customer, **({"active": True} if agent else {}))
    p=get_object_or_404(m.Product,pk=product, **({"active": True} if agent else {}))
    order_id=request.GET.get("order")
    order_id=int(order_id) if order_id and order_id.isdecimal() and len(order_id)<=18 else None
    if agent and order_id:
        current = get_object_or_404(m.Order, pk=order_id, seller=agent)
        if current.customer_id != c.pk:
            order_id = None
    old=m.OrderItem.objects.filter(order_id=order_id,product=p).first() if order_id else None
    suggested = old.unit_price if agent and old else s.suggest_price(c,p,exclude_order=order_id,seller=agent)
    return JsonResponse(dict(price=str(suggested),vat_rate=str(old.vat_rate if old else p.vat_rate)))

@login_required
def production(request):
    form=f.translate(f.ProductionForm(request.POST if request.method=="POST" else None,initial={"date":timezone.localdate()}))
    if request.method=="POST" and form.is_valid():
        try:
            s.record_production(form.cleaned_data,request.user)
            messages.success(request,"Producción registrada e inventario actualizado.")
            return redirect("production")
        except (ValidationError,IntegrityError,ValueError) as error:
            show_error(request,error)
    return render(request,"form.html",{"title":"Registrar producción","form":form,"back":reverse("plan")})

@login_required
def adjust(request):
    form=f.translate(f.AdjustmentForm(request.POST if request.method=="POST" else None,initial={"request_key":uuid.uuid4()}))
    if request.method=="POST" and form.is_valid():
        try:
            s.adjust_stock(**form.cleaned_data,user=request.user)
            messages.success(request,"Movimiento registrado.")
            return redirect("inventory")
        except (ValidationError,IntegrityError,ValueError) as error:
            show_error(request,error)
    return render(request,"form.html",{"title":"Movimiento de inventario","form":form,"back":reverse("inventory")})

def _stock_page(request, inventory):
    title = "Inventario" if inventory else "Plan de producción"
    rows = s.stock_plan()
    if request.GET.get("export") == "xlsx":
        return stock_export(rows, title, "inventario" if inventory else "plan-produccion")
    return render(request, "stock.html", {"title": title, "rows": rows, "inventory": inventory})


@login_required
def plan(request):
    return _stock_page(request, inventory=False)


@login_required
def inventory(request):
    return _stock_page(request, inventory=True)


@login_required
def remittance(request,pk):
    obj=get_object_or_404(m.Order,pk=pk,status__in=["DISPATCH","BILLING","INVOICED"])
    items = sorted(obj.items.all(), key=product_key)
    return render(request, "remittance_cash.html" if obj.remittance_mode == "CASH" else "remittance_branded.html",
                  {"order": obj, "items": items, "total_packages": sum(i.packages for i in items)})

