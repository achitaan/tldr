"""Append-only source extraction lineage and per-page extraction provenance."""

import uuid

from django.db import models


class SourceExtractionVersion(models.Model):
    source = models.OneToOneField(
        "study.Source", on_delete=models.CASCADE, related_name="extraction_version"
    )
    lineage = models.UUIDField(default=uuid.uuid4, db_index=True)
    number = models.PositiveIntegerField()
    predecessor = models.ForeignKey(
        "study.Source",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="successor_extraction_versions",
    )
    input_digest = models.CharField(max_length=64)
    extractor_version = models.CharField(max_length=32)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["lineage", "number"]
        constraints = [
            models.UniqueConstraint(
                fields=["lineage", "number"], name="unique_source_extraction_version"
            ),
            models.UniqueConstraint(
                fields=["lineage", "input_digest", "extractor_version"],
                name="unique_source_extraction_input",
            ),
        ]


class PageExtractionProvenance(models.Model):
    METHODS = [
        ("embedded", "Embedded PDF text"),
        ("ocr", "OCR fallback"),
        ("source_text", "Uploaded source text"),
        ("web_text", "Parsed web text"),
        ("unknown", "Legacy or unknown"),
    ]

    page = models.OneToOneField(
        "study.Page", on_delete=models.CASCADE, related_name="extraction_metadata"
    )
    method = models.CharField(max_length=16, choices=METHODS)
    source_digest = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
