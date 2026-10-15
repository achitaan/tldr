"""Persistence for immutable, source-linked structured notes."""

from django.db import models


class ContentRevision(models.Model):
    source = models.ForeignKey(
        "study.Source", on_delete=models.CASCADE, related_name="content_revisions"
    )
    number = models.PositiveIntegerField()
    source_digest = models.CharField(max_length=64)
    source_provenance = models.JSONField(default=dict)
    document = models.JSONField()
    accepted = models.BooleanField(default=False)
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="children",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(
                fields=["source", "number"], name="unique_source_content_revision"
            )
        ]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValueError("Content revisions are immutable; create a new revision.")
        return super().save(*args, **kwargs)


class ContentSearchProjection(models.Model):
    """Searchable accepted text kept separate from exact source quotations."""

    revision = models.ForeignKey(
        ContentRevision, on_delete=models.CASCADE, related_name="search_projections"
    )
    source = models.ForeignKey(
        "study.Source", on_delete=models.CASCADE, related_name="content_search_projections"
    )
    page = models.ForeignKey(
        "study.Page", null=True, blank=True, on_delete=models.CASCADE
    )
    region = models.ForeignKey(
        "study.Region", null=True, blank=True, on_delete=models.SET_NULL
    )
    block_id = models.CharField(max_length=80)
    kind = models.CharField(max_length=16)
    text = models.TextField(max_length=100000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["source_id", "revision_id", "block_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["revision", "block_id"],
                name="unique_content_search_revision_block",
            )
        ]
        indexes = [
            models.Index(fields=["source", "page"], name="content_search_source_page"),
        ]
