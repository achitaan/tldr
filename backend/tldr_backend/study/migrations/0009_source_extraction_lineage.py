import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("study", "0008_revision_live_format")]

    operations = [
        migrations.CreateModel(
            name="SourceExtractionVersion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("lineage", models.UUIDField(db_index=True, default=uuid.uuid4)),
                ("number", models.PositiveIntegerField()),
                ("input_digest", models.CharField(max_length=64)),
                ("extractor_version", models.CharField(max_length=32)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("predecessor", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="successor_extraction_versions", to="study.source")),
                ("source", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="extraction_version", to="study.source")),
            ],
            options={"ordering": ["lineage", "number"]},
        ),
        migrations.AddConstraint(
            model_name="sourceextractionversion",
            constraint=models.UniqueConstraint(fields=("lineage", "number"), name="unique_source_extraction_version"),
        ),
        migrations.AddConstraint(
            model_name="sourceextractionversion",
            constraint=models.UniqueConstraint(fields=("lineage", "input_digest", "extractor_version"), name="unique_source_extraction_input"),
        ),
        migrations.CreateModel(
            name="PageExtractionProvenance",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("method", models.CharField(choices=[("embedded", "Embedded PDF text"), ("ocr", "OCR fallback"), ("source_text", "Uploaded source text"), ("web_text", "Parsed web text"), ("unknown", "Legacy or unknown")], max_length=16)),
                ("source_digest", models.CharField(max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("page", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="extraction_metadata", to="study.page")),
            ],
        ),
    ]
