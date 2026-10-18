from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('study', '0012_youtube')]

    operations = [
        migrations.AddField(model_name='lesson', name='study_scope',
                            field=models.JSONField(blank=True, default=dict)),
    ]
