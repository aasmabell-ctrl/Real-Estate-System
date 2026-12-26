# T45 internal security and event protocol proposal

For owner review. The proposed values below apply to the first four services and the gateway. The [API guide](API.md) describes the operations and event catalogue. The approved baseline is [ADR-031](DECISIONS.md#adr-031--approved-api-baseline-consolidated).

## Internal credentials

Use a short-lived signed JWT in the internal Authorization bearer header. Each issuer signs with its own Ed25519 key using EdDSA. Receivers pin the algorithm and trusted public keys by issuer and key ID. Reject unknown keys and any key URL supplied by a caller.

Require issuer, single receiving-service audience, caller identity, issue and expiry times, unique credential ID and an exact operation scope. Propose a 60-second lifetime and at most five seconds of clock tolerance. The gateway includes the authenticated landlord UUID for delegated reads. Workers use their own service identity. Browser authentication stays session-based.

The receiving service binds the calling service to the verified issuer and its registered key. Only the gateway may assert a delegated landlord UUID, which is separate from the calling service. Require both the service permission and the landlord's permission for delegated reads. Tenancy alone may request activation settlement evidence from Finance. Notifications may retrieve only the records it needs for the named delivery. An event credential identifies the publisher, target consumer and allowed event type. The receiver checks the authenticated publisher against the envelope and catalogue.

Consume each credential ID once per issuer and audience, atomically across receiver instances. Retain the ID through expiry plus clock tolerance. A retry uses a fresh credential and preserves the original event or idempotency key. Reject a repeated credential as invalid.

## Key custody

Keep private signing keys in service-specific secret mounts outside source control. Publish replacement verification keys before switching signers. Keep the previous public key until all old credentials expire plus the accepted clock tolerance, then remove it. Revoke compromised keys immediately and reject their credentials. Record rotations without recording key material.

Use separate service-owned encryption keys for sensitive fields. Propose authenticated encryption with AES-256-GCM, a fresh nonce per encryption and a key version stored with the ciphertext. Keep wrapping keys separate from the database. Rotate by writing with the new version and migrating existing records with verification. Retain old decryption keys until recovery tests confirm that required backups remain readable.

## Event processing and recovery

Start with schema version 1. Validate the complete envelope and payload against the local catalogue. Reject unsupported versions before processing. Introduce breaking changes under a new version after consumers support it.

Each publisher increments the affected record's event revision in the same transaction as its outbox entry. Consumers track revisions by publisher, aggregate type and UUID. Deduplicate by publisher and event UUID. Preserve correlation and causation on retries.

Propose a separate contiguous delivery sequence per publisher, aggregate and consumer, allocated only for events addressed to that consumer. A jump in aggregate revision alone does not establish a missed delivery. For example, Finance receives ContractApproved and Notifications receives SigningRequested for the same contract version. A gap in the consumer's delivery sequence requires reconciliation with the publisher's delivery history before advancing. Preserve earlier distinct actions in sequence, even when a later projection already exists. Retries reuse the original sequence.

Allocate the sequence and persist the delivery record in the outbox transaction. Send the sequence as separate delivery metadata alongside the unchanged envelope. Bind the sequence, consumer, event ID and digest of the exact message bytes to the signed delivery credential. Verify the binding before processing. Reject a reused sequence with a different event or a reused event with a different sequence. Persist the consumer checkpoint, inbox record and local effects atomically. Acknowledge only after commit.

Restrict workers to their own service and job type. The landlord may request an audited retry of a failed delivery to one authorised consumer. Preserve the original event ID and payload. Reconcile uncertain email delivery before retrying. A replay cannot create a second financial entry or receipt.

Keep deduplication records for at least the entire permitted replay window. Until retention is approved, disable automatic purges and limit replay to events with intact deduplication history. Production retention periods require the separate privacy decision.

## Activation and failures

Tenancy coordinates activation. After signing and archiving, it checks both initial obligations directly with Finance. Use the returned settlement revision as evidence and recheck stale evidence before proceeding. A failed check leaves activation pending. After activation, Finance retries subsequent billing idempotently against the tenancy and term. A failed notification never reverses a confirmed payment.

### Proposed activation decision protocol

1. Tenancy persists a unique activation attempt UUID for the tenancy and contract version before contacting Finance. Only one attempt may be pending for that tenancy.
2. Finance serializes the settlement check and reservation with reversals against the same obligations. It records the attempt UUID and settlement revision durably. A competing reversal waits for resolution. A repeated request returns the existing outcome.
3. Tenancy locks the attempt and records exactly one terminal outcome. A pending attempt with matching evidence and completed signing may commit activation and its outbox event atomically. Cancellation records an irreversible abort under the same lock. A late worker cannot activate an aborted attempt.
4. Finance releases the reservation only after verifying the durable outcome with Tenancy. Expiry triggers reconciliation, never automatic release. If the attempt is pending, Finance requests cancellation and waits for the resulting terminal decision. If Tenancy is unavailable, keep the hold, retry and alert the landlord. A lost acknowledgement is recovered by querying the same attempt UUID.

Bind the evidence to the attempt UUID, tenancy UUID, contract version UUID, both obligation UUIDs and their settlement revision. Finance serializes every mutation that can invalidate settlement under the same obligation locks. If a reversal wins first, the settlement check uses the revised balances. A failed check closes the Tenancy attempt as aborted before a new attempt can begin.

Finance retains a terminal record for each attempt, including cancellations received before a reservation. Under the same attempt lock, a delayed reservation or duplicate after release returns the terminal outcome without creating another hold. Tenancy sends cancellation even when the original reservation response was lost. If reservation arrives first, Finance reconciles the durable outcome before releasing it.

The owner must decide how to handle a reversal after activation. Until then, flag it for manual review without automatically changing tenancy status. The proposed hold can extend during an outage.

### Required verification

- Reject an untrusted issuer, mismatched caller, unauthorised delegation, expired credential, revoked key and reused credential ID. Verify rotation at the clock-tolerance boundary.
- Deliver a filtered revision gap and a genuine missing delivery. Only the missing delivery requires recovery. Verify that distinct earlier actions are preserved.
- Expire a pending attempt before commit, cancel it and retry the stale worker. Verify no activation follows release.
- Crash after activation commits but before acknowledgement. Recover the committed outcome and verify duplicate completion produces one activation and one outbox event.
- Race a reversal against reservation creation and cancellation. Verify the reversal cannot invalidate a pending settlement check.
- Cancel before reservation, retry after release, and let a reversal win first. Verify no stale hold is recreated and an unsuccessful settlement check closes the attempt.
- Send one event to two consumers with different sequence histories. Test out-of-order arrival, tampered metadata, conflicting sequence reuse, a crash before checkpoint commit and duplicate delivery after commit.

Return the documented safe error code and correlation ID. Omit credentials, personal details, raw payloads, SQL and stack traces from responses and routine logs.
