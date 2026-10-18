"""Persistent local state for explicit YouTube uploads.

Sensitive values are always Windows-DPAPI ciphertext.  The API serializers in
``youtube_views`` deliberately expose only the public upload fields.
"""
from django.db import models


class YouTubeCredential(models.Model):
    key = models.CharField(max_length=16, primary_key=True, default="youtube", editable=False)
    protected_blob = models.BinaryField()
    updated_at = models.DateTimeField(auto_now=True)


class YouTubeConnection(models.Model):
    key = models.CharField(max_length=16, primary_key=True, default="youtube", editable=False)
    channel_id = models.CharField(max_length=128)
    channel_title = models.CharField(max_length=240)
    scopes = models.JSONField(default=list)
    connected_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class YouTubeOAuthState(models.Model):
    state_digest = models.CharField(max_length=64, primary_key=True)
    verifier_protected = models.BinaryField()
    redirect_uri = models.URLField(max_length=2048)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class YouTubePreview(models.Model):
    short_revision = models.ForeignKey("ShortRevision", on_delete=models.PROTECT, related_name="youtube_previews")
    course = models.ForeignKey("Course", on_delete=models.CASCADE, related_name="youtube_previews")
    channel_id = models.CharField(max_length=128)
    channel_title = models.CharField(max_length=240)
    media_sha256 = models.CharField(max_length=64)
    media_size = models.PositiveBigIntegerField()
    title = models.CharField(max_length=100)
    description = models.TextField(max_length=5000, blank=True)
    privacy = models.CharField(max_length=16, default="private")
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValueError("YouTube previews are immutable; create a new preview.")
        return super().save(*args, **kwargs)


class YouTubeUpload(models.Model):
    preview = models.ForeignKey(YouTubePreview, on_delete=models.PROTECT, related_name="uploads")
    course = models.ForeignKey("Course", on_delete=models.CASCADE, related_name="youtube_uploads")
    job = models.OneToOneField("Job", null=True, blank=True, on_delete=models.SET_NULL, related_name="youtube_upload")
    channel_id = models.CharField(max_length=128)
    media_sha256 = models.CharField(max_length=64)
    media_size = models.PositiveBigIntegerField()
    title = models.CharField(max_length=100)
    description = models.TextField(max_length=5000, blank=True)
    privacy = models.CharField(max_length=16, default="private")
    made_for_kids = models.BooleanField()
    contains_synthetic_media = models.BooleanField()
    metadata_hash = models.CharField(max_length=64)
    idempotency_key = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=32, default="queued")
    progress = models.PositiveIntegerField(default=0)
    next_byte = models.PositiveBigIntegerField(default=0)
    session_protected = models.BinaryField(blank=True, default=bytes)
    video_id = models.CharField(max_length=32, blank=True)
    error = models.TextField(max_length=1000, blank=True)
    needs_reconciliation = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["preview"], name="unique_youtube_preview_upload"),
        ]
