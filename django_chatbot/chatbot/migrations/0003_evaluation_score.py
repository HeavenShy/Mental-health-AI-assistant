from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('chatbot', '0002_evaluation'),
    ]

    operations = [
        migrations.AddField(
            model_name='evaluation',
            name='score',
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
    ]
