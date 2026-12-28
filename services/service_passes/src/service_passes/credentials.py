from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID, uuid4

import jwt
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from django.conf import settings
from django.db import transaction

from .models import ConsumedPass

SERVICES = frozenset({"identity", "tenancy", "finance", "notifications"})
ACTION = "health.live"
LIFETIME = 60


class InvalidPass(Exception):
    pass


class ForbiddenPass(Exception):
    pass


def issue(private_key, audience: str, request_id: UUID):
    return _issue(private_key, audience, request_id, ACTION, {})


def issue_delivery(private_key, audience, event_id, event_type, sequence, message):
    metadata = {"sequence": sequence, "digest": sha256(message).hexdigest()}
    return _issue(private_key, audience, event_id, f"events.{event_type}", metadata)


def _issue(private_key, audience, request_id, scope, metadata):
    if audience not in SERVICES or audience == settings.SERVICE_NAME:
        raise ValueError("Invalid receiving service")
    now = int(datetime.now(UTC).timestamp())
    headers = {"typ": "dasso-service+jwt"}
    if metadata:
        headers["kid"] = sha256(private_key.public_key().public_bytes_raw()).hexdigest()
    return jwt.encode(
        {
            "iss": settings.SERVICE_NAME,
            "aud": audience,
            "iat": now,
            "exp": now + LIFETIME,
            "jti": str(uuid4()),
            "request_id": str(request_id),
            "scope": scope,
            **metadata,
        },
        private_key,
        algorithm="EdDSA",
        headers=headers,
    )


def consume(token: str, request_id: UUID):
    _consume(token, request_id, ACTION, {})


def consume_delivery(token, event_id, event_type, sequence, message):
    metadata = {"sequence": sequence, "digest": sha256(message).hexdigest()}
    return _consume(token, event_id, f"events.{event_type}", metadata)


def _consume(token, request_id, scope, metadata):
    if not token or len(token) > 2048:
        raise InvalidPass
    try:
        header = jwt.get_unverified_header(token)
        issuer = jwt.decode(token, options={"verify_signature": False})["iss"]
        if not isinstance(issuer, str) or issuer not in SERVICES:
            raise InvalidPass
        key = settings.SERVICE_PASS_PUBLIC_KEYS[issuer]
        expected_header = {"alg": "EdDSA", "typ": "dasso-service+jwt"}
        if metadata:
            if isinstance(key, str):
                key = load_pem_public_key(key.encode())
            expected_header["kid"] = sha256(key.public_bytes_raw()).hexdigest()
        if header != expected_header:
            raise InvalidPass
        claims = jwt.decode(
            token,
            key,
            algorithms=["EdDSA"],
            issuer=issuer,
            audience=settings.SERVICE_NAME,
            options={
                "strict_aud": True,
                "require": ["iss", "aud", "iat", "exp", "jti", "request_id", "scope"],
            },
        )
        identifier = UUID(claims["jti"])
    except (
        jwt.PyJWTError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        OverflowError,
    ) as error:
        raise InvalidPass from error
    if (
        type(claims["iat"]) is not int
        or type(claims["exp"]) is not int
        or claims["exp"] - claims["iat"] != LIFETIME
        or claims["request_id"] != str(request_id)
        or claims["jti"] != str(identifier)
    ):
        raise InvalidPass
    if issuer == settings.SERVICE_NAME or claims["scope"] != scope:
        raise ForbiddenPass
    if any(
        type(claims.get(name)) is not type(value) or claims[name] != value
        for name, value in metadata.items()
    ):
        raise ForbiddenPass
    with transaction.atomic():
        _, created = ConsumedPass.objects.get_or_create(
            issuer=issuer,
            identifier=identifier,
            defaults={"expires_at": datetime.fromtimestamp(claims["exp"], UTC)},
        )
        if not created or datetime.now(UTC).timestamp() >= claims["exp"]:
            raise InvalidPass

    return issuer
