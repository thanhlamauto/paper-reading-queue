"""Experiment results that members' own Claude read on their machines and upload (actor: Result Agent).

The agent never runs training. It reads a finished or running run's folder (logs, configs, figures),
writes a short summary, shows the member a preview, and only then uploads. Uploading the same run again
(same run_key) updates it, so a long run can be reported as it goes.
"""

from django.conf import settings
from django.db import models
from django.urls import reverse

from ideas.models import Idea
from teams.models import Team, WithTeam

RUN_STATUS = [("running", "Running"), ("finished", "Finished"), ("failed", "Failed"), ("unknown", "Unknown")]


class Experiment(models.Model):
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="experiments")
    objects = WithTeam()
    idea = models.ForeignKey(Idea, null=True, blank=True, on_delete=models.SET_NULL, related_name="experiments")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                    related_name="experiments")
    run_key = models.CharField(max_length=200, help_text="Stable id of the run on the member's machine")
    name = models.CharField(max_length=200)
    summary = models.TextField(blank=True, help_text="What was tried, the key numbers, what stands out")
    run_status = models.CharField(max_length=10, choices=RUN_STATUS, default="unknown")
    config = models.JSONField(default=dict, blank=True)
    # final or best value per metric, e.g. {"val/fvd": 212.4, "train/loss": 0.031}
    metrics = models.JSONField(default=dict, blank=True)
    # per metric, a list of [step, value], at most MAX_POINTS each
    curves = models.JSONField(default=dict, blank=True)
    source = models.CharField(max_length=300, blank=True, help_text="Machine and folder it was read from")
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    MAX_POINTS = 500

    class Meta:
        ordering = ["-updated_at"]
        constraints = [models.UniqueConstraint(fields=["team", "uploaded_by", "run_key"], name="one_experiment_per_run")]

    def __str__(self) -> str:
        return self.name

    def get_absolute_url(self) -> str:
        return reverse("experiments:detail", args=[self.team.slug, self.pk])


class ExperimentFile(models.Model):
    KINDS = [("figure", "Figure"), ("log", "Log"), ("other", "Other")]

    experiment = models.ForeignKey(Experiment, on_delete=models.CASCADE, related_name="files")
    file = models.FileField(upload_to="experiments/")
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=10, choices=KINDS, default="figure")
    caption = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["experiment", "name"], name="one_file_per_name")]
