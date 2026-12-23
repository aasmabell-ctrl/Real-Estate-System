from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "setup_dev_secrets.py"
SECRET_NAMES = (
    "postgres_admin_password",
    "identity_db_password",
    "tenancy_db_password",
    "finance_db_password",
    "notifications_db_password",
    "identity_django_secret_key",
    "tenancy_django_secret_key",
    "finance_django_secret_key",
    "notifications_django_secret_key",
)


class SetupDevSecretsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.secret_directory = Path(self.temporary_directory.name) / "secrets"

    def run_setup(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--directory", str(self.secret_directory)],
            check=False,
            text=True,
            capture_output=True,
        )

    def test_creates_private_directory_and_secret_files(self) -> None:
        result = self.run_setup()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(stat.S_IMODE(self.secret_directory.stat().st_mode), 0o700)
        for name in SECRET_NAMES:
            secret_path = self.secret_directory / name
            self.assertTrue(secret_path.is_file())
            self.assertEqual(stat.S_IMODE(secret_path.stat().st_mode), 0o600)
            self.assertTrue(secret_path.read_text(encoding="utf-8").strip())

    def test_rejects_existing_secret_with_unsafe_mode(self) -> None:
        self.secret_directory.mkdir(mode=0o700)
        secret_path = self.secret_directory / SECRET_NAMES[0]
        secret_path.write_text("do-not-replace\n", encoding="utf-8")
        secret_path.chmod(0o644)

        result = self.run_setup()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("mode 0600", result.stderr)
        self.assertEqual(secret_path.read_text(encoding="utf-8"), "do-not-replace\n")

    def test_rejects_existing_secret_symlink(self) -> None:
        self.secret_directory.mkdir(mode=0o700)
        target = Path(self.temporary_directory.name) / "target"
        target.write_text("do-not-touch\n", encoding="utf-8")
        (self.secret_directory / SECRET_NAMES[0]).symlink_to(target)

        result = self.run_setup()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("regular file", result.stderr)
        self.assertEqual(target.read_text(encoding="utf-8"), "do-not-touch\n")

    def test_safe_rerun_keeps_existing_values(self) -> None:
        first = self.run_setup()
        self.assertEqual(first.returncode, 0, first.stderr)
        before = {
            name: (self.secret_directory / name).read_bytes() for name in SECRET_NAMES
        }

        second = self.run_setup()

        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(
            before,
            {name: (self.secret_directory / name).read_bytes() for name in SECRET_NAMES},
        )


if __name__ == "__main__":
    unittest.main()
