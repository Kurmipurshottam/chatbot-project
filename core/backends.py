from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import User


class EmailBackend(ModelBackend):
    """
    Authenticate using email address instead of username.
    Falls back to Django's default permission checks.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        # The admin form sends the value in the 'username' field regardless of label
        email = username or kwargs.get('email')
        if not email or not password:
            return None

        try:
            user = User.objects.get(email__iexact=email)
        except User.DoesNotExist:
            return None
        except User.MultipleObjectsReturned:
            # If duplicate emails exist, pick the first active staff/superuser
            user = (
                User.objects.filter(email__iexact=email, is_active=True)
                .order_by('-is_superuser', '-is_staff')
                .first()
            )
            if user is None:
                return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
