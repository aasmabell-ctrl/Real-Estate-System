import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.validate_contracts import EVENT_IDENTITIES, contract_errors


class ContractPresenceTests(TestCase):
    def test_reports_each_missing_contract_source(self) -> None:
        with TemporaryDirectory() as directory:
            errors = contract_errors(Path(directory))

        self.assertEqual(
            errors,
            [
                "missing docs/API.md",
                "missing OpenAPI specifications: identity.yaml, tenancy.yaml, "
                "finance.yaml, notifications.yaml, gateway.yaml",
                "incomplete event schema set in contracts/events/ (found 0, need at least 12)",
            ],
        )

    def test_accepts_nonempty_contract_source_set(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "docs").mkdir()
            (root / "docs" / "API.md").write_text("# API\n", encoding="utf-8")
            (root / "contracts" / "openapi").mkdir(parents=True)
            for service in ("identity", "tenancy", "finance", "notifications", "gateway"):
                (root / "contracts" / "openapi" / f"{service}.yaml").write_text(
                    "openapi: 3.0.3\n", encoding="utf-8"
                )
            (root / "contracts" / "events").mkdir(parents=True)
            for index, identity in enumerate(EVENT_IDENTITIES):
                schema = {
                    "$schema": "https://json-schema.org/draft/2020-12/schema",
                    "$id": f"https://example.invalid/events/v1/event-{index}.json",
                    "title": identity,
                    "type": "object",
                }
                (root / "contracts" / "events" / f"event-{index}.json").write_text(
                    json.dumps(schema), encoding="utf-8"
                )
            envelope = {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "$id": "https://example.invalid/events/v1/envelope.json",
                "title": "EventEnvelope",
                "type": "object",
            }
            (root / "contracts" / "events" / "envelope.json").write_text(
                json.dumps(envelope), encoding="utf-8"
            )

            errors = contract_errors(root)

        self.assertEqual(errors, [])

    def test_rejects_wrong_openapi_version_and_placeholder_event_set(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "docs").mkdir()
            (root / "docs" / "API.md").write_text("# API\n", encoding="utf-8")
            (root / "contracts" / "openapi").mkdir(parents=True)
            for service in ("identity", "tenancy", "finance", "notifications", "gateway"):
                version = "3.1.0" if service == "gateway" else "3.0.3"
                (root / "contracts" / "openapi" / f"{service}.yaml").write_text(
                    f"openapi: {version}\n", encoding="utf-8"
                )
            (root / "contracts" / "events").mkdir(parents=True)
            (root / "contracts" / "events" / "placeholder.json").write_text(
                "{}\n", encoding="utf-8"
            )

            errors = contract_errors(root)

        self.assertEqual(
            errors,
            [
                "OpenAPI specification must declare 3.0.3: gateway.yaml",
                "incomplete event schema set in contracts/events/ (found 1, need at least 12)",
            ],
        )

    def test_rejects_missing_and_duplicate_approved_event_identities(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "docs").mkdir()
            (root / "docs" / "API.md").write_text("# API\n", encoding="utf-8")
            (root / "contracts" / "openapi").mkdir(parents=True)
            for service in ("identity", "tenancy", "finance", "notifications", "gateway"):
                (root / "contracts" / "openapi" / f"{service}.yaml").write_text(
                    "openapi: 3.0.3\n", encoding="utf-8"
                )
            events_dir = root / "contracts" / "events"
            events_dir.mkdir(parents=True)
            identities = list(EVENT_IDENTITIES[:-1]) + [EVENT_IDENTITIES[0]]
            for index, identity in enumerate(identities):
                schema = {
                    "$schema": "https://json-schema.org/draft/2020-12/schema",
                    "$id": f"https://example.invalid/events/v1/event-{index}.json",
                    "title": identity,
                    "type": "object",
                }
                (events_dir / f"event-{index}.json").write_text(
                    json.dumps(schema), encoding="utf-8"
                )
            envelope = {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "$id": "https://example.invalid/events/v1/envelope.json",
                "title": "EventEnvelope",
                "type": "object",
            }
            (events_dir / "envelope.json").write_text(
                json.dumps(envelope), encoding="utf-8"
            )

            errors = contract_errors(root)

        self.assertEqual(
            errors,
            [
                "duplicate approved event identity: TenantUpdated",
                "missing approved event identities: DepositRefunded",
            ],
        )

    def test_rejects_duplicate_event_envelope_identity(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "docs").mkdir()
            (root / "docs" / "API.md").write_text("# API\n", encoding="utf-8")
            (root / "contracts" / "openapi").mkdir(parents=True)
            for service in ("identity", "tenancy", "finance", "notifications", "gateway"):
                (root / "contracts" / "openapi" / f"{service}.yaml").write_text(
                    "openapi: 3.0.3\n", encoding="utf-8"
                )
            events_dir = root / "contracts" / "events"
            events_dir.mkdir(parents=True)
            for index, identity in enumerate(EVENT_IDENTITIES):
                schema = {
                    "$schema": "https://json-schema.org/draft/2020-12/schema",
                    "$id": f"https://example.invalid/events/v1/event-{index}.json",
                    "title": identity,
                    "type": "object",
                }
                (events_dir / f"event-{index}.json").write_text(
                    json.dumps(schema), encoding="utf-8"
                )
            for index in range(2):
                envelope = {
                    "$schema": "https://json-schema.org/draft/2020-12/schema",
                    "$id": f"https://example.invalid/events/v1/envelope-{index}.json",
                    "title": "EventEnvelope",
                    "type": "object",
                }
                (events_dir / f"envelope-{index}.json").write_text(
                    json.dumps(envelope), encoding="utf-8"
                )

            errors = contract_errors(root)

        self.assertEqual(
            errors,
            ["duplicate standard event envelope identity: EventEnvelope"],
        )
