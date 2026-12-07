from django import forms

from .models import Team


class TeamForm(forms.ModelForm):
    topics = forms.CharField(
        required=False,
        label="Topics to follow",
        help_text="arXiv categories or keywords, separated by commas, e.g. cs.CV, diffusion, world models",
    )

    class Meta:
        model = Team
        fields = ["name", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["topics"] = ", ".join(self.instance.topics)

    def clean_topics(self):
        raw = self.cleaned_data.get("topics", "")
        return [t.strip() for t in raw.split(",") if t.strip()][:20]
