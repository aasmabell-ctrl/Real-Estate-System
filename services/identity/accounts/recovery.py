from allauth.account.internal.flows.password_reset_by_code import (
    PasswordResetVerificationProcess,
)
from allauth.headless.account.views import RequestPasswordResetView, ResetPasswordView
from allauth.headless.base.response import ConflictResponse
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.crypto import constant_time_compare

PASSWORD_STATE = "identity_reset_password_state"


class RequestReset(RequestPasswordResetView):
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == 401:
            process = PasswordResetVerificationProcess.resume(request)
            if process and process.user:
                request.session[PASSWORD_STATE] = process.user.get_session_auth_hash()
            else:
                request.session.pop(PASSWORD_STATE, None)
        return response


class CompleteReset(ResetPasswordView):
    http_method_names = ["post", "options"]

    @transaction.atomic
    def post(self, request, *args, **kwargs):
        user = self.input.user
        if user is None:
            return ConflictResponse(request)
        current = (
            get_user_model().objects.select_for_update().filter(pk=user.pk).first()
        )
        # A successful change replaces the password hash, invalidating every
        # outstanding challenge even if another request loaded the old session.
        if (
            not current
            or not current.is_active
            or not self.process.is_valid()
            or not constant_time_compare(
                request.session.get(PASSWORD_STATE, ""), current.get_session_auth_hash()
            )
        ):
            return ConflictResponse(request)
        self.input.user = current
        response = super().post(request, *args, **kwargs)
        request.session.pop(PASSWORD_STATE, None)
        return response
