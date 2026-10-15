import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("study", "0005_revision_teaching_plan")]

    operations = [
        migrations.CreateModel(
            name="ContentRevision",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("number", models.PositiveIntegerField()),
                ("source_digest", models.CharField(max_length=64)),
                ("source_provenance", models.JSONField(default=dict)),
                ("document", models.JSONField()),
                ("accepted", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("parent", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="children", to="study.contentrevision")),
                ("source", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="content_revisions", to="study.source")),
            ],
            options={"ordering": ["-number"]},
        ),
        migrations.AddConstraint(
            model_name="contentrevision",
            constraint=models.UniqueConstraint(fields=("source", "number"), name="unique_source_content_revision"),
        ),
        migrations.CreateModel(
            name="ContentSearchProjection",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("block_id", models.CharField(max_length=80)),
                ("kind", models.CharField(max_length=16)),
                ("text", models.TextField(max_length=100000)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("page", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to="study.page")),
                ("region", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to="study.region")),
                ("revision", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="search_projections", to="study.contentrevision")),
                ("source", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="content_search_projections", to="study.source")),
            ],
            options={"ordering": ["source_id", "revision_id", "block_id"]},
        ),
        migrations.AddConstraint(
            model_name="contentsearchprojection",
            constraint=models.UniqueConstraint(fields=("revision", "block_id"), name="unique_content_search_revision_block"),
        ),
        migrations.AddIndex(
            model_name="contentsearchprojection",
            index=models.Index(fields=["source", "page"], name="content_search_source_page"),
        ),
        migrations.RunSQL(
            "CREATE VIRTUAL TABLE IF NOT EXISTS study_content_fts USING fts5(text, course UNINDEXED, source UNINDEXED, revision UNINDEXED, block UNINDEXED)",
            "DROP TABLE IF EXISTS study_content_fts",
        ),
        migrations.RunSQL(
            """CREATE TRIGGER IF NOT EXISTS study_content_fts_insert AFTER INSERT ON study_contentsearchprojection BEGIN
                INSERT INTO study_content_fts(rowid,text,course,source,revision,block)
                VALUES(new.id,new.text,(SELECT course_id FROM study_source WHERE id=new.source_id),new.source_id,new.revision_id,new.block_id);
            END""",
            "DROP TRIGGER IF EXISTS study_content_fts_insert",
        ),
        migrations.RunSQL(
            """CREATE TRIGGER IF NOT EXISTS study_content_fts_delete AFTER DELETE ON study_contentsearchprojection BEGIN
                DELETE FROM study_content_fts WHERE rowid=old.id;
            END""",
            "DROP TRIGGER IF EXISTS study_content_fts_delete",
        ),
    ]
