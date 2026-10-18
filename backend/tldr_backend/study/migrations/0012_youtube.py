import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("study", "0011_shorts")]

    operations = [
        migrations.CreateModel(
            name="YouTubeConnection",
            fields=[
                ("key", models.CharField(default="youtube", editable=False, max_length=16, primary_key=True, serialize=False)),
                ("channel_id", models.CharField(max_length=128)),
                ("channel_title", models.CharField(max_length=240)),
                ("scopes", models.JSONField(default=list)),
                ("connected_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.CreateModel(
            name="YouTubeCredential",
            fields=[
                ("key", models.CharField(default="youtube", editable=False, max_length=16, primary_key=True, serialize=False)),
                ("protected_blob", models.BinaryField()),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.CreateModel(
            name="YouTubeOAuthState",
            fields=[
                ("state_digest", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("verifier_protected", models.BinaryField()),
                ("redirect_uri", models.URLField(max_length=2048)),
                ("expires_at", models.DateTimeField()),
                ("used_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name="YouTubePreview",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("channel_id", models.CharField(max_length=128)),
                ("channel_title", models.CharField(max_length=240)),
                ("media_sha256", models.CharField(max_length=64)),
                ("media_size", models.PositiveBigIntegerField()),
                ("title", models.CharField(max_length=100)),
                ("description", models.TextField(blank=True, max_length=5000)),
                ("privacy", models.CharField(default="private", max_length=16)),
                ("expires_at", models.DateTimeField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("course", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="youtube_previews", to="study.course")),
                ("short_revision", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="youtube_previews", to="study.shortrevision")),
            ],
        ),
        migrations.CreateModel(
            name="YouTubeUpload",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("channel_id", models.CharField(max_length=128)),
                ("media_sha256", models.CharField(max_length=64)),
                ("media_size", models.PositiveBigIntegerField()),
                ("title", models.CharField(max_length=100)),
                ("description", models.TextField(blank=True, max_length=5000)),
                ("privacy", models.CharField(default="private", max_length=16)),
                ("made_for_kids", models.BooleanField()),
                ("contains_synthetic_media", models.BooleanField()),
                ("metadata_hash", models.CharField(max_length=64)),
                ("idempotency_key", models.CharField(max_length=64, unique=True)),
                ("status", models.CharField(default="queued", max_length=32)),
                ("progress", models.PositiveIntegerField(default=0)),
                ("next_byte", models.PositiveBigIntegerField(default=0)),
                ("session_protected", models.BinaryField(blank=True, default=bytes)),
                ("video_id", models.CharField(blank=True, max_length=32)),
                ("error", models.TextField(blank=True, max_length=1000)),
                ("needs_reconciliation", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("course", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="youtube_uploads", to="study.course")),
                ("job", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="youtube_upload", to="study.job")),
                ("preview", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="uploads", to="study.youtubepreview")),
            ],
            options={
                "constraints": [models.UniqueConstraint(fields=("preview",), name="unique_youtube_preview_upload")]
            },
        ),
    ]
