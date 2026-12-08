from django import forms

from .models import Idea


class IdeaForm(forms.ModelForm):
    papers = forms.CharField(
        required=False,
        label="Related papers",
        help_text="arXiv ids or links, separated by commas. You can add more later.",
    )

    class Meta:
        model = Idea
        fields = ["title", "hypothesis"]
        widgets = {"hypothesis": forms.Textarea(attrs={"rows": 5})}


class CommentForm(forms.Form):
    body = forms.CharField(widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Add to the discussion"}), max_length=5000)
    parent = forms.IntegerField(required=False, widget=forms.HiddenInput)
    page = forms.IntegerField(required=False, min_value=1, widget=forms.HiddenInput)
    quote = forms.CharField(required=False, max_length=2000, widget=forms.HiddenInput)
