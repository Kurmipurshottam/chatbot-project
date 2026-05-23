from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.models import User
from core.models import UserProfile


class Command(BaseCommand):
    help = 'Create a superuser (admin) account for the SupportBot panel'

    def add_arguments(self, parser):
        parser.add_argument('--email', type=str, help='Admin email address')
        parser.add_argument('--first-name', type=str, default='Admin', help='First name')
        parser.add_argument('--last-name', type=str, default='', help='Last name')
        parser.add_argument('--password', type=str, help='Password (prompted if omitted)')

    def handle(self, *args, **options):
        email = options.get('email')
        if not email:
            email = input('Email: ').strip()
        if not email:
            raise CommandError('Email is required.')

        if User.objects.filter(username=email).exists():
            raise CommandError(f'A user with email "{email}" already exists.')

        password = options.get('password')
        if not password:
            import getpass
            password = getpass.getpass('Password: ')
            confirm = getpass.getpass('Confirm password: ')
            if password != confirm:
                raise CommandError('Passwords do not match.')

        first_name = options.get('first_name') or 'Admin'
        last_name = options.get('last_name') or ''

        user = User.objects.create_user(
            username=email,
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name,
        )
        UserProfile.objects.create(user=user, role='admin')

        self.stdout.write(self.style.SUCCESS(
            f'Admin user "{email}" created successfully. '
            f'Login at /login/ and you will be redirected to the admin panel.'
        ))
