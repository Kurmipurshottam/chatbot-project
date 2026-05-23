import secrets
from django.db import models
from django.contrib.auth.models import User


class UserProfile(models.Model):
    ROLE_CHOICES = [('user', 'User'), ('admin', 'Admin'), ('agent', 'Agent')]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='user')
    phone = models.CharField(max_length=20, blank=True)
    bio = models.TextField(blank=True)
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)

    def __str__(self):
        return f"{self.user.get_full_name()} ({self.role})"


class Intent(models.Model):
    name = models.CharField(max_length=100, unique=True)
    training_phrases = models.TextField(help_text="One phrase per line")
    linked_response = models.TextField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    def phrases_count(self):
        return len([p for p in self.training_phrases.splitlines() if p.strip()])



class Conversation(models.Model):
    STATUS_CHOICES = [
        ('open', 'Open'),
        ('resolved', 'Resolved'),
        ('escalated', 'Escalated'),
    ]
    CHANNEL_CHOICES = [
        ('web', 'Web'),
        ('mobile', 'Mobile'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='conversations')
    session_id = models.CharField(max_length=100, unique=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='open')
    channel = models.CharField(max_length=20, choices=CHANNEL_CHOICES, default='web')
    assigned_agent = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='assigned_conversations'
    )
    intents_detected = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"CONV-{self.pk} ({self.user.username})"


class Message(models.Model):
    SENDER_CHOICES = [
        ('user', 'User'),
        ('bot', 'Bot'),
        ('agent', 'Live Agent'),
    ]

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name='messages'
    )
    sender_type = models.CharField(max_length=10, choices=SENDER_CHOICES)
    text = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    # NLP metadata — populated for bot messages only
    detected_intent = models.CharField(max_length=100, blank=True)
    confidence = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ['timestamp']
        indexes = [
            models.Index(fields=['conversation', 'timestamp']),
        ]

    def __str__(self):
        return f"[{self.sender_type}] {self.text[:50]}"


class MessageFeedback(models.Model):
    """Thumbs-up / thumbs-down rating that users submit on bot replies."""
    RATING_CHOICES = [('up', 'Helpful'), ('down', 'Not Helpful')]

    message = models.OneToOneField(
        Message, on_delete=models.CASCADE, related_name='feedback'
    )
    rating = models.CharField(max_length=4, choices=RATING_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.rating} on MSG-{self.message_id}"


class BotSettings(models.Model):
    # Rasa is always the primary NLP engine; TF-IDF is the automatic fallback.
    rasa_url = models.URLField(
        default='http://localhost:5005',
        help_text='URL of the running Rasa server (e.g. http://localhost:5005).',
    )
    rasa_project_path = models.CharField(
        max_length=500,
        blank=True,
        help_text=(
            'Absolute path to the Rasa project folder where training files will be written. '
            'Defaults to <project_root>/rasa_project if left blank.'
        ),
    )
    rasa_executable = models.CharField(
        max_length=200,
        default='rasa',
        help_text='Path to the rasa executable (e.g. rasa or /home/user/.venv/bin/rasa).',
    )
    live_agent_enabled = models.BooleanField(default=True)
    multichannel_enabled = models.BooleanField(default=True)
    secure_storage = models.BooleanField(default=True)
    email_notifications = models.BooleanField(default=False)
    auto_training = models.BooleanField(
        default=False,
        help_text='Automatically add thumbs-up user messages as training phrases (TF-IDF only).',
    )
    notification_email = models.EmailField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Bot Settings'

    def __str__(self):
        return "Bot Settings"

    @classmethod
    def get_settings(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class APIToken(models.Model):
    """REST API token for mobile / third-party channel authentication."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='api_token')
    token = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"APIToken({self.user.username})"

    @classmethod
    def generate(cls, user):
        """Create or replace an active token for *user*. Returns the token object."""
        token_str = secrets.token_hex(32)
        obj, _ = cls.objects.update_or_create(
            user=user,
            defaults={'token': token_str, 'is_active': True},
        )
        return obj


class AccuracyTestResult(models.Model):
    """Stores results of each accuracy test run triggered from the admin panel."""

    run_at = models.DateTimeField(auto_now_add=True)
    total_queries = models.IntegerField()
    correct = models.IntegerField()
    accuracy = models.FloatField()
    details = models.JSONField(default=list)

    class Meta:
        ordering = ['-run_at']

    def __str__(self):
        return f"Test @ {self.run_at.strftime('%Y-%m-%d %H:%M')} — {self.accuracy:.1f}%"


class RequestLog(models.Model):
    """Records every chat request for monitoring and threshold alerting."""

    STATUS_SUCCESS         = 'success'
    STATUS_BELOW_THRESHOLD = 'below_threshold'
    STATUS_ERROR           = 'error'

    STATUS_CHOICES = [
        (STATUS_SUCCESS,         'Success'),
        (STATUS_BELOW_THRESHOLD, 'Below Threshold'),
        (STATUS_ERROR,           'Error'),
    ]
    CHANNEL_CHOICES = [
        ('web',    'Web'),
        ('mobile', 'Mobile'),
    ]

    timestamp        = models.DateTimeField(auto_now_add=True, db_index=True)
    user             = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='request_logs'
    )
    session_id       = models.CharField(max_length=100, blank=True)
    channel          = models.CharField(max_length=20, choices=CHANNEL_CHOICES, default='web')
    ip_address       = models.GenericIPAddressField(null=True, blank=True)
    user_message     = models.TextField()
    detected_intent  = models.CharField(max_length=100, blank=True)
    confidence       = models.FloatField(null=True, blank=True)
    bot_reply        = models.TextField(blank=True)
    response_time_ms = models.IntegerField(null=True, blank=True)
    status           = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_SUCCESS)
    error_message    = models.TextField(blank=True)

    class Meta:
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['timestamp']),
            models.Index(fields=['status', 'timestamp']),
            models.Index(fields=['user', 'timestamp']),
        ]

    def __str__(self):
        return f"[{self.status}] {self.timestamp.strftime('%Y-%m-%d %H:%M:%S')} — {self.user}"

    @property
    def confidence_pct(self):
        return round(self.confidence * 100, 1) if self.confidence is not None else None


class RasaTrainingLog(models.Model):
    """Records every Rasa model training attempt triggered from the admin panel."""

    trained_at = models.DateTimeField(auto_now_add=True)
    success = models.BooleanField()
    message = models.TextField()
    output = models.TextField(blank=True, help_text='stdout from rasa train')
    error = models.TextField(blank=True, help_text='stderr or error message')
    intent_count = models.IntegerField(default=0)
    phrase_count = models.IntegerField(default=0)
    nlu_preview = models.TextField(blank=True, help_text='First 3000 chars of generated NLU YAML')

    class Meta:
        ordering = ['-trained_at']

    def __str__(self):
        status = 'OK' if self.success else 'FAIL'
        return f"[{status}] Rasa training @ {self.trained_at.strftime('%Y-%m-%d %H:%M')}"
