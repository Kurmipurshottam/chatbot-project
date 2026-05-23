from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.forms import AuthenticationForm
from .models import UserProfile, Intent, BotSettings


class LoginForm(AuthenticationForm):
    username = forms.EmailField(
        widget=forms.EmailInput(attrs={
            'placeholder': 'Enter your email',
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Enter your password',
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )


class SignupForm(forms.ModelForm):
    first_name = forms.CharField(
        max_length=30,
        widget=forms.TextInput(attrs={
            'placeholder': 'Enter first name',
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )
    last_name = forms.CharField(
        max_length=30,
        widget=forms.TextInput(attrs={
            'placeholder': 'Enter last name',
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={
            'placeholder': 'Enter your email',
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Enter phone number',
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Enter your password',
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Confirm your password',
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email', 'password']

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('password') != cleaned.get('confirm_password'):
            raise forms.ValidationError("Passwords do not match.")
        if User.objects.filter(username=cleaned.get('email')).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return cleaned


class ProfileForm(forms.Form):
    first_name = forms.CharField(
        max_length=30,
        widget=forms.TextInput(attrs={
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )
    last_name = forms.CharField(
        max_length=30,
        widget=forms.TextInput(attrs={
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )
    bio = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'rows': 3,
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
            'placeholder': 'Tell us about yourself...',
        })
    )


class ChangePasswordForm(forms.Form):
    current_password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Enter current password',
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )
    new_password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Enter new password',
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Confirm new password',
            'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
        })
    )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('new_password') != cleaned.get('confirm_password'):
            raise forms.ValidationError("New passwords do not match.")
        return cleaned


class IntentForm(forms.ModelForm):
    class Meta:
        model = Intent
        fields = ['name', 'training_phrases', 'linked_response', 'is_active']
        widgets = {
            'name': forms.TextInput(attrs={
                'placeholder': 'e.g., order_tracking',
                'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
            }),
            'training_phrases': forms.Textarea(attrs={
                'rows': 4,
                'placeholder': 'Where is my order?\nTrack my package\nOrder status',
                'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
            }),
            'linked_response': forms.TextInput(attrs={
                'placeholder': 'Response text for this intent',
                'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
            }),
        }



class BotSettingsForm(forms.ModelForm):
    class Meta:
        model = BotSettings
        fields = [
            'rasa_url', 'rasa_project_path', 'rasa_executable',
            'multichannel_enabled', 'secure_storage', 'auto_training',
        ]
        widgets = {
            'rasa_url': forms.URLInput(attrs={
                'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
            }),
            'rasa_project_path': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
                'placeholder': '/home/user/chatbot/rasa_project',
            }),
            'rasa_executable': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:border-indigo-500',
                'placeholder': 'rasa',
            }),
        }
