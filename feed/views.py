from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from reading.models import QueueItem

from .models import FeedPost
from .ranking import rank_posts


@login_required
def today(request):
    fields = request.user.expertiseprofile.fields() if hasattr(request.user, "expertiseprofile") else set()
    posts = rank_posts(FeedPost.objects.select_related("source")[:100], fields)[:50]
    queued = set(QueueItem.objects.filter(user=request.user).values_list("paper__arxiv_id", flat=True))
    return render(request, "feed/today.html", {"posts": posts, "queued": queued, "fields": fields})
