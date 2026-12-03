from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.shortcuts import redirect, render

from .forms import InterestFormSet
from .models import ExpertiseProfile


def signup(request):
    form = UserCreationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        return redirect("accounts:profile")
    return render(request, "accounts/signup.html", {"form": form})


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
