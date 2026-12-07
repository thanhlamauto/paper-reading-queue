from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .forms import InterestFormSet
from .models import ExpertiseProfile


@login_required
def profile(request):
    profile, _ = ExpertiseProfile.objects.get_or_create(user=request.user)
    if request.method == "POST":
        formset = InterestFormSet(request.POST)
        if formset.is_valid():
            profile.interests = [
                {"field": f.cleaned_data["field"].strip(), "level": f.cleaned_data["level"]}
                for f in formset
                if f.cleaned_data.get("field", "").strip()
            ]
            profile.save()
            return redirect("accounts:profile")
    else:
        formset = InterestFormSet(initial=profile.interests)
    return render(request, "accounts/profile.html", {"formset": formset})
