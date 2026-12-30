# T01 — Documentation reconciliation and gap register

**Version:** 1.0, 22 December 2026

**Status:** In progress; independent verification and owner acceptance pending.

**Baseline:** Git commit `c4500508d7b7b0228597949008469df86ffd27e6` (`docs: add workflow and reconcile project guidance`). This register and reconciliation were prepared on top of that baseline and are now published on `origin/main` in [commit `917b518`](https://github.com/aasmabell-ctrl/Real-Estate-System/commit/917b518a0d65bac2800499da2923e27c3d1d0cd7).
**Authority:** [roadmap](PROJECT_ROADMAP.md), [SRS](SRS.md), [architecture](ARCHITECTURE.md), [decisions](DECISIONS.md), [database design](DATABASE.md) and the owner's T01 confirmation of 22 December 2026. Dates below are the existing roadmap targets, not evidence of completion.

## Reconciliation outcomes

| Item | Evidence / status |
|---|---|
| Repository instructions | [AGENTS.md](../AGENTS.md) exists. Earlier missing-file references were stale. |
| API decision history | [ADR-031](DECISIONS.md#adr-031--approved-api-baseline-consolidated) is the owner-approved consolidated replacement. Recovery of the original grouping of 12 is not required. Initial drafts are available for review. |
| API type generation | openapi-typescript is approved, not merely recommended. |
| Repository visibility | GitHub metadata on 22 December 2026 identifies `aasmabell-ctrl/Real-Estate-System` as public. The application is intended for private use; no visibility change was made. |
| Signing and uploads | Physical signing remains independent of Documenso; tenant signing links last seven days and can be revoked or regenerated; permitted uploads are PDF, JPEG and PNG up to 20 MB. An upload alone does not establish execution. |
| Business rules | The owner directed use of the A02 charging terms for new agreements. See [ADR-032](DECISIONS.md#adr-032--inclusive-rent-and-communal-charges). Preserve historical signed terms. |

## Outstanding documentation deliverables

The initial [API draft](API.md) covers four reads and the event catalogue. The [T45 proposal](T45_PROTOCOL_PROPOSAL.md) awaits owner review. CI passed on the draft scope. Further interfaces and acceptance scenarios remain open. See [commit 5293509](https://github.com/aasmabell-ctrl/Real-Estate-System/commit/529350995bd1e35d8521d9516fb8cfb0dbff7013) and [CI run 51971486602](https://github.com/aasmabell-ctrl/Real-Estate-System/actions/runs/51971486602).

| Priority | Deliverable | Owner / affected tasks | Needed by / impact |
|---|---|---|---|
| High | `docs/API.md` and supporting API documentation | Technical Lead; T01 tracks, T02 foundation, T04 contract validation, T05–T08 and domain implementation | Establish and approve relevant interface contracts before dependent API implementation and CI validation. Independent project scaffolding may be planned separately. |
| High | OpenAPI 3.0.3 specifications for identity, tenancy, finance, notifications and gateway | Technical Lead; T04, T06, T09–T37 | Needed before contract-first endpoint implementation, type generation and contract checks for the affected interfaces. |
| High | Versioned business-event schemas and standard event envelope | Technical Lead; T04, T07, T22, T30–T31, T35 | Needed before implementing and validating affected event integrations. |
| High | API acceptance scenarios | Technical Lead with independent Testing; T04, T06, T37 | Needed for corresponding API verification; preserve existing SRS/UAT requirements. |

## Decisions still open

For new agreements, confirm how to transition from historical terms at renewal or cutover. Preserve the signed schedule, deposit and recorded balances. Resolve how to treat signing before commencement, early termination and any outstanding included amounts before applying adjustments. T44 and T46 own these questions.

The following remain open; proposed implementations are not owner-approved decisions. “Defer” means only unrelated work may proceed, and does not waive the specified gate.

| Decision | Affected service / requirements | Dependent roadmap tasks / existing target | Effect |
|---|---|---|---|
| Irregular periods, early termination and same-month turnover | Finance and Tenancy | T44, A12, T21–T23 | Confirm how to handle partial periods and adjustments. The regular instalments already include charges. |
| Month-end anniversaries on 29th–31st | Tenancy and Finance; BR-001, BR-003, FR-CON-001, FR-BILL-001 | T44 by 24 Dec; T13, T21–T23 | Blocks affected date calculations, not unrelated foundation work. |
| Activation and settlement evidence | Tenancy and Finance | T46, T13, T18–T20, T35 | Preserve signing and full allocation of initial rent and deposit. Confirm how to handle an unpaid included component and reconcile the earlier separate-charge exception. |
| Partial allocations and reporting | Finance | A12, T21, T24, T51 | Decide whether to track a single obligation or linked components, how to allocate partial receipts and how to display balances without double counting. |
| Earned-income recognition and partial-month rounding | Finance; FR-FIN-001 and financial requirements | T51 by 1 Mar; T33–T34 | Blocks affected profitability calculations and reports; cash receipt tracking can be separate. |
| Historical opening-balance reconciliation | Tenancy and Finance; FR-HIST-001, FR-FIN-001 | T46 by 12 Jan; T35–T36 and A21 by 13 Mar | Blocks affected import/production onboarding until reconciled; not basic scaffolding. |
| Internal credential format, signing algorithm and expiry | Identity/Gateway and all services; FR-AUTH-001, NFR-001 | T45 by 31 Dec; T06–T07 and service integration | Blocks the affected internal authentication implementation, not isolated scaffolding. |
| Credential and encryption key storage/rotation | Identity/Gateway and sensitive-data owners; NFR-001, FR-TEN-001 | T45 by 31 Dec; T10, T17, T39 | Blocks affected secure handling and real-data use; no production tenant data without approved controls. |
| Saga ownership, coordination, compensation and recovery | Tenancy, Finance and Notifications; NFR-002 | T45 and T46; T07, T20, T22, T35 | Blocks affected distributed workflows; isolated local transactions can be designed separately. |
| Communal reminder treatment under inclusive rent | Finance and Notifications; FR-NOT-001, BR-004 | A17/T50 by 24 Feb; T30–T32 | Confirm whether separate notices are needed and avoid duplicate demands; rent reminders remain governed by the approved schedule. |
| Retention periods and lawful deletion | All services, especially Tenancy and Finance; NFR-008, FR-TEN-001 | T38/T52 and A23 by 18 Mar; T10, T35, T39–T42 | Blocks final retention/deletion policy and production data handling; archival alone is not proof of compliance. |

Other previously documented open items, including VPS/domain, backup and restoration policy, legal contract wording, Documenso licensing and Cameroonian compliance, remain in the [roadmap decision register](PROJECT_ROADMAP.md#81-decision-register--do-not-silently-invent-business-rules). Do not close them based on this confirmation.

## Validation and limitations

- The original baseline working tree was clean; the listed baseline predates the reconciliation and foundation commit.
- GitHub connector metadata confirmed repository ownership and public visibility. The later Git event verification confirmed `917b518` on both local `main` and `origin/main`; publication does not grant deployment authority.
- At the original T01 baseline, tracked-file inventory and documentation comparisons found no service code, API contracts or event schemas. Commit `917b518` subsequently added the T02/T03 service foundation; Commit `5293509` added the initial technical drafts.
- A pattern search across the three locally available commit snapshots found no matches for selected private-key, GitHub token, OpenAI-style token and AWS access-key formats. This is **not** a comprehensive secret scan; unrecognized credentials, binary content, inaccessible refs or history, and contextual personal information may be missed. The tracked Markdown email-pattern matches inspected in the baseline were fictional `example.com` examples. The public documentation includes property and financial planning information; this is not a complete privacy or legal assessment.
- An automated relative-link and heading-anchor check examined 18 Markdown files and reported no candidate broken links. It excludes fenced code and external URLs and is not a full Markdown-rendering test. Targeted searches checked the formerly stale decisions and upload/link rules. No application, database, API or deployment tests are implied.

## T01 and T02 gates

T01 remains in progress until this reconciliation and gap record receive the project's required independent verification and owner acceptance. Commit and push are recorded separately and do not prove those gates. T02 was separately authorised and its foundation is included in `917b518`; outstanding endpoint and event decisions still block their affected work, while confirmed business rules and unrelated foundation design need not be reopened.
