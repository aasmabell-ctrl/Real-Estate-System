"""Offline checks for the proposed API and event contracts."""

import json
import unittest
from pathlib import Path
from uuid import UUID

import yaml
from jsonschema import Draft202012Validator
from openapi_schema_validator import OAS30Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parent
ID = "00000000-0000-4000-8000-000000000001"
AGGREGATE_FIELDS = {
    "TenantUpdated": "tenantId",
    "ContractApproved": "contractVersionId",
    "SigningRequested": "contractVersionId",
    "ContractSigned": "contractVersionId",
    "TenancyActivated": "tenancyId",
    "TenancyRenewed": "tenancyId",
    "TenancyTerminated": "tenancyId",
    "PaymentConfirmed": "paymentId",
    "ReceiptGenerated": "receiptId",
    "PaymentReminderRequested": "obligationId",
    "DepositRefunded": "depositTransactionId",
}


def matches_context(message, parent=None):
    """Check proposed relationships that JSON Schema cannot compare directly."""
    field = AGGREGATE_FIELDS[message["eventType"]]
    if message["aggregateId"] != message["payload"][field]:
        return False
    if parent is None:
        return "causationId" not in message
    return (
        message.get("causationId") == parent["eventId"]
        and message["correlationId"] == parent["correlationId"]
    )


class EventContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schemas = [
            json.loads(path.read_text())
            for path in (ROOT / "events/v1").glob("*.json")
        ]
        cls.events = {schema["title"]: schema for schema in schemas}
        registry = Registry().with_resources(
            (schema["$id"], Resource.from_contents(schema)) for schema in schemas
        )
        cls.validator = Draft202012Validator(
            cls.events["EventEnvelope"],
            registry=registry,
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        )

    def test_catalogue(self):
        for name, schema in self.events.items():
            if name == "EventEnvelope":
                continue
            with self.subTest(event=name):
                fields = schema["properties"]["payload"]["required"]
                message = {
                    "eventId": ID,
                    "eventType": name,
                    "schemaVersion": 1,
                    "sourceService": schema["properties"]["sourceService"]["const"],
                    "occurredAt": "2027-01-15T10:00:00Z",
                    "correlationId": str(UUID(int=2)),
                    "aggregateVersion": 1,
                    "payload": {
                        field: "2027-01-15" if field == "effectiveDate" else str(UUID(int=index))
                        for index, field in enumerate(fields, start=4)
                    },
                }
                message["aggregateId"] = message["payload"][AGGREGATE_FIELDS[name]]
                self.validator.validate(message)
                self.assertTrue(matches_context(message))
                self.assertFalse(matches_context(message | {"aggregateId": str(UUID(int=3))}))
                parent = {"eventId": str(UUID(int=7)), "correlationId": message["correlationId"]}
                self.assertFalse(matches_context(message, parent))
                derived = message | {"causationId": parent["eventId"]}
                self.validator.validate(derived)
                self.assertTrue(matches_context(derived, parent))
                self.assertFalse(matches_context(derived | {"correlationId": ID}, parent))
                for invalid in (
                    {"sourceService": "finance" if message["sourceService"] == "tenancy" else "tenancy"},
                    {"eventId": "invalid"},
                    {"aggregateVersion": 0},
                    {"schemaVersion": 2},
                    {"payload": {}},
                    {"payload": dict(message["payload"], email="test@example.invalid")},
                ):
                    self.assertFalse(self.validator.is_valid(message | invalid))


class StrictLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        seen = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=True)
            if key in seen:
                raise ValueError(f"Duplicate YAML key {key!r} at {key_node.start_mark}")
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def read_spec(path):
    return yaml.load(path.read_text(), Loader=StrictLoader)


class ReadContracts(unittest.TestCase):
    def test_duplicate_responses_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate YAML key '403'"):
            yaml.load("responses:\n  '403':\n  '403': {}\n", Loader=StrictLoader)

    def test_response_policy(self):
        codes = {
            "400": "INVALID_IDENTIFIER",
            "401": "AUTHENTICATION_REQUIRED",
            "403": "ACCESS_DENIED",
            "404": "RESOURCE_UNAVAILABLE",
            "429": "RATE_LIMITED",
            "503": "SERVICE_UNAVAILABLE",
        }
        for file in (ROOT / "openapi").glob("*.yaml"):
            spec = read_spec(file)
            for path, operation in spec["paths"].items():
                responses = operation["get"]["responses"]
                expected = {"200", "401", "403", "429", "503"}
                if "{" in path:
                    expected.update({"400", "404"})
                self.assertEqual(set(responses), expected)
                for status, response in responses.items():
                    with self.subTest(file=file.name, path=path, status=status):
                        cache = response["headers"]["Cache-Control"]["schema"]
                        self.assertEqual(cache["enum"], ["private, no-store"])
                        if status == "200":
                            continue
                        schema = response["content"]["application/json"]["schema"]
                        base, restriction = schema["allOf"]
                        self.assertEqual(base["$ref"], "#/components/schemas/Error")
                        validator = OAS30Validator({
                            "allOf": [spec["components"]["schemas"]["Error"], restriction]
                        })
                        error = {"code": codes[status], "message": "Unavailable", "correlationId": ID}
                        validator.validate(error)
                        self.assertFalse(validator.is_valid(error | {"code": "UNKNOWN"}))
                        for other in set(codes.values()) - {codes[status]}:
                            self.assertFalse(validator.is_valid(error | {"code": other}))

    def test_gateway_matches_owners(self):
        specs = {
            path.stem: read_spec(path)
            for path in (ROOT / "openapi").glob("*.yaml")
        }
        gateway = specs.pop("gateway")
        paths = {}
        for spec in specs.values():
            self.assertEqual(spec["security"], [{"Internal": []}])
            paths.update(spec["paths"])
            for name, schema in spec["components"]["schemas"].items():
                self.assertEqual(schema, gateway["components"]["schemas"][name])
        self.assertEqual(paths, gateway["paths"])
        self.assertEqual(gateway["security"], [{"Session": []}])

    def test_read_examples(self):
        gateway = read_spec(ROOT / "openapi/gateway.yaml")
        examples = {
            "/session": {"userId": ID, "preferredLanguage": "fr"},
            "/tenants/{tenantId}": {"tenantId": ID, "preferredLanguage": "en"},
            "/obligations/{obligationId}": {"obligationId": ID, "outstandingFcfa": 75000},
            "/notifications/{notificationId}": {"notificationId": ID, "status": "DELIVERED"},
        }
        for path, example in examples.items():
            with self.subTest(path=path):
                responses = gateway["paths"][path]["get"]["responses"]
                self.assertTrue({"401", "403"} <= responses.keys())
                ref = responses["200"]["content"]["application/json"]["schema"]["$ref"]
                schema = gateway["components"]["schemas"][ref.rsplit("/", 1)[-1]]
                validator = OAS30Validator(schema)
                validator.validate(example)
                self.assertFalse(validator.is_valid(dict(example, email="test@example.invalid")))

    def test_whole_fcfa(self):
        finance = read_spec(ROOT / "openapi/finance.yaml")
        schema = finance["components"]["schemas"]["FinanceView"]
        validator = OAS30Validator(schema)
        validator.validate({"obligationId": ID, "outstandingFcfa": 75000})
        for amount in (1.5, -1, "75000"):
            self.assertFalse(
                validator.is_valid({"obligationId": ID, "outstandingFcfa": amount})
            )


if __name__ == "__main__":
    unittest.main()
