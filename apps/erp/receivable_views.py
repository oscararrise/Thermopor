from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core import signing
from django.db import transaction, IntegrityError
from django.http import HttpResponse
from django.shortcuts import render
from . import receivables as r
from .models import Order, ReceivableImportBatch, ReconciliationIssue, FreightApplication
from .services import audit

@login_required
def reconcile(request):
    context={}
    if request.method=="POST":
        upload=request.FILES.get("file")
        if not upload or upload.size>r.MAX_BYTES or not upload.name.lower().endswith(".xlsx"):
            return render(request,"receivables.html",{"error":"Cargue un archivo XLSX de máximo 6 MB."})
        raw=upload.read()
        try:
            if request.POST.get("action")=="export":
                token=signing.loads(request.POST.get("token",""),salt="receivables",max_age=1800)
                if token["digest"]!=r.digest(raw) or token["user"]!=request.user.pk:
                    raise ValidationError("El archivo no coincide con la previsualización.")
                chosen={int(v) for v in request.POST.getlist("confirm")}
                with transaction.atomic():
                    # Lock matched orders so repeated submissions cannot consume the same freight.
                    list(Order.objects.select_for_update().filter(pk__in=token["orders"]).order_by("pk"))
                    header,rows=r.preview(raw)
                    eligible={x["row"]:x for x in rows if x["eligible"]}
                    if not chosen.issubset(eligible) or not chosen.issubset(set(token["rows"])):
                        raise ValidationError("Las coincidencias cambiaron; vuelva a revisar.")
                    batch=ReceivableImportBatch.objects.create(digest=r.digest(raw),user=request.user)
                    for row in rows:
                        if row["row"] in chosen:
                            FreightApplication.objects.create(order_id=row["order_id"],batch=batch,amount=row["candidate"],user=request.user)
                        elif not row["eligible"]:
                            ReconciliationIssue.objects.create(batch=batch,row_number=row["row"],document=row["document"],reason=row["reason"])
                    audit(request.user,"receivables.export",batch,{"confirmed":len(chosen)})
                    output=r.export(header,rows,chosen)
                response=HttpResponse(output,content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                response["Content-Disposition"]='attachment; filename="cartera-complementada.xlsx"'
                return response
            header,rows=r.preview(raw)
            candidates=[x for x in rows if x["eligible"]]
            token=signing.dumps({"digest":r.digest(raw),"user":request.user.pk,"orders":[x["order_id"] for x in candidates],"rows":[x["row"] for x in candidates]},salt="receivables",compress=True)
            context={"rows":rows,"token":token,"candidate_count":len(candidates),"count":len(rows)}
        except (ValidationError, signing.BadSignature, IntegrityError, ValueError) as error:
            context={"error":"; ".join(error.messages) if isinstance(error,ValidationError) else "Archivo o confirmación inválida. Vuelva a previsualizar."}
    return render(request,"receivables.html",context)
