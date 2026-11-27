# RuleTrace — System Architecture

| Field | Value |
|---|---|
| Status | Design baseline plus implemented prototype. Production release requires product, legal and operational sign-off. |
| Version | 0.1 |
| Scope | Architecture, module responsibilities, document-processing pipeline, rule model, comparison, impact assessment, verification workflow, API boundaries, risks |
| Companion documents | `database-design.md`, `api-specification.md`, `threat-model.md` |
| Claims | This document contains no measured production statistics, no deployment claims, and no invented government rules. All rule examples are marked illustrative and synthetic. Implemented runtime topology is in `production-architecture.md`. |

---

## 1. Product boundary

RuleTrace monitors **official** scholarship and education-benefit notifications, converts them into **evidence-linked structured rules**, detects **rule-level changes between document versions**, and reports **potential effects** on applicants.

### 1.1 In scope

- A registry of official sources (central and state departments, autonomous bodies, statutory portals).
- Immutable archival of every fetched document version, including byte-level originals.
- Text extraction with page/offset provenance, including OCR fallback for scanned PDFs.
- Candidate rule extraction (eligibility, required documents, deadlines, process steps) with mandatory evidence spans.
- Human verification before any rule or change is visible to end users.
- Version-to-version comparison producing typed, classified change records.
- Impact assessment expressed as *possible effects on a described applicant profile*, never as eligibility or approval.
- Read APIs, a review console, and operational tooling.

### 1.2 Explicitly out of scope for v1

- Eligibility determination, approval prediction, ranking, or "chance of selection" scoring.
- Legal advice or government-representative behaviour.
- Automated form filling, portal submission on behalf of applicants, or payment handling.
- Uploading or storing applicant income certificates, caste certificates, bank statements, Aadhaar, or other identity documents.
- A general-purpose AI chatbot; any conversational surface is a constrained explanation renderer over verified data.
- Scraping authenticated or CAPTCHA-protected portals, or bypassing rate limits.
- "Notifying" users that they qualify. Notifications describe *rule changes*, not user outcomes.

### 1.3 The single sentence that governs design

> RuleTrace reports what the official document says changed, where it says it, and what that change could mean for a described profile — and always routes the applicant back to the official source for any decision.

---

## 2. Assumptions

Each assumption carries an explicit response if it turns out to be false. Assumptions are reviewed at every milestone; unresolved ones block launch of the dependent feature.

| ID | Assumption | If wrong |
|---|---|---|
| A1 | Target sources publish public, unauthenticated PDFs/HTML on government-controlled domains. | Source registry shrinks; manual intake queue becomes primary; product value drops and must be re-scoped. |
| A2 | A document is stable enough to model as a *document* with *versions*, even when the URL is reused and content changes silently. | Fall back to URL+content-hash clusters with human-confirmed document identity; comparison precision degrades. |
| A3 | Publication date is often available (metadata, portal listing, letter number) while **effective date is frequently absent or ambiguous**. | If effective dates are consistently present, temporal modelling simplifies; if both are absent, temporal claims must stay `unknown` and be shown as such. |
| A4 | Volume is low: tens to low hundreds of documents per month across the initial source set (< 5k pages/month). | Batch architecture still holds; add per-source concurrency limits and queue partitioning before scaling horizontally. |
| A5 | Rules are written in prose and tables, not machine-readable feeds. Extraction is assistive and human-confirmed. | If structured feeds appear, ingest them as a separate high-trust channel with the same evidence model. |
| A6 | Domain-expert reviewers are available at roughly 20–40 rule decisions per reviewer-hour. | Review backlog becomes the throughput bottleneck; publish-latency SLOs must be relaxed, not bypassed. |
| A7 | Primary language is English, with some Hindi/regional-language documents. | Add language detection and a translation *aid* only; translations are never authoritative and never used as evidence. |
| A8 | Applicant-side data is limited to **self-declared, minimal, opt-in profiles**; no document uploads in v1. | Uploading documents triggers DPDP significant-data-fiduciary obligations, storage encryption design, and a new threat surface; requires separate approval. |
| A9 | The legal posture is informational and non-advisory; the platform is not a government service. | If advisory positioning is desired, regulatory review and disclaimers change materially; architecture unaffected but product copy/UX must change. |
| A10 | Deployment targets a single region (India preferred) with Postgres, Redis, S3-compatible object storage, and container runtime. | Multi-region adds replication, residency, and consistency design; out of scope until needed. |
| A11 | Celery provides at-least-once delivery; duplicates are normal. | If exactly-once is assumed anywhere, that assumption is a defect; all stages are made idempotent regardless. |
| A12 | A meaningful subset of PDFs are scanned images requiring OCR. | OCR path remains but is deprioritised; evidence quality gates still apply. |
| A13 | Sources may rate-limit, block, or reorganise without notice. | Ingestion must degrade per source, alert, and never infer content when a fetch fails. |
| A14 | The rule taxonomy will grow and change. | Schema is versioned (`rule_schema_version`, `pipeline_version`); historical rules are never rewritten in place. |
| A15 | A general LLM is **not** trusted to author rules in v1. Any model output is a *candidate suggestion*, verifiable against page text, and never publishable without human approval. | If LLM-assisted extraction is expanded, the evidence-verbatim check, candidate quarantine, and review gate remain mandatory. |
| A16 | Reviewers, not automation, own the truth of every published rule. | Removing this assumption would violate the product's non-negotiables; it is a hard constraint, not a preference. |

---

## 3. Non-negotiable requirements and how the architecture enforces them

These are treated as testable invariants, not documentation slogans. Each maps to a mechanism and to the check that would catch a regression.

| # | Requirement | Enforcement mechanism | Verification |
|---|---|---|---|
| N1 | Never invent government rules | Rules exist only as (a) rows created from document text or (b) rows created by a reviewer. No rule row may be created without at least one evidence span pointing into an immutable document version. Candidate generation is quarantined until reviewed. | DB constraint: `verified`/`published` rule requires ≥1 `evidence_span`; service-level guard rejects rule creation without document_version_id. |
| N2 | Never present unverified extraction as official truth | Publication state machine: `candidate → under_review → verified → published`. Public read APIs filter to `published` by default; every payload carries `verification_status`, `source`, and a disclaimer block. | API contract tests assert no `candidate`/`under_review` records leak; response schema requires disclaimer fields. |
| N3 | Every extracted rule has evidence and a page reference where available | `evidence_span` stores `page_no`, `char_start`, `char_end`, `quote`, `quote_sha256`, optional bbox. Service re-validates that the quote is an exact substring of the normalised page text at ingest and at publish. | Validation job re-checks stored quotes against stored page text; failure moves rule to `under_review` and raises an incident. |
| N4 | Preserve all historical document versions | `document_version` rows are append-only; files written to object storage with content-addressed keys; no update/delete path in application code; DB triggers reject UPDATE of immutable columns and DELETE. | Trigger tests; storage lifecycle policy is versioning-enabled with object lock where available. |
| N5 | Distinguish publication date from effective date | Separate typed columns with explicit provenance (`published_at`, `published_at_source`; `effective_from`, `effective_date_status`). No coalescing. | API schemas expose both plus `*_source`/`*_status`; UI fixture tests reject a card that shows one date unlabelled. |
| N6 | Never claim an applicant is eligible or guaranteed approval | Impact outputs are constrained to `possible_effect` classes with mandatory `disclaimer`, `unknowns[]`, and `verify_with_official_source_url`. No boolean "eligible" field exists in any external schema. | Schema review + response linter with a denylist of prohibited phrases ("you are eligible", "guaranteed", "approved"); lint runs in CI on fixtures. |
| N7 | No fake statistics or mock production claims | Public metrics derive only from `impact_assessment` over recorded cohorts, labelled with `n` and scope; no population extrapolation fields exist. UI copy requires "among profiles recorded by RuleTrace". | Metrics endpoint returns `cohort_size` and `scope`; contract test rejects percentage fields without `n`. |
| N8 | No unnecessary microservices | Single backend deployable (FastAPI) + single worker image with queue roles; one Postgres; one Redis; one object store. | Architecture review; deployment manifests contain no cross-service RPC beyond broker and DB. |
| N9 | No AI chatbot as the primary product | No open-ended chat endpoint in v1. Optional `explanation` rendering is template-bound to a verified change and refuses out-of-scope input. | Endpoint allowlist; contract tests reject free-form prompt bodies. |

---

## 4. Architecture decisions (ADRs)

| ID | Decision | Rationale | Consequences |
|---|---|---|---|
| ADR-01 | **Modular monolith** for the API, plus stateless Celery workers from the same codebase | Low volume, small team, one domain model; avoids distributed transactions and duplicated rule logic. | Enforce module boundaries in code review and import rules (`api` may not import `ingestion`, etc.). Can be split later along existing module seams. |
| ADR-02 | **PostgreSQL is the sole source of truth**; Redis is broker/cache only | Celery result backends lose tasks and make state opaque. Job state must be auditable. | Every task writes its own outcome row (`ingestion_run`, `extraction_run`, `dead_letter_job`) and is idempotent by DB unique keys. |
| ADR-03 | **Immutable, content-addressed document archive** in object storage (`sha256` keys) | Non-negotiable N4; diff and review must be able to replay any historical version. | Storage grows monotonically; dedupe by hash; need retention policy that never deletes rule-linked versions. |
| ADR-04 | **Rules are versioned, not updated in place.** A rule belongs to exactly one document version and one scheme concept. | Comparison needs stable "before" snapshots; audit needs history. | Editing a rule creates a new revision with `supersedes_rule_id`; old revisions remain queryable. |
| ADR-05 | **Evidence-first extraction.** Every rule condition is stored with the verbatim quote and character offsets it came from. | Enables N1/N3 and makes reviewer verification fast. | Extraction must preserve text layout; offsets are validated at write time; re-extraction after parser upgrade creates new runs, not mutations. |
| ADR-06 | **Deterministic extraction + human verification; LLM only as optional, quarantined assist.** | Hallucinated rules are the product's catastrophic failure mode. | Candidate suggestions must pass a verbatim-quote check and are never auto-published. Assist can be disabled by config per source. |
| ADR-07 | **Three-valued logic (true / false / unknown) for all rule evaluation.** | Missing documents and ambiguous text must not be silently treated as "false" (which would fabricate a negative finding) or "true". | Rule trees, cohort evaluation, and impact classification all use Kleene semantics; `unknown` propagates. |
| ADR-08 | **Typed change taxonomy with explicit direction, gated by review.** | "What changed" must be specific and must not overstate certainty. | Change records carry `confidence`, `direction` (including `unknown`), and `review_state`; low-confidence diffs cannot publish. |
| ADR-09 | **Publication is a human act, not a pipeline side effect.** | N2. | `change_set` moves to `published` only via a reviewer action that records a decision, timestamp, and audit event. |
| ADR-10 | **Applicant profiles are opt-in, minimal, and ephemeral by default for previews.** | Privacy minimisation and DPDP posture (see `threat-model.md`). | Individual preview requests are evaluated in-memory and not persisted unless the user creates a saved profile; saved profiles store no identity documents. |
| ADR-11 | **No eligibility computation is exposed; only differential impact.** | N6. | Impact compares rule outcomes *for the described profile* before/after and reports which rule dimensions changed; it never returns a verdict. |
| ADR-12 | **Two separate frontends' surfaces share one API but different auth scopes:** public read vs review console. | Review console is privileged; public API must be cacheable and unauthenticated. | Separate route prefixes, separate auth dependencies, separate rate-limit tiers, separate CORS policies. |
| ADR-13 | **Idempotency everywhere, enforced by database constraints.** | At-least-once queues and re-polled sources create duplicates. | Unique keys: `(document_id, content_sha256)`, `(source_id, fetch_url, content_sha256)`, `(change_set_id, rule_change_key)`, `(review_task_id, reviewer_id, decision_seq)`. |
| ADR-14 | **Schema and pipeline versioning are data, not config-only.** | Reproducing a 2024 extraction in 2026 requires knowing the parser/model config. | `extraction_run` stores `pipeline_version`, parser versions, OCR flag, model identifiers and `config_hash`; rules record the run that produced them. |
| ADR-15 | **Docker Compose for local/dev/CI; same images for a single-host or managed-container production topology.** | Requirement states Docker; avoid Kubernetes complexity at this volume. | Compose defines `api`, `worker-default`, `worker-heavy`, `beat`, `postgres`, `redis`, `minio`, `proxy`. Production uses the same images with externalised DB/Redis/object storage. |
| ADR-16 | **Explicit failure states, no silent fallbacks.** Unparsed text, failed OCR, missing dates, and unresolved rule alignment are first-class states surfaced to reviewers. | Silent fallbacks are how invented rules enter a system. | Enumerated statuses and `pipeline_error` records; "unknown" is never rendered as a value. |

---

## 5. System context

```mermaid
flowchart LR
  subgraph External
    SRC[Official source websites<br/>PDF / HTML]
    PORTAL[Official application portals]
  end

  subgraph RuleTrace
    API[FastAPI application<br/>public read - review - admin]
    WRK[Celery workers<br/>fetch - extract - diff - impact]
    BEAT[Celery beat<br/>schedules and sweeps]
    DB[(PostgreSQL<br/>system of record)]
    REDIS[(Redis<br/>broker and cache)]
    OBJ[(Object storage<br/>raw files, page text, artifacts)]
    OCR[OCR / PDF sandbox<br/>no network]
  end

  subgraph Users
    PUB[Public reader<br/>applicant, advisor, journalist]
    REV[Reviewer / verifier / publisher]
    OPS[Operator]
  end

  SRC -->|HTTPS fetch, allowlisted domains| WRK
  PORTAL -.->|link only, never automated| PUB
  WRK --> OCR
  WRK --> DB
  WRK --> OBJ
  WRK <--> REDIS
  BEAT --> REDIS
  API --> DB
  API --> REDIS
  API --> OBJ
  PUB -->|read-only| API
  REV -->|privileged, OIDC| API
  OPS -->|ops endpoints, mTLS/VPN| API
```

### 5.1 Trust boundaries

1. **Internet → fetcher**: untrusted bytes, untrusted TLS endpoints, hostile PDFs.
2. **Review console → API**: authenticated humans with elevated privileges; highest-value target.
3. **Public API → public readers**: untrusted clients, scraping, abuse.
4. **Worker sandbox → core**: OCR/PDF parsing runs with no network and no database credentials.
5. **Application → object storage**: credentials scoped per bucket prefix; archive writes append-only.
6. **Operator → infrastructure**: separate credentials from application roles.

---

## 6. Module responsibilities

The backend is one deployable package with hard internal boundaries. Cross-module access goes through service interfaces; no module reaches into another's tables.

### 6.1 Backend modules

| Module | Responsibility | May depend on | Explicitly must not |
|---|---|---|---|
| `core.config` | Typed settings, secrets loading, environment validation, feature flags | — | Contain business logic |
| `core.db` | Engine/session, transaction helpers, migration hooks | config | Know about HTTP |
| `core.security` | AuthN (OIDC), RBAC dependencies, request signing, SSRF guard, response linters | config | Encode domain rules |
| `domain` | Pure domain types: documents, versions, rules, changes, assessments, review states; validation; three-valued logic; rule AST evaluation | — (no I/O) | Import FastAPI, SQLAlchemy, Celery, requests |
| `storage` | Content-addressed blob store, page-text store, signed URL issuance, checksum verification | config | Parse documents |
| `sources` | Source registry, domain allowlist, polling schedule, conditional GET (ETag/Last-Modified), polite rate limits, robots/ToS policy flags | storage, domain | Interpret content |
| `ingestion` | Fetch orchestration, snapshotting, document identity resolution, version creation, dedupe, retry/backoff, per-source circuit breaker | sources, storage, domain | Extract rules |
| `extraction` | PDF/HTML text extraction, layout blocks, table extraction, OCR decision, normalisation, page text persistence, candidate rule/requirement generation, evidence span construction | storage, domain | Publish or verify anything |
| `rules` | Rule persistence service, schema validation, evidence re-verification, revisioning (`supersedes_rule_id`), requirement modelling | domain, extraction (read-only) | Change verification status without a decision record |
| `diffing` | Rule alignment across versions, typed comparison, change classification, change-set assembly, non-substantive change suppression | domain, rules | Decide direction when either side is unverified |
| `impact` | Cohort definitions, profile fact validation, three-valued rule evaluation, differential classification, disclaimer assembly | domain, rules, diffing | Emit eligibility, approval, or population statistics |
| `review` | Task creation, assignment, state machine, four-eyes enforcement, decision recording, escalation, SLA tracking | rules, diffing, impact (read), audit | Auto-approve |
| `publication` | Publication gate checks, publish/unpublish/withdraw actions, cache invalidation, public projection building | review, diffing, rules, audit | Publish without a decision record |
| `notifications` | Subscriptions (source/scheme/topic), digest assembly, delivery adapters, preference management | publication (read) | Send content that is not published |
| `audit` | Append-only event log with hash chain, actor attribution, export | — | Allow updates/deletes |
| `ops` | Health/readiness, metrics, queue introspection, reprocessing commands, dead-letter management, backfills | all (admin scope) | Be reachable from public routes |
| `api` | HTTP layer only: routing, request/response schemas, pagination, error mapping, rate limits, OpenAPI | service modules | Contain domain logic |

### 6.2 Worker roles (same image, different queues)

| Queue | Worker | Work | Isolation |
|---|---|---|---|
| `q.fetch` | default | HTTP fetch, conditional GET, snapshot write, version creation | Network egress via proxy with allowlist; tight timeouts |
| `q.extract` | heavy | PDF text extraction, OCR, normalisation, candidate generation | No network, memory/CPU limits, read-only root filesystem |
| `q.diff` | default | Alignment, typed comparison, change-set construction | DB only |
| `q.impact` | default | Cohort re-evaluation after publish; batch assessments | DB only |
| `q.notify` | default | Digest generation and delivery | Outbound to email provider only |
| `q.maintenance` | default | Retention sweeps, evidence re-validation, cache warm, source-health checks | DB + storage |

### 6.3 Frontend modules (React + TypeScript + Vite)

| Area | Responsibility |
|---|---|
| `app/` | Routing, layout, error boundaries, environment config |
| `features/sources` | Source directory and provenance/verification badges |
| `features/documents` | Document list, version timeline, page viewer with evidence highlighting |
| `features/changes` | Change feed, filters (scheme, state, direction, date), change detail with side-by-side quotes |
| `features/impact` | Profile form (self-declared), differential result with prominent unknowns and disclaimers |
| `features/review` | Privileged console: task queue, evidence pane, structured editor, decision + reason, four-eyes prompts |
| `features/notifications` | Subscriptions and digest preferences |
| `shared/api` | Generated typed client from OpenAPI; no hand-written fetch types |
| `shared/ui` | Design system, date/provenance components (`PublicationDate`, `EffectiveDate`, `VerificationBadge`) that make date confusion structurally hard |
| `shared/copy` | Centralised wording, including mandatory disclaimers and prohibited-phrase guardrails |

**Boundary rule:** the review console is a separate route group built from the same app but gated by role and never linked from public pages. If operational simplicity later demands it, it can be split into its own build without API changes.

---

## 7. Document-processing pipeline

### 7.1 Stage overview

```mermaid
stateDiagram-v2
  [*] --> DISCOVERED
  DISCOVERED --> FETCHED: fetch ok, snapshot stored
  DISCOVERED --> FETCH_FAILED: error / blocked / not allowed
  FETCHED --> DUPLICATE: content hash already stored
  FETCHED --> EXTRACTING
  EXTRACTING --> EXTRACTED: text + layout + pages
  EXTRACTING --> EXTRACTION_FAILED: unreadable / encrypted / OCR failed
  EXTRACTED --> CANDIDATES_READY: candidate rules and requirements
  EXTRACTED --> NEEDS_HUMAN: low confidence / no candidates found
  CANDIDATES_READY --> IN_REVIEW
  NEEDS_HUMAN --> IN_REVIEW
  IN_REVIEW --> VERIFIED: all rules decided
  IN_REVIEW --> WITHDRAWN: source retracted / superseded pre-publication
  VERIFIED --> PUBLISHED_VERSION: publication gate passed
  PUBLISHED_VERSION --> SUPERSEDED: newer version published
```

### 7.2 Stages, contracts, and failure handling

| # | Stage | Input | Output (persisted) | Idempotency key | Failure handling |
|---|---|---|---|---|---|
| 0 | **Source registration** | Manual/ops entry with justification, owning department, domain, cadence | `source` row, allowlist entry, `source_check` baseline | `(source_id)` unique canonical URL | Rejected sources cannot be polled; no ad-hoc URL fetching |
| 1 | **Scheduling** | Source cadence + jitter + backoff state | `ingestion_run` (queued) | `(source_id, scheduled_for)` unique | Beat misfires logged; missed windows retried, never skipped silently |
| 2 | **Discovery** | Listing pages / known doc URLs | `fetch_attempt` + discovered candidate URLs | `(ingestion_run_id, url_hash)` unique | Parse failure → `pipeline_error`; no guessed URLs |
| 3 | **Fetch** | Candidate URL | Raw bytes in object storage, headers, TLS info, final URL, HTTP status, `content_sha256` | `(source_id, canonical_url, content_sha256)` unique | Retry with jitter (max 3), circuit breaker per host, `FETCH_FAILED` recorded with cause; **never** substitute cached content for a failed fetch |
| 4 | **Snapshot & identity** | Raw bytes | `document_artifact` (raw), `document` resolution, `document_version` | `(document_id, content_sha256)` unique | Ambiguous identity → `document_identity_review` task; version not created until resolved or explicitly clustered |
| 5 | **Metadata extraction** | Headers, PDF metadata, letter head text, portal listing | `published_at` + `published_at_source`; `effective_date_raw` + status; letter/reference number; expiry/supersession text | version-scoped, one row per claim in `version_date_claim` | Missing → `unknown`; conflicting claims are all stored, none privileged |
| 6 | **Format handling** | Raw bytes, MIME sniffed from magic bytes (not extension) | Normalised PDF/HTML artifact | version-scoped | Encrypted/DRM/unsupported → `EXTRACTION_FAILED` with reason; no guessing |
| 7 | **Text extraction** | Normalised artifact | `document_page` rows (text, blocks, dimensions), reading order, tables as structured blocks | `(version_id, page_no)` unique | Partial extraction flagged per page; pages with zero text → OCR candidate |
| 8 | **OCR decision & execution** | Pages with low text density or image-only | OCR text with engine + language + confidence stored | `(version_id, page_no, engine, lang)` unique | OCR in sandbox; failure marks page `ocr_failed`; rule extraction blocked on that page |
| 9 | **Normalisation** | Extracted text | Normalised text per page + mapping to raw offsets | version-scoped, deterministic | Normalisation is pure and versioned; raw text retained; offsets validated against normalised text |
| 10 | **Document-level classification** | Title, headers, structure | `doc_type` (notification/corrigendum/guideline/form/faq), scheme guess with confidence, cycle/year | version-scoped | Low confidence → reviewer task; never auto-attached to a scheme |
| 11 | **Candidate extraction** | Extended text, tables, section headings | `extraction_candidate` records (eligibility clauses, document requirements, deadlines, process steps) each with quote + page + offsets | `(extraction_run_id, candidate_fingerprint)` unique | No candidate generated is acceptable output ("no rules found" is a valid, logged result); must never synthesise default rules |
| 12 | **Candidate validation** | Candidates | Promoted to `rule` (`status=candidate`) only if quote verifies verbatim and schema validates | `(version_id, rule_fingerprint)` unique | Invalid quote/schema → candidate rejected with reason; run marked `partially_invalid` |
| 13 | **Review packaging** | Candidate rules, requirements, dates, doc classification | `review_task` per document version with checklist | `(target_type, target_id, task_type)` unique | Priority ordering; SLA clock; unresolved low-confidence items remain tasks, not published content |
| 14 | **Comparison** | New verified version + prior published version of the same document | `change_set` + `rule_change` rows | `(document_id, from_version_id, to_version_id)` unique | Insufficient verification on either side → `change_set.status=blocked`, reason recorded |
| 15 | **Change review & publication** | Change set + impact previews | `publication_event`, `change_set.status=published` | `(change_set_id, publication_seq)` unique | Four-eyes for thresholds/effective-date changes; rejection keeps version published but change unpublished |

### 7.3 Extraction policy detail

- **Byte-faithful archive first.** Extraction never has the only copy; the raw artifact is written and checksummed before any parsing.
- **Page-anchored evidence.** All text is addressed by `(page_no, char_start, char_end)` in the *normalised* page text; the raw page text and normalisation version are stored so offsets can be recomputed.
- **Tables are first-class.** Many eligibility conditions live in tables (category vs income ceiling, caste/category codes, age relaxations). Tables are extracted as structured blocks with row/column indices; a rule derived from a table cell cites the cell coordinates.
- **No cross-page guessing.** If a clause spans pages, evidence spans may cover multiple pages only when the reviewer confirms continuity; otherwise it is a review task.
- **OCR route.** Pages are OCR-eligible only when text density is below a configured threshold or the page is image-only. OCR output is labelled with engine and language; rules depending on OCR evidence carry `evidence_quality=ocr` and require explicit reviewer acknowledgement.
- **Language.** Non-English text is stored verbatim. Machine translation may be shown to reviewers as a *reading aid* in a separate field; it is never attached as evidence and never used to justify a rule.
- **No inferred values.** Unit conversion, threshold rounding, and date parsing are stored as `derived` with the raw string preserved. If a value cannot be parsed, the field is `null` with a reason, never a plausible default.

### 7.4 Reproducibility

Every derived artifact is traceable to:

```
document_artifact.sha256
  → document_version.id + pipeline_version + extraction_run.id
    → extraction_run.parser_versions / ocr_engine / model_versions / config_hash
      → rule rows with rule_schema_version
        → change_set with diff_pipeline_version
```

Re-running any stage creates a new run and new derived rows; it never mutates history. This allows an audit question such as "why did RuleTrace claim X in March 2026?" to be answered exactly.

---

## 8. Rule representation (summary)

Full schema and validation rules are in `database-design.md` §6. The essentials:

- A rule belongs to **one document version** and one **scheme concept**.
- It is a typed object: `scope`, `subject`, `logic` (AND/OR/NOT tree of small comparisons), `modality`, `requirement_type`, `temporal`, `exceptions`, `evidence[]`.
- Values are typed (`amount_inr`, `age_years`, `date`, `enum_set`, `text`), with `raw_value` retained alongside any parsed value.
- Every rule carries `extraction` (method, confidence, ambiguity flags) and `verification` (status, decisions).
- Modality is mandatory: `mandatory`, `conditional`, `discretionary`, `informational`. "May", "subject to availability", "as decided by the committee" default to `discretionary`/`conditional` and flag `ambiguity=discretionary_language`, which suppresses direction claims in diffs.
- Unknown is a value: `null` plus `unknown_reason`; the schema has no `default` field.

A synthetic, clearly-labelled illustration (not a real rule):

```json
{
  "rule_schema_version": "1.0",
  "scheme_key": "EXAMPLE_SCHEME",
  "requirement_type": "eligibility",
  "scope": {"level": "central", "category_codes": ["EXAMPLE-A"], "cycle": "2026-27"},
  "logic": {
    "operator": "ALL",
    "children": [
      {"fact": "household.annual_income_inr", "op": "lte",
       "value": {"type": "amount_inr", "parsed": 250000, "raw": "Rs. 2.50 lakh"},
       "modality": "mandatory", "source_kind": "table_cell"}
    ]
  },
  "modality": "mandatory",
  "temporal": {"effective_from": null, "effective_date_status": "unknown"},
  "exceptions": [],
  "evidence": [{"page_no": 3, "char_start": 4112, "char_end": 4188,
                "quote": "...synthetic illustrative quote...", "quote_sha256": "<sha256>"}],
  "extraction": {"method": "deterministic", "confidence": 0.71,
                 "ambiguity_flags": ["table_header_inferred"]},
  "verification": {"status": "candidate", "decision_ids": []}
}
```

---

## 9. Version comparison (summary)

Algorithm, in order:

1. **Candidate pairing.** Versions are compared only within the same resolved `document` family; cross-document comparisons (notification vs corrigendum) are explicitly modelled as `document_relationship`, not silently diffed.
2. **Rule alignment.** Rules are matched across versions by `(scheme_key, concept_key, category scope)`; unmatched rules attempt a constrained similarity match; anything still unmatched becomes `rule_change.type=unmatched_*` and requires reviewer confirmation. Alignment is recorded, so a match can be disputed and corrected without rewriting history.
3. **Typed comparison per dimension**: threshold value, comparison operator, category/enum set, subject/fact, modality, exceptions, required-document set, deadline/date, process step, scope/cycle, and free text.
4. **Direction classification** with explicit semantics: e.g. lowering an income ceiling (ceiling) is `tightened`; raising a minimum age is `tightened`; adding a required document is `tightened`; moving a deadline earlier is `tightened`; adding an exemption is `relaxed`. Ambiguous modality or unparsed values force `direction=unknown`.
5. **Severity** = `f(change_type, direction, affected population breadth within scope, evidence quality)`; severity is a triage aid, never a legal characterisation.
6. **Non-substantive suppression.** If normalised text hashes match, the version is recorded but no change set is raised (metadata-only or formatting change). If only dates/contact details change, a `metadata_change` record is raised without rule changes.
7. **Blocking rules.** If either side is `candidate`/`rejected`, or evidence re-validation fails, the change set is `blocked` and cannot publish. Missing effective dates are surfaced as `temporal_unknown`, not inferred.
8. **Change set → review → publication.** Reviewers confirm alignment, direction, wording, and impact preview. Publication records an explicit decision.

Comparison never modifies either version's rules. It only creates new `rule_change` rows referencing both sides.

---

## 10. Impact assessment (summary)

- Inputs: a **cohort** (a saved, explicit set of criteria or imported profiles) or a **one-off profile**, plus a published `change_set`.
- Facts are self-declared and typed; each has `source=user_declared`, `as_of`, and an `unknown` option. No documents are uploaded in v1.
- Evaluation uses **three-valued logic**: `true`, `false`, `unknown` with Kleene `AND`/`OR`/`NOT`. Unknowns are never coerced.
- Only **changed rule dimensions** are evaluated differentially; unchanged rules are shown as context, not recomputed into a verdict.
- Output classes: `potentially_affected_adverse`, `potentially_affected_favourable`, `possibly_affected`, `likely_unaffected`, `undetermined`. Each carries: the specific changed rules, before/after quotes with page references, the profile facts used, `unknowns[]`, `evidence_quality`, and the official source URL.
- **Prohibited outputs**, enforced at schema level: eligibility booleans, approval probability, rank, "you qualify", population-wide percentages.
- Cohorts are reported only as "among profiles recorded by RuleTrace (n = …)", with the recording method disclosed; there is no extrapolation.
- Every assessment stores `methodology_version` and `input_snapshot_hash` so it can be reproduced or invalidated when a rule is corrected.

---

## 11. Source verification and human-review workflow

### 11.1 Source trust tiers

| Tier | Definition | Effect |
|---|---|---|
| `T1 official-primary` | Domain owned by the administering department/statutory body; document signed/letter-numbered | Eligible for publication after rule review |
| `T2 official-secondary` | Government aggregator (e.g. a national scholarship portal) republishing a state notification | Publishable, but original-source link required and `provenance_note` mandatory |
| `T3 official-adjacent` | Government-funded institution site, district administration page | Requires verifier confirmation that it is authoritative for the scheme |
| `T4 unverified` | Anything else (news, coaching sites, social posts) | Never used as rule evidence; may appear only as an unverified "mention" if at all |

Rules may only cite `T1`–`T3` documents, and `T2`/`T3` require an extra verification checkbox.

### 11.2 Roles

| Role | Can do | Cannot do |
|---|---|---|
| Intake operator | Register sources, triage failed fetches, resolve document identity | Approve rules or publish changes |
| Extractor-reviewer | Correct extracted rules, fix evidence spans, resolve dates, set ambiguity flags | Publish; approve own final verification alone |
| Verifier | Independently verify rules and change sets, approve alignment/direction | Publish |
| Publisher | Publish/unpublish/withdraw verified content | Edit rule content |
| Admin | Manage users, sources, config | Bypass publication gate (audited; no override path in v1) |

### 11.3 Review state machine and gates

```mermaid
flowchart LR
  C[candidate] --> R[under_review]
  R --> V[verified]
  R --> X[rejected]
  V --> P[published]
  V --> X
  P --> W[withdrawn]
  P --> S[superseded]
  X --> R2[reopened]
```

Publication gates (all must hold):

1. Source tier allows publication and source is `active`.
2. Document version is the current version for its document (or explicitly published as a historical version).
3. Every rule in the change set is `verified` by a reviewer who is not the sole author of the change.
4. Every rule has ≥1 validated evidence span with a page reference (or an explicit `page_unavailable` justification approved by a verifier).
5. Four-eyes satisfied for: any threshold change, any effective-date change, any new scheme scope, any `direction=unknown` being published as "under review" note.
6. Effective date is represented as `explicit` or `unknown`; no inferred effective date can be published as fact.
7. Disclaimer payload present and current.

### 11.4 Review triggers and quality controls

- **Reopen triggers:** parser/pipeline upgrade, source issuing a corrigendum, evidence re-validation failure, applicant/reader correction report accepted by a verifier, or discovery of an aligned-rule error.
- **Sampling audit:** a fixed percentage of published rules re-checked monthly by a second reviewer; discrepancies become incidents and reopen the change.
- **Correction reports:** public readers can report a suspected error; reports create `review_task` with source citation, never edit content directly.
- **No silent re-verification:** if a rule's source document is superseded, its `verification.status` stays `verified` for its own version; the *current* view uses the newest published version.

---

## 12. Data lifecycle and storage layout

| Data | Store | Retention | Notes |
|---|---|---|---|
| Raw documents | Object storage, content-addressed | Indefinite while linked to a rule/change; never deleted otherwise | Versioning + object lock; checksums re-verified periodically |
| Page text / layout | Postgres (`document_page`) | Same as version | Enables evidence re-validation without re-parsing |
| Derived candidates | Postgres | Retained with run; purged only for failed runs older than policy window | Candidate rows keep provenance |
| Rules, changes, assessments | Postgres | Indefinite (history is the product) | Never hard-deleted; `withdrawn`/`superseded` states |
| Applicant saved profiles | Postgres | Until user deletes; hard delete + audit tombstone (no content) | No identity documents, no Aadhaar, no bank data |
| Ephemeral preview requests | In-memory / request-scoped | Not persisted (default) | Cache key includes a hash, never raw profile |
| Audit events | Postgres append-only, hash-chained | ≥ 7 years or per legal advice | Exportable; no mutation path |
| Application logs | Log store | 30–90 days | No document text, no profile values, no secrets |
| Metrics | Metrics backend | 13 months | Aggregates only; no high-cardinality PII labels |

Object key layout:

```
documents/{source_key}/{document_id}/{version_no}/{sha256}.pdf
documents/{source_key}/{document_id}/{version_no}/meta.json
ocr/{version_id}/{page_no}.txt
artifacts/{version_id}/layout.json
exports/{change_set_id}/{generated_at}.pdf
```

---

## 13. Deployment topology

### 13.1 Local / dev / CI (Docker Compose)

| Service | Image | Purpose |
|---|---|---|
| `proxy` | Caddy/nginx | TLS termination locally, static frontend, API proxy |
| `api` | backend | Uvicorn workers, public + review routes |
| `worker-default` | backend | `q.fetch`, `q.diff`, `q.impact`, `q.notify`, `q.maintenance` |
| `worker-heavy` | backend + extract extras | `q.extract` (PyMuPDF/OCR), network-disabled, resource-limited |
| `beat` | backend | Schedules source polls, sweeps, re-validation |
| `postgres` | postgres:16 | Single DB; migrations run by a one-shot `migrate` service |
| `redis` | redis:7 | Broker, cache, rate limiting |
| `minio` | minio | S3-compatible object storage |
| `frontend` | built static assets | Served by proxy; dev uses Vite on 127.0.0.1 |

Health: `api` exposes `/healthz` (process), `/readyz` (DB + Redis + storage reachability). Workers expose a liveness heartbeat row and a scrape endpoint.

### 13.2 Production shape

Same images; externalised Postgres with PITR, managed Redis with persistence, object storage with versioning and object lock, reverse proxy with TLS, secrets via a managed secret store. Horizontal scaling only for `api` and `worker-extract` initially. Migrations are forward-only, applied before rollout, with a documented rollback (restore, not down-migration).

### 13.3 Configuration

- 12-factor env config, validated at startup; fail fast on missing required values.
- Per-source config (cadence, concurrency, allowed content types, OCR threshold) is **data**, not env, so it is auditable and changeable without redeploy.
- Feature flags for: LLM assist per source, OCR, impact previews, notifications. Flags cannot override publication gates.

---

## 14. Observability and SLOs

| Signal | Target (design intent, not measured) | Alert |
|---|---|---|
| Source poll success rate | ≥ 98% per source per day | Page on 2 consecutive failures or circuit open |
| Detection latency (publish → fetched) | p95 < 6 h for daily sources | Warn at 12 h |
| Pipeline success (fetch → candidates) | ≥ 95% of new versions | Page on extraction failure spike |
| Review backlog age | p90 < 48 h | Warn at 72 h |
| Public API availability | 99.5% monthly | Standard error-budget burn alerts |
| Public API read latency | p95 < 300 ms cached, < 800 ms uncached | Warn |
| Evidence validation failures | 0 tolerated | Page immediately (data-integrity event) |
| Celery queue depth / oldest task age | bounded per queue | Warn/scale |

Key metrics: documents fetched by source, duplicates suppressed, extraction failures by cause, OCR page ratio, candidates per document, review decisions per reviewer, time-to-publish, change counts by type/direction, impact assessments by class, blocked change sets, evidence re-validation failures, audit chain verification status.

Tracing: one trace per ingestion run propagated through Celery headers; log correlation includes `ingestion_run_id`, `version_id`, `change_set_id`, never profile values.

---

## 15. Risk register

Likelihood/impact rated L/M/H. "Residual" is after the listed mitigations.

| ID | Risk | Type | L | I | Mitigation | Residual |
|---|---|---|---|---|---|---|
| R1 | Extraction hallucinates a rule that is not in the document | Product/legal | M | H | Evidence-verbatim validation, candidate quarantine, human verification, no auto-publish, assist disabled by default per source | M — mitigated by review, not eliminated |
| R2 | OCR/parse error changes a threshold (e.g. 2.5 vs 25 lakh) | Data integrity | M | H | Raw text + OCR confidence stored; thresholds require reviewer confirmation; side-by-side viewer; re-validation job | M |
| R3 | Publication vs effective date confusion misleads applicants | Product/legal | H | H | Separate typed fields with provenance, dedicated UI components, mandatory `unknown`, no inferred effective dates | M |
| R4 | Change direction mischaracterised (relaxed vs tightened) | Product | M | H | Explicit direction semantics table, review gate, four-eyes for thresholds, `unknown` default for ambiguous modality | M |
| R5 | Users treat output as an eligibility decision | Product/legal | H | H | Schema forbids verdicts; disclaimers, "potential effect" language, mandatory official link, phrase linter | M |
| R6 | Applicant PII leakage via profiles or logs | Privacy | M | H | Minimisation, opt-in saved profiles, no document uploads, log scrubbing, field-level access control, deletion flow | L–M |
| R7 | DPDP consent/purpose violations | Legal | M | H | Explicit notice, purpose limitation, deletion, retention policy, DPA with processors, legal review before launch | M |
| R8 | Hostile or malformed PDF exploits the parser | Security | M | H | Sandboxed no-network extraction, resource limits, pinned parser versions, MIME sniffing, size caps, seccomp | L–M |
| R9 | SSRF via malicious redirect or source URL | Security | M | H | Domain allowlist, redirect re-validation, block private/link-local ranges, egress proxy | L |
| R10 | Redis/Celery task loss or duplication causes drift | Reliability | M | M | DB as source of truth, idempotent stages, unique keys, dead-letter queue, reconciliation sweeps | L |
| R11 | Source changes URL/structure silently, breaking discovery | Reliability | H | M | Conditional GET, content hashing, per-source health metrics, discovery failure alerts, manual URL pinning | M |
| R12 | Review bottleneck delays publication past usefulness | Operational | M | M | Priority queues, SLA dashboards, batch review for low-risk fields, staffing assumption A6 validated early | M |
| R13 | Historical versions lost or mutated | Compliance | L | H | Append-only tables with triggers, content-addressed storage, object lock, restore drills | L |
| R14 | Scope creep into advice/chatbot erodes trust and compliance | Product | M | H | Explicit out-of-scope list, ADR-16, review of any new endpoint against §1 | L |
| R15 | Team publishes an "example" fixture as real content | Operational | L | H | Fixture data seeded only in non-production with `is_synthetic=true`, excluded from public projections; CI check on seed provenance | L |
| R16 | Legal challenge over publishing derived interpretations | Legal | L | H | Non-advisory framing, evidence quotes always shown, correction process, takedown/withdraw path, legal sign-off | M |
| R17 | Silent accessibility failure of critical evidence views | Product | M | M | WCAG 2.2 AA target for public + review UI, keyboard-first evidence viewer, manual audit before launch | M |

---

## 16. Delivery sequencing (design intent only)

1. **Foundation:** DB schema, audit log, source registry, immutable archive, auth/RBAC.
2. **Ingestion + extraction:** fetch → snapshot → page text → evidence spans; review console read-only over extracted text.
3. **Rules:** schema, candidate promotion, verification, publication gate; no comparison yet.
4. **Diffing:** alignment, typed comparison, change sets, four-eyes publication.
5. **Public read experience:** sources, documents, versions, changes, evidence viewer, disclaimers.
6. **Impact:** cohorts, profile-based differential previews, methodology versioning.
7. **Notifications:** subscriptions and digests, strictly over published content.
8. **Hardening:** sandboxing, SLOs, sampling audits, correction workflow, load and failure drills.

No phase may publish unverified content to satisfy a demo. A demo uses synthetic fixtures explicitly labelled `synthetic`.

---

## 17. Open questions requiring sign-off

1. **Initial source set and legal basis for polling** each source (robots/ToS review per domain).
2. **Reviewer staffing and service-level expectations** — determines whether 48 h publication is realistic.
3. **Applicant profile persistence** — v1 default is ephemeral previews; saved profiles require a privacy review and deletion UX.
4. **Effective-date policy** when a notification says "from the date of publication" — product must decide whether that is `derived` (with shown derivation) or `unknown`.
5. **Corrigendum handling** — treat as a new document version of the parent, or as a related document with its own version chain; both are modelled, the policy determines default.
6. **Language support order** and whether translation aids are exposed to reviewers at all in v1.
7. **Whether any LLM assist is enabled at launch** (default: disabled) and the approval process to enable it per source.
8. **Data residency and retention period** for audit logs and archived documents beyond the minimum.
