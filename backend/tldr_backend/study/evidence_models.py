"""Immutable evidence decisions; provider advice never substitutes for a human review."""
from django.db import models


class ImmutableEvidence(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValueError('Evidence records are immutable; create a new record.')
        return super().save(*args, **kwargs)


class EvidenceSnapshot(ImmutableEvidence):
    lesson = models.ForeignKey('Lesson', on_delete=models.CASCADE, related_name='evidence_snapshots')
    draft_version = models.PositiveIntegerField()
    definition_hash = models.CharField(max_length=64)
    map_hash = models.CharField(max_length=64)
    evidence_map = models.JSONField()
    provenance = models.JSONField()
    findings = models.JSONField()
    prompt_metadata = models.JSONField(default=dict)


class EvidenceReview(ImmutableEvidence):
    snapshot = models.ForeignKey(EvidenceSnapshot, on_delete=models.CASCADE, related_name='reviews')
    reviewer_type = models.CharField(max_length=16)
    decision = models.CharField(max_length=16)
    resolutions = models.JSONField(default=list)
    note = models.TextField(max_length=4000)
    findings = models.JSONField(default=list)
    prompt_metadata = models.JSONField(default=dict)
