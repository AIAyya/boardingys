import json
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import (
    base64url_to_bytes,
    bytes_to_base64url,
    parse_authentication_credential_json,
    parse_client_data_json,
    parse_registration_credential_json,
)
from webauthn.helpers.exceptions import InvalidJSONStructure, WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from .models import Passkey, PasskeyChallenge, Rider
from .navigation import auth_destination, safe_next


CHALLENGE_LIFETIME = timedelta(minutes=3)
INVALID_RESPONSE = "Не удалось подтвердить ключ доступа. Попробуйте ещё раз."
EXPIRED_RESPONSE = "Запрос ключа доступа устарел. Попробуйте ещё раз."
VERIFICATION_ERRORS = (WebAuthnException, ValueError, TypeError, AttributeError, RecursionError)


def _session_fingerprint(session_key):
    return salted_hmac("boardlog.passkey", session_key, algorithm="sha256").hexdigest()


def _issue_options(request, options, purpose, user=None):
    if not request.session.session_key:
        request.session.create()
    now = timezone.now()
    PasskeyChallenge.objects.filter(expires_at__lte=now).delete()
    PasskeyChallenge.objects.create(
        challenge=bytes_to_base64url(options.challenge),
        session_fingerprint=_session_fingerprint(request.session.session_key),
        expires_at=now + CHALLENGE_LIFETIME,
        user=user,
        purpose=purpose,
    )
    return JsonResponse({"publicKey": json.loads(options_to_json(options)), "origin": settings.APP_ORIGIN})


def _read_payload(request):
    if request.content_type != "application/json":
        return {}
    try:
        payload = json.loads(request.body)
    except (ValueError, RecursionError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _consume_challenge(request, token, purpose, user=None):
    session_key = request.session.session_key
    if not session_key or not isinstance(token, str) or len(token) != 86:
        return None
    # Deletion consumes the challenge atomically across tabs and workers.
    remaining = PasskeyChallenge.objects.filter(
        challenge=token,
        session_fingerprint=_session_fingerprint(session_key),
        expires_at__gt=timezone.now(),
        purpose=purpose,
        user=user,
    )
    count, _ = remaining.delete()
    return base64url_to_bytes(token) if count else None


def _require_top_level(credential):
    if parse_client_data_json(credential.response.client_data_json).cross_origin:
        raise InvalidJSONStructure("Cross-origin credentials are not accepted")


def _error(message, status=400):
    return JsonResponse({"error": message}, status=status)


@never_cache
@login_required
@require_POST
def registration_options(request):
    rider, _ = Rider.objects.get_or_create(user=request.user)
    existing_ids = request.user.passkeys.values_list("credential_id", flat=True)
    options = generate_registration_options(
        rp_id=settings.PASSKEY_RP_ID,
        rp_name=settings.PASSKEY_RP_NAME,
        user_id=rider.passkey_handle.bytes,
        user_name=request.user.get_username(),
        user_display_name=request.user.get_short_name() or request.user.get_username(),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(key)) for key in existing_ids],
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,
            resident_key=ResidentKeyRequirement.REQUIRED,
            require_resident_key=True,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
    )
    return _issue_options(request, options, PasskeyChallenge.Purpose.REGISTER, request.user)


@never_cache
@login_required
@require_POST
def registration_verify(request):
    payload = _read_payload(request)
    challenge = _consume_challenge(request, payload.get("challenge"), PasskeyChallenge.Purpose.REGISTER, request.user)
    if not challenge:
        return _error(EXPIRED_RESPONSE)
    try:
        credential = parse_registration_credential_json(payload.get("credential"))
        _require_top_level(credential)
        result = verify_registration_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=settings.PASSKEY_RP_ID,
            expected_origin=settings.APP_ORIGIN,
            require_user_verification=True,
        )
    except VERIFICATION_ERRORS:
        return _error(INVALID_RESPONSE)

    if not 0 < len(result.credential_id) <= 1023:
        return _error(INVALID_RESPONSE)
    try:
        Passkey.objects.create(
            user=request.user,
            credential_id=bytes_to_base64url(result.credential_id),
            public_key=result.credential_public_key,
            sign_count=result.sign_count,
        )
    except IntegrityError:
        return _error("Этот ключ доступа уже зарегистрирован.")
    messages.success(request, "Ключ доступа добавлен.")
    return JsonResponse({"redirect": reverse("accounts:profile")})


@never_cache
@require_POST
def login_options(request):
    options = generate_authentication_options(
        rp_id=settings.PASSKEY_RP_ID,
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    return _issue_options(request, options, PasskeyChallenge.Purpose.LOGIN)


@never_cache
@require_POST
def login_verify(request):
    payload = _read_payload(request)
    challenge = _consume_challenge(request, payload.get("challenge"), PasskeyChallenge.Purpose.LOGIN)
    if not challenge:
        return _error(EXPIRED_RESPONSE)
    try:
        credential = parse_authentication_credential_json(payload.get("credential"))
        _require_top_level(credential)
        passkey = Passkey.objects.select_related("user__rider").get(credential_id=credential.id, user__is_active=True)
        if credential.response.user_handle != passkey.user.rider.passkey_handle.bytes:
            return _error(INVALID_RESPONSE)
        result = verify_authentication_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=settings.PASSKEY_RP_ID,
            expected_origin=settings.APP_ORIGIN,
            credential_public_key=bytes(passkey.public_key),
            credential_current_sign_count=passkey.sign_count,
            require_user_verification=True,
        )
    except (*VERIFICATION_ERRORS, Passkey.DoesNotExist, Rider.DoesNotExist):
        return _error(INVALID_RESPONSE)

    # A concurrent assertion must not move an authenticator's counter backwards.
    updated = Passkey.objects.filter(pk=passkey.pk, sign_count=passkey.sign_count).update(
        sign_count=result.new_sign_count,
        last_used_at=timezone.now(),
    )
    if not updated:
        return _error(INVALID_RESPONSE)
    login(request, passkey.user)
    return JsonResponse({"redirect": auth_destination(passkey.user, safe_next(payload.get("next")))})


@never_cache
@login_required
@require_POST
def remove(request, pk):
    passkey = get_object_or_404(request.user.passkeys, pk=pk)
    passkey.delete()
    messages.success(request, "Ключ доступа удалён.")
    return redirect("accounts:profile")
