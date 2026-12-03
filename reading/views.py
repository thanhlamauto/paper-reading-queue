from django.contrib.auth.decorators import login_required
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from .models import QueueItem

STATUSES = dict(QueueItem.STATUS)


@login_required
def queue_list(request):
    items = QueueItem.objects.filter(user=request.user).select_related("paper")
    status = request.GET.get("status", "")
    q = request.GET.get("q", "").strip()
    if status in STATUSES:
        items = items.filter(status=status)
    if q:
        items = items.filter(paper__title__icontains=q)
    counts = {s: QueueItem.objects.filter(user=request.user, status=s).count() for s in STATUSES}
    return render(
        request,
        "reading/list.html",
        {"items": items, "status": status, "q": q, "statuses": QueueItem.STATUS, "counts": counts},
    )


@login_required
@require_POST
def set_status(request, pk: int):
    item = get_object_or_404(QueueItem, pk=pk, user=request.user)
    status = request.POST.get("status", "")
    if status not in STATUSES:
        return HttpResponseBadRequest("Unknown status")
    item.status = status
    item.save(update_fields=["status", "updated_at"])
    return render(request, "reading/_status.html", {"item": item, "statuses": QueueItem.STATUS})
