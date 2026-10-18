"""Persistent state for source-backed portrait study shorts."""
from django.db import models


class ShortSeries(models.Model):
    course = models.ForeignKey('Course', on_delete=models.CASCADE, related_name='short_series')
    title = models.CharField(max_length=240)
    parent_revision = models.ForeignKey(
        'Revision', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='derived_short_series',
    )
    source_revision_ids = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']


class BackgroundAsset(models.Model):
    """Locally registered footage. There is deliberately no write API."""
    course = models.ForeignKey('Course', on_delete=models.CASCADE, related_name='short_backgrounds')
    title = models.CharField(max_length=240)
    creator = models.CharField(max_length=240)
    source_url = models.URLField(max_length=2048)
    license_name = models.CharField(max_length=160)
    license_url = models.URLField(max_length=2048)
    file = models.FileField(upload_to='short-backgrounds/%Y/%m/')
    sha256 = models.CharField(max_length=64)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    duration_seconds = models.FloatField()
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']


class ShortDraft(models.Model):
    series = models.ForeignKey(ShortSeries, on_delete=models.CASCADE, related_name='shorts')
    order = models.PositiveIntegerField()
    title = models.CharField(max_length=240)
    concept = models.TextField(max_length=2000)
    version = models.PositiveIntegerField(default=1)
    definition = models.JSONField()
    background = models.ForeignKey(
        BackgroundAsset, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='short_drafts',
    )
    review_snapshot = models.JSONField(null=True, blank=True, default=None)
    review_decision = models.CharField(max_length=16, blank=True)
    review_note = models.TextField(max_length=4000, blank=True)
    reviewed_version = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'id']
        constraints = [
            models.UniqueConstraint(fields=['series', 'order'], name='unique_short_series_order'),
        ]


class ShortRevision(models.Model):
    short = models.ForeignKey(ShortDraft, on_delete=models.CASCADE, related_name='revisions')
    number = models.PositiveIntegerField()
    title = models.CharField(max_length=240)
    definition = models.JSONField()
    manifest = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['number']
        constraints = [
            models.UniqueConstraint(fields=['short', 'number'], name='unique_short_revision_number'),
        ]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValueError('Short revisions are immutable; create a new revision.')
        return super().save(*args, **kwargs)


class ShortSession(models.Model):
    series = models.OneToOneField(ShortSeries, on_delete=models.CASCADE, related_name='session')
    short_revision = models.ForeignKey(
        ShortRevision, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='sessions',
    )
    time_seconds = models.FloatField(default=0)
    watched_revision_ids = models.JSONField(default=list)
    updated_at = models.DateTimeField(auto_now=True)
