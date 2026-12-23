from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "verify_database_persistence.py"


def load_module():
    specification = importlib.util.spec_from_file_location(
        "verify_database_persistence", SCRIPT
    )
    module = importlib.util.module_from_spec(specification)
    assert specification.loader is not None
    specification.loader.exec_module(module)
    return module


class VerifyDatabasePersistenceTests(unittest.TestCase):
    def test_verification_failure_still_cleans_every_service(self) -> None:
        module = load_module()
        cleanup_services = []

        def fake_service_python(service: str, code: str) -> None:
            if "SELECT marker" in code:
                raise AssertionError("fictional verification failure")
            if "DROP TABLE" in code:
                cleanup_services.append(service)

        module.service_python = fake_service_python
        module.compose = lambda *arguments, **kwargs: None
        module.wait_for_postgres = lambda: None

        with self.assertRaisesRegex(AssertionError, "fictional verification failure"):
            module.main()

        self.assertEqual(cleanup_services, list(module.SERVICES))

    def test_cleanup_failure_is_reported_with_verification_failure(self) -> None:
        module = load_module()

        def fake_service_python(service: str, code: str) -> None:
            if "SELECT marker" in code:
                raise AssertionError("fictional verification failure")
            if "DROP TABLE" in code and service == "finance":
                raise AssertionError("fictional cleanup failure")

        module.service_python = fake_service_python
        module.compose = lambda *arguments, **kwargs: None
        module.wait_for_postgres = lambda: None

        with self.assertRaisesRegex(
            AssertionError,
            "verification failed.*cleanup failed.*finance.*fictional cleanup failure",
        ):
            module.main()


if __name__ == "__main__":
    unittest.main()
