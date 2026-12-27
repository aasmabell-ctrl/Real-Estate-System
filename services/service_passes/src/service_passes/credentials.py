from datetime import UTC, datetime
from uuid import UUID, uuid4

import jwt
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
    if audience not in SERVICES or audience == settings.SERVICE_NAME:
        raise ValueError("Invalid receiving service")
    now = int(datetime.now(UTC).timestamp())
    return jwt.encode(
        {
            "iss": settings.SERVICE_NAME,
            "aud": audience,
            "iat": now,
            "exp": now + LIFETIME,
            "jti": str(uuid4()),
            "request_id": str(request_id),
            "scope": ACTION,
        },
        private_key,
        algorithm="EdDSA",
        headers={"typ": "dasso-service+jwt"},
    )


def consume(token: str, request_id: UUID):
    if not token or len(token) > 2048:
        raise InvalidPass
    try:
        header = jwt.get_unverified_header(token)
        if header != {"alg": "EdDSA", "typ": "dasso-service+jwt"}:
            raise InvalidPass
        issuer = jwt.decode(token, options={"verify_signature": False})["iss"]
        if not isinstance(issuer, str) or issuer not in SERVICES:
            raise InvalidPass
        key = settings.SERVICE_PASS_PUBLIC_KEYS[issuer]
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
    if issuer == settings.SERVICE_NAME or claims["scope"] != ACTION:
        raise ForbiddenPass
    with transaction.atomic():
        _, created = ConsumedPass.objects.get_or_create(
            issuer=issuer,
            identifier=identifier,
            defaults={"expires_at": datetime.fromtimestamp(claims["exp"], UTC)},
        )
        if not created or datetime.now(UTC).timestamp() >= claims["exp"]:
            raise InvalidPass
