#!/usr/bin/env python3
"""Create missing local-only development secrets without printing their values."""

from __future__ import annotations

import argparse
import os
import secrets
import stat
import sys
from pathlib import Path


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


def require_owned(path: Path, owner_id: int, actual_owner_id: int) -> None:
    if actual_owner_id != owner_id:
        raise RuntimeError(f"{path} must be owned by the current user")


def ensure_secret_directory(secret_directory: Path) -> None:
    try:
        directory_status = os.lstat(secret_directory)
    except FileNotFoundError:
        secret_directory.mkdir(mode=0o700)
        directory_status = os.lstat(secret_directory)

    if not stat.S_ISDIR(directory_status.st_mode):
        raise RuntimeError(f"{secret_directory} must be a real directory")
    require_owned(secret_directory, os.getuid(), directory_status.st_uid)
    if stat.S_IMODE(directory_status.st_mode) != 0o700:
        raise RuntimeError(f"{secret_directory} must have mode 0700")


def validate_existing_secret(secret_path: Path) -> None:
    secret_status = os.lstat(secret_path)
    if not stat.S_ISREG(secret_status.st_mode):
        raise RuntimeError(f"{secret_path} must be a regular file, not a symlink")
    require_owned(secret_path, os.getuid(), secret_status.st_uid)
    if stat.S_IMODE(secret_status.st_mode) != 0o600:
        raise RuntimeError(f"{secret_path} must have mode 0600")
    if secret_status.st_nlink != 1:
        raise RuntimeError(f"{secret_path} must not have additional hard links")
    if secret_status.st_size == 0:
        raise RuntimeError(f"{secret_path} must not be empty")


def create_secret(secret_path: Path) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(secret_path, flags, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as secret_file:
            descriptor = -1
            secret_file.write(f"{secrets.token_urlsafe(48)}\n")
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def parse_arguments() -> argparse.Namespace:
    default_directory = Path(__file__).resolve().parent.parent / ".secrets"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory",
        type=Path,
        default=default_directory,
        help=argparse.SUPPRESS,
    )
    return parser.parse_args()


def main() -> int:
    secret_directory = parse_arguments().directory
    try:
        ensure_secret_directory(secret_directory)

        created = []
        for name in SECRET_NAMES:
            secret_path = secret_directory / name
            try:
                os.lstat(secret_path)
            except FileNotFoundError:
                create_secret(secret_path)
                created.append(name)
            else:
                validate_existing_secret(secret_path)
    except (OSError, RuntimeError) as error:
        print(f"Secret setup failed: {error}", file=sys.stderr)
        return 1

    if created:
        print(f"Created {len(created)} local development secret files.")
    else:
        print("Local development secret files already exist.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
