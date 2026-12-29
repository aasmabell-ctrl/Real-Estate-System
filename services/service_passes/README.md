# Internal service passes

Each receiver runs `python manage.py migrate service_passes` against its own
database. Configure `SERVICE_PASS_PUBLIC_KEYS_FILE` with a JSON object mapping
trusted service names to their distinct Ed25519 public keys in PEM format.
For disposable tests the same JSON can be supplied in `SERVICE_PASS_PUBLIC_KEYS`.
An empty trust map rejects every pass. Keep private keys with their issuer only.

For liveness the action is `health.live` on private GET `/internal/v1/health/live/`.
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
Browser access remains session-based. The separate event check is described below.

## Event delivery and jobs

Apply `python manage.py migrate delivery` in each service's own database.
The v1 catalogue is loaded from `contracts/events/v1` and copied into each
image at build time. Tenancy and Finance can publish. Finance and Notifications
receive private POSTs at `/internal/v1/events/`. The gateway denies this path.
A publisher needs its own Ed25519 PEM at `SERVICE_PASS_PRIVATE_KEY_FILE`.
The receiver pins the issuer's public key and verifies the key ID, event type,
event ID, receiving service, delivery sequence and digest of the exact bytes.
Use fictional data in development. Production key provisioning is separate.

Call `delivery.events.publish` via `service_passes.delivery.events` inside the
transaction that changes the record and increments its revision. Supply the
parent event for derived messages. A delivery sequence advances only for
addressed consumers. A missing predecessor blocks that stream. For a gap,
compare the consumer's checkpoint and inbox with the publisher's delivery
history. Reconcile the missing entry before advancing. Do not edit a sequence
or discard inbox history. There is no automatic purge.

The foundation stores the accepted message and checkpoint together. Register
local transactional callbacks in `EVENT_HANDLERS` by event type when implementing
domain effects. Without a handler the acknowledgement means durable receipt
only. Register local database-only jobs in `JOB_HANDLERS` by kind. Use
`events.once` for a requester, operation and key with a stable JSON fingerprint
and a UUID result. External actions need their own reconciliation and
idempotency before being retried.

Run `python manage.py run_jobs delivery --limit 50` from cron on each publisher.
Use one registered job kind per invocation. A worker leases a job for 60 seconds.
After five unsuccessful attempts the job is failed. Inspect safe error codes with
`run_jobs delivery --failed`. Only a trusted local operator acting on an
authenticated landlord request may run `run_jobs delivery --retry JOB_UUID
--actor LANDLORD_UUID`. The configured `RETRY_LANDLORD_ID` must match. The CLI
checks the reference, not the person's identity. Leave this setting empty
until that trusted process is in place. A retry is audited and targets one
failed job with the original bytes. Reconcile uncertain external effects first.

Run `python scripts/verify_event_delivery.py` on a fresh disposable Compose
project only. It applies migrations, recreates receivers with a fictional trust
map, sends two events to two consumers and simulates a lost acknowledgement
followed by a restart. Remove the test stack and volume afterwards.

## Monitoring and audit

Apply `python manage.py migrate` locally in each service before using monitoring.
Private GET `/health/ready/` checks the local job, audit and pass tables and
returns only `ok` or `unavailable` (503). Liveness remains database-independent.
Readiness covers these local dependencies, with no external provider checks.

Grant `delivery.view_job` in Identity only to the authorised landlord. The
session-authenticated GET `/api/v1/jobs/{service}/{uuid}` returns the service,
job ID and status. The permission covers all jobs in this single-landlord
system. A missing session returns 401, insufficient permission 403, and
a missing job in the selected service 404. Remote polling requires Identity's
`SERVICE_PASS_PRIVATE_KEY_FILE` and its public key in each receiver's trust
map. The single-use `jobs.read` pass binds the target, job and correlation ID.
Only Identity can invoke private `/internal/v1/jobs/{uuid}`.

Each service records local audit actions with timestamps and restricted actor
and resource references. There is no audit endpoint or default audit model
permission. Restrict database access to authorised operators. JSON application
logs carry only service, action, outcome and correlation UUID. The gateway
generates a new correlation UUID and the receiver uses the authenticated value.
Events use their validated envelope correlation ID. Browser headers cannot set
the trace. Keep raw access logs disabled and protect audit data and backups.

Run `python scripts/verify_monitoring.py` only on a fresh disposable stack.
It migrates databases, recreates Finance with fictional trust settings,
creates a fictional account and job and checks both audit records.
