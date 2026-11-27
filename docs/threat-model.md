# RuleTrace — Threat Model

Method: STRIDE for security, LINDDUN-style analysis for privacy, plus an explicit reliability/failure-mode table. Scope covers the v1 design in `architecture.md`, `database-design.md`, and `api-specification.md`.

Status: design baseline plus implemented prototype. Ratings are qualitative judgements for prioritisation, **not measured statistics**.

---

## 1. What we are protecting

### 1.1 Assets

| ID | Asset | Why it matters | Impact if compromised |
|---|---|---|---|
| AS1 | Integrity of published rules and changes | The entire product claim is "this is what the official document says" | Wrong rules mislead applicants; reputational and possible legal exposure |
| AS2 | Evidence chain (quotes, page refs, offsets, raw documents) | The only defence against "you made this up" | Loss of accountability; unverifiable claims |
| AS3 | Historical document archive | Non-negotiable requirement; needed to prove what a document said when | Irrecoverable loss of provenance |
| AS4 | Publication gate and review decisions | Prevents unverified content going public | Unverified content published as if official |
| AS5 | Reviewer accounts and sessions | Privileged ability to change what the public sees | Targeted disinformation, mass approval |
| AS6 | Applicant profile data (self-declared facts) | Sensitive personal data (income, category, disability, state) | Privacy harm, discrimination, DPDP breach |
| AS7 | Subscriber emails | Direct marketing / phishing target | Spam, phishing, reputational harm |
| AS8 | Audit log | Dispute resolution and insider accountability | Undetectable tampering |
| AS9 | Service credentials (DB, storage, IdP, email provider) | Full compromise of the above | Total loss |
| AS10 | Source allowlist and fetch policy | Prevents fetching attacker-controlled "official" documents | Injection of fabricated notifications |

### 1.2 Actors

| Actor | Trust | Notes |
|---|---|---|
| Anonymous public reader | Untrusted | May scrape, fuzz, attempt enumeration |
| Applicant submitting a preview profile | Untrusted, privacy-sensitive | Data is self-declared, must not persist by default |
| Reviewer / verifier / publisher | Semi-trusted insider | Highest-value target; may make mistakes or act maliciously |
| Intake operator | Semi-trusted insider | Can add sources (attack surface for SSRF/content injection) |
| Admin | Trusted but audited | Cannot bypass publication gate |
| Upstream government site | Untrusted content, trusted-ish identity | May be compromised or typo-squatted |
| Worker / queue | Trusted service within network boundary | Sandboxed for parsing |
| External email provider | Processor | Receives subscriber emails |
| Attacker (external) | Untrusted | Opportunistic and targeted |
| Attacker (insider) | Untrusted intent, trusted access | Highest severity scenarios |

### 1.3 Trust boundaries

```mermaid
flowchart TB
  subgraph Internet
    U[Public readers]
    G[Government sources]
    A[Attacker]
  end
  subgraph Edge
    P[Reverse proxy / WAF / TLS]
  end
  subgraph AppNetwork
    API[FastAPI app]
    RV[Review console SPA]
  end
  subgraph WorkerNetwork
    W[Fetch worker]
    X[Extraction sandbox - no egress]
  end
  subgraph Data
    DB[(PostgreSQL)]
    R[(Redis)]
    O[(Object storage)]
  end
  U --> P --> API
  RV --> P
  G --> W
  A -.-> P
  A -.-> G
  W --> O
  W --> DB
  X --> O
  API --> DB
  API --> R
  API --> O
```

Boundaries that require explicit controls: Internet→Edge (TLS, rate limits, WAF), Edge→API (authn), API→DB (least-privilege role), Fetch worker→Internet (allowlist + egress proxy), Extraction sandbox→everything (no network, no DB creds), Review console→API (OIDC+MFA+CSRF), Operator→infra (separate credentials).

---

## 2. Security threats (STRIDE)

Ratings: L/M/H for likelihood and impact; "Residual" after the stated mitigations.

### 2.1 Spoofing

| ID | Threat | L | I | Mitigations | Residual |
|---|---|---|---|---|---|
| S1 | Attacker registers a look-alike domain and gets it added as a source | M | H | Manual source registration only; `allowed_domains` reviewed by a verifier; TLS issuer + domain ownership check recorded; admin activation after dry-run; `source_check` history; public "source verified" provenance | L–M |
| S2 | Reviewer account takeover via phishing | M | H | OIDC with org IdP, MFA mandatory for privileged roles, 15-min tokens, session revocation, anomaly alerts on unusual publish patterns, no shared accounts | M |
| S3 | Session fixation / token theft in review console | L | H | PKCE, tokens in memory (not localStorage), `HttpOnly` refresh cookie with `SameSite=Strict`, strict CSP, short lifetimes, server-side session record | L |
| S4 | Service impersonation on internal API | L | H | mTLS client certs + HMAC request signing with timestamp window; internal API not internet-routable | L |
| S5 | Email sender spoofing of RuleTrace digests | M | M | SPF, DKIM, DMARC with `p=reject`; digests carry no action links that require credentials | L |

### 2.2 Tampering

| ID | Threat | L | I | Mitigations | Residual |
|---|---|---|---|---|---|
| T1 | Database write access used to alter a published rule | L | H | DB roles: app has limited DML, no UPDATE on immutable tables; append-only triggers; audit hash chain; nightly chain verification; PITR + restore drills; publish requires decision records | M (insider with DBA access remains a risk; mitigated by dual control on prod DB) |
| T2 | Evidence quote edited to support a false rule | M | H | Quote re-validated against stored page text on write, on publish, and nightly; `quote_sha256`; `validation_state='failed'` blocks publication; changes to evidence create new rows with audit events | L |
| T3 | Reviewer silently changes a threshold then approves own change | M | H | Rule edits create new revisions; four-eyes for threshold/date changes; same-reviewer second approval blocked by DB trigger; `review_decision` append-only with reason | L–M |
| T4 | Bucket object overwritten or deleted | L | H | Content-addressed keys, bucket versioning, object lock, separate write credentials for workers; checksum verification job; lifecycle policy forbids deletion of referenced objects | L |
| T5 | Audit log rows modified or deleted | L | H | Append-only table, no UPDATE/DELETE grants, hash chain with `prev_hash`, chain verification job, export to separate immutable store | L |
| T6 | Attacker-supplied PDF contains text designed to produce a false rule (e.g. hidden white text, layered content) | M | M | Extraction is human-reviewed; hidden-text detection heuristics (render mode 3, off-page coordinates, tiny font) flag `suspicious_hidden_text`; reviewer sees the rendered page alongside extracted text; only allowlisted sources accepted | M |
| T7 | Corrigendum paired with the wrong parent document, producing a false diff | M | M | `document_relationship` requires reviewer confirmation; unconfirmed relationships are not diffed; alignment review gate | L–M |
| T8 | Cache poisoning of public responses | L | M | CDN caches keyed on full query + `Vary`; no user-specific data in public responses; cache purge on publish; `Cache-Control` set by app only | L |

### 2.3 Repudiation

| ID | Threat | L | I | Mitigations | Residual |
|---|---|---|---|---|---|
| R1 | Reviewer denies approving a wrong rule | M | M | Immutable `review_decision` with `signature_hash` over decision payload; actor identity from IdP `sub`; audit chain; NTP-synced timestamps | L |
| R2 | Publisher denies initiating a withdrawal | L | M | `publication_event` + audit event with actor; reason mandatory | L |
| R3 | Dispute over what the document said at a given time | M | H | Immutable versions + content hashes + stored page text + archived raw artifact; timestamps of retrieval; ability to replay the exact view | L |

### 2.4 Information disclosure

| ID | Threat | L | I | Mitigations | Residual |
|---|---|---|---|---|---|
| I1 | Applicant profile facts exposed via API, logs, or cache | M | H | Preview requests not persisted; `no-store`; log scrubbing (no fact values); metrics exclude profile labels; saved profiles encrypted at rest and column-restricted; no third-party analytics | M |
| I2 | Profile re-identification from cohort aggregates | M | H | Cohort reports require `n ≥ threshold` (config, e.g. 20) or are suppressed; no cross-filtering that yields small cells; report builder blocks secondary breakdowns below threshold | L–M |
| I3 | Internal document text leaked before review (embargoed notifications) | L | M | Public API reads only verified/published views; review payloads `no-store`; no public "raw document" endpoint until publication | L |
| I4 | Secrets in logs, error responses, or crash dumps | M | H | Structured logging with allowlisted fields; exception handler returns generic codes; secret scanning in CI; no request bodies logged on profile endpoints | L |
| I5 | Reviewer email addresses exposed publicly | L | L | Public API exposes source/publisher only; reviewer identity shown as "verified by RuleTrace" without name, or name only with consent | L |
| I6 | Enumeration of unpublished change sets via id probing | L | L | UUIDv7 ids, 404 for unpublished regardless of existence, rate limits, no timing difference in not-found paths | L |
| I7 | Email list disclosure | L | M | Double opt-in, provider-side list isolation, unsubscribe tokens are HMAC-signed and single-purpose, no email in URLs | L |
| I8 | Metadata leakage via object storage URLs | M | M | No public bucket; signed short-lived URLs for reviewers; public evidence exposed only through API, not raw storage URLs | L |

### 2.5 Denial of service

| ID | Threat | L | I | Mitigations | Residual |
|---|---|---|---|---|---|
| D1 | Expensive PDF (thousands of pages, deeply nested objects) exhausts extraction workers | M | M | Size cap (e.g. 25 MB), page cap (e.g. 500) per document, per-job memory/CPU/time limits, heavy queue isolation, circuit breaker on repeated failures | L |
| D2 | PDF decompression/zip bomb or pathological xref | M | M | Sandboxed parser with limits, `ulimit`, no network, watchdog kill, quarantine artifact on failure | L |
| D3 | Impact preview endpoint abused to burn CPU or probe the rule corpus | M | M | Strict per-IP limits (10/min), 16 KiB body cap, single change set per request, typed facts only, evaluation of only changed rules, failure counting | L |
| D4 | Scraping of the public API | H | L | Rate limits, ETags, optional API keys, no bulk export of page text beyond per-page endpoints, `Retry-After` | L |
| D5 | Source site blocks or rate-limits RuleTrace | M | M | Per-source concurrency 1, jittered cadence, conditional GET, honest User-Agent with contact URL, backoff, no circumvention; source-level `blocked` state surfaced | M |
| D6 | Queue flooding via many new documents (real or malicious) | L | M | Per-source concurrency limits, queue depth alerting, priority lanes, dead-letter handling, admission control on manual intake | L |
| D7 | Credential-stuffing against the review console | M | M | IdP handles lockout/MFA; IP allowlist optional; alerting on failed auth spikes | L |

### 2.6 Elevation of privilege

| ID | Threat | L | I | Mitigations | Residual |
|---|---|---|---|---|---|
| E1 | IDOR on review endpoints (acting on another team's task) | M | H | Object-level authorization on every handler; deny-by-default route registry test; no client-supplied role claims trusted | L |
| E2 | Public user reaches review/internal endpoints | L | H | Separate route groups and auth dependencies; internal network isolation; route enumeration test | L |
| E3 | Mass assignment to change status (client sends `status: published`) | M | H | Write schemas exclude state fields; state transitions only via dedicated endpoints with gates; `expected_status` optimistic concurrency | L |
| E4 | SSRF via source registration or redirect | M | H | Domain allowlist, resolve-then-check (block RFC1918, loopback, link-local, metadata IPs), re-validate every redirect hop, egress proxy with allowlist, no arbitrary URL fetch endpoint | L |
| E5 | SQL injection | L | H | SQLAlchemy parameterised queries; no string-built SQL; DB role without DDL; code review checklist | L |
| E6 | XSS in review console via quoted document text | M | H | Treat all extracted text as untrusted; React escaping by default, no `dangerouslySetInnerHTML`; strict CSP (`script-src 'self'`, no `unsafe-inline`); PDF rendered in sandboxed viewer, not inline HTML | L |
| E7 | Dependency compromise (parser, framework, OCR) | M | H | Pinned versions + lockfiles, private mirror, SCA scanning in CI, sandboxed parsing, no post-install scripts in images, SBOM | M |
| E8 | Malicious PDF exploits PyMuPDF in-process | M | H | Extraction in a separate container with no network, read-only FS, non-root user, seccomp/AppArmor profile, memory cap, pinned library, minimal base image | L–M |

### 2.7 Prompt-injection / model-specific threats (only if LLM assist is enabled)

| ID | Threat | L | I | Mitigations | Residual |
|---|---|---|---|---|---|
| M1 | Document text contains instructions that manipulate an extraction model into emitting a fabricated rule | M | H | Assist output is a quarantined candidate only; verbatim-quote validation; never auto-published; reviewer sees the source page; assist disabled by default per source | M |
| M2 | Injected content causes the model to exfiltrate other documents or secrets | L | H | Assist call receives only the current page's text; no retrieval of other documents; no DB credentials in the assist path; outbound allowlist | L |
| M3 | Model silently changes numbers during paraphrase | M | H | Responses must include exact quote spans; any value not present verbatim in the quote is rejected; model output is never used to render public text (`statement.template` is deterministic) | M |
| M4 | Reviewer automation bias ("the model said so") | M | H | UI shows quote first, model suggestion second; assist confidence not displayed as authority; sampling audits; reviewer training | M |

---

## 3. Privacy analysis

### 3.1 Data inventory

| Data | Sensitivity | Purpose | Retention | Legal basis (to confirm with counsel) |
|---|---|---|---|---|
| Source registry and document archive | Public | Core product | Indefinite | Publicly available information; ToS/robots review per source |
| Reviewer identity, decisions | Internal | Accountability | ≥ 7 years | Legitimate interest / employment |
| Subscriber email | Personal | Change notifications | Until unsubscribe + 30 days | Consent (double opt-in) |
| Self-declared profile facts (age band, income band, category, state, education level) | Sensitive personal data | Impact preview | Not stored by default; saved profiles until deletion | Explicit consent, purpose-limited |
| Correction reports | Personal if email supplied | Quality | 12 months | Legitimate interest |
| Audit log | Internal, may contain actor identity | Security/accountability | ≥ 7 years | Legal obligation / legitimate interest |
| Access logs, IPs | Personal | Security | 90 days | Legitimate interest, security |

### 3.2 Privacy threats (LINDDUN)

| ID | Threat | L | I | Mitigations | Residual |
|---|---|---|---|---|---|
| P1 | **Linking** a profile to a real person across requests | M | H | No identifiers on preview; no cookies for preview; in-memory evaluation; IP not combined with facts in logs; saved profiles are separate, explicit, and pseudonymous | M |
| P2 | **Identifying** individuals from cohort data | M | H | Minimum cell size, suppression rules, no free-form drill-down, cohort owner accountability, no export of member-level facts | L–M |
| P3 | **Non-repudiation** of a user's declared facts (server proving a person said X) | L | M | Preview not persisted; no signed receipts; logs exclude values | L |
| P4 | **Detectability** — inferring someone used the service from traffic patterns | L | L | TLS, no third-party scripts on impact pages, no ad pixels, minimal caching metadata | L |
| P5 | **Disclosure** through error messages echoing input | M | M | Validation errors reference field paths, never values; generic 500 bodies; no debug tracebacks in responses | L |
| P6 | **Unawareness** — users not knowing what is stored | M | M | Plain-language notice before profile entry, "stored: false" in response, dedicated "saved profiles" management with delete, no dark patterns | L |
| P7 | **Non-compliance** — using profile data for a new purpose (e.g. analytics, marketing) | M | H | Purpose limitation enforced in code (impact module has no access to notification/analytics modules), no third-party analytics on profile pages, DPA review for processors | L–M |
| P8 | **Unlinkability failure** — combining declared facts into a rare, identifying combination stored long-term | M | M | Age bands instead of DOB, income bands, state not district, no name/phone; free-text prohibited; retention cap on saved profiles | M |
| P9 | Children's data (applicants may be minors) | M | H | No accounts for minors; preview optional; no profiles required to read; parental-consent review before any account feature | M |
| P10 | Cross-border transfer to processors | M | H | Region-pinned DB/storage; processor list reviewed; no analytics vendors; email provider region reviewed | L–M |

### 3.3 DPDP-oriented controls (India)

Design intent pending legal review; not a compliance certification.

1. **Notice and consent**: plain-language notice at the point of profile entry; separate consent for saved profiles; consent version stored with the profile; withdrawal deletes data.
2. **Purpose limitation**: profile facts are used only to compute the requested impact preview; no analytics, no model training, no marketing.
3. **Data minimisation**: bands instead of exact values where the rule comparison permits; no identity documents; no Aadhaar; no bank data; no free text.
4. **Retention**: previews not stored; saved profiles deleted on request and after 24 months of inactivity; audit tombstones contain no facts.
5. **Security safeguards**: encryption at rest and in transit, least-privilege access, logging without values, access review.
6. **Grievance/correction**: public correction-report workflow for content errors; a data-deletion request path for profiles; contact and turnaround disclosed.
7. **Breach handling**: incident runbook with notification decision within statutory timelines; breach register.
8. **Processors**: DPAs with hosting, email, and monitoring providers; no data sale; no ad tech.

### 3.4 Public-content privacy considerations

Publishing quotes from official documents is generally low-risk, but reviewers must redact when a document incidentally contains personal data (e.g. an officer's phone number, a list of individual applicants). The evidence model supports a `redacted_quote` with an explicit `redaction_note` and a page reference, rather than publishing the raw span.

---

## 4. Product-integrity risks (the failure mode that matters most)

These are not classic security threats, but they are the threats most likely to harm users.

| ID | Failure | Cause | Impact | Controls |
|---|---|---|---|---|
| PI1 | Fabricated rule published | Model hallucination, reviewer over-trust, copy error | Applicants act on a rule that does not exist | Evidence-verbatim check, mandatory human verification, four-eyes for thresholds, sampling audit, public correction path |
| PI2 | Silent threshold corruption (2.5 → 25) | OCR, table parsing, font encoding | Large numbers of applicants misled | Raw + normalised text preserved; numeric values require reviewer confirmation; side-by-side viewer; unit/scale anomaly detection flags orders-of-magnitude changes as `needs_confirmation` |
| PI3 | Publication date shown as effective date | UI or API coalescing | Applicants miss a deadline or assume immediate effect | Separate typed fields with `status`/`source`; dedicated UI components; API test forbidding a single unlabelled date; `unknown` renders as "not stated" |
| PI4 | Direction mischaracterised | Ambiguous modality ("may be revised") | Applicants over- or under-react | Direction semantics table as data; `unknown` for ambiguous modality; reviewer note required to override |
| PI5 | Deleted/rewritten history | "Cleanup" migration or manual edit | Loss of auditability and trust | Append-only tables and triggers, object lock, restore drills, no delete path in app |
| PI6 | Stale content shown as current | Cache not invalidated on publish/withdraw | Users see superseded rules | Version-aware public views, purge on publish, `is_current` uniqueness, ETag from payload hash |
| PI7 | Eligibility framing creeps in | Feature request for "am I eligible?" | Regulatory/legal exposure; user harm | Schema has no verdict fields; API surface allowlist; copy review; ADR-11 |
| PI8 | Fake population statistics | Aggregating recorded profiles and presenting as national | Misinformation; reputational damage | `cohort_size` mandatory, scope label mandatory, no extrapolation fields, minimum cell size, public methodology page |
| PI9 | Synthetic fixtures leak to production | Seeding script run against prod | Fabricated "official" content | `is_synthetic` flag, seed command refuses prod, CI check, separate fixture namespace |
| PI10 | Wrong document version paired (corrigendum vs parent) | Identity resolution error | Diff shows changes that did not occur | Identity review gate, relationship confirmation, provisional state, no auto-merge |
| PI11 | Missed notification | Polling failure, structure change | Users unaware of a real change | Per-source health metrics, circuit breaker alerts, coverage notes, manual intake, "last checked" shown publicly |
| PI12 | Review backlog hides urgent change | Queue starvation | Time-sensitive changes published late | Priority by severity/deadline proximity, SLA dashboards, backlog alerts |

---

## 5. Reliability and resilience

### 5.1 Failure modes

| ID | Failure | Detection | Behaviour | Recovery |
|---|---|---|---|---|
| F1 | Celery task lost after enqueue | Run row stuck in `running` beyond threshold | Reconciliation sweep re-enqueues idempotently | Automatic; manual replay endpoint |
| F2 | Duplicate task execution | Unique constraints violate on second insert | Second execution no-ops with `already_exists` | Inherent |
| F3 | Redis unavailable | `/readyz` fails; broker errors | API degrades to read-only DB paths; ingestion pauses; no data loss (DB is truth) | Restart/restore Redis; queued work resumes from run rows |
| F4 | Postgres failover | Connection errors, latency alert | API returns `503 temporarily_unavailable`; workers retry with backoff | Managed failover; PITR for corruption |
| F5 | Object storage outage | Checksum/read failures | Extraction stops; publication blocked (evidence must be readable) | Retry; fail closed rather than publishing unevidenced content |
| F6 | Source returns 200 with an HTML error page | Content-type sniff mismatch, low text density | Recorded as `unsupported_type`; no version created | Alert; manual check |
| F7 | Partial OCR failure on a page | `quality_flags`, `ocr_failed` | Rules on that page blocked; reviewer task raised | Re-run OCR with different engine/language |
| F8 | Parser upgrade changes output | New `extraction_run` differs from previous | Old rules stay published until re-review; diff between runs available | Deliberate re-review, not automatic replacement |
| F9 | Notification email provider down | Delivery failures | Digest retried with backoff; after max attempts marked failed and surfaced | Provider failover; subscribers can use RSS/feed |
| F10 | Disk full on workers | Health checks, write errors | Jobs fail fast; dead-lettered | Capacity alerts, cleanup of temp artifacts |
| F11 | Clock drift | NTP monitoring | Wrong `retrieved_at`/audit ordering | NTP enforcement; timestamps are evidence, alert on drift |
| F12 | Publish succeeds in DB but cache purge fails | Feed shows stale ETag | Users see previous state briefly | Purge retry + version-based ETag; alert on purge failures |

### 5.2 Backpressure and blast radius

- Per-source concurrency = 1 by default; global fetch concurrency capped; extraction queue isolated so a pathological PDF cannot starve diff/notify.
- Circuit breaker per host: 5 consecutive failures → open for 30 min, with alert.
- Manual intake capped per operator per hour.
- Public API has separate worker pool/rate limits from review API; a public traffic spike cannot lock reviewers out.
- Publication is fail-closed: any missing evidence, unreachable storage, or gate failure blocks publishing rather than degrading to "publish anyway".

### 5.3 Data durability

- Postgres: daily full + WAL archiving (PITR), restore drill quarterly, documented RPO/RTO targets set with the business (design intent: RPO ≤ 15 min, RTO ≤ 4 h).
- Object storage: versioning + object lock; cross-region copy optional; monthly sample restore test.
- Backups encrypted; restore credentials separate from runtime credentials; restore verified by querying a known evidence quote.

### 5.4 Supply chain and build integrity

- Lockfiles committed; dependency updates reviewed; SCA and container scanning in CI; images pinned by digest.
- SBOM published per release.
- No post-install scripts from untrusted packages; internal package mirror.
- Build provenance (commit sha) exposed in `/healthz`; deployments recorded in audit.

---

## 6. Abuse and legal risk

| ID | Risk | L | I | Mitigations | Residual |
|---|---|---|---|---|---|
| L1 | Claim of defamation or misrepresentation against a publisher/department | L | H | Non-advisory framing, verbatim quotes with page refs, prominent official link, correction and withdrawal workflow, legal review of copy | M |
| L2 | Users relying on a summary and suffering loss | M | H | Disclaimers at every surface, "potential effect" language, "verify with the department" next step, no verdicts, no deadline alarms framed as authoritative | M |
| L3 | Scraping terms-of-service violation | M | M | Per-source ToS/robots review recorded before activation; polite cadence; no auth/CAPTCHA circumvention; honour takedown requests | L–M |
| L4 | Copyright in republished document text | M | M | Publish short evidence quotes (fair dealing for reporting/verification) rather than whole documents; link to original; no bulk redistribution; per-source policy flag | M |
| L5 | Government objection to being monitored | L | M | Neutral presentation, no impersonation, no official logos implying endorsement, clear "not a government service" notice, contact channel | M |
| L6 | Discrimination via differential impact framing | M | M | Impact language is neutral and rule-referenced; no "deserving/undeserving" framing; cohorts not characterised as groups of people; legal review of any cohort reporting | M |
| L7 | Harassment of reviewers | L | M | Reviewer names optional publicly; no direct contact exposure; moderation of correction reports | L |

---

## 7. Controls baseline (checklist for implementation review)

**Identity & access**
- [ ] OIDC + PKCE; MFA for privileged roles; short token lifetimes; server-side revocation.
- [ ] Role matrix enforced by dependencies; deny-by-default route registry test.
- [ ] Service-to-service mTLS + HMAC with replay window.
- [ ] Separate DB roles for API (DML only), workers, migrations (DDL), read-only analytics.
- [ ] Secrets in a managed store; no secrets in images, env files in git, or logs.

**Data protection**
- [ ] TLS 1.2+ everywhere, HSTS, secure cookies.
- [ ] Encryption at rest for DB, backups, object storage.
- [ ] Profile data excluded from logs, traces, metrics labels, and error bodies.
- [ ] Signed, short-lived URLs for reviewer file access; no public bucket.
- [ ] Column/table-level restrictions for profile and reviewer tables.

**Application**
- [ ] Strict CSP, no inline scripts, `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`.
- [ ] CSRF protection for cookie-based console sessions (double-submit or same-site strict + origin check).
- [ ] Parameterised queries only; no dynamic SQL.
- [ ] Input size limits and strict schema validation (Pydantic, `extra="forbid"`).
- [ ] SSRF guard: allowlist + resolve + block private ranges + redirect re-validation.
- [ ] Upload-free design (no file endpoints) in v1.
- [ ] Rate limits per route tier with `Retry-After`.

**Content pipeline**
- [ ] Sandboxed extraction: no network, non-root, read-only FS, seccomp, memory/CPU/time limits.
- [ ] MIME sniffing by magic bytes; size and page caps.
- [ ] Immutable archive with checksums; object lock; restore test.
- [ ] Evidence-verbatim validation at write, publish, and nightly.
- [ ] Publication gates enforced server-side; no admin override path.
- [ ] Audit hash chain verified daily; break alerts to on-call.

**Operations**
- [ ] Alerting on evidence-validation failure, audit-chain break, source failure streak, queue age, publish-gate denial spikes.
- [ ] Incident response runbook with roles, comms templates, and DPDP notification decision step.
- [ ] Access reviews quarterly; leavers offboarded within 24 h.
- [ ] Backup restore drills; documented RPO/RTO.
- [ ] Change management: migrations reviewed, forward-only, rehearsed on a restore of production data.

---

## 8. Residual risk statement

Even with every control implemented, RuleTrace cannot eliminate these risks:

1. **Interpretation risk.** Converting prose into structured rules requires judgement. A reviewer can be wrong. Mitigation is process (four-eyes, sampling audits, corrections), not prevention. The product must therefore never present itself as authoritative.
2. **Coverage risk.** RuleTrace monitors a defined set of sources. A scheme change published elsewhere, or communicated only through a portal update, can be missed. Public copy must state what is monitored and display "last checked".
3. **Insider risk.** A determined insider with production database access can alter data. Append-only structures, hash chains, and dual control raise the cost and improve detection but do not make it impossible.
4. **Legal-characterisation risk.** Whether a change is "more restrictive" is a defensible interpretation, not a fact. The system labels the basis and allows a reviewer to set `unknown`.
5. **OCR risk.** Scanned documents can yield misread digits even with review, because reviewers may skim. Evidence display of the page image alongside OCR text is the primary countermeasure and must not be removed for UI convenience.
6. **Third-party dependency risk.** Parser, IdP, email, and hosting providers can fail or be compromised. Isolation and least privilege limit blast radius but do not remove it.

**Acceptance:** these residual risks are acceptable only under the product framing of "informational, evidence-linked, non-advisory", with visible provenance and a working correction path. Any feature that removes evidence display, human verification, or the "not a determination" framing invalidates this threat model and requires re-review.

---

## 9. Out-of-model items

Not analysed here because they are out of scope for v1 (see `architecture.md` §1.2), and each would require its own review before being added:

- Applicant document uploads or OCR of user-submitted certificates (major privacy and malware surface).
- Automated form submission to government portals.
- Payments or fee handling.
- Mobile apps with offline storage of profile data.
- Any open-ended AI assistant with access to documents or user data.
- Multi-tenant partner access to cohort-level data.
- Public bulk data export or full-text search across all archived documents.
