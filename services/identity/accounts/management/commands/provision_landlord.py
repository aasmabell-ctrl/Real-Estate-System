import sys
from getpass import getpass

from allauth.account.models import EmailAddress
from allauth.mfa.recovery_codes.internal.auth import RecoveryCodes
from allauth.mfa.totp.internal.auth import (
    TOTP,
    generate_totp_secret,
    validate_totp_code,
)
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


class Command(BaseCommand):
    help = "Provision the sole landlord from a private interactive terminal."

    def handle(self, *args, **options):
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise CommandError("A private interactive terminal is required.")
        users = get_user_model().objects
        if users.exists():
            raise CommandError("An account already exists.")
        email = users.normalize_email(input("Verified landlord email: "))
        password = getpass("Password: ")
        if password != getpass("Confirm password: "):
            raise CommandError("Passwords differ.")
        user = users.model(email=email)
        user.full_clean(exclude=["password"])
        validate_password(password, user)
        secret = generate_totp_secret()
        self.stdout.write(f"Enter this key in your authenticator app: {secret}")
        if not validate_totp_code(secret, getpass("Authenticator code: ")):
            raise CommandError("Invalid authenticator code.")
        with transaction.atomic():
            with connection.cursor() as cursor:
                table = connection.ops.quote_name(users.model._meta.db_table)
                cursor.execute(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE")
            if users.exists():
                raise CommandError("An account already exists.")
            user = users.create_user(email, password)
            EmailAddress.objects.create(
                user=user, email=email, verified=True, primary=True
            )
            TOTP.activate(user, secret)
            codes = RecoveryCodes.activate(user).get_unused_codes()
        self.stdout.write("Save these recovery codes privately:")
        self.stdout.write("\n".join(codes))
