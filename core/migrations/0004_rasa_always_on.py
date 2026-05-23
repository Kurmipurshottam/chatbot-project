# Migration: Task 3 final — Rasa always-on
# Removes nlp_provider choice field (Rasa is now always the primary engine).
# Adds rasa_project_path and rasa_executable to BotSettings.
# Creates RasaTrainingLog model for training history.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0003_task3_rasa_task6_ml_retrain'),
    ]

    operations = [
        # ── Remove nlp_provider (Rasa is always used now) ─────────────────────
        migrations.RemoveField(
            model_name='botsettings',
            name='nlp_provider',
        ),

        # ── Add Rasa project configuration fields ─────────────────────────────
        migrations.AddField(
            model_name='botsettings',
            name='rasa_project_path',
            field=models.CharField(
                blank=True,
                max_length=500,
                help_text=(
                    'Absolute path to the Rasa project folder where training files '
                    'will be written. Defaults to <project_root>/rasa_project if blank.'
                ),
            ),
        ),
        migrations.AddField(
            model_name='botsettings',
            name='rasa_executable',
            field=models.CharField(
                default='rasa',
                max_length=200,
                help_text='Path to the rasa executable (e.g. rasa or /home/user/.venv/bin/rasa).',
            ),
        ),

        # ── RasaTrainingLog ───────────────────────────────────────────────────
        migrations.CreateModel(
            name='RasaTrainingLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('trained_at', models.DateTimeField(auto_now_add=True)),
                ('success', models.BooleanField()),
                ('message', models.TextField()),
                ('output', models.TextField(blank=True, help_text='stdout from rasa train')),
                ('error', models.TextField(blank=True, help_text='stderr or error message')),
                ('intent_count', models.IntegerField(default=0)),
                ('phrase_count', models.IntegerField(default=0)),
                ('nlu_preview', models.TextField(blank=True, help_text='First 3000 chars of generated NLU YAML')),
            ],
            options={'ordering': ['-trained_at']},
        ),
    ]
