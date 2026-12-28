import json
from functools import lru_cache
from uuid import UUID

from django.conf import settings
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

# Routing and aggregate identity follow the v1 catalogue in docs/API.md.
FINANCE = ("finance",)
NOTIFICATIONS = ("notifications",)
ROUTES = {
    "TenantUpdated": ("Tenant", "tenantId", FINANCE + NOTIFICATIONS),
    "ContractApproved": ("ContractVersion", "contractVersionId", FINANCE),
    "SigningRequested": ("ContractVersion", "contractVersionId", NOTIFICATIONS),
    "ContractSigned": ("ContractVersion", "contractVersionId", NOTIFICATIONS),
    "TenancyActivated": ("Tenancy", "tenancyId", FINANCE),
    "TenancyRenewed": ("Tenancy", "tenancyId", FINANCE),
    "TenancyTerminated": ("Tenancy", "tenancyId", FINANCE),
    "PaymentConfirmed": ("Payment", "paymentId", NOTIFICATIONS),
    "ReceiptGenerated": ("Receipt", "receiptId", NOTIFICATIONS),
    "PaymentReminderRequested": ("Obligation", "obligationId", NOTIFICATIONS),
    "DepositRefunded": ("DepositTransaction", "depositTransactionId", NOTIFICATIONS),
}


@lru_cache
def validator():
    schemas = {
        path.stem: json.loads(path.read_text())
        for path in settings.EVENT_SCHEMAS.glob("*.json")
    }
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas.values()
    )
    return Draft202012Validator(
        schemas["EventEnvelope"],
        registry=registry,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def validate(message):
    if not validator().is_valid(message):
        raise ValueError("Invalid event")
    kind, field, targets = ROUTES[message["eventType"]]
    if message["aggregateId"] != message["payload"][field]:
        raise ValueError("Invalid aggregate")
    if (
        type(message["aggregateVersion"]) is not int
        or type(message["schemaVersion"]) is not int
        or message["aggregateVersion"] > 2**63 - 1
    ):
        raise ValueError("Invalid version")
    for name in ("eventId", "aggregateId", "correlationId", "causationId"):
        if name in message and str(UUID(message[name])) != message[name]:
            raise ValueError("Invalid identifier")
    return kind, targets
