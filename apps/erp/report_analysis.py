"""Administrative report aggregates. All figures use actual recorded ERP data."""
from collections import Counter, defaultdict
from decimal import Decimal
from django.db.models import Count, Sum
from django.utils import timezone
from . import models as m
from .operations import alert_filters, service_times

ZERO = Decimal(0)

def ratio(numerator, denominator):
    return (Decimal(numerator) * 100 / Decimal(denominator)).quantize(Decimal("0.1")) if denominator else None

def average(values):
    return (Decimal(sum(values)) / len(values)).quantize(Decimal("0.1")) if values else None

def metric(label, value, unit="count", note="", tone=""):
    return {"label":label,"value":value,"unit":unit,"note":note,"tone":tone}

def section(title, sheet, headers, rows, note=""):
    return {"title":title,"sheet":sheet,"headers":headers,"rows":list(rows),"note":note}

def chart_spec(title, rows, **kwargs):
    return {"title":title,"rows":list(rows),**kwargs}

def commercial(filters):
    from .reports import filtered_orders
    orders=filtered_orders(m.Order.objects.filter(status="INVOICED",invoice__isnull=False),filters,"invoice__date")
    lines=m.OrderItem.objects.filter(order__in=orders)
    product=filters.get("product")
    if product:
        lines=lines.filter(product=product)
    # Use document totals for unfiltered invoices; filtered product uses only its line totals.
    source=lines if product else orders
    prefix="order__" if product else ""
    grouped=source.aggregate(net=Sum("subtotal"),tax=Sum("vat"),gross=Sum("total"))
    net=grouped["net"] or ZERO
    gross=grouped["gross"] or ZERO
    tax=grouped["tax"] or ZERO
    invoice_count=orders.count()
    client_count=orders.values("customer_id").distinct().count()
    def ranking(id_field,name_field):
        return list(source.values(prefix+id_field,prefix+name_field).annotate(
            net=Sum("subtotal"),orders=Count(prefix+"id" if not product else "order_id",distinct=True)
        ).order_by("-net",prefix+id_field).values_list(prefix+name_field,"net","orders"))
    customers=ranking("customer_id","customer__name")
    sellers=ranking("seller_id","seller__name")
    def share_rows(items):
        cumulative=ZERO
        result=[]
        for name,value,n in items:
            cumulative+=value
            result.append([name,n,value,ratio(value,net),ratio(cumulative,net)])
        return result
    product_rank=list(lines.values("product_id","product__name").annotate(
        net=Sum("subtotal"),units=Sum("quantity")
    ).order_by("-net","product_id").values_list("product__name","units","net"))
    product_total=sum((row[2] for row in product_rank),ZERO)
    product_rows=[]
    cumulative=ZERO
    for name,units,value in product_rank:
        cumulative+=value
        product_rows.append([name,units,value,ratio(value,product_total),ratio(cumulative,product_total)])
    periods=defaultdict(lambda:[set(),ZERO,ZERO,ZERO])
    for number,date,subtotal,vat,total in source.values_list(prefix+"id" if not product else "order_id",prefix+"invoice__date","subtotal","vat","total"):
        key=date.strftime("%Y-%m")
        row=periods[key]
        row[0].add(number);row[1]+=subtotal;row[2]+=vat;row[3]+=total
    monthly=[[month,len(values[0]),*values[1:]] for month,values in sorted(periods.items())]
    metrics=[
        metric("Venta neta facturada",net,"COP","Sin IVA; no equivale a recaudo."),
        metric("Total facturado",gross,"COP","Incluye IVA registrado."),
        metric("Facturas",invoice_count,"count","Documentos únicos en el periodo."),
        metric("Clientes facturados",client_count),
        metric("Ticket medio neto",(net/invoice_count).quantize(Decimal("0.01")) if invoice_count else None,"COP","Venta neta por factura."),
        metric("IVA facturado",tax,"COP"),
        metric("Participación cliente principal",ratio(customers[0][1],net) if customers else None,"%","Concentración comercial."),
    ]
    tables=[
        section("Evolución mensual","Ventas mensuales",["Mes","Facturas","Venta neta COP","IVA COP","Total COP"],monthly),
        section("Ventas y Pareto de clientes","Clientes",["Cliente","Facturas","Venta neta COP","Participación %","Acumulado %"],share_rows(customers),"Participación sobre la venta neta filtrada."),
        section("Ventas y Pareto de productos","Productos",["Producto","Unidades","Venta neta COP","Participación %","Acumulado %"],product_rows,"Participación sobre el total de líneas facturadas."),
        section("Desempeño de vendedores","Vendedores",["Vendedor","Facturas","Venta neta COP","Participación %","Acumulado %"],share_rows(sellers)),
    ]
    charts=[
        chart_spec("Venta neta por mes",[(r[0],r[2]) for r in monthly[-12:]],currency=True,kind="bar"),
        chart_spec("Principales clientes por venta neta",[(r[0],r[1]) for r in customers[:8]],currency=True,axis="y"),
    ]
    return {"metrics":metrics,"sections":tables,"charts":charts,"note":"El periodo corresponde a la fecha de factura. Los importes no representan recaudo, utilidad ni saldo de cartera."}

def inventory(rows):
    # Detail columns: product, physical, reserved, available, demand, shortage.
    physical=sum(r[1] for r in rows);reserved=sum(r[2] for r in rows)
    available=sum(r[3] for r in rows);demand=sum(r[4] for r in rows);pending=sum(r[5] for r in rows)
    priorities=sorted((r for r in rows if r[5]>0),key=lambda r:(-r[5],r[0]))
    no_demand=sorted((r for r in rows if r[3]>0 and r[4]==0),key=lambda r:(-r[3],r[0]))
    shortage_products=len(priorities)
    covered=sum(min(max(r[3],0),r[4]) for r in rows)
    metrics=[
        metric("Unidades físicas",physical,"count","Bodega Principal; saldo al consultar."),
        metric("Unidades disponibles",available,"count","Físico menos reservas."),
        metric("Unidades reservadas",reserved),
        metric("Demanda en producción",demand,"count","Pedidos en estado Para producción."),
        metric("Unidades por fabricar",pending,"count","Faltante por producto.", "warning" if pending else ""),
        metric("Productos con faltante",shortage_products,"count","Priorizar fabricación.","warning" if shortage_products else ""),
        metric("Demanda cubierta",ratio(covered,demand),"%","Disponible aplicable a cada artículo, no stock de otros productos."),
    ]
    headers=["Producto","Físico","Reservado","Disponible","Demanda","Pendiente"]
    tables=[
        section("Prioridades de fabricación","Prioridades",headers,priorities,"Ordenadas por unidades faltantes."),
        section("Disponible sin demanda de producción","Sin demanda actual",headers,no_demand,"No indica obsolescencia ni ausencia de otras ventas."),
    ]
    charts=[
        chart_spec("Inventario disponible y reservado",[("Disponible",max(0,available)),("Reservado",reserved)],kind="doughnut"),
        chart_spec("Productos con mayor faltante",[(r[0],r[5]) for r in priorities[:8]],axis="y"),
    ]
    # No cost accounting exists. Do not equate catalogue prices with inventory costs.
    return {"metrics":metrics,"sections":tables,"charts":charts,"note":"Fotografía actual del inventario de la bodega Principal. No se reconstruyen saldos históricos ni se calcula costo de inventario."}

def logistics(filters,detail):
    from .reports import filtered_orders
    orders=filtered_orders(m.Order.objects.all(),filters)
    today=timezone.localdate()
    active=orders.exclude(status="CANCELLED")
    state_totals=Counter(r[2] for r in detail)
    state_values=defaultdict(lambda:ZERO)
    for r in detail:
        state_values[r[2]]+=r[14]
    alerts={key:orders.filter(condition).count() for key,_,condition in alert_filters(today)}
    awaiting=active.filter(status__in=("ORDER","PRODUCTION","DISPATCH")).count()
    dispatched=active.filter(status__in=("BILLING","INVOICED"),dispatch__actual_date__isnull=False)
    punctual=0;scheduled=0;shipping_days=[];delivery_days=[]
    for created,planned,actual,delivered in dispatched.values_list("created_at","dispatch__planned_date","dispatch__actual_date","dispatch__delivered_date"):
        created=timezone.localdate(created)
        if actual < created or actual > today:
            continue
        shipping_days.append((actual-created).days)
        if planned:
            scheduled+=1
            punctual+=int(actual<=planned)
        if delivered and actual<=delivered<=today:
            delivery_days.append((delivered-created).days)
    by_customer,by_product=service_times(orders,filters.get("product"))
    exceptions=[]
    for r in detail:
        number,name,state,logistic,_,planned,actual,delivered,delay,tracking,*_=r
        if state=="Anulado":
            continue
        if delay or logistic in ("Sin fecha programada","Sin despacho registrado","En tránsito / sin confirmación") or (actual and not tracking):
            exceptions.append([number,name,logistic,planned,actual,delivered,delay,tracking])
    exceptions.sort(key=lambda r:(-r[6],r[0]))
    metrics=[
        metric("Pedidos recibidos",len(detail),"count","Según fecha de creación; incluye anulados."),
        metric("Pendientes de despacho",awaiting,"count","Pedidos, producción y para despachar."),
        metric("Despachos atrasados",alerts["overdue"],"count","Fecha programada vencida; aún no enviados.","warning" if alerts["overdue"] else ""),
        metric("Entregas confirmadas",alerts["delivered"]),
        metric("En tránsito / sin confirmar",alerts["in_transit"],"count","Ya despachados, sin confirmación de entrega."),
        metric("Despacho a tiempo",ratio(punctual,scheduled),"%",f"{punctual} de {scheduled} despachos con fecha prevista y efectiva válidas."),
        metric("Promedio pedido → despacho",average(shipping_days),"días",f"{len(shipping_days)} pedidos con fechas válidas."),
        metric("Promedio pedido → entrega",average(delivery_days),"días",f"{len(delivery_days)} entregas confirmadas con fechas válidas."),
        metric("Despachos sin fecha",alerts["unscheduled"],"count","No se clasifican como atrasados.", "warning" if alerts["unscheduled"] else ""),
        metric("Despachados sin guía",alerts["missing_tracking"],"count","Requieren completar transporte."),
        metric("Pedidos anulados",state_totals["Anulado"]),
    ]
    service_headers=["Nombre","Pedidos despachados","Promedio despacho (días)","Entregas confirmadas","Promedio entrega (días)"]
    state_rows=[[label,state_totals[label],state_values[label]] for _,label in m.STATUS_CHOICES]
    tables=[
        section("Pedidos por estado comercial","Estados",["Estado","Pedidos","Valor pedido COP"],state_rows,"El valor del pedido no representa facturación."),
        section("Excepciones y prioridades","Excepciones",["Pedido","Cliente","Estado logístico","Despacho previsto","Despacho efectivo","Entrega real","Días de atraso despacho","Guía"],exceptions),
        section("Tiempos de atención por cliente","Servicio por cliente",service_headers,by_customer,"Promedios desde la creación del pedido; días calendario."),
        section("Tiempos de atención por producto","Servicio por producto",service_headers,by_product,"Un pedido se cuenta una vez por producto."),
    ]
    charts=[
        chart_spec("Distribución por estado",[(r[0],r[1]) for r in state_rows if r[1]],kind="doughnut"),
        chart_spec("Principales días de atraso",[(f"Pedido #{r[0]}",r[6]) for r in exceptions if r[6]>0][:8],axis="y"),
    ]
    return {"metrics":metrics,"sections":tables,"charts":charts,"note":"El periodo corresponde a la creación del pedido. La puntualidad mide despacho, no entrega: no existe fecha prometida de entrega. Si se filtra producto, se incluyen pedidos que lo contienen y el valor sigue siendo el del pedido completo."}
