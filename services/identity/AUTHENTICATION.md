# T05 local Identity authentication

The Identity service exposes the following Allauth 65.23.3 browser operations
under `/api/v1/auth/` on its private service interface. These are native
Allauth responses. The proposed gateway profile read remains separate.

| Method | Path | Purpose |
|---|---|---|
| GET | session | Inspect authentication and obtain the CSRF cookie |
| DELETE | session | End the current session |
| POST | login | Submit email and password |
| POST | 2fa/authenticate | Submit a TOTP or single-use recovery code |
| POST | password/request | Request a recovery code by email |
| POST | password/reset | Submit the code as key and the new password |

Use HTTPS and send the CSRF cookie value in X-CSRFToken on writes. Refresh
the token after login. A 401 with a pending MFA flow requires a second factor.
The session cookie is secure, HttpOnly and SameSite=Lax. Sessions expire
after one hour. A password reset invalidates earlier authenticated sessions.
Unknown addresses receive the same response without sending mail. The reset
challenge is bound to the password state at issuance. Completion locks the
account and checks that state before writing. A competing reset receives 409
after the first change commits. Request a new code after a password change.

Use fictional data. Before enrollment, provision a stable, independent Fernet
key in a private file and point MFA_ENCRYPTION_KEY_FILE at it. Keep it outside
source control and back it up securely. The key is required for MFA. Use a
stable Django secret as well. Apply migrations to the isolated Identity DB.
Run `python manage.py provision_landlord` only from a private terminal without
recording or logging output. Verify ownership of the email out of band first.
The command displays the setup key and recovery codes once. Store them securely.

The development mail backend keeps messages in memory. Tests exercise recovery
without sending mail. Real delivery requires an approved mail configuration.
The local rate limiter uses a single-process cache. Shared enforcement and
trusted client IP handling must be verified before multi-worker operation.
Caddy forwards the exact methods and paths listed above. The default local
HTTP listener supports route checks. Use HTTPS for secure browser cookies.

Run `uv run --locked pytest --reuse-db` with the database variables pointing
to a disposable PostgreSQL instance and a pre-created test database named
`test_<DB_NAME>`, owned by a restricted role. See the Identity CI step.
