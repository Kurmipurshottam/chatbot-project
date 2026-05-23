import uuid
import json
import base64
import hashlib
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.http import JsonResponse, HttpResponseRedirect
from django.views import View
from django.views.generic import TemplateView, ListView, DetailView, CreateView, UpdateView
from django.urls import reverse_lazy
from django.views.decorators.csrf import csrf_exempt
from django.contrib import messages
from django.conf import settings as django_settings
from django.core.cache import cache
from django.utils import timezone
from django.utils.decorators import method_decorator
from datetime import timedelta
from django.db.models import Count

from .models import (
    UserProfile, Intent, Conversation, Message,
    MessageFeedback, BotSettings, APIToken, AccuracyTestResult, RequestLog,
)
from .forms import (
    LoginForm, SignupForm, ProfileForm, ChangePasswordForm,
    IntentForm, BotSettingsForm
)
from .nlp import EntityExtractor
from .nlp.rasa_client import RasaClient, DEFAULT_CONFIDENCE_THRESHOLD

_extractor = EntityExtractor()


def _get_client_ip(request):
    x_forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded:
        return x_forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')

# ─── Encryption helpers ────────────────────────────────────────────────────────

_ENCRYPT_PREFIX = 'ENC:'


def _get_cipher_key():
    return base64.urlsafe_b64encode(
        hashlib.sha256(django_settings.SECRET_KEY.encode()).digest()
    )


def _encrypt_text(text):
    try:
        from cryptography.fernet import Fernet
        return _ENCRYPT_PREFIX + Fernet(_get_cipher_key()).encrypt(text.encode()).decode()
    except Exception:
        return text


def _decrypt_text(text):
    if not isinstance(text, str) or not text.startswith(_ENCRYPT_PREFIX):
        return text
    try:
        from cryptography.fernet import Fernet
        return Fernet(_get_cipher_key()).decrypt(text[len(_ENCRYPT_PREFIX):].encode()).decode()
    except Exception:
        return text


def _compute_avg_response():
    """Calculate average bot first-reply time across recent conversations."""
    total_secs = 0
    count = 0
    convs = Conversation.objects.prefetch_related('messages').order_by('-created_at')[:200]
    for conv in convs:
        msgs = list(conv.messages.order_by('timestamp'))
        first_user = next((m for m in msgs if m.sender_type == 'user'), None)
        first_bot  = next((m for m in msgs if m.sender_type == 'bot'
                           and first_user and m.timestamp > first_user.timestamp), None)
        if first_user and first_bot:
            diff = (first_bot.timestamp - first_user.timestamp).total_seconds()
            if 0 < diff < 300:
                total_secs += diff
                count += 1
    if count == 0:
        return 'N/A'
    avg = total_secs / count
    return f'{avg:.1f}s'


# ─── Helpers ───────────────────────────────────────────────────────────────────

def is_admin(user):
    try:
        return user.profile.role == 'admin'
    except UserProfile.DoesNotExist:
        return False


def is_agent(user):
    try:
        return user.profile.role == 'agent'
    except UserProfile.DoesNotExist:
        return False


def _token_required(view_func):
    """Decorator: authenticates requests via 'Authorization: Token <hex>' header."""
    def wrapper(request, *args, **kwargs):
        auth = request.META.get('HTTP_AUTHORIZATION', '')
        if not auth.startswith('Token '):
            return JsonResponse({'error': 'Authentication required. Use: Authorization: Token <your_token>'}, status=401)
        token_str = auth[6:].strip()
        try:
            api_token = APIToken.objects.select_related('user').get(token=token_str, is_active=True)
            api_token.last_used = timezone.now()
            api_token.save(update_fields=['last_used'])
            request.user = api_token.user
        except APIToken.DoesNotExist:
            return JsonResponse({'error': 'Invalid or inactive token'}, status=401)
        return view_func(request, *args, **kwargs)
    wrapper.__name__ = view_func.__name__
    return wrapper


class AdminRequiredMixin:
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('login')
        if not is_admin(request.user):
            return redirect('agent_dashboard' if is_agent(request.user) else 'user_dashboard')
        return super().dispatch(request, *args, **kwargs)


class AgentRequiredMixin:
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('login')
        if not is_agent(request.user):
            return redirect('admin_home' if is_admin(request.user) else 'user_dashboard')
        return super().dispatch(request, *args, **kwargs)


# ─── Auth Views ────────────────────────────────────────────────────────────────

def _role_redirect(user):
    if is_admin(user):
        return redirect('admin_home')
    if is_agent(user):
        return redirect('agent_dashboard')
    return redirect('user_dashboard')


class LoginView(View):
    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return _role_redirect(request.user)
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        return render(request, 'login.html', {'error': None})

    def post(self, request):
        email    = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')
        user     = authenticate(request, username=email, password=password)
        if user:
            login(request, user)
            return _role_redirect(user)
        return render(request, 'login.html', {'error': "Invalid email or password."})


class SignupView(CreateView):
    form_class    = SignupForm
    template_name = 'signup.html'
    success_url   = reverse_lazy('login')

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('user_dashboard')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.setdefault('errors', [])
        return ctx

    def form_valid(self, form):
        email = form.cleaned_data['email']
        user  = User.objects.create_user(
            username=email, email=email,
            password=form.cleaned_data['password'],
            first_name=form.cleaned_data['first_name'],
            last_name=form.cleaned_data['last_name'],
        )
        UserProfile.objects.create(user=user, role='user', phone=form.cleaned_data.get('phone', ''))
        self.object = user  # required by CreateView.get_success_url() in Django 6+
        messages.success(self.request, "Account created successfully! Please login.")
        return HttpResponseRedirect(self.get_success_url())

    def form_invalid(self, form):
        errors = [e for errs in form.errors.values() for e in errs]
        return self.render_to_response(self.get_context_data(form=form, errors=errors))


class LogoutView(View):
    def get(self, request):
        logout(request)
        return redirect('login')


@method_decorator(csrf_exempt, name='dispatch')
class PasswordResetRequestView(View):
    """Public API: POST {email} → validate against User table → send reset email."""

    def post(self, request):
        from django.core.mail import send_mail

        email = request.POST.get('email', '').strip().lower()
        if not email:
            return JsonResponse({'success': False, 'error': 'Email is required.'})

        try:
            user = User.objects.get(email__iexact=email)
        except User.DoesNotExist:
            return JsonResponse({'success': False, 'error': 'No account found with this email address.'})

        token = str(uuid.uuid4())
        cache.set(f'pwd_reset_{token}', user.pk, timeout=django_settings.PASSWORD_RESET_TIMEOUT)

        reset_url = request.build_absolute_uri(f'/password-reset/confirm/?token={token}')

        send_mail(
            subject='Reset Your SupportBot Password',
            message=(
                f'Hi {user.first_name or user.username},\n\n'
                f'Click the link below to reset your password (valid for 1 hour):\n\n'
                f'{reset_url}\n\n'
                f'If you did not request this, you can safely ignore this email.'
            ),
            from_email=django_settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=False,
        )
        return JsonResponse({'success': True})


class PasswordResetConfirmView(View):
    """GET: render reset form; POST {token, new_password, confirm_password} → update password."""

    def get(self, request):
        token = request.GET.get('token', '')
        user_pk = cache.get(f'pwd_reset_{token}')
        if not user_pk:
            return render(request, 'password_reset_confirm.html', {
                'error': 'This reset link is invalid or has expired. Please request a new one.',
                'token': '',
            })
        return render(request, 'password_reset_confirm.html', {'token': token, 'error': None})

    def post(self, request):
        token            = request.POST.get('token', '')
        new_password     = request.POST.get('new_password', '')
        confirm_password = request.POST.get('confirm_password', '')

        user_pk = cache.get(f'pwd_reset_{token}')
        if not user_pk:
            return render(request, 'password_reset_confirm.html', {
                'error': 'This reset link is invalid or has expired.',
                'token': '',
            })

        if len(new_password) < 8:
            return render(request, 'password_reset_confirm.html', {
                'error': 'Password must be at least 8 characters.',
                'token': token,
            })
        if new_password != confirm_password:
            return render(request, 'password_reset_confirm.html', {
                'error': 'Passwords do not match.',
                'token': token,
            })

        try:
            user = User.objects.get(pk=user_pk)
        except User.DoesNotExist:
            return render(request, 'password_reset_confirm.html', {
                'error': 'User not found.',
                'token': '',
            })

        user.set_password(new_password)
        user.save()
        cache.delete(f'pwd_reset_{token}')
        return render(request, 'password_reset_confirm.html', {'success': True, 'token': ''})


# ─── User Views ────────────────────────────────────────────────────────────────

RESUME_WINDOW_SECONDS = 300  # 5 minutes — must match AgentPollView.IDLE_LIMIT_SECONDS


def _is_resumable(conv):
    """A conversation can be resumed if it's still escalated and the customer's
    last heartbeat (or initial escalation) is within RESUME_WINDOW_SECONDS."""
    if conv.status != 'escalated':
        return False
    last_seen = cache.get(f'chat_seen:{conv.pk}')
    if last_seen:
        return (timezone.now().timestamp() - float(last_seen)) <= RESUME_WINDOW_SECONDS
    # No heartbeat recorded yet (just escalated, not polled).
    return (timezone.now() - conv.updated_at).total_seconds() <= RESUME_WINDOW_SECONDS


class UserDashboardView(LoginRequiredMixin, TemplateView):
    login_url     = 'login'
    template_name = 'user/dashboard.html'

    def get(self, request, *args, **kwargs):
        if is_admin(request.user):
            return redirect('admin_home')
        if is_agent(request.user):
            return redirect('agent_dashboard')
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['settings'] = BotSettings.get_settings()

        # Resume support: ?resume=<conv_id> rehydrates an escalated chat that
        # is still within the 5-minute window.
        resume_id = self.request.GET.get('resume')
        ctx['resume_session_id'] = ''
        ctx['resume_messages']   = '[]'
        ctx['resume_agent_mode'] = False
        ctx['resume_expired']    = False
        ctx['resume_agent_name'] = ''
        if resume_id:
            try:
                conv = Conversation.objects.get(pk=int(resume_id), user=self.request.user)
            except (Conversation.DoesNotExist, ValueError):
                conv = None
            if conv:
                if _is_resumable(conv):
                    msgs = [
                        {
                            'pk':     m.pk,
                            'sender': m.sender_type,
                            'text':   _decrypt_text(m.text),
                            'time':   m.timestamp.strftime('%H:%M'),
                        }
                        for m in conv.messages.all()
                    ]
                    ctx['resume_session_id'] = conv.session_id
                    ctx['resume_messages']   = json.dumps(msgs)
                    ctx['resume_agent_mode'] = True
                    if conv.assigned_agent:
                        ctx['resume_agent_name'] = (
                            conv.assigned_agent.get_full_name()
                            or conv.assigned_agent.username
                        )
                else:
                    ctx['resume_expired'] = True
        return ctx


class UserConversationsView(LoginRequiredMixin, ListView):
    login_url            = 'login'
    template_name        = 'user/conversations.html'
    context_object_name  = 'conversations'

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and is_admin(request.user):
            return redirect('admin_home')
        if request.user.is_authenticated and is_agent(request.user):
            return redirect('agent_dashboard')
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        qs            = Conversation.objects.filter(user=self.request.user)
        status_filter = self.request.GET.get('status', '')
        search        = self.request.GET.get('search', '')
        if status_filter:
            qs = qs.filter(status=status_filter)
        if search:
            qs = qs.filter(intents_detected__icontains=search)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['status_filter']  = self.request.GET.get('status', '')
        ctx['search']         = self.request.GET.get('search', '')
        ctx['resumable_pks']  = {
            c.pk for c in ctx['conversations'] if _is_resumable(c)
        }
        return ctx


class UserProfileView(LoginRequiredMixin, View):
    login_url = 'login'

    def get(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        return render(request, 'user/profile.html', {
            'profile': profile,
            'success': None,
            'errors':  [],
        })

    def post(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        success = None
        errors  = []
        action  = request.POST.get('action')

        if action == 'update_profile':
            request.user.first_name = request.POST.get('first_name', '')
            request.user.last_name  = request.POST.get('last_name', '')
            request.user.email      = request.POST.get('email', '')
            request.user.username   = request.POST.get('email', '')
            request.user.save()
            profile.phone = request.POST.get('phone', '')
            profile.bio   = request.POST.get('bio', '')
            if 'avatar' in request.FILES:
                profile.avatar = request.FILES['avatar']
            profile.save()
            success = "Profile updated successfully!"

        elif action == 'change_password':
            current  = request.POST.get('current_password', '')
            new_pass = request.POST.get('new_password', '')
            confirm  = request.POST.get('confirm_password', '')
            if not request.user.check_password(current):
                errors.append("Current password is incorrect.")
            elif new_pass != confirm:
                errors.append("New passwords do not match.")
            else:
                request.user.set_password(new_pass)
                request.user.save()
                update_session_auth_hash(request, request.user)
                success = "Password updated successfully!"

        elif action == 'delete_account':
            request.user.delete()
            return redirect('login')

        return render(request, 'user/profile.html', {
            'profile': profile,
            'success': success,
            'errors':  errors,
        })


# ─── Chat API ──────────────────────────────────────────────────────────────────

class SendMessageView(LoginRequiredMixin, View):
    login_url = 'login'

    # Friendly messages shown in-chat instead of technical errors
    _MSG_UNCLEAR = (
        "I'm not quite sure what you mean. Could you rephrase that? "
        "I can help with orders, refunds, billing, shipping, and technical support."
    )
    _MSG_AUTO_ESCALATE = (
        "I've had trouble understanding your last couple of messages. "
        "Let me connect you with a live support agent who can help you better."
    )
    _MSG_TECHNICAL = (
        "I seem to be having a little trouble right now. Please try again in a moment."
    )
    _LOW_CONF_TTL   = 1800   # cache TTL for streak counter (30 min)
    _STREAK_TRIGGER = 2      # consecutive misses before auto-escalate

    def post(self, request):
        import time as _time
        data         = json.loads(request.body)
        user_message = data.get('message', '').strip()
        session_id   = data.get('session_id', '')

        if not user_message:
            return JsonResponse({'error': 'Empty message'}, status=400)

        bot_settings = BotSettings.get_settings()
        encrypt      = bot_settings.secure_storage

        conversation, _ = Conversation.objects.get_or_create(
            session_id=session_id,
            defaults={'user': request.user, 'status': 'open', 'channel': 'web'}
        )
        Message.objects.create(
            conversation=conversation, sender_type='user',
            text=_encrypt_text(user_message) if encrypt else user_message,
        )

        if conversation.status == 'escalated':
            return JsonResponse({'agent_mode': True, 'session_id': session_id})

        streak_key = f'low_conf_streak:{session_id}'
        t_start    = _time.monotonic()

        try:
            bot_result = get_bot_response(user_message, session_id)
        except RuntimeError as exc:
            elapsed_ms = int((_time.monotonic() - t_start) * 1000)
            err_str    = str(exc)
            is_below   = 'below threshold' in err_str.lower()
            log_status = RequestLog.STATUS_BELOW_THRESHOLD if is_below else RequestLog.STATUS_ERROR

            RequestLog.objects.create(
                user=request.user, session_id=session_id, channel='web',
                ip_address=_get_client_ip(request), user_message=user_message,
                response_time_ms=elapsed_ms, status=log_status, error_message=err_str,
            )

            if is_below:
                streak = cache.get(streak_key, 0) + 1

                if streak >= self._STREAK_TRIGGER:
                    # Auto-escalate after N consecutive low-confidence responses
                    cache.delete(streak_key)
                    conversation.status = 'escalated'
                    conversation.save(update_fields=['status', 'updated_at'])

                    bot_msg = Message.objects.create(
                        conversation=conversation, sender_type='bot',
                        text=_encrypt_text(self._MSG_AUTO_ESCALATE) if encrypt
                             else self._MSG_AUTO_ESCALATE,
                    )
                    Message.objects.create(
                        conversation=conversation, sender_type='agent',
                        text=_encrypt_text('You have been connected to a live agent. Please wait...') if encrypt
                             else 'You have been connected to a live agent. Please wait...',
                    )
                    return JsonResponse({
                        'reply':      self._MSG_AUTO_ESCALATE,
                        'message_id': bot_msg.pk,
                        'agent_mode': True,
                        'session_id': session_id,
                    })

                # First miss — show friendly "I don't understand" in chat
                cache.set(streak_key, streak, self._LOW_CONF_TTL)
                bot_msg = Message.objects.create(
                    conversation=conversation, sender_type='bot',
                    text=_encrypt_text(self._MSG_UNCLEAR) if encrypt else self._MSG_UNCLEAR,
                )
                return JsonResponse({
                    'reply':      self._MSG_UNCLEAR,
                    'message_id': bot_msg.pk,
                    'session_id': session_id,
                })

            # Non-threshold runtime error — show friendly technical message
            bot_msg = Message.objects.create(
                conversation=conversation, sender_type='bot',
                text=_encrypt_text(self._MSG_TECHNICAL) if encrypt else self._MSG_TECHNICAL,
            )
            return JsonResponse({
                'reply':      self._MSG_TECHNICAL,
                'message_id': bot_msg.pk,
                'session_id': session_id,
            })

        except Exception as exc:
            elapsed_ms = int((_time.monotonic() - t_start) * 1000)
            RequestLog.objects.create(
                user=request.user, session_id=session_id, channel='web',
                ip_address=_get_client_ip(request), user_message=user_message,
                response_time_ms=elapsed_ms, status=RequestLog.STATUS_ERROR,
                error_message=str(exc),
            )
            bot_msg = Message.objects.create(
                conversation=conversation, sender_type='bot',
                text=_encrypt_text(self._MSG_TECHNICAL) if encrypt else self._MSG_TECHNICAL,
            )
            return JsonResponse({
                'reply':      self._MSG_TECHNICAL,
                'message_id': bot_msg.pk,
                'session_id': session_id,
            })

        # Successful response — reset the low-confidence streak
        cache.delete(streak_key)

        elapsed_ms = int((_time.monotonic() - t_start) * 1000)
        bot_msg = Message.objects.create(
            conversation=conversation,
            sender_type='bot',
            text=_encrypt_text(bot_result['reply']) if encrypt else bot_result['reply'],
            detected_intent=bot_result['intent'] or '',
            confidence=bot_result['confidence'],
        )
        RequestLog.objects.create(
            user=request.user, session_id=session_id, channel='web',
            ip_address=_get_client_ip(request), user_message=user_message,
            detected_intent=bot_result['intent'] or '',
            confidence=bot_result['confidence'],
            bot_reply=bot_result['reply'][:500],
            response_time_ms=elapsed_ms,
            status=RequestLog.STATUS_SUCCESS,
        )
        return JsonResponse({'reply': bot_result['reply'], 'session_id': session_id, 'message_id': bot_msg.pk})


def get_bot_response(message, sender_id):
    """
    Return a structured bot reply using Rasa NLU.

    Returns::

        {
          'reply':      str   – text to send to the user,
          'intent':     str   – matched intent name (for analytics),
          'confidence': float – NLP confidence score 0–1,
          'provider':   str   – 'rasa',
        }

    Raises RuntimeError if Rasa returns no usable result.
    Propagates requests exceptions (ConnectionError, Timeout, HTTPError)
    if the Rasa server is unreachable or returns a non-2xx status.
    Successful responses are cached by message text.
    """
    cache_key = f'bot_response_v2:{message.lower().strip()}'
    cached    = cache.get(cache_key)
    if cached and isinstance(cached, dict):
        return cached

    bot_settings = BotSettings.get_settings()
    rasa         = RasaClient(bot_settings.rasa_url)
    nlu          = rasa.parse_nlu(message)

    if nlu['confidence'] < DEFAULT_CONFIDENCE_THRESHOLD:
        raise RuntimeError(
            f"Rasa confidence {nlu['confidence']:.2f} is below threshold "
            f"{DEFAULT_CONFIDENCE_THRESHOLD}."
        )

    intent_obj = Intent.objects.filter(name=nlu['intent'], is_active=True).first()

    if intent_obj and intent_obj.linked_response:
        response_text = intent_obj.linked_response
        entities = _extractor.extract(message)
        if entities.get('order_id'):
            response_text = response_text.replace('{order_id}', entities['order_id'][0])
    else:
        rasa_resp = rasa.get_response(message, sender_id)
        if not rasa_resp:
            raise RuntimeError("Rasa returned no response for the detected intent.")
        response_text = rasa_resp['reply']

    result = {
        'reply':      response_text,
        'intent':     nlu['intent'],
        'confidence': nlu['confidence'],
        'provider':   'rasa',
    }
    cache.set(cache_key, result, django_settings.BOT_RESPONSE_CACHE_TTL)
    return result


class EscalateConversationView(LoginRequiredMixin, View):
    login_url = 'login'

    def post(self, request):
        data       = json.loads(request.body)
        session_id = data.get('session_id', '')
        conv_id    = None
        try:
            conv = Conversation.objects.get(session_id=session_id, user=request.user)
            conv.status = 'escalated'
            conv.save()
            conv_id = conv.pk
            Message.objects.create(
                conversation=conv, sender_type='agent',
                text='You have been connected to a live agent. Please wait...'
            )
        except Conversation.DoesNotExist:
            pass
        return JsonResponse({'status': 'escalated', 'conv_id': conv_id})


class ConversationMessagesView(LoginRequiredMixin, DetailView):
    """Returns conversation messages as JSON, scoped to the logged-in user."""
    login_url    = 'login'
    model        = Conversation
    pk_url_kwarg = 'conv_id'

    def get_queryset(self):
        return Conversation.objects.filter(user=self.request.user)

    def get(self, request, *args, **kwargs):
        conv = self.get_object()
        msgs = [
            {'sender': m.sender_type, 'text': _decrypt_text(m.text), 'time': m.timestamp.strftime('%H:%M')}
            for m in conv.messages.all()
        ]
        agent_name = ''
        if conv.assigned_agent:
            agent_name = conv.assigned_agent.get_full_name() or conv.assigned_agent.username
        return JsonResponse({
            'messages':   msgs,
            'conv_id':    f"CONV-{conv.pk}",
            'user_name':  conv.user.get_full_name() or conv.user.username,
            'agent_name': agent_name,
        })


# ─── Polling (user side) ───────────────────────────────────────────────────────

class PollMessagesView(LoginRequiredMixin, View):
    """Returns messages newer than `after` pk for the given session, scoped to the logged-in user."""
    login_url = 'login'

    def get(self, request):
        session_id = request.GET.get('session_id', '')
        after_pk   = int(request.GET.get('after', 0))
        try:
            conv = Conversation.objects.get(session_id=session_id, user=request.user)
        except Conversation.DoesNotExist:
            return JsonResponse({'messages': [], 'status': 'not_found'})

        # Heartbeat: record that the user is currently on the chat tab.
        cache.set(f'chat_seen:{conv.pk}', timezone.now().timestamp(), timeout=900)

        msgs = conv.messages.filter(pk__gt=after_pk).order_by('timestamp')
        agent_name = ''
        if conv.assigned_agent:
            agent_name = conv.assigned_agent.get_full_name() or conv.assigned_agent.username
        return JsonResponse({
            'messages': [
                {
                    'pk':     m.pk,
                    'sender': m.sender_type,
                    'text':   _decrypt_text(m.text),
                    'time':   m.timestamp.strftime('%H:%M'),
                }
                for m in msgs
            ],
            'status':     conv.status,
            'agent_name': agent_name,
        })


# ─── Feedback API ──────────────────────────────────────────────────────────────

class SubmitFeedbackView(LoginRequiredMixin, View):
    login_url = 'login'

    def post(self, request):
        data       = json.loads(request.body)
        message_id = data.get('message_id')
        rating     = data.get('rating')

        if rating not in ('up', 'down'):
            return JsonResponse({'error': 'rating must be "up" or "down"'}, status=400)

        try:
            msg = Message.objects.get(
                pk=message_id,
                conversation__user=request.user,
                sender_type='bot',
            )
        except Message.DoesNotExist:
            return JsonResponse({'error': 'Message not found'}, status=404)

        MessageFeedback.objects.update_or_create(message=msg, defaults={'rating': rating})

        bot_settings = BotSettings.get_settings()
        if rating == 'up' and bot_settings.auto_training and msg.detected_intent:
            _auto_train_from_message(msg)

        return JsonResponse({'success': True})


def _auto_train_from_message(bot_message):
    """
    Add the preceding user message as a new training phrase to the matched
    intent.  Called automatically when auto_training is enabled and a user
    gives a thumbs-up on a bot reply.
    """
    import logging as _logging
    _log = _logging.getLogger(__name__)
    try:
        user_msg = Message.objects.filter(
            conversation=bot_message.conversation,
            sender_type='user',
            timestamp__lt=bot_message.timestamp,
        ).order_by('-timestamp').first()

        if not user_msg:
            return

        intent_obj = Intent.objects.filter(name=bot_message.detected_intent).first()
        if not intent_obj:
            return

        existing   = [p.strip().lower() for p in intent_obj.training_phrases.splitlines()]
        new_phrase = user_msg.text.strip()

        if new_phrase and new_phrase.lower() not in existing:
            intent_obj.training_phrases = intent_obj.training_phrases.rstrip() + '\n' + new_phrase
            intent_obj.save()
            _log.info("Auto-trained intent '%s' with phrase: %s", intent_obj.name, new_phrase)
    except Exception as exc:
        import logging as _logging2
        _logging2.getLogger(__name__).error("_auto_train_from_message failed: %s", exc)


# ─── Mobile / Multi-channel REST API ──────────────────────────────────────────

@method_decorator(csrf_exempt, name='dispatch')
@method_decorator(_token_required, name='dispatch')
class MobileChatView(View):
    """
    Token-authenticated chat endpoint for mobile and third-party channels.

    Request headers:
        Authorization: Token <your_api_token>
        Content-Type: application/json

    Request body:
        {"message": "...", "session_id": "optional-session-id"}

    Response:
        {"reply": "...", "message_id": 42, "session_id": "...", "channel": "mobile"}
    """

    def post(self, request):
        import time as _time
        data         = json.loads(request.body)
        user_message = data.get('message', '').strip()
        session_id   = data.get('session_id') or f'mobile_{request.user.pk}_{uuid.uuid4().hex[:8]}'

        if not user_message:
            return JsonResponse({'error': 'Empty message'}, status=400)

        bot_settings = BotSettings.get_settings()
        encrypt      = bot_settings.secure_storage

        conversation, _ = Conversation.objects.get_or_create(
            session_id=session_id,
            defaults={'user': request.user, 'status': 'open', 'channel': 'mobile'}
        )
        Message.objects.create(
            conversation=conversation, sender_type='user',
            text=_encrypt_text(user_message) if encrypt else user_message,
        )

        t_start = _time.monotonic()
        try:
            bot_result = get_bot_response(user_message, session_id)
        except Exception as exc:
            elapsed_ms = int((_time.monotonic() - t_start) * 1000)
            err_str    = str(exc)
            status     = (
                RequestLog.STATUS_BELOW_THRESHOLD
                if 'below threshold' in err_str.lower()
                else RequestLog.STATUS_ERROR
            )
            RequestLog.objects.create(
                user=request.user, session_id=session_id, channel='mobile',
                ip_address=_get_client_ip(request), user_message=user_message,
                response_time_ms=elapsed_ms, status=status, error_message=err_str,
            )
            return JsonResponse({'error': str(exc)}, status=503)

        elapsed_ms = int((_time.monotonic() - t_start) * 1000)
        bot_msg = Message.objects.create(
            conversation=conversation,
            sender_type='bot',
            text=_encrypt_text(bot_result['reply']) if encrypt else bot_result['reply'],
            detected_intent=bot_result['intent'] or '',
            confidence=bot_result['confidence'],
        )
        RequestLog.objects.create(
            user=request.user, session_id=session_id, channel='mobile',
            ip_address=_get_client_ip(request), user_message=user_message,
            detected_intent=bot_result['intent'] or '',
            confidence=bot_result['confidence'],
            bot_reply=bot_result['reply'][:500],
            response_time_ms=elapsed_ms,
            status=RequestLog.STATUS_SUCCESS,
        )

        return JsonResponse({
            'reply':      bot_result['reply'],
            'message_id': bot_msg.pk,
            'session_id': session_id,
            'channel':    'mobile',
        })


@method_decorator(csrf_exempt, name='dispatch')
@method_decorator(_token_required, name='dispatch')
class MobileEscalateView(View):
    """Token-authenticated escalation endpoint for mobile channel."""

    def post(self, request):
        data       = json.loads(request.body)
        session_id = data.get('session_id', '')
        try:
            conv = Conversation.objects.get(session_id=session_id, user=request.user)
            conv.status = 'escalated'
            conv.save()
            Message.objects.create(
                conversation=conv, sender_type='agent',
                text='You have been connected to a live agent. Please wait...'
            )
        except Conversation.DoesNotExist:
            return JsonResponse({'error': 'Conversation not found'}, status=404)

        return JsonResponse({'status': 'escalated'})


# ─── Admin Views ───────────────────────────────────────────────────────────────

class AdminHomeView(AdminRequiredMixin, TemplateView):
    template_name = 'admin_panel/dashboard.html'

    def get_context_data(self, **kwargs):
        ctx          = super().get_context_data(**kwargs)
        total_conv   = Conversation.objects.count()
        resolved     = Conversation.objects.filter(status='resolved').count()
        escalated    = Conversation.objects.filter(status='escalated').count()
        active_today = Conversation.objects.filter(
            created_at__date=timezone.now().date()
        ).values('user').distinct().count()

        ctx.update({
            'total_conv':    total_conv,
            'resolved':      resolved,
            'escalated':     escalated,
            'active_today':  active_today,
            'total_intents': Intent.objects.count(),
            'recent_convs':  Conversation.objects.select_related('user').order_by('-created_at')[:10],
            'avg_response':  _compute_avg_response(),
        })
        return ctx


class AdminIntentsView(AdminRequiredMixin, View):
    def get(self, request):
        return render(request, 'admin_panel/intents.html', {
            'intents': Intent.objects.all().order_by('-created_at'),
            'form':    IntentForm(),
        })

    def post(self, request):
        if request.headers.get('X-Requested-With') != 'XMLHttpRequest':
            return self.get(request)

        action = request.POST.get('action')

        if action == 'save':
            intent_id = request.POST.get('intent_id')
            instance  = get_object_or_404(Intent, pk=intent_id) if intent_id else None
            form = IntentForm(request.POST, instance=instance)
            if form.is_valid():
                form.save()
                return JsonResponse({'success': True})
            return JsonResponse({'success': False, 'errors': form.errors})

        if action == 'delete':
            Intent.objects.filter(pk=request.POST.get('intent_id')).delete()
            return JsonResponse({'success': True})

        if action == 'get':
            intent = get_object_or_404(Intent, pk=request.POST.get('intent_id'))
            return JsonResponse({
                'id':               intent.pk,
                'name':             intent.name,
                'training_phrases': intent.training_phrases,
                'linked_response':  intent.linked_response,
                'is_active':        intent.is_active,
            })

        return self.get(request)



class AdminHistoryView(AdminRequiredMixin, ListView):
    template_name       = 'admin_panel/history.html'
    context_object_name = 'conversations'

    def get_queryset(self):
        qs             = Conversation.objects.select_related('user').order_by('-created_at')
        search         = self.request.GET.get('search', '')
        status_filter  = self.request.GET.get('status', '')
        channel_filter = self.request.GET.get('channel', '')
        date_from      = self.request.GET.get('date_from', '')
        date_to        = self.request.GET.get('date_to', '')

        if search:
            qs = qs.filter(user__username__icontains=search)
        if status_filter:
            qs = qs.filter(status=status_filter)
        if channel_filter:
            qs = qs.filter(channel=channel_filter)
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)
        return qs

    def get(self, request, *args, **kwargs):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            action = request.GET.get('action')
            if action == 'view':
                conv = get_object_or_404(Conversation, pk=request.GET.get('conv_id'))
                msgs = [
                    {'sender': m.sender_type, 'text': _decrypt_text(m.text), 'time': m.timestamp.strftime('%H:%M')}
                    for m in conv.messages.all()
                ]
                agent_name = ''
                if conv.assigned_agent:
                    agent_name = conv.assigned_agent.get_full_name() or conv.assigned_agent.username
                return JsonResponse({
                    'messages':   msgs,
                    'conv_id':    f"CONV-{conv.pk}",
                    'user_name':  conv.user.get_full_name() or conv.user.username,
                    'agent_name': agent_name,
                })
            if action == 'delete':
                Conversation.objects.filter(pk=request.GET.get('conv_id')).delete()
                return JsonResponse({'success': True})
            if action == 'resolve':
                conv = get_object_or_404(Conversation, pk=request.GET.get('conv_id'))
                conv.status = 'resolved'
                conv.save(update_fields=['status', 'updated_at'])
                return JsonResponse({'success': True})
            if action == 'reopen':
                conv = get_object_or_404(Conversation, pk=request.GET.get('conv_id'))
                conv.status = 'open'
                conv.save(update_fields=['status', 'updated_at'])
                return JsonResponse({'success': True})
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['search']         = self.request.GET.get('search', '')
        ctx['status_filter']  = self.request.GET.get('status', '')
        ctx['channel_filter'] = self.request.GET.get('channel', '')
        return ctx


class AdminAnalyticsView(AdminRequiredMixin, TemplateView):
    template_name = 'admin_panel/analytics.html'

    def get_context_data(self, **kwargs):
        ctx   = super().get_context_data(**kwargs)
        today = timezone.now().date()

        labels       = []
        daily_counts = []
        for i in range(6, -1, -1):
            day = today - timedelta(days=i)
            labels.append(day.strftime('%b %d'))
            daily_counts.append(Conversation.objects.filter(created_at__date=day).count())

        total      = Conversation.objects.count()
        escalated  = Conversation.objects.filter(status='escalated').count()
        resolved   = Conversation.objects.filter(status='resolved').count()
        open_count = Conversation.objects.filter(status='open').count()
        total_safe = total or 1

        total_feedback  = MessageFeedback.objects.count()
        helpful_count   = MessageFeedback.objects.filter(rating='up').count()
        unhelpful_count = total_feedback - helpful_count

        # Intent match rate — how often Rasa successfully detected an intent
        total_bot_msgs  = Message.objects.filter(sender_type='bot').count()
        matched_msgs    = Message.objects.filter(
            sender_type='bot'
        ).exclude(detected_intent='').count()
        intent_match_rate = round((matched_msgs / total_bot_msgs) * 100, 1) if total_bot_msgs else 0

        # Top 5 most triggered intents
        top_intents = (
            Message.objects
            .filter(sender_type='bot')
            .exclude(detected_intent='')
            .values('detected_intent')
            .annotate(count=Count('id'))
            .order_by('-count')[:5]
        )

        total_active_intents = Intent.objects.filter(is_active=True).count()

        ctx.update({
            'labels':               json.dumps(labels),
            'daily_counts':         json.dumps(daily_counts),
            'chart_counts':         json.dumps([resolved, escalated, open_count]),
            'resolution_rate':      round((resolved  / total_safe) * 100, 1),
            'escalation_rate':      round((escalated / total_safe) * 100, 1),
            'active_today':         Conversation.objects.filter(
                                        created_at__date=today
                                    ).values('user').distinct().count(),
            'total':                total,
            'resolved':             resolved,
            'escalated':            escalated,
            'open_count':           open_count,
            'total_feedback':       total_feedback,
            'helpful_count':        helpful_count,
            'unhelpful_count':      unhelpful_count,
            'helpful_pct':          round((helpful_count / total_feedback) * 100, 1) if total_feedback else 0,
            'intent_match_rate':    intent_match_rate,
            'matched_msgs':         matched_msgs,
            'total_bot_msgs':       total_bot_msgs,
            'top_intents':          list(top_intents),
            'total_active_intents': total_active_intents,
        })
        return ctx


class AdminSettingsView(AdminRequiredMixin, UpdateView):
    model         = BotSettings
    form_class    = BotSettingsForm
    template_name = 'admin_panel/settings.html'

    def get_object(self, queryset=None):
        return BotSettings.get_settings()

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['bot_settings']      = self.object
        ctx['users_with_tokens'] = self._users_with_tokens()
        ctx.setdefault('success', None)
        return ctx

    def _users_with_tokens(self):
        return User.objects.select_related('api_token').filter(
            profile__isnull=False
        ).order_by('date_joined')

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        action = request.POST.get('action')

        if action == 'reset':
            self.object.rasa_url             = 'http://localhost:5005'
            self.object.multichannel_enabled = True
            self.object.secure_storage       = True
            self.object.auto_training        = False
            self.object.save()
            form = self.get_form_class()(instance=self.object)
            return self.render_to_response(
                self.get_context_data(form=form, success="Settings reset to defaults!")
            )

        form = self.get_form()
        if form.is_valid():
            return self.form_valid(form)
        return self.form_invalid(form)

    def form_valid(self, form):
        self.object = form.save()
        return self.render_to_response(
            self.get_context_data(form=form, success="Settings saved successfully!")
        )


class GenerateApiTokenView(AdminRequiredMixin, View):
    def post(self, request):
        data    = json.loads(request.body)
        user_id = data.get('user_id')
        try:
            target_user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return JsonResponse({'error': 'User not found'}, status=404)

        api_token = APIToken.generate(target_user)
        return JsonResponse({'success': True, 'token': api_token.token, 'user': target_user.username})


class AdminUsersView(AdminRequiredMixin, ListView):
    template_name       = 'admin_panel/users.html'
    context_object_name = 'users'

    def get_queryset(self):
        return User.objects.select_related('profile').order_by('date_joined')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        qs = User.objects.select_related('profile').order_by('date_joined')
        ctx['users_list']  = qs.filter(profile__role='user')
        ctx['agents_list'] = qs.filter(profile__role='agent')
        ctx['admins_list'] = qs.filter(profile__role='admin')
        return ctx

    def post(self, request, *args, **kwargs):
        if request.headers.get('X-Requested-With') != 'XMLHttpRequest':
            return self.get(request, *args, **kwargs)

        action  = request.POST.get('action')
        user_id = request.POST.get('user_id')

        if action == 'set_role':
            new_role = request.POST.get('role')
            if new_role not in ('user', 'admin', 'agent'):
                return JsonResponse({'success': False, 'error': 'Invalid role'})
            try:
                target_user = User.objects.get(pk=user_id)
                if target_user == request.user:
                    return JsonResponse({'success': False, 'error': 'Cannot change your own role'})
                profile, _ = UserProfile.objects.get_or_create(user=target_user)
                profile.role = new_role
                profile.save()
                return JsonResponse({'success': True})
            except User.DoesNotExist:
                return JsonResponse({'success': False, 'error': 'User not found'})

        if action == 'delete':
            try:
                target_user = User.objects.get(pk=user_id)
                if target_user == request.user:
                    return JsonResponse({'success': False, 'error': 'Cannot delete yourself'})
                target_user.delete()
                return JsonResponse({'success': True})
            except User.DoesNotExist:
                return JsonResponse({'success': False, 'error': 'User not found'})

        if action == 'get_user':
            try:
                target_user = User.objects.select_related('profile').get(pk=user_id)
                profile = getattr(target_user, 'profile', None)
                return JsonResponse({
                    'success':    True,
                    'first_name': target_user.first_name,
                    'last_name':  target_user.last_name,
                    'email':      target_user.email,
                    'phone':      profile.phone if profile else '',
                    'bio':        profile.bio   if profile else '',
                })
            except User.DoesNotExist:
                return JsonResponse({'success': False, 'error': 'User not found'})

        if action == 'update_profile':
            try:
                target_user = User.objects.select_related('profile').get(pk=user_id)
                if target_user == request.user:
                    return JsonResponse({'success': False, 'error': 'Use your profile page to edit your own account'})

                first_name = request.POST.get('first_name', '').strip()
                last_name  = request.POST.get('last_name', '').strip()
                email      = request.POST.get('email', '').strip().lower()
                phone      = request.POST.get('phone', '').strip()
                bio        = request.POST.get('bio', '').strip()

                if not email:
                    return JsonResponse({'success': False, 'error': 'Email is required'})
                if User.objects.filter(email=email).exclude(pk=target_user.pk).exists():
                    return JsonResponse({'success': False, 'error': 'Email is already in use by another account'})

                target_user.first_name = first_name
                target_user.last_name  = last_name
                target_user.email      = email
                target_user.save()

                profile, _ = UserProfile.objects.get_or_create(user=target_user)
                profile.phone = phone
                profile.bio   = bio
                profile.save()

                return JsonResponse({
                    'success':   True,
                    'full_name': target_user.get_full_name() or target_user.username,
                    'email':     email,
                    'phone':     phone,
                })
            except User.DoesNotExist:
                return JsonResponse({'success': False, 'error': 'User not found'})

        if action == 'reset_password':
            try:
                target_user = User.objects.get(pk=user_id)
                if target_user == request.user:
                    return JsonResponse({'success': False, 'error': 'Use your profile page to change your own password'})

                new_password     = request.POST.get('new_password', '')
                confirm_password = request.POST.get('confirm_password', '')

                if len(new_password) < 8:
                    return JsonResponse({'success': False, 'error': 'Password must be at least 8 characters'})
                if new_password != confirm_password:
                    return JsonResponse({'success': False, 'error': 'Passwords do not match'})

                target_user.set_password(new_password)
                target_user.save()
                return JsonResponse({'success': True})
            except User.DoesNotExist:
                return JsonResponse({'success': False, 'error': 'User not found'})

        if action == 'create_member':
            from django.core.mail import send_mail

            role = request.POST.get('role', 'user')
            if role not in ('user', 'agent', 'admin'):
                return JsonResponse({'success': False, 'error': 'Invalid role'})

            first_name       = request.POST.get('first_name', '').strip()
            last_name        = request.POST.get('last_name', '').strip()
            email            = request.POST.get('email', '').strip().lower()
            phone            = request.POST.get('phone', '').strip()
            password         = request.POST.get('password', '').strip()
            confirm_password = request.POST.get('confirm_password', '').strip()

            if not email:
                return JsonResponse({'success': False, 'error': 'Email is required'})
            if not password or len(password) < 8:
                return JsonResponse({'success': False, 'error': 'Password must be at least 8 characters'})
            if password != confirm_password:
                return JsonResponse({'success': False, 'error': 'Passwords do not match'})
            if User.objects.filter(email__iexact=email).exists():
                return JsonResponse({'success': False, 'error': 'An account with this email already exists'})

            new_user = User.objects.create_user(
                username=email, email=email, password=password,
                first_name=first_name, last_name=last_name,
            )
            UserProfile.objects.create(user=new_user, role=role, phone=phone)

            member_name = new_user.get_full_name() or email
            admin_name  = request.user.get_full_name() or request.user.username
            role_label  = role.capitalize()
            login_url   = request.build_absolute_uri('/login/')

            send_mail(
                subject=f'Your {role_label} Account Has Been Created',
                message=(
                    f'Hello {member_name},\n\n'
                    f'A {role_label} account has been created for you on the SupportBot platform.\n\n'
                    f'Login Details:\n'
                    f'  Email: {email}\n'
                    f'  Password: {password}\n\n'
                    f'Login URL: {login_url}\n\n'
                    f'Please change your password after your first login.\n\n'
                    f'Regards,\n{admin_name}'
                ),
                from_email=django_settings.DEFAULT_FROM_EMAIL,
                recipient_list=[email],
                fail_silently=True,
            )

            if request.user.email:
                send_mail(
                    subject=f'New {role_label} Account Created: {member_name}',
                    message=(
                        f'Hello {admin_name},\n\n'
                        f'A new {role_label} account has been successfully created.\n\n'
                        f'Details:\n'
                        f'  Name: {member_name}\n'
                        f'  Email: {email}\n'
                        f'  Phone: {phone or "N/A"}\n'
                        f'  Role: {role_label}\n\n'
                        f'Created by: {admin_name}\n\n'
                        f'Regards,\nSupportBot'
                    ),
                    from_email=django_settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[request.user.email],
                    fail_silently=True,
                )

            return JsonResponse({
                'success':       True,
                'member_name':   member_name,
                'member_email':  email,
                'member_id':     new_user.pk,
                'role':          role,
            })

        return self.get(request, *args, **kwargs)


class CheckNlpStatusView(AdminRequiredMixin, View):
    """AJAX — returns live connectivity status for Rasa."""

    def get(self, request):
        bot_settings = BotSettings.get_settings()
        rasa = RasaClient(bot_settings.rasa_url)
        return JsonResponse({'rasa': rasa.check_connection()})


class AdminRasaView(AdminRequiredMixin, TemplateView):
    """Rasa NLP management page."""
    template_name = 'admin_panel/rasa.html'

    def get_context_data(self, **kwargs):
        from .models import RasaTrainingLog
        from .nlp.rasa_trainer import generate_nlu_yaml

        ctx          = super().get_context_data(**kwargs)
        bot_settings = BotSettings.get_settings()
        intents      = Intent.objects.filter(is_active=True).order_by('name')

        intent_data   = []
        total_phrases = 0
        for intent in intents:
            count = len([p for p in intent.training_phrases.splitlines() if p.strip()])
            total_phrases += count
            intent_data.append({'intent': intent, 'phrase_count': count})

        ctx.update({
            'bot_settings':   bot_settings,
            'intent_data':    intent_data,
            'total_phrases':  total_phrases,
            'nlu_preview':    generate_nlu_yaml(list(intents)),
            'training_logs':  RasaTrainingLog.objects.all()[:8],
            'accuracy_tests': AccuracyTestResult.objects.all()[:5],
            'last_accuracy':  AccuracyTestResult.objects.first(),
        })
        return ctx


class TrainRasaModelView(AdminRequiredMixin, View):
    """Trigger a full Rasa model training run."""

    def post(self, request):
        from .nlp.rasa_trainer import RasaTrainer
        from django.conf import settings as ds

        bot_settings = BotSettings.get_settings()
        project_path = (
            bot_settings.rasa_project_path.strip()
            or str(ds.BASE_DIR / 'rasa_project')
        )

        trainer = RasaTrainer(
            rasa_url=bot_settings.rasa_url,
            project_path=project_path,
            rasa_executable=bot_settings.rasa_executable or 'rasa',
        )
        return JsonResponse(trainer.train(Intent.objects.filter(is_active=True)))


class RunAccuracyTestView(AdminRequiredMixin, View):
    """Run accuracy test: send each intent's training phrases through Rasa and check correctness."""

    def post(self, request):
        bot_settings = BotSettings.get_settings()
        rasa         = RasaClient(bot_settings.rasa_url)
        intents      = Intent.objects.filter(is_active=True)

        total   = 0
        correct = 0
        details = []

        for intent in intents:
            phrases = [p.strip() for p in intent.training_phrases.splitlines() if p.strip()]
            for phrase in phrases[:5]:  # cap at 5 phrases per intent to avoid timeout
                total += 1
                try:
                    nlu        = rasa.parse_nlu(phrase)
                    detected   = nlu.get('intent', '')
                    confidence = nlu.get('confidence', 0)
                    is_correct = detected == intent.name
                    if is_correct:
                        correct += 1
                    details.append({
                        'phrase':      phrase,
                        'expected':    intent.name,
                        'detected':    detected,
                        'confidence':  round(confidence, 3),
                        'correct':     is_correct,
                    })
                except Exception as exc:
                    details.append({
                        'phrase':     phrase,
                        'expected':   intent.name,
                        'detected':   'ERROR',
                        'confidence': 0,
                        'correct':    False,
                        'error':      str(exc),
                    })

        accuracy = round((correct / total) * 100, 1) if total > 0 else 0.0
        result   = AccuracyTestResult.objects.create(
            total_queries=total,
            correct=correct,
            accuracy=accuracy,
            details=details,
        )

        return JsonResponse({
            'success':  True,
            'accuracy': accuracy,
            'total':    total,
            'correct':  correct,
            'run_at':   result.run_at.strftime('%Y-%m-%d %H:%M'),
        })


class TestIntentSuggestionView(AdminRequiredMixin, View):
    """Intent suggestion tester — sends a test message through Rasa."""

    def post(self, request):
        data    = json.loads(request.body)
        message = data.get('message', '').strip()

        if not message:
            return JsonResponse({'error': 'Empty message'}, status=400)

        bot_settings = BotSettings.get_settings()
        rasa         = RasaClient(bot_settings.rasa_url)

        try:
            rasa_nlu    = rasa.parse_nlu(message)
            rasa_result = {
                'intent':     rasa_nlu['intent'],
                'confidence': rasa_nlu['confidence'],
                'pct':        f"{rasa_nlu['confidence'] * 100:.1f}%",
                'available':  True,
            }
        except Exception as exc:
            return JsonResponse({'error': f'Rasa unavailable: {exc}'}, status=503)

        triggered_response = None
        if rasa_nlu['confidence'] >= DEFAULT_CONFIDENCE_THRESHOLD:
            intent_obj = Intent.objects.filter(name=rasa_nlu['intent'], is_active=True).first()
            if intent_obj:
                triggered_response = intent_obj.linked_response

        conf        = rasa_nlu['confidence']
        intent_name = rasa_nlu['intent']

        if conf >= 0.80:
            suggestion_level = 'success'
            suggestion = (
                f'Excellent! Rasa detected intent "{intent_name}" with high confidence ({conf*100:.1f}%). '
                'The model is well-trained for this input.'
            )
        elif conf >= 0.60:
            suggestion_level = 'info'
            suggestion = (
                f'Good detection — intent "{intent_name}" at {conf*100:.1f}% confidence. '
                'Add 5–10 more varied training phrases to push confidence above 80%.'
            )
        elif conf > 0:
            suggestion_level = 'warning'
            suggestion = (
                f'Low confidence ({conf*100:.1f}%) for intent "{intent_name}". '
                'Add at least 15 diverse training phrases, then retrain the Rasa model.'
            )
        else:
            suggestion_level = 'warning'
            suggestion = (
                'No intent detected by Rasa. Either create a new intent that matches this '
                'type of message, or add training phrases to an existing intent, then retrain.'
            )

        return JsonResponse({
            'message':            message,
            'rasa':               rasa_result,
            'triggered_response': triggered_response,
            'suggestion_level':   suggestion_level,
            'suggestion':         suggestion,
        })


class RetrainFromFeedbackView(AdminRequiredMixin, View):
    """Process all positive feedback and add phrases as training data."""

    def post(self, request):
        from django.db import transaction

        positive_fb = (
            MessageFeedback.objects
            .filter(rating='up', message__sender_type='bot')
            .exclude(message__detected_intent='')
            .select_related('message', 'message__conversation')
        )

        trained = 0
        skipped = 0

        with transaction.atomic():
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
                    skipped += 1
                    continue

                intent_obj = Intent.objects.filter(name=bot_msg.detected_intent).first()
                if not intent_obj:
                    skipped += 1
                    continue

                existing   = [p.strip().lower() for p in intent_obj.training_phrases.splitlines()]
                new_phrase = user_msg.text.strip()

                if new_phrase and new_phrase.lower() not in existing:
                    intent_obj.training_phrases = (
                        intent_obj.training_phrases.rstrip() + '\n' + new_phrase
                    )
                    intent_obj.save()
                    trained += 1
                else:
                    skipped += 1

        return JsonResponse({
            'success': True,
            'trained': trained,
            'skipped': skipped,
            'message': (
                f'Added {trained} new training phrase(s) from positive feedback. '
                f'Skipped {skipped} (already present or no matching intent).'
            ),
        })


class AdminRequestLogsView(AdminRequiredMixin, ListView):
    template_name       = 'admin_panel/request_logs.html'
    context_object_name = 'logs'
    paginate_by         = 50

    def get_queryset(self):
        qs = RequestLog.objects.select_related('user').order_by('-timestamp')

        status_filter  = self.request.GET.get('status', '')
        channel_filter = self.request.GET.get('channel', '')
        date_from      = self.request.GET.get('date_from', '')
        date_to        = self.request.GET.get('date_to', '')
        search         = self.request.GET.get('search', '').strip()

        if status_filter:
            qs = qs.filter(status=status_filter)
        if channel_filter:
            qs = qs.filter(channel=channel_filter)
        if date_from:
            qs = qs.filter(timestamp__date__gte=date_from)
        if date_to:
            qs = qs.filter(timestamp__date__lte=date_to)
        if search:
            qs = qs.filter(user_message__icontains=search)

        return qs

    def get_context_data(self, **kwargs):
        from django.db.models import Avg, Count
        ctx = super().get_context_data(**kwargs)

        total        = RequestLog.objects.count()
        today        = timezone.now().date()
        today_total  = RequestLog.objects.filter(timestamp__date=today).count()
        below_thresh = RequestLog.objects.filter(status=RequestLog.STATUS_BELOW_THRESHOLD).count()
        errors       = RequestLog.objects.filter(status=RequestLog.STATUS_ERROR).count()
        success      = RequestLog.objects.filter(status=RequestLog.STATUS_SUCCESS).count()

        avg_conf = (
            RequestLog.objects
            .filter(status=RequestLog.STATUS_SUCCESS, confidence__isnull=False)
            .aggregate(avg=Avg('confidence'))['avg']
        )
        avg_rt = (
            RequestLog.objects
            .filter(response_time_ms__isnull=False)
            .aggregate(avg=Avg('response_time_ms'))['avg']
        )

        ctx.update({
            'total':          total,
            'today_total':    today_total,
            'below_thresh':   below_thresh,
            'error_count':    errors,
            'success_count':  success,
            'avg_confidence': round(avg_conf * 100, 1) if avg_conf else None,
            'avg_response_ms': round(avg_rt) if avg_rt else None,
            'threshold_pct':  int(DEFAULT_CONFIDENCE_THRESHOLD * 100),
            'status_filter':  self.request.GET.get('status', ''),
            'channel_filter': self.request.GET.get('channel', ''),
            'date_from':      self.request.GET.get('date_from', ''),
            'date_to':        self.request.GET.get('date_to', ''),
            'search':         self.request.GET.get('search', ''),
        })
        return ctx


class AdminProfileView(AdminRequiredMixin, View):
    def get(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        return render(request, 'admin_panel/profile.html', {
            'profile': profile,
            'success': None,
            'errors':  [],
        })

    def post(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        success = None
        errors  = []
        action  = request.POST.get('action')

        if action == 'update_profile':
            request.user.first_name = request.POST.get('first_name', '')
            request.user.last_name  = request.POST.get('last_name', '')
            request.user.email      = request.POST.get('email', '')
            request.user.username   = request.POST.get('email', '')
            request.user.save()
            profile.phone = request.POST.get('phone', '')
            profile.bio   = request.POST.get('bio', '')
            if 'avatar' in request.FILES:
                profile.avatar = request.FILES['avatar']
            profile.save()
            success = "Profile updated successfully!"

        elif action == 'change_password':
            current  = request.POST.get('current_password', '')
            new_pass = request.POST.get('new_password', '')
            confirm  = request.POST.get('confirm_password', '')
            if not request.user.check_password(current):
                errors.append("Current password is incorrect.")
            elif new_pass != confirm:
                errors.append("New passwords do not match.")
            else:
                request.user.set_password(new_pass)
                request.user.save()
                update_session_auth_hash(request, request.user)
                success = "Password updated successfully!"

        elif action == 'delete_account':
            request.user.delete()
            return redirect('login')

        return render(request, 'admin_panel/profile.html', {
            'profile': profile,
            'success': success,
            'errors':  errors,
        })


# ─── Admin Live Chat ────────────────────────────────────────────────────────────

class AdminLiveChatListView(AdminRequiredMixin, ListView):
    template_name       = 'admin_panel/live_chat_list.html'
    context_object_name = 'conversations'

    def get_queryset(self):
        return Conversation.objects.filter(
            status='escalated'
        ).select_related('user').order_by('-updated_at')


class AdminLiveChatRoomView(AdminRequiredMixin, View):
    def get(self, request, conv_id):
        conv = get_object_or_404(Conversation, pk=conv_id)
        msgs = [
            {
                'pk':     m.pk,
                'sender': m.sender_type,
                'text':   _decrypt_text(m.text),
                'time':   m.timestamp.strftime('%H:%M'),
            }
            for m in conv.messages.all()
        ]
        return render(request, 'admin_panel/live_chat_room.html', {
            'conv':          conv,
            'messages_json': json.dumps(msgs),
        })


class AdminSendAgentMessageView(AdminRequiredMixin, View):
    def post(self, request, conv_id):
        conv = get_object_or_404(Conversation, pk=conv_id)
        data = json.loads(request.body)
        text = data.get('message', '').strip()
        if not text:
            return JsonResponse({'error': 'Empty message'}, status=400)

        bot_settings = BotSettings.get_settings()
        encrypt      = bot_settings.secure_storage
        msg = Message.objects.create(
            conversation=conv,
            sender_type='agent',
            text=_encrypt_text(text) if encrypt else text,
        )
        return JsonResponse({
            'pk':     msg.pk,
            'sender': 'agent',
            'text':   text,
            'time':   msg.timestamp.strftime('%H:%M'),
        })


class AdminPollMessagesView(AdminRequiredMixin, View):
    """Returns messages newer than `after` pk for an admin watching a conversation."""
    def get(self, request, conv_id):
        conv     = get_object_or_404(Conversation, pk=conv_id)
        after_pk = int(request.GET.get('after', 0))
        msgs     = conv.messages.filter(pk__gt=after_pk).order_by('timestamp')
        return JsonResponse({
            'messages': [
                {
                    'pk':     m.pk,
                    'sender': m.sender_type,
                    'text':   _decrypt_text(m.text),
                    'time':   m.timestamp.strftime('%H:%M'),
                }
                for m in msgs
            ],
            'status': conv.status,
        })


# ─── Agent Views ────────────────────────────────────────────────────────────────

class AgentDashboardView(AgentRequiredMixin, TemplateView):
    template_name = 'agent/dashboard.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['pending_convs'] = Conversation.objects.filter(
            status='escalated', assigned_agent=None
        ).select_related('user').order_by('-updated_at')
        ctx['my_convs'] = Conversation.objects.filter(
            status='escalated', assigned_agent=self.request.user
        ).select_related('user').order_by('-updated_at')
        ctx['past_convs'] = Conversation.objects.filter(
            status='resolved', assigned_agent=self.request.user
        ).select_related('user').order_by('-updated_at')[:50]
        ctx['max_pending_pk'] = (
            Conversation.objects.filter(status='escalated', assigned_agent=None)
            .order_by('pk').values_list('pk', flat=True).last() or 0
        )
        return ctx


class AgentAcceptConversationView(AgentRequiredMixin, View):
    def post(self, request, conv_id):
        from django.db import transaction
        with transaction.atomic():
            try:
                conv = Conversation.objects.select_for_update().get(
                    pk=conv_id, status='escalated', assigned_agent=None
                )
            except Conversation.DoesNotExist:
                return JsonResponse({'success': False, 'error': 'Already claimed or not found'}, status=409)
            conv.assigned_agent = request.user
            conv.save(update_fields=['assigned_agent', 'updated_at'])

        bot_settings = BotSettings.get_settings()
        encrypt      = bot_settings.secure_storage
        agent_name   = request.user.get_full_name() or request.user.username
        Message.objects.create(
            conversation=conv, sender_type='agent',
            text=_encrypt_text(f'{agent_name} has joined the chat.') if encrypt
                 else f'{agent_name} has joined the chat.',
        )
        return JsonResponse({'success': True, 'conv_id': conv.pk})


class AgentChatRoomView(AgentRequiredMixin, View):
    def get(self, request, conv_id):
        conv = get_object_or_404(
            Conversation, pk=conv_id, assigned_agent=request.user
        )
        msgs = [
            {
                'pk':     m.pk,
                'sender': m.sender_type,
                'text':   _decrypt_text(m.text),
                'time':   m.timestamp.strftime('%H:%M'),
            }
            for m in conv.messages.all()
        ]
        return render(request, 'agent/chat_room.html', {
            'conv':          conv,
            'messages_json': json.dumps(msgs),
        })


class AgentSendMessageView(AgentRequiredMixin, View):
    def post(self, request, conv_id):
        conv = get_object_or_404(Conversation, pk=conv_id, assigned_agent=request.user)
        if conv.status != 'escalated':
            return JsonResponse({'error': 'Chat has ended (read-only).'}, status=409)
        data = json.loads(request.body)
        text = data.get('message', '').strip()
        if not text:
            return JsonResponse({'error': 'Empty message'}, status=400)

        bot_settings = BotSettings.get_settings()
        encrypt      = bot_settings.secure_storage
        msg = Message.objects.create(
            conversation=conv, sender_type='agent',
            text=_encrypt_text(text) if encrypt else text,
        )
        return JsonResponse({
            'pk':     msg.pk,
            'sender': 'agent',
            'text':   text,
            'time':   msg.timestamp.strftime('%H:%M'),
        })


class AgentPollView(AgentRequiredMixin, View):
    """Returns messages newer than `after` pk in the agent's assigned conversation."""
    IDLE_LIMIT_SECONDS = 300  # 5 minutes — auto-close if the user is away this long

    def get(self, request, conv_id):
        conv     = get_object_or_404(Conversation, pk=conv_id, assigned_agent=request.user)
        after_pk = int(request.GET.get('after', 0))

        # Auto-close if the user has been gone for longer than IDLE_LIMIT_SECONDS.
        if conv.status == 'escalated':
            last_seen = cache.get(f'chat_seen:{conv.pk}')
            now_ts    = timezone.now().timestamp()
            if last_seen and (now_ts - float(last_seen)) > self.IDLE_LIMIT_SECONDS:
                bot_settings = BotSettings.get_settings()
                encrypt      = bot_settings.secure_storage
                note = 'Chat auto-closed: user inactive for 5 minutes.'
                Message.objects.create(
                    conversation=conv, sender_type='agent',
                    text=_encrypt_text(note) if encrypt else note,
                )
                conv.status = 'resolved'
                conv.save(update_fields=['status', 'updated_at'])
                cache.delete(f'chat_seen:{conv.pk}')

        msgs     = conv.messages.filter(pk__gt=after_pk).order_by('timestamp')
        return JsonResponse({
            'messages': [
                {
                    'pk':     m.pk,
                    'sender': m.sender_type,
                    'text':   _decrypt_text(m.text),
                    'time':   m.timestamp.strftime('%H:%M'),
                }
                for m in msgs
            ],
            'status': conv.status,
        })


class AgentPendingConvsView(AgentRequiredMixin, View):
    """Returns newly escalated conversations for popup notifications."""
    def get(self, request):
        after_conv = int(request.GET.get('after_conv', 0))
        convs = Conversation.objects.filter(
            status='escalated', assigned_agent=None, pk__gt=after_conv
        ).select_related('user').order_by('pk')
        return JsonResponse({
            'conversations': [
                {
                    'pk':    c.pk,
                    'user':  c.user.get_full_name() or c.user.username,
                    'email': c.user.email,
                    'time':  c.updated_at.strftime('%H:%M'),
                }
                for c in convs
            ]
        })


class AgentResolveConversationView(AgentRequiredMixin, View):
    def post(self, request, conv_id):
        conv = get_object_or_404(Conversation, pk=conv_id, assigned_agent=request.user)
        conv.status = 'resolved'
        conv.save(update_fields=['status', 'updated_at'])
        return JsonResponse({'success': True})


class AgentChatHistoryView(AgentRequiredMixin, View):
    """Read-only view of a past conversation the agent attended."""
    def get(self, request, conv_id):
        conv = get_object_or_404(
            Conversation, pk=conv_id, assigned_agent=request.user
        )
        msgs = [
            {
                'sender': m.sender_type,
                'text':   _decrypt_text(m.text),
                'time':   m.timestamp.strftime('%b %d, %H:%M'),
            }
            for m in conv.messages.all()
        ]
        return render(request, 'agent/chat_history.html', {
            'conv':         conv,
            'chat_history': msgs,
        })


class AgentProfileView(AgentRequiredMixin, View):
    def get(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        return render(request, 'agent/profile.html', {
            'profile': profile,
            'success': None,
            'errors':  [],
        })

    def post(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        success = None
        errors  = []
        action  = request.POST.get('action')

        if action == 'update_profile':
            request.user.first_name = request.POST.get('first_name', '')
            request.user.last_name  = request.POST.get('last_name', '')
            request.user.email      = request.POST.get('email', '')
            request.user.username   = request.POST.get('email', '')
            request.user.save()
            profile.phone = request.POST.get('phone', '')
            profile.bio   = request.POST.get('bio', '')
            if 'avatar' in request.FILES:
                profile.avatar = request.FILES['avatar']
            profile.save()
            success = "Profile updated successfully!"

        elif action == 'change_password':
            current  = request.POST.get('current_password', '')
            new_pass = request.POST.get('new_password', '')
            confirm  = request.POST.get('confirm_password', '')
            if not request.user.check_password(current):
                errors.append("Current password is incorrect.")
            elif new_pass != confirm:
                errors.append("New passwords do not match.")
            else:
                request.user.set_password(new_pass)
                request.user.save()
                update_session_auth_hash(request, request.user)
                success = "Password updated successfully!"

        elif action == 'delete_account':
            request.user.delete()
            return redirect('login')

        return render(request, 'agent/profile.html', {
            'profile': profile,
            'success': success,
            'errors':  errors,
        })


class UserCloseChatView(LoginRequiredMixin, View):
    """User closes an active escalated chat from the chat tab."""
    login_url = 'login'

    def post(self, request):
        try:
            data       = json.loads(request.body or '{}')
        except json.JSONDecodeError:
            data = {}
        session_id = data.get('session_id') or request.POST.get('session_id', '')
        if not session_id:
            return JsonResponse({'success': False, 'error': 'session_id required'}, status=400)
        try:
            conv = Conversation.objects.get(session_id=session_id, user=request.user)
        except Conversation.DoesNotExist:
            return JsonResponse({'success': False, 'error': 'not found'}, status=404)

        if conv.status == 'escalated':
            bot_settings = BotSettings.get_settings()
            encrypt      = bot_settings.secure_storage
            note = 'User closed the chat.'
            Message.objects.create(
                conversation=conv, sender_type='agent',
                text=_encrypt_text(note) if encrypt else note,
            )
            conv.status = 'resolved'
            conv.save(update_fields=['status', 'updated_at'])
        cache.delete(f'chat_seen:{conv.pk}')
        return JsonResponse({'success': True})
