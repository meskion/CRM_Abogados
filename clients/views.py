from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render

from budgets.models import Budget
from correspondence.models import EmailRecord
from documents.models import Document
from matters.models import Matter

from .forms import ClientForm
from .models import Client


@login_required
def client_list(request):
    query = request.GET.get("q", "").strip()
    clients = Client.objects.annotate(matter_count=Count("matters", filter=Q(matters__deleted_at__isnull=True)))
    if query:
        clients = clients.filter(
            Q(full_name__icontains=query)
            | Q(email__icontains=query)
            | Q(phone__icontains=query)
        )
    template_name = (
        "clients/_client_results.html"
        if request.headers.get("HX-Request") == "true"
        else "clients/client_list.html"
    )
    return render(request, template_name, {"clients": clients, "query": query})


@login_required
def client_detail(request, pk):
    client = get_object_or_404(Client, pk=pk)
    context = {
        "client": client,
        "matters": Matter.objects.filter(client=client).order_by("-updated_at"),
        "documents": Document.objects.filter(client=client).order_by("-uploaded_at")[:8],
        "budgets": Budget.objects.filter(client=client),
        "emails": EmailRecord.objects.filter(client=client)[:10],
    }
    return render(request, "clients/client_detail.html", context)


@login_required
def client_create(request):
    form = ClientForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        client = form.save(commit=False)
        client.created_by = request.user
        client.updated_by = request.user
        client.save()
        messages.success(request, "La ficha del cliente se ha creado.")
        return redirect("clients:detail", pk=client.pk)
    return render(request, "clients/client_form.html", {"form": form, "is_edit": False})


@login_required
def client_update(request, pk):
    client = get_object_or_404(Client, pk=pk)
    form = ClientForm(request.POST or None, instance=client)
    if request.method == "POST" and form.is_valid():
        client = form.save(commit=False)
        client.updated_by = request.user
        client.save()
        messages.success(request, "Los datos del cliente se han actualizado.")
        return redirect("clients:detail", pk=client.pk)
    return render(
        request,
        "clients/client_form.html",
        {"form": form, "client": client, "is_edit": True},
    )
