# Generated migration — Task 3 (Rasa NLP) + Task 6 (ML auto-retraining)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0002_accuracytestresult_apitoken_messagefeedback_and_more'),
    ]

    operations = [
        # ── Task 6: store NLP metadata on bot messages ─────────────────────────
        migrations.AddField(
            model_name='message',
            name='detected_intent',
            field=models.CharField(blank=True, default='', max_length=100),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='message',
            name='confidence',
            field=models.FloatField(blank=True, null=True),
        ),

        # ── Task 3: explicit NLP provider choice in BotSettings ────────────────
        migrations.AddField(
            model_name='botsettings',
            name='nlp_provider',
            field=models.CharField(
                choices=[
                    ('local', 'Local TF-IDF (built-in)'),
                    ('rasa',  'Rasa NLP Server'),
                ],
                default='local',
                help_text='Primary NLP engine. Falls back to TF-IDF when Rasa is unavailable.',
                max_length=10,
            ),
        ),
    ]
