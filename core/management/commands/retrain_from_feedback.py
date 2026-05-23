"""
Management command: retrain_from_feedback
==========================================
Processes all positive (thumbs-up) feedback entries and adds the
corresponding user messages as new training phrases to their matched
intents, then reloads the in-process NLP model.

Usage
-----
    python manage.py retrain_from_feedback
    python manage.py retrain_from_feedback --dry-run

How it works
------------
For every MessageFeedback with rating='up':
  1. Find the bot Message it refers to (must have a detected_intent).
  2. Find the user Message immediately before it in the same conversation.
  3. Add that user message text as a new training phrase to the intent —
     if it isn't already present (case-insensitive duplicate check).
After processing, retrain Rasa from the admin panel to apply the new phrases.

--dry-run
    Prints what would be added without writing to the database.
"""

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Add positive-feedback user messages as intent training phrases.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Preview changes without writing to the database.',
        )

    def handle(self, *args, **options):
        from core.models import MessageFeedback, Message, Intent

        dry_run = options['dry_run']
        if dry_run:
            self.stdout.write(self.style.WARNING('--- DRY RUN — no changes will be saved ---\n'))

        positive_fb = (
            MessageFeedback.objects
            .filter(rating='up', message__sender_type='bot')
            .exclude(message__detected_intent='')
            .select_related('message', 'message__conversation')
        )

        total = positive_fb.count()
        self.stdout.write(f"Found {total} positive feedback entries to process.\n")

        trained = 0
        skipped = 0

        for fb in positive_fb:
            bot_msg = fb.message

            if not bot_msg.detected_intent:
                skipped += 1
                continue

            user_msg = Message.objects.filter(
                conversation=bot_msg.conversation,
                sender_type='user',
                timestamp__lt=bot_msg.timestamp,
            ).order_by('-timestamp').first()

            if not user_msg:
                self.stdout.write(
                    self.style.WARNING(
                        f'  SKIP  No preceding user message for MSG-{bot_msg.pk}'
                    )
                )
                skipped += 1
                continue

            intent_obj = Intent.objects.filter(name=bot_msg.detected_intent).first()
            if not intent_obj:
                self.stdout.write(
                    self.style.WARNING(
                        f"  SKIP  Intent '{bot_msg.detected_intent}' not found in DB"
                    )
                )
                skipped += 1
                continue

            existing = [p.strip().lower() for p in intent_obj.training_phrases.splitlines()]
            new_phrase = user_msg.text.strip()

            if not new_phrase or new_phrase.lower() in existing:
                skipped += 1
                continue

            if not dry_run:
                intent_obj.training_phrases = (
                    intent_obj.training_phrases.rstrip() + '\n' + new_phrase
                )
                intent_obj.save()

            trained += 1
            self.stdout.write(
                self.style.SUCCESS(
                    f"  {'[DRY] ' if dry_run else 'ADD   '}"
                    f"'{new_phrase[:60]}' → intent '{intent_obj.name}'"
                )
            )


        self.stdout.write(
            self.style.SUCCESS(
                f'\nResult: {trained} phrase(s) added, {skipped} skipped.'
            )
        )
