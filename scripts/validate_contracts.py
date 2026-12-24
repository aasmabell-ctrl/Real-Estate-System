#!/usr/bin/env python3
"""Fail clearly until the approved API and event contract sources exist."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

OPENAPI_SERVICES = ("identity", "tenancy", "finance", "notifications", "gateway")
OPENAPI_VERSION = re.compile(r"(?m)^openapi:\s*['\"]?3\.0\.3['\"]?\s*(?:#.*)?$")
SCHEMA_VERSION = re.compile(r"(?:^|[/_.-])(?:v\d+|\d+\.\d+\.\d+)(?:[/_.-]|$)")
EVENT_SCHEMA_MINIMUM = 12  # The eleven approved initial events plus one envelope.
EVENT_IDENTITIES = (
    "TenantUpdated",
    "ContractApproved",
    "SigningRequested",
    "ContractSigned",
    "TenancyActivated",
    "TenancyRenewed",
    "TenancyTerminated",
    "PaymentConfirmed",
    "ReceiptGenerated",
    "PaymentReminderRequested",
    "DepositRefunded",
)
EVENT_ENVELOPE_IDENTITY = "EventEnvelope"


def event_schema_errors(events_dir: Path) -> list[str]:
    files = sorted(events_dir.rglob("*.json")) if events_dir.is_dir() else []
    if len(files) < EVENT_SCHEMA_MINIMUM:
        return [
            "incomplete event schema set in contracts/events/ "
            f"(found {len(files)}, need at least {EVENT_SCHEMA_MINIMUM})"
        ]

    errors: list[str] = []
    envelope_count = 0
    approved_identities: set[str] = set()
    for path in files:
        relative_path = path.relative_to(events_dir)
        try:
            schema = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            errors.append(f"invalid JSON event schema: {relative_path}")
            continue

        if not isinstance(schema, dict):
            errors.append(f"event schema must be a JSON object: {relative_path}")
            continue

        schema_id = schema.get("$id")
        if not isinstance(schema.get("$schema"), str):
            errors.append(f"event schema missing $schema: {relative_path}")
        if not isinstance(schema_id, str):
            errors.append(f"event schema missing $id: {relative_path}")
        elif not SCHEMA_VERSION.search(schema_id):
            errors.append(f"event schema $id is not versioned: {relative_path}")
        if schema.get("type") != "object":
            errors.append(f"event schema must declare object type: {relative_path}")

        title = schema.get("title")
        if title == EVENT_ENVELOPE_IDENTITY:
            envelope_count += 1
        elif title in EVENT_IDENTITIES:
            if title in approved_identities:
                errors.append(f"duplicate approved event identity: {title}")
            approved_identities.add(title)

    if envelope_count == 0:
        errors.append("missing standard event envelope schema in contracts/events/")
    elif envelope_count > 1:
        errors.append("duplicate standard event envelope identity: EventEnvelope")
    missing_identities = [
        identity for identity in EVENT_IDENTITIES if identity not in approved_identities
    ]
    if missing_identities:
        errors.append(
            f"missing approved event identities: {', '.join(missing_identities)}"
        )
    return errors


def contract_errors(root: Path) -> list[str]:
    errors: list[str] = []
    api_doc = root / "docs" / "API.md"
    openapi_dir = root / "contracts" / "openapi"
    events_dir = root / "contracts" / "events"

    if not api_doc.is_file():
        errors.append("missing docs/API.md")

    expected_openapi = [openapi_dir / f"{service}.yaml" for service in OPENAPI_SERVICES]
    missing_openapi = [path.name for path in expected_openapi if not path.is_file()]
    if missing_openapi:
        errors.append(f"missing OpenAPI specifications: {', '.join(missing_openapi)}")
    for path in expected_openapi:
        if path.is_file() and not OPENAPI_VERSION.search(
            path.read_text(encoding="utf-8")
        ):
            errors.append(f"OpenAPI specification must declare 3.0.3: {path.name}")

    errors.extend(event_schema_errors(events_dir))

    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()

    errors = contract_errors(args.root)
    if errors:
        print("Contract validation cannot run:")
        for error in errors:
            print(f"- {error}")
        print("T01 tracks these missing approved sources; do not fabricate substitutes.")
        return 1

    print("Contract sources are present and ready for schema validation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
