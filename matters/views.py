from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from agenda.models import Event, Task
from agenda.deadlines import refresh_deadlines
from budgets.models import Budget
from correspondence.models import EmailRecord
from documents.models import Document

from .forms import MatterForm
from .models import Matter
from .numbering import create_numbered_matter


@login_required
def matter_list(request):
    query = request.GET.get("q", "").strip()
    matters = Matter.objects.select_related("client")
    if query:
        matters = matters.filter(
            Q(reference__icontains=query)
            | Q(title__icontains=query)
            | Q(client__full_name__icontains=query)
        )
    return render(request, "matters/matter_list.html", {"matters": matters, "query": query})


@login_required
def matter_detail(request, pk):
    matter = get_object_or_404(Matter.objects.select_related("client"), pk=pk)
    refresh_deadlines(request.user, matter)
    documents = Document.objects.filter(matter=matter).order_by("-uploaded_at")
    tasks = Task.objects.filter(matter=matter, assignee=request.user)
    events = Event.objects.filter(matter=matter, assignee=request.user).select_related("calculated_deadline")
    return render(
        request,
        "matters/matter_detail.html",
        {"matter": matter, "documents": documents, "tasks": tasks, "events": events,
         "budgets": Budget.objects.filter(matter=matter),
         "emails": EmailRecord.objects.filter(matter=matter)[:10]},
    )


@login_required
def matter_create(request):
    initial = {}
    client_id = request.GET.get("client")
    if client_id:
        initial["client"] = client_id
    form = MatterForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        matter = form.save(commit=False)
        matter.created_by = request.user
        matter.updated_by = request.user
        try:
            create_numbered_matter(matter)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "El expediente se ha creado.")
            return redirect("matters:detail", pk=matter.pk)
    return render(request, "matters/matter_form.html", {"form": form})


@login_required
def matter_update(request, pk):
    if request.method == "POST":
        with transaction.atomic():
            matter = get_object_or_404(Matter.objects.select_for_update(), pk=pk)
            form = MatterForm(request.POST, instance=matter)
            if form.is_valid():
                matter = form.save(commit=False)
                matter.updated_by = request.user
                matter.save()
                messages.success(request, "El expediente se ha actualizado.")
                return redirect("matters:detail", pk=matter.pk)
    else:
        matter = get_object_or_404(Matter, pk=pk)
        form = MatterForm(instance=matter)
    return render(
        request,
        "matters/matter_form.html",
        {"form": form, "matter": matter, "is_edit": True},
    )
