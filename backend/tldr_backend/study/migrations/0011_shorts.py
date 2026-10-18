from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('study', '0010_evidence_snapshot_review')]

    operations = [
        migrations.CreateModel(
            name='BackgroundAsset',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=240)),
                ('creator', models.CharField(max_length=240)),
                ('source_url', models.URLField(max_length=2048)),
                ('license_name', models.CharField(max_length=160)),
                ('license_url', models.URLField(max_length=2048)),
                ('file', models.FileField(upload_to='short-backgrounds/%Y/%m/')),
                ('sha256', models.CharField(max_length=64)),
                ('width', models.PositiveIntegerField()),
                ('height', models.PositiveIntegerField()),
                ('duration_seconds', models.FloatField()),
                ('enabled', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('course', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='short_backgrounds', to='study.course')),
            ],
            options={'ordering': ['id']},
        ),
        migrations.CreateModel(
            name='ShortSeries',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=240)),
                ('source_revision_ids', models.JSONField(default=list)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('course', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='short_series', to='study.course')),
                ('parent_revision', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='derived_short_series', to='study.revision')),
            ],
            options={'ordering': ['id']},
        ),
        migrations.CreateModel(
            name='ShortDraft',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('order', models.PositiveIntegerField()),
                ('title', models.CharField(max_length=240)),
                ('concept', models.TextField(max_length=2000)),
                ('version', models.PositiveIntegerField(default=1)),
                ('definition', models.JSONField()),
                ('review_snapshot', models.JSONField(blank=True, default=None, null=True)),
                ('review_decision', models.CharField(blank=True, max_length=16)),
                ('review_note', models.TextField(blank=True, max_length=4000)),
                ('reviewed_version', models.PositiveIntegerField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('background', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='short_drafts', to='study.backgroundasset')),
                ('series', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='shorts', to='study.shortseries')),
            ],
            options={'ordering': ['order', 'id']},
        ),
        migrations.CreateModel(
            name='ShortRevision',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('number', models.PositiveIntegerField()),
                ('title', models.CharField(max_length=240)),
                ('definition', models.JSONField()),
                ('manifest', models.JSONField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('short', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='revisions', to='study.shortdraft')),
            ],
            options={'ordering': ['number']},
        ),
        migrations.CreateModel(
            name='ShortSession',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('time_seconds', models.FloatField(default=0)),
                ('watched_revision_ids', models.JSONField(default=list)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('series', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='session', to='study.shortseries')),
                ('short_revision', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='sessions', to='study.shortrevision')),
            ],
        ),
        migrations.AddConstraint(
            model_name='shortdraft',
            constraint=models.UniqueConstraint(fields=('series', 'order'), name='unique_short_series_order'),
        ),
        migrations.AddConstraint(
            model_name='shortrevision',
            constraint=models.UniqueConstraint(fields=('short', 'number'), name='unique_short_revision_number'),
        ),
    ]
