from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import DocumentForm
from .file_access import open_document
from .models import Document


@login_required
def document_list(request):
    query = request.GET.get("q", "").strip()
    documents = Document.objects.select_related("client", "matter", "uploaded_by")
    if query:
        documents = documents.filter(
            Q(title__icontains=query)
            | Q(original_filename__icontains=query)
            | Q(client__full_name__icontains=query)
            | Q(matter__reference__icontains=query)
        )
    return render(
        request,
        "documents/document_list.html",
        {"documents": documents, "query": query},
    )


@login_required
def document_upload(request):
    initial = {}
    if client_id := request.GET.get("client"):
        initial["client"] = client_id
    if matter_id := request.GET.get("matter"):
        initial["matter"] = matter_id

    form = DocumentForm(request.POST or None, request.FILES or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        document = form.save(commit=False)
        document.original_filename = request.FILES["file"].name[:255]
        document.uploaded_by = request.user
        document.save()
        messages.success(request, "El documento se ha guardado en la ficha indicada.")
        return redirect("documents:list")
    return render(request, "documents/document_form.html", {"form": form})


@login_required
def document_download(request, pk):
    document = get_object_or_404(Document.objects.select_related("client", "matter"), pk=pk)
    try:
        file_handle = open_document(document)
    except FileNotFoundError:
        messages.error(
            request,
            "El archivo ya no está disponible en esta demo temporal. Puedes volver a subirlo.",
        )
        return redirect("documents:list")
    except OSError as exc:
        raise Http404("No se pudo abrir el documento.") from exc

    response = FileResponse(
        file_handle,
        as_attachment=True,
        filename=document.original_filename,
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@require_POST
def document_visibility(request, pk):
    document = get_object_or_404(Document, pk=pk)
    visibility = request.POST.get("visible_to_client")
    if visibility not in {"0", "1"}:
        raise Http404("Opción de visibilidad no válida.")
    if visibility == "1" and (not document.matter_id or document.matter.client_id != document.client_id):
        messages.error(request, "El documento debe estar vinculado a un expediente de su cliente.")
    else:
        document.visible_to_client = visibility == "1"
        document.save(update_fields=["visible_to_client"])
        messages.success(request, "Se ha actualizado la visibilidad del documento.")
    return redirect("documents:list")
