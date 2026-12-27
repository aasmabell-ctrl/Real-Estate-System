# Internal service passes

Each receiver runs `python manage.py migrate service_passes` against its own
database. Configure `SERVICE_PASS_PUBLIC_KEYS_FILE` with a JSON object mapping
trusted service names to their distinct Ed25519 public keys in PEM format.
For disposable tests the same JSON can be supplied in `SERVICE_PASS_PUBLIC_KEYS`.
An empty trust map rejects every pass. Keep private keys with their issuer only.

The sole action is `health.live` on private GET `/internal/v1/health/live/`.
Use `service_passes.credentials.issue(private_key, audience, request_id)` with
an Ed25519 private key and a UUID. Send the result as a Bearer credential and
the UUID in `X-Request-ID`. Retry with a fresh pass and the same request ID.
The receiver records the issuer and token ID under a database uniqueness
constraint. The request ID alone grants no access or business idempotency.
Keep clocks synchronized. Never log credentials. Expired replay records are
retained pending a retention policy.

Run `python scripts/verify_service_passes.py` only against a disposable Compose
project. It migrates all four databases, creates temporary receivers and uses
ephemeral keys. The local HTTP check uses fictional data on private networks.
Browser access remains session-based. This check covers no business endpoints,
event delivery or production key provisioning.
