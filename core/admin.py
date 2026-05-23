from django import forms
from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.utils.translation import gettext_lazy as _
from .models import UserProfile, Intent, Conversation, Message, BotSettings


class EmailAdminAuthenticationForm(AdminAuthenticationForm):
    """Admin login form that accepts an email address instead of a username."""

    username = forms.EmailField(
        label=_("Email address"),
        widget=forms.EmailInput(attrs={'autofocus': True}),
    )


admin.site.login_form = EmailAdminAuthenticationForm
admin.site.login_template = None  # use the default admin login template


# ─── UserProfile ──────────────────────────────────────────────────────────────

@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    """Admin view for user profiles with role management."""
    list_display = ('user', 'role', 'phone')
    list_filter = ('role',)
    search_fields = ('user__username', 'user__email', 'phone')


# ─── Intent ───────────────────────────────────────────────────────────────────

@admin.register(Intent)
class IntentAdmin(admin.ModelAdmin):
    """Admin view for chatbot intents and training phrases."""
    list_display = ('name', 'phrases_count', 'is_active', 'created_at', 'updated_at')
    list_filter = ('is_active',)
    search_fields = ('name', 'training_phrases')
    readonly_fields = ('created_at', 'updated_at')



# ─── Conversation ─────────────────────────────────────────────────────────────

class MessageInline(admin.TabularInline):
    """Inline messages displayed inside a conversation admin view."""
    model = Message
    extra = 0
    readonly_fields = ('sender_type', 'text', 'timestamp')
    can_delete = False


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    """Admin view for conversation history with inline messages."""
    list_display = ('__str__', 'user', 'status', 'intents_detected', 'created_at')
    list_filter = ('status',)
    search_fields = ('user__username', 'session_id', 'intents_detected')
    readonly_fields = ('session_id', 'created_at', 'updated_at')
    inlines = [MessageInline]


# ─── Message ──────────────────────────────────────────────────────────────────

@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    """Admin view for individual chat messages."""
    list_display = ('conversation', 'sender_type', 'text', 'timestamp')
    list_filter = ('sender_type',)
    search_fields = ('text',)
    readonly_fields = ('timestamp',)


# ─── BotSettings ──────────────────────────────────────────────────────────────

@admin.register(BotSettings)
class BotSettingsAdmin(admin.ModelAdmin):
    """Admin view for global bot configuration settings."""
    list_display = ('rasa_url', 'live_agent_enabled', 'multichannel_enabled', 'updated_at')
    readonly_fields = ('updated_at',)
