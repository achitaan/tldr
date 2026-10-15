"""Editable proposals and learner state, separate from immutable lesson revisions."""
from django.db import models


class LiveDraft(models.Model):
    lesson = models.OneToOneField('Lesson', on_delete=models.CASCADE, related_name='live_draft')
    version = models.PositiveIntegerField(default=1)
    definition = models.JSONField()
    updated_at = models.DateTimeField(auto_now=True)


class PlaybackSession(models.Model):
    revision = models.OneToOneField('Revision', on_delete=models.CASCADE, related_name='playback_session')
    time_seconds = models.FloatField(default=0)
    practice_enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)


class PracticeAttempt(models.Model):
    revision = models.ForeignKey('Revision', on_delete=models.CASCADE, related_name='practice_attempts')
    practice_id = models.CharField(max_length=80)
    action = models.CharField(max_length=16)
    response = models.TextField(blank=True, max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)
