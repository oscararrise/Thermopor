"""Conciliación conservadora de la exportación SIIGO, sin persistir archivos."""
import hashlib
from collections import Counter
from decimal import Decimal, InvalidOperation
from io import BytesIO
from zipfile import ZipFile, BadZipFile
from django.core.exceptions import ValidationError
from openpyxl import load_workbook, Workbook
from openpyxl.utils.exceptions import InvalidFileException
from .models import InvoiceReference, FreightApplication

REQUIRED=("Identificación","Documento","Total cartera")
EXTRA=("Remisión Thermopor","Valor antes de IVA","Flete Thermopor candidato","Flete confirmado","Valor a cobrar","Revisión")
MAX_BYTES=6*1024*1024
MAX_ROWS=10000

def text(value):
    return "" if value is None else str(value).strip()

def amount(value):
    if isinstance(value,bool) or value is None:
        raise ValueError("Saldo ausente o inválido")
    if isinstance(value,str):
        value=value.strip().replace("$","").replace(" ","")
        if "," in value:
            value=value.replace(".","").replace(",",".")
    try:
        result=Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Saldo inválido") from exc
    if not result.is_finite() or abs(result)>Decimal("99999999999999.99"):
        raise ValueError("Saldo inválido")
    return result.quantize(Decimal("0.01"))

def parse(raw):
    if not raw or len(raw)>MAX_BYTES:
        raise ValidationError("Archivo vacío o superior a 6 MB.")
    try:
        with ZipFile(BytesIO(raw)) as archive:
            if len(archive.infolist())>1000 or sum(x.file_size for x in archive.infolist())>80*1024*1024:
                raise ValidationError("Excel descomprimido demasiado grande.")
        wb=load_workbook(BytesIO(raw),read_only=True,data_only=True,keep_links=False)
    except (BadZipFile,InvalidFileException,ValueError,KeyError, OSError) as exc:
        raise ValidationError("No se pudo abrir el archivo XLSX.") from exc
    try:
        if len(wb.worksheets)!=1:
            raise ValidationError("Cargue la exportación original SIIGO de una sola hoja.")
        sheet=wb.worksheets[0]
        if sheet.max_row>MAX_ROWS or sheet.max_column>100:
            raise ValidationError("El archivo supera los límites permitidos.")
        header=None
        rows=[]
        for index, values in enumerate(sheet.iter_rows(values_only=True),start=1):
            if header is None:
                possible=[text(v) for v in values]
                if all(x in possible for x in REQUIRED):
                    if len(set(x for x in possible if x))!=len([x for x in possible if x]):
                        raise ValidationError("Encabezados duplicados.")
                    header=possible
                elif index>=30:
                    raise ValidationError("No se encontraron encabezados SIIGO.")
                continue
            if any(v is not None for v in values):
                rows.append((index,list(values)))
        if header is None:
            raise ValidationError("No se encontraron encabezados SIIGO.")
        return header,rows
    finally:
        wb.close()

def preview(raw):
    header,rows=parse(raw)
    doc_index=header.index("Documento")
    id_index=header.index("Identificación")
    balance_index=header.index("Total cartera")
    counts=Counter(text(values[doc_index]) for _,values in rows if text(values[doc_index]))
    docs=list(counts)
    invoices={}
    # Exact document including prefix. Never match by customer name.
    for invoice in InvoiceReference.objects.filter(number__in=docs,order__status="INVOICED").select_related("order","order__dispatch"):
        invoices[invoice.number]=invoice.order
    applied=set(FreightApplication.objects.filter(order_id__in=[o.pk for o in invoices.values()]).values_list("order_id",flat=True))
    results=[]
    for row_number,values in rows:
        doc=text(values[doc_index])
        nit=text(values[id_index])
        row={"row":row_number,"document":doc,"identification":nit,"source":values,"balance":None,
             "order_id":None,"remittance":None,"subtotal":None,"candidate":Decimal(0),"eligible":False,"reason":""}
        try:
            row["balance"]=amount(values[balance_index])
        except ValueError:
            row["reason"]="Saldo inválido o fila resumen"
        else:
            order=invoices.get(doc)
            if not doc or not nit:
                row["reason"]="Falta documento o identificación"
            elif counts[doc]>1:
                row["reason"]="Documento duplicado en el archivo"
            elif row["balance"]<=0:
                row["reason"]="Saldo cero o saldo a favor"
            elif order is None:
                row["reason"]="Sin factura interna exacta"
            elif order.customer_identification!=nit:
                row["reason"]="Identificación diferente"
            elif not hasattr(order,"dispatch"):
                row["reason"]="Sin registro de despacho"
            else:
                row.update(order_id=order.pk,remittance=order.number,subtotal=order.subtotal,candidate=order.dispatch.freight_thermopor)
                if order.pk in applied:
                    row["reason"]="Flete ya incluido en una exportación anterior; revisar"
                elif row["candidate"]<=0:
                    row["reason"]="Sin flete registrado"
                elif row["candidate"]>row["balance"]:
                    row["reason"]="Flete mayor al saldo"
                else:
                    row["eligible"]=True
                    row["reason"]="Candidato: confirme que continúa pendiente"
        results.append(row)
    return header,results

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def write_safe(sheet,values):
    sheet.append(values)
    # Prevent formula injection when exporting arbitrary uploaded text.
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value,str):
            cell.data_type="s"

def export(header,rows,confirmed):
    wb=Workbook()
    ws=wb.active
    ws.title="Cartera complementada"
    write_safe(ws,header+list(EXTRA))
    for r in rows:
        discount=r["candidate"] if r["row"] in confirmed else Decimal(0)
        balance=r["balance"]
        write_safe(ws,r["source"]+[r["remittance"],r["subtotal"],r["candidate"],discount,
                   balance-discount if balance is not None else None,"Confirmado en exportación" if discount else r["reason"]])
    from .reports import format_sheet
    format_sheet(ws)
    for row in ws.iter_rows(min_row=2,min_col=len(header)+2,max_col=len(header)+5):
        for cell in row:
            if isinstance(cell.value,(int,float,Decimal)):
                cell.number_format='"$" #,##0.00'
    stream=BytesIO()
    wb.save(stream)
    return stream.getvalue()
