# DASSO API and events — draft for review

This contract-only slice proposes four read operations and the initial event catalogue. It follows [ADR-031](DECISIONS.md#adr-031--approved-api-baseline-consolidated), the [SRS](SRS.md) and the [architecture](ARCHITECTURE.md#business-event-architecture). The routes below are proposals. Identity implements private browser authentication under `/api/v1/auth/`. See the [authentication guide](../services/identity/AUTHENTICATION.md).

## Implemented job polling

The landlord can use `GET /api/v1/jobs/{service}/{uuid}` with an authenticated session and Identity’s `delivery.view_job` permission. The response contains `service`, `jobId` and `status`. Identity uses a single-use pass for remote polling. Each service exposes private readiness at `GET /health/ready/`. See the [monitoring guide](../services/service_passes/README.md#monitoring-and-audit).

## Read operations

The [draft gateway specification](../contracts/openapi/gateway.yaml) proposes these paths under `/api/v1`. Each would map to the same suffix under `/internal/v1` in its owning service. Caddy routes browser authentication under `/api/v1/auth/`. Single-use passes cover private `GET /internal/v1/health/live/` and signed `POST /internal/v1/events/` to Finance and Notifications. See the [service pass guide](../services/service_passes/README.md).

| Owner | GET suffix | Result |
|---|---|---|
| [Identity](../contracts/openapi/identity.yaml) | /session | Current landlord UUID and preferred language |
| [Tenancy](../contracts/openapi/tenancy.yaml) | /tenants/{tenantId} | Tenant UUID and preferred language |
| [Finance](../contracts/openapi/finance.yaml) | /obligations/{obligationId} | Obligation UUID and outstanding whole FCFA |
| [Notifications](../contracts/openapi/notifications.yaml) | /notifications/{notificationId} | Notification UUID and delivery state |

Under the proposed read design, the gateway would check the landlord session, strip client identity headers and forward a signed credential limited to the intended service and operation. The owning service would check scope and resource access. Missing or invalid authentication returns 401, insufficient scope 403, unavailable records 404 and unavailable services 503. Errors carry a safe code, message and correlation UUID. No credentials, tenant details or internal traces belong in errors.

Identity uses Django’s default `sessionid` cookie. Forwarding the proposed business reads requires separate route and permission decisions. The approved defaults for future collections are 20 items and a maximum of 100. State changes require explicit actions, applicable idempotency checks and browser CSRF protection.

### Proposed access and error handling

For internal reads and event delivery the receiver verifies the issuer, intended audience, signature, expiry, caller identity and permission for the specific operation. For event delivery the verified publisher must match sourceService. A valid credential for another service cannot authorise a request here.

| Condition | Proposed response and safe code |
|---|---|
| Missing, expired, invalid or wrong-audience credential | 401 AUTHENTICATION_REQUIRED |
| Authenticated caller lacks operation scope or claims another publisher | 403 ACCESS_DENIED |
| Malformed UUID | 400 INVALID_IDENTIFIER |
| Missing or inaccessible record | 404 RESOURCE_UNAVAILABLE |
| Request limit exceeded | 429 RATE_LIMITED |
| Dependency unavailable | 503 SERVICE_UNAVAILABLE |

Return private, no-store responses. The proposed resource policy conceals whether an inaccessible record exists. Rate thresholds and credential mechanics remain open.

### Additional reads needed for event processing

The four views above cannot supply the following information. These dependencies require separate internal contracts and permission checks before integration.

| Caller | Owner | Purpose and minimum data |
|---|---|---|
| Finance | Tenancy | Resolve the exact approved contract version by UUID. Retrieve the tenancy, tenant reference, effective dates and agreed financial terms for obligation generation. |
| Tenancy | Finance | Check activation eligibility using the tenancy UUID, initial rent and deposit obligation IDs, confirmed allocations and remaining balances. |
| Notifications | Tenancy | Resolve the tenant's delivery address and language for the specific notice. |
| Notifications | Identity | Resolve the sole landlord's delivery address and language. |
| Notifications | Finance | Retrieve the issued receipt by UUID and verify its payment and recipient association before delivery. |
| Notifications | Tenancy | Retrieve the approved agreement and purpose-specific signing instructions for the nominated tenant and version. |

Finance must match the approved version to the tenancy before applying terms. Activation starts subsequent billing. It must preserve the initial rent and deposit obligations already established at signing.

## Event delivery

Validate the complete message against [EventEnvelope](../contracts/events/v1/EventEnvelope.json) with the sibling schemas registered locally by their IDs. The IDs identify schemas without requiring network access. Each event definition constrains the publisher and payload. The proposed version is 1. The originating operation sets a correlation UUID and a derived event also carries its cause's UUID. The aggregate UUID and version identify the affected record and its revision.

| Publisher | Event | Consumer | Purpose |
|---|---|---|---|
| Tenancy | TenantUpdated | Finance, Notifications | Refresh the tenant reference |
| Tenancy | ContractApproved | Finance | Identify the approved version for financial setup |
| Tenancy | SigningRequested | Notifications | Send instructions for the specified version |
| Tenancy | ContractSigned | Notifications | Notify parties of completed signing |
| Tenancy | TenancyActivated | Finance | Establish subsequent obligations from the effective date |
| Tenancy | TenancyRenewed | Finance | Update terms under the existing tenancy UUID |
| Tenancy | TenancyTerminated | Finance | Reconcile obligations against the effective date |
| Finance | PaymentConfirmed | Notifications | Notify the tenant and the sole landlord of the confirmed payment |
| Finance | ReceiptGenerated | Notifications | Deliver the issued receipt |
| Finance | PaymentReminderRequested | Notifications | Identify the obligation for a reminder |
| Finance | DepositRefunded | Notifications | Identify the refund transaction |

The publisher records the change and outbox entry atomically. Delivery is at least once, tracked per consumer. A consumer acknowledges only after durable acceptance and deduplicates by event UUID. The message carries references only. Access to further details requires an authorised owner-service operation. A signed-page upload alone cannot establish execution. A payment confirmation alone cannot establish activation.

### Proposed event consistency checks

The aggregate ID must equal the indicated payload field. The publisher records the revision of that entity with the outbox entry in the same transaction. The revision tracks changes to the entity independently of the schema version. The following mapping is proposed for review.

| Event | Aggregate type | Payload field |
|---|---|---|
| TenantUpdated | Tenant | tenantId |
| ContractApproved, SigningRequested, ContractSigned | ContractVersion | contractVersionId |
| TenancyActivated, TenancyRenewed, TenancyTerminated | Tenancy | tenancyId |
| PaymentConfirmed | Payment | paymentId |
| ReceiptGenerated | Receipt | receiptId |
| PaymentReminderRequested | Obligation | obligationId |
| DepositRefunded | DepositTransaction | depositTransactionId |

For an event caused by another event, require causationId equal to the triggering event's ID and preserve its correlation ID. A direct landlord action can start a chain without a parent. Replays preserve the event ID. Consumers must avoid overwriting newer projections and reconcile missing revisions before advancing. The exact revision counters, replay permissions and retention period need T45 review.

## Decisions before finalization

Tenancy may emit TenancyActivated only after the landlord verifies the tenant's signature, completes or records the landlord signature, and archives the complete agreement and signed pages. Finance must also confirm full allocation of both initial rent and the security deposit for that tenancy. A partial allocation or unallocated credit cannot satisfy either obligation. The earlier exception for separate communal charges needs owner clarification for inclusive rent. Confirm how Finance proves settlement if an included component remains unpaid.

Tenancy checks settlement directly with Finance before emitting TenancyActivated. Finance must return the two obligations for the same tenancy, with confirmed allocations covering each amount and zero outstanding balances. If either obligation is missing, the response is inconsistent, or Finance is unavailable, Tenancy leaves activation pending. A payment notice cannot substitute for this check.

Notifications resolves the tenant and the sole landlord through authorised records. PaymentConfirmed carries payment and tenancy references. ReceiptGenerated remains the trigger for issuing the receipt notification.

The [T45 proposal](T45_PROTOCOL_PROPOSAL.md) covers the remaining credential, ordering, replay, retention and recovery decisions. Billing exceptions, historical imports and communal reminder scheduling remain outside this slice.

## Fictional acceptance scenarios

Use fictional UUIDs throughout. These cases specify expected behavior for future implementations.

| Scenario | Expected outcome |
|---|---|
| A signed-in landlord reads an obligation with 75,000 FCFA outstanding | 200 with the matching UUID and integer 75000 |
| An anonymous caller supplies a forged landlord header | 401 without any record data |
| An expired or wrongly signed internal credential is used for any read or event delivery | 401 without processing |
| A valid Finance credential claims Tenancy as publisher | 403 without acknowledging the event |
| A permitted caller requests another user's inaccessible record | 404 with the same error shape as an absent record |
| A caller supplies a malformed UUID or exceeds the configured limit | 400 or 429 respectively, with a safe error and no cached response |
| A credential intended for Finance is presented to Tenancy | 401 because the intended audience is wrong |
| Finance calls Tenancy with a valid Tenancy-audience credential lacking read scope | 403 because the verified caller lacks permission |
| A permitted caller requests an absent notification | 404 with a correlation UUID |
| A receipt event is delivered twice with the same event UUID | One logical notification |
| A payment event names Tenancy as publisher or includes an email address | Reject the message before processing |
| A tenant uploads a page before landlord verification | No ContractSigned or TenancyActivated event |
| The tenant signature is verified and both obligations are settled, but the landlord signature or archive is missing | No TenancyActivated event |
| Signing is complete and archived, but initial rent is only partly allocated | No TenancyActivated event |
| Signing is complete and archived, but the deposit is only partly allocated | No TenancyActivated event |
| Signing is complete and archived, and initial rent and deposit are fully allocated | The tenancy is eligible for activation |
| Signing is complete and archived, but an included communal component remains unpaid | Owner decision required on settlement evidence and the earlier separate-charge exception |
| Finance is unavailable or returns settlement evidence for another tenancy | Keep activation pending and emit no TenancyActivated event |
| Finance confirms a payment and the event is retried | Maintain one logical notification per authorised recipient. Reconcile an ambiguous provider result before retrying delivery. |
| A renewal repeats the tenancy UUID | Preserve the tenancy and avoid duplicate initial obligations |
