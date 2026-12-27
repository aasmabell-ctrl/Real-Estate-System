from allauth.account.adapter import DefaultAccountAdapter
from allauth.mfa.adapter import DefaultMFAAdapter
from allauth.mfa.models import Authenticator
from cryptography.fernet import Fernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.http import JsonResponse


class LandlordAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        return False

    def pre_login(self, request, user, **kwargs):
        if not Authenticator.objects.filter(
            user=user, type=Authenticator.Type.TOTP
        ).exists():
            return JsonResponse({"status": 403}, status=403)
        return super().pre_login(request, user, **kwargs)


class EncryptedMFAAdapter(DefaultMFAAdapter):
    def cipher(self):
        if not settings.MFA_ENCRYPTION_KEY:
            raise ImproperlyConfigured("A separate MFA encryption key is required.")
        return Fernet(settings.MFA_ENCRYPTION_KEY)

    def encrypt(self, text):
        return self.cipher().encrypt(text.encode()).decode()

    def decrypt(self, encrypted_text):
        return self.cipher().decrypt(encrypted_text.encode()).decode()
