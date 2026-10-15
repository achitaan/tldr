from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('study', '0006_content_revision')]
    operations = [
        migrations.CreateModel(name='LiveDraft', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('version', models.PositiveIntegerField(default=1)),
            ('definition', models.JSONField()),
            ('updated_at', models.DateTimeField(auto_now=True)),
            ('lesson', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='live_draft', to='study.lesson')),
        ]),
        migrations.CreateModel(name='PlaybackSession', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('time_seconds', models.FloatField(default=0)),
            ('practice_enabled', models.BooleanField(default=False)),
            ('updated_at', models.DateTimeField(auto_now=True)),
            ('revision', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='playback_session', to='study.revision')),
        ]),
        migrations.CreateModel(name='PracticeAttempt', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('practice_id', models.CharField(max_length=80)),
            ('action', models.CharField(max_length=16)),
            ('response', models.TextField(blank=True, max_length=4000)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('revision', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='practice_attempts', to='study.revision')),
        ]),
    ]
