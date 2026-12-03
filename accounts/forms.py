from django import forms
from django.forms import formset_factory

from .models import LEVELS


class InterestForm(forms.Form):
    field = forms.CharField(max_length=80, required=False, label="Field", widget=forms.TextInput(attrs={"placeholder": "e.g. computer vision"}))
    level = forms.ChoiceField(choices=LEVELS, initial="intermediate", label="Level")


InterestFormSet = formset_factory(InterestForm, extra=3)
