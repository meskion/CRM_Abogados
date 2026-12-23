from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import render

from clients.models import Client
from documents.models import Document
from matters.models import Matter


@login_required
def dashboard(request):
    context = {
        "client_count": Client.objects.count(),
        "matter_count": Matter.objects.count(),
        "document_count": Document.objects.count(),
        "recent_matters": Matter.objects.select_related("client").order_by("-updated_at")[:5],
        "active_client_count": Client.objects.filter(status=Client.Status.ACTIVE).count(),
    }
    return render(request, "accounts/dashboard.html", context)


def health_check(request):
    return HttpResponse("ok", content_type="text/plain")
