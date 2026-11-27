# RuleTrace — API Specification

Status: design baseline plus implemented API surface. Every example below uses **synthetic** identifiers and values. No real scheme, threshold, or date is asserted anywhere in this document. Production documentation endpoints are disabled; use the local `ENABLE_API_DOCS=true` setting or the tests as the executable reference.

---

## 1. API principles

| Principle | Consequence |
|---|---|
| Verification is visible in the contract | Every rule/change payload carries `verification_status`, `evidence[]`, and a `disclaimer` object. Unverified content is never silently omitted-but-implied. |
| No verdicts in the schema | No `eligible`, `qualifies`, `approved`, `probability`, `chance`, or `rank` field exists anywhere. Impact responses use constrained `outcome_class` values only. |
| Dates are never merged | `publication_date` and `effective_date` are separate objects, each with `status` and `source`. Clients cannot receive "the date" as a single field. |
| Evidence is addressable | Every claim links to `evidence` with `page`, `quote`, `char_start`, `char_end`, and a deep link to the document viewer. |
| Public read is unauthenticated and cacheable | Separate route prefix, ETags, short TTLs, strict rate limits. |
| Review console is privileged and separate | `/review/v1/*`, OIDC + MFA, no public CORS, no caching. |
| Internal pipeline is not on the internet | `/internal/v1/*` reachable only from the worker network with service credentials. |
| Idempotent writes | `Idempotency-Key` required on non-GET endpoints that accept user input. |
| Errors are typed | RFC 7807 `application/problem+json` with stable `code` values. |
| Versioned | `/public/v1`, `/review/v1`, `/internal/v1`. Breaking changes → `/v2`; additive fields are not breaking. |

Base URLs (illustrative):

```
https://api.ruletrace.example/public/v1
https://api.ruletrace.example/review/v1
https://internal.ruletrace.example/internal/v1     (private network only)
```

### 1.1 Route group summary

| Prefix | Audience | Auth | Cache | Rate limit |
|---|---|---|---|---|
| `/public/v1` | Applicants, advisors, journalists, integrations | None (optional API key for higher quota) | Public, ETag + `max-age=60..300` | 60 req/min/IP default |
| `/public/v1/impact/preview` | Applicants | None | `no-store` | 10 req/min/IP, 300/day/IP |
| `/review/v1` | Reviewers, verifiers, publishers | OIDC JWT + MFA + role | `no-store` | 600 req/min/user |
| `/internal/v1` | Workers, ops CLI | mTLS client cert or HMAC-signed service token | none | network-scoped |
| `/admin/v1` | Admins | OIDC + `admin` role + IP allowlist | none | 120 req/min/user |
| `/ops` (`/healthz`, `/readyz`, `/metrics`) | Orchestrator, monitoring | network policy | none | n/a |

**Boundary rule:** no endpoint under `/public/v1` may return `candidate`, `under_review`, `rejected` rules, or any unpublished `change_set`. Queries are issued against `v_public_rule` / `v_public_change` views only (see `database-design.md` §10).

---

## 2. Authentication and authorization

### 2.1 Public

- Anonymous. Optional `X-API-Key` for identified integrators (quota, contact for breaking-change notice).
- CORS: `https://ruletrace.example` and configured partner origins only; `GET`/`OPTIONS`.
- No cookies, no credentials, no per-user state.

### 2.2 Review console

- OIDC Authorization Code + PKCE against the organisation IdP.
- Access token: JWT, 15-minute lifetime, audience `ruletrace-review`.
- MFA required for `extractor_reviewer`, `verifier`, `publisher`, `admin`.
- Server-side session record with revocation; logout revokes.
- Role hierarchy (coarse, per `database-design.md` §8.1):

| Capability | intake_operator | extractor_reviewer | verifier | publisher | admin |
|---|---|---|---|---|---|
| Read review data | ✓ | ✓ | ✓ | ✓ | ✓ |
| Edit extracted rules (creates revision) | | ✓ | ✓ | | ✓ |
| Record extraction review decision | | ✓ | | | ✓ |
| Record verification decision | | | ✓ | | ✓ |
| Publish / unpublish / withdraw | | | | ✓ | ✓ |
| Manage sources | ✓ | | | | ✓ |
| Manage users / config | | | | | ✓ |
| Bypass publication gate | — | — | — | — | **no such capability** |

- Every mutating call writes `audit_event` with actor, correlation id, and before/after digest.

### 2.3 Internal

- Workers do not call the public API to do their own work; they use service modules directly.
- Internal HTTP endpoints (used by ops/backfill tooling) require mTLS client certificates issued by the platform CA, plus an HMAC-SHA256 signature over method+path+body digest+timestamp (5-minute window) to prevent replay.
- Tokens are per-service, rotated, and scoped to specific endpoint groups.

### 2.4 Authorization enforcement

- FastAPI dependencies resolve `Principal` then `require_role(...)` and `require_source_scope(...)`.
- Object-level checks are mandatory: a reviewer may act only on tasks assigned to them or their team; a verifier cannot approve their own authored revision in a two-approval task (enforced by DB trigger as well).
- Deny-by-default route registry: a test enumerates all routes and asserts each declares an auth dependency and a rate-limit tier.

---

## 3. Cross-cutting conventions

### 3.1 Media type and casing

- JSON only; `application/json; charset=utf-8`.
- `snake_case` keys.
- All ids are UUID strings (UUIDv7).
- All timestamps ISO 8601 UTC (`2026-04-01T09:30:00Z`); date-only fields are `YYYY-MM-DD`.

### 3.2 Standard headers

| Header | Direction | Meaning |
|---|---|---|
| `X-Request-Id` | in/out | Client-supplied or generated; echoed; used in logs |
| `Idempotency-Key` | in | Required for `POST` that creates/updates state; UUID or 16–64 char string |
| `If-None-Match` / `ETag` | in/out | Public GET caching |
| `Retry-After` | out | On 429/503 |
| `X-RateLimit-Limit/Remaining/Reset` | out | All tiers |
| `X-Verification-Status` | out | Mirror of payload state for debugging |
| `Sunset` | out | On deprecated endpoints |

### 3.3 Pagination

Cursor-based, opaque, stable under inserts:

```json
{
  "data": [ ... ],
  "pagination": { "next_cursor": "eyJpZCI6...", "has_more": true, "limit": 25 }
}
```

- `limit` default 25, max 100.
- Cursors encode `(sort_key, id)`; no offsets.
- Invalid cursor → `400 invalid_cursor`.

### 3.4 Filtering and sorting

- Repeatable query params for multi-value: `?scheme_key=a&scheme_key=b`.
- Unknown filter params are rejected (`400 unknown_parameter`) rather than ignored — silently ignored filters create false confidence.
- Sorting limited to an allowlist per endpoint.

### 3.5 Errors (RFC 7807)

```json
{
  "type": "https://ruletrace.example/problems/verification-required",
  "title": "Content is not verified",
  "status": 409,
  "code": "verification_required",
  "detail": "This change set has 2 rule changes awaiting verification.",
  "instance": "/review/v1/change-sets/0192.../publish",
  "request_id": "req_01H...",
  "errors": [
    {"field": "rule_change_ids[1]", "code": "unconfirmed", "message": "Alignment not confirmed"}
  ]
}
```

Stable codes (non-exhaustive):

| HTTP | `code` | Meaning |
|---|---|---|
| 400 | `invalid_request`, `unknown_parameter`, `invalid_cursor`, `schema_validation_failed` | Malformed input |
| 401 | `unauthenticated`, `token_expired` | Missing/invalid credentials |
| 403 | `forbidden`, `insufficient_role`, `out_of_scope`, `csrf_failed` | Authenticated but not allowed |
| 404 | `not_found` | Unknown id or not published |
| 409 | `conflict`, `verification_required`, `four_eyes_required`, `stale_version`, `already_published` | State conflict |
| 410 | `withdrawn` | Content withdrawn |
| 413 | `payload_too_large` | Body limit |
| 422 | `unprocessable_rule`, `quote_mismatch`, `fact_not_in_vocabulary` | Semantically invalid |
| 429 | `rate_limited` | Quota exceeded |
| 500 | `internal_error` | Unexpected |
| 503 | `temporarily_unavailable`, `source_unavailable` | Dependency/backpressure |

Errors never echo submitted applicant fact values. Validation messages reference field paths, not values.

### 3.6 Idempotency

- `Idempotency-Key` stored for 24 h keyed by `(principal, route, key)` with a hash of the request body.
- Replay with the same key and body → original response, `Idempotency-Replayed: true`.
- Same key with a different body → `409 conflict`.

### 3.7 Caching

| Route | Policy |
|---|---|
| Public list/detail | `Cache-Control: public, max-age=60, stale-while-revalidate=300`, strong `ETag` over payload hash |
| Public evidence quotes | `max-age=300` (immutable per version) |
| Impact preview | `no-store` |
| Review/internal | `no-store`, `Pragma: no-cache` |
| Error responses | `no-store` |

Cache invalidation on publish/withdraw targets the change set and its document; a versioned URL suffix (`?v=<etag>`) is not used — ETags suffice.

### 3.8 Payload limits

- Review and internal JSON: 2 MiB.
- Public impact preview: 16 KiB (typed facts only, no free text).
- No file upload endpoints exist in v1.

---

## 4. Shared schemas

### 4.1 `SourceRef`

```json
{
  "source_id": "0192a1...",
  "name": "Example Department of Education",
  "publisher": "Example State Government",
  "trust_tier": "T1",
  "jurisdiction_level": "state",
  "state_code": "XX",
  "official_domain": "education.example.gov.in"
}
```

### 4.2 `DocumentDate` (never merged)

```json
{
  "date": "2026-04-01",
  "status": "explicit",
  "source": "document_metadata",
  "note": null
}
```

`status` ∈ `explicit | derived | unknown | not_applicable`. For `unknown`, `date` is `null`. For `derived`, `note` is mandatory and shown in the UI. `source` ∈ `document_metadata | portal_listing | letter_head_text | server_last_modified | reviewer_entered | unknown`.

### 4.3 `EvidenceRef`

```json
{
  "evidence_id": "0192b2...",
  "page": 3,
  "char_start": 4112,
  "char_end": 4188,
  "quote": "...synthetic illustrative quote...",
  "quote_sha256": "9f2c...",
  "block_id": "p3-b7",
  "table_ref": null,
  "quality": "text",
  "viewer_url": "/documents/0192c3.../versions/2?page=3&span=4112-4188"
}
```

`page` is `null` only when `page_unavailable_reason` is present (verifier-approved). Clients must render an explicit "page reference unavailable" state rather than blank space.

### 4.4 `Verification`

```json
{
  "status": "verified",
  "verified_at": "2026-04-02T11:05:00Z",
  "decision_count": 2,
  "evidence_complete": true,
  "ambiguity_flags": ["table_header_inferred"]
}
```

### 4.5 `Disclaimer`

Returned on every public payload containing rules, changes, or impact:

```json
{
  "version": "2026-04-01",
  "text": "RuleTrace summarises official documents and highlights changes. It is not a government service and does not determine eligibility, approval, or entitlement. Always confirm with the official notification and the administering department.",
  "official_source_url": "https://education.example.gov.in/notifications/1234",
  "machine_readable_notice": "informational_only_no_eligibility_determination"
}
```

### 4.6 `ChangeSummary`

```json
{
  "change_set_id": "0192d4...",
  "document": {"document_id": "0192c3...", "title": "Example Scheme Guidelines", "doc_type": "notification", "scheme_key": "EXAMPLE_SCHEME"},
  "from_version": {"version_id": "0192e5...", "version_no": 1, "publication_date": {"date": "2025-11-10", "status": "explicit", "source": "document_metadata", "note": null}},
  "to_version": {"version_id": "0192f6...", "version_no": 2, "publication_date": {"date": "2026-04-01", "status": "explicit", "source": "document_metadata", "note": null}},
  "effective_date": {"date": null, "status": "unknown", "source": "unknown", "note": "The notification does not state an effective date."},
  "counts": {"threshold_changed": 1, "document_requirement_added": 1, "metadata_only": 0, "unparsed_change": 0},
  "max_severity": "high",
  "directions": ["tightened"],
  "publication_date_changed": false,
  "effective_date_changed": false,
  "requires_review_note": null,
  "published_at": "2026-04-03T08:00:00Z",
  "verification": {"status": "verified", "verified_at": "2026-04-03T07:40:00Z", "decision_count": 2, "evidence_complete": true, "ambiguity_flags": []}
}
```

---

## 5. Public read API

### 5.1 `GET /public/v1/sources`

List official sources being monitored.

Query: `jurisdiction_level`, `state_code`, `scheme_key`, `trust_tier`, `q`, `limit`, `cursor`.

```json
{
  "data": [
    {
      "source_id": "0192a1...",
      "name": "Example Department of Education",
      "publisher": "Example State Government",
      "jurisdiction_level": "state",
      "state_code": "XX",
      "trust_tier": "T1",
      "official_domain": "education.example.gov.in",
      "documents_monitored": 14,
      "last_checked_at": "2026-04-03T06:00:00Z",
      "verified_notice": "Source identity and domain confirmed by a RuleTrace verifier on 2026-02-11."
    }
  ],
  "pagination": {"next_cursor": null, "has_more": false, "limit": 25},
  "disclaimer": { "...": "..." }
}
```

`documents_monitored` is a count of registered documents, not a claim of completeness. The response includes `coverage_note` when the source is newly registered or partially polled:

```json
"coverage_note": "Polling began 2026-02-11; documents published earlier may not be present."
```

### 5.2 `GET /public/v1/documents`

Query: `source_id`, `scheme_key`, `doc_type`, `state_code`, `published_from`, `published_to`, `q`, `sort` (`published_desc|updated_desc|title`), `limit`, `cursor`.

```json
{
  "data": [
    {
      "document_id": "0192c3...",
      "title": "Example Scheme Guidelines",
      "doc_type": "notification",
      "scheme": {"scheme_key": "EXAMPLE_SCHEME", "name": "Example Scholarship", "level": "state", "state_code": "XX"},
      "source": {"source_id": "0192a1...", "name": "Example Department of Education", "trust_tier": "T1"},
      "current_version": {"version_id": "0192f6...", "version_no": 2, "page_count": 9},
      "publication_date": {"date": "2026-04-01", "status": "explicit", "source": "document_metadata", "note": null},
      "effective_date": {"date": null, "status": "unknown", "source": "unknown", "note": "Not stated in the document."},
      "latest_change_set_id": "0192d4...",
      "has_language_variants": false
    }
  ],
  "pagination": {"next_cursor": "eyJpZCI6...", "has_more": true, "limit": 25},
  "disclaimer": { "...": "..." }
}
```

### 5.3 `GET /public/v1/documents/{document_id}`

Returns document metadata, current version summary, version timeline (published versions only), and related documents (corrigenda/amendments) with confirmed relationships only.

```json
{
  "document_id": "0192c3...",
  "title": "Example Scheme Guidelines",
  "doc_type": "notification",
  "language": "en",
  "source": { "...": "..." },
  "scheme": { "...": "..." },
  "current_version": { "...": "..." },
  "dates": {
    "publication": {"date": "2026-04-01", "status": "explicit", "source": "document_metadata", "note": null},
    "effective_from": {"date": null, "status": "unknown", "source": "unknown", "note": "Not stated in the document."},
    "effective_to": {"date": null, "status": "not_applicable", "source": "unknown", "note": null}
  },
  "versions": [
    {"version_id": "0192f6...", "version_no": 2, "publication_date": {"date": "2026-04-01", "status": "explicit", "source": "document_metadata", "note": null}, "is_current": true, "supersedes": "0192e5...", "change_set_id": "0192d4..."},
    {"version_id": "0192e5...", "version_no": 1, "publication_date": {"date": "2025-11-10", "status": "explicit", "source": "portal_listing", "note": null}, "is_current": false, "supersedes": null, "change_set_id": null}
  ],
  "related_documents": [
    {"document_id": "01930a...", "title": "Corrigendum to Example Scheme Guidelines", "relationship": "corrigendum_to", "confirmed_at": "2026-04-02T10:00:00Z"}
  ],
  "official_source_url": "https://education.example.gov.in/notifications/1234",
  "disclaimer": { "...": "..." }
}
```

### 5.4 `GET /public/v1/documents/{document_id}/versions`

Returns the published version timeline. Historical versions remain accessible after supersession. A `410 withdrawn` is returned only if every version is withdrawn.

### 5.5 `GET /public/v1/versions/{version_id}`

Structure summary of a published version: sections, page count, requirement counts, documented rule categories — **not** full rule text (see 5.7).

### 5.6 `GET /public/v1/versions/{version_id}/text?page=n`

Returns stored page text for the version, with block ids matching evidence references.

```json
{
  "version_id": "0192f6...",
  "page": 3,
  "width_pt": 595.0,
  "height_pt": 842.0,
  "blocks": [
    {"block_id": "p3-b7", "type": "paragraph", "bbox": [72.0, 210.5, 523.0, 268.0], "text": "...synthetic illustrative paragraph..."},
    {"block_id": "p3-t1", "type": "table", "bbox": [72.0, 280.0, 523.0, 430.0],
     "table": {"headers": ["Category", "Ceiling (illustrative)"], "rows": [["EXAMPLE-A", "synthetic value"]]}}
  ],
  "extraction": {"method": "pdf_text", "quality_flags": [], "ocr": null},
  "note": "Text is provided for verification of quoted evidence. Layout may differ from the original PDF."
}
```

Page text is public because evidence must be checkable. It is a faithful extraction, not a re-publication of the document; the original PDF link is always shown alongside.

### 5.7 `GET /public/v1/versions/{version_id}/rules`

Verified rules only. Grouped by `requirement_type`.

```json
{
  "version_id": "0192f6...",
  "rules": [
    {
      "rule_id": "01931b...",
      "concept_key": "income_ceiling",
      "requirement_type": "eligibility",
      "applies_to": {"category_codes": ["EXAMPLE-A"], "level": "state", "cycle": "2026-27"},
      "statement": {
        "template": "Household annual income must not exceed {value}.",
        "values": [{"label": "Household annual income ceiling", "value": "synthetic value", "raw": "as printed in the notification"}],
        "modality": "mandatory"
      },
      "modality": "mandatory",
      "temporal": {"effective_from": null, "effective_date_status": "unknown"},
      "verification": {"status": "verified", "verified_at": "2026-04-02T11:05:00Z", "decision_count": 2, "evidence_complete": true, "ambiguity_flags": ["table_header_inferred"]},
      "evidence": [{ "...EvidenceRef...": "" }],
      "read_more_url": "/documents/0192c3.../versions/2#rule-01931b"
    }
  ],
  "requirements": [
    {
      "requirement_id": "01932c...",
      "requirement_type": "document",
      "label": "Income certificate",
      "detail": {"issuer": "As stated in the notification", "copies": null, "self_attestation_allowed": null},
      "is_mandatory": true,
      "verification": { "...": "..." },
      "evidence": [{ "...EvidenceRef...": "" }]
    }
  ],
  "disclaimer": { "...": "..." }
}
```

`statement.template` is a fixed template filled with extracted values; it is not generated prose. If a value is unparsed, the template renders the raw quoted string and the response adds `"value_status": "unparsed"` — never a guessed number.

### 5.8 `GET /public/v1/changes`

The change feed. Published change sets only.

Query: `scheme_key`, `source_id`, `direction`, `change_type`, `severity`, `published_from`, `published_to`, `effective_from`, `effective_to`, `q`, `sort` (`published_desc|effective_desc|severity_desc`), `limit`, `cursor`.

Response: array of `ChangeSummary`.

Explicit behaviour: a change set that affects no verified rule (metadata-only) is returned only when `include_metadata_only=true`, and it never carries `direction`.

### 5.9 `GET /public/v1/changes/{change_set_id}`

Full detail, including side-by-side evidence.

```json
{
  "change_set_id": "0192d4...",
  "document": {"document_id": "0192c3...", "title": "Example Scheme Guidelines", "doc_type": "notification"},
  "scheme": {"scheme_key": "EXAMPLE_SCHEME", "name": "Example Scholarship"},
  "from_version": {"version_id": "0192e5...", "version_no": 1, "publication_date": {"date": "2025-11-10", "status": "explicit", "source": "portal_listing", "note": null}},
  "to_version": {"version_id": "0192f6...", "version_no": 2, "publication_date": {"date": "2026-04-01", "status": "explicit", "source": "document_metadata", "note": null}},
  "dates": {
    "publication_date_change": {"from": "2025-11-10", "to": "2026-04-01", "note": "New version published."},
    "effective_date_change": {"from": {"date": null, "status": "unknown"}, "to": {"date": null, "status": "unknown"}, "note": "Neither version states an effective date."}
  },
  "summary": {
    "counts": {"threshold_changed": 1, "document_requirement_added": 1},
    "max_severity": "high",
    "directions": ["tightened"],
    "plain_language": "Two verified changes were found. One numeric threshold is more restrictive than in the previous version. One additional document is now listed as required.",
    "alignment_method": "structured_key",
    "reviewed_by_count": 2
  },
  "changes": [
    {
      "rule_change_id": "01933d...",
      "change_type": "threshold_changed",
      "concept_key": "income_ceiling",
      "dimension": "parsed_value",
      "direction": "tightened",
      "direction_basis": "ceiling_decreased",
      "severity": "high",
      "before": {
        "rule_id": "01934e...",
        "quote": "...synthetic illustrative previous wording...",
        "evidence": [{ "...EvidenceRef...": "" }],
        "parsed_value": {"value": "synthetic value", "raw": "as printed"}
      },
      "after": {
        "rule_id": "01935f...",
        "quote": "...synthetic illustrative new wording...",
        "evidence": [{ "...EvidenceRef...": "" }],
        "parsed_value": {"value": "synthetic value", "raw": "as printed"}
      },
      "delta": {"numeric_delta": null, "unit": null, "display": "Value decreased; exact delta not shown because units differ between versions."},
      "verification": {"status": "verified", "verified_at": "2026-04-03T07:40:00Z", "decision_count": 2, "evidence_complete": true, "ambiguity_flags": []}
    },
    {
      "rule_change_id": "019360...",
      "change_type": "document_requirement_added",
      "concept_key": "required_document.example_certificate",
      "direction": "tightened",
      "direction_basis": "requirement_added",
      "severity": "medium",
      "before": null,
      "after": {"requirement_id": "01932c...", "label": "Example certificate", "evidence": [{ "...EvidenceRef...": "" }]},
      "delta": null,
      "verification": { "...": "..." }
    }
  ],
  "unknowns": [
    {"item": "effective_date", "why_it_matters": "The notification does not state when the new requirement applies.", "state": "unknown"}
  ],
  "official_source_url": "https://education.example.gov.in/notifications/1234",
  "verification": {"status": "verified", "verified_at": "2026-04-03T07:40:00Z", "decision_count": 2, "evidence_complete": true, "ambiguity_flags": []},
  "disclaimer": { "...": "..." }
}
```

`display` inside `delta` is computed deterministically; no LLM paraphrasing in the response path.

### 5.10 `GET /public/v1/changes/{change_set_id}/explanation`

Constrained, template-bound explanation. **Not a chatbot.** Input: optional `reading_level` (`plain|detailed`) and `language`. No free-text prompt parameter exists.

```json
{
  "change_set_id": "0192d4...",
  "method": "deterministic_template",
  "sections": [
    {"heading": "What the document now says", "text": "...template filled with quoted values...", "evidence": [{ "...EvidenceRef...": "" }]},
    {"heading": "What changed", "text": "...", "evidence": [{ "...EvidenceRef...": "" }]},
    {"heading": "What is not stated", "text": "The document does not state an effective date.", "evidence": []},
    {"heading": "What to do next", "text": "Check the official notification and contact the administering department.", "evidence": []}
  ],
  "official_source_url": "https://education.example.gov.in/notifications/1234",
  "disclaimer": { "...": "..." }
}
```

If the change set is unpublished or unverified → `404`/`409`. Unknown `reading_level`/`language` → `400`. There is no endpoint that accepts arbitrary questions.

### 5.11 `GET /public/v1/schemes`

Directory of tracked schemes with counts of monitored documents and published changes. Counts are described as "documents monitored by RuleTrace", never as total notifications issued.

### 5.12 `GET /public/v1/disclaimers`

Returns the current disclaimer text and version, so clients can pin and display it. Required by the frontend on every page that renders rules or impact.

---

## 6. Applicant impact preview API

### 6.1 Scope and safety

- Purpose: answer "does this published change touch rules relevant to a profile like this, and how?" — never "am I eligible?"
- Facts are self-declared and typed; no uploads, no identity documents, no free text.
- Requests are **not persisted** by default; response includes `stored: false`.
- Preview evaluation runs against published, verified rules only.
- The endpoint is deliberately narrow: it evaluates **one published change set**, not the whole rule corpus. Portfolio-wide "check all schemes" is out of scope for v1 (it invites eligibility framing and heavier privacy exposure).

### 6.2 `POST /public/v1/impact/preview`

Headers: `Idempotency-Key` optional (no state created), `Content-Type: application/json`.

Request (≤ 16 KiB):

```json
{
  "change_set_id": "0192d4...",
  "profile": {
    "facts": {
      "applicant.age_years": 19,
      "household.annual_income_inr": 220000,
      "household.category_code": "EXAMPLE-A",
      "applicant.education_level": "class_12_passed",
      "applicant.state_code": "XX"
    },
    "as_of": "2026-04-05",
    "declared": true
  },
  "consent": {"purpose": "impact_preview", "version": "2026-04-01"}
}
```

Validation rules:

1. Keys must exist in `fact_vocabulary`; unknown keys → `422 fact_not_in_vocabulary`.
2. Value types must match the vocabulary (`integer`, `enum_set` member, etc.).
3. No strings longer than 64 chars; no nested objects beyond one level; no arrays beyond vocabulary enum sets.
4. `declared: true` required — the client asserts the user entered these facts.
5. Rate limited per IP; failures are counted to prevent enumeration.

Response:

```json
{
  "change_set_id": "0192d4...",
  "outcome_class": "possibly_affected",
  "outcome_label": "The change may affect a profile like this, and the effect cannot be fully determined from the document.",
  "affected_changes": [
    {
      "rule_change_id": "01933d...",
      "concept_key": "income_ceiling",
      "direction": "tightened",
      "why": "The document's stated income ceiling changed. Your declared income is below the ceiling shown in the previous version but the comparison requires the exact figures printed in the notification.",
      "before_quote": "...synthetic illustrative previous wording...",
      "after_quote": "...synthetic illustrative new wording...",
      "evidence": [{ "...EvidenceRef...": "" }]
    }
  ],
  "unchanged_context": [
    {"concept_key": "min_age", "statement": "Not changed in this version.", "evidence": [{ "...EvidenceRef...": "" }]}
  ],
  "unknowns": [
    {"fact": "household.annual_income_inr", "why_it_matters": "Income definitions may differ between versions.", "state": "needs_official_confirmation"},
    {"item": "effective_date", "why_it_matters": "The document does not state when the change applies.", "state": "unknown"}
  ],
  "next_steps": [
    "Read the official notification linked below.",
    "Contact the administering department to confirm how the change applies to you."
  ],
  "official_source_url": "https://education.example.gov.in/notifications/1234",
  "disclaimer": { "...": "..." },
  "methodology": {"version": "impact-v1", "evaluated_at": "2026-04-05T12:00:00Z", "rules_evaluated": 1, "rules_unknown": 1},
  "stored": false
}
```

Hard constraints on this response:

- No boolean eligibility field.
- No probability, score, rank, or "chance".
- `outcome_class` is one of five enumerated values; `possibly_affected` and `undetermined` must not be collapsed.
- `unknowns` is mandatory and may not be empty when any relevant fact or date is unknown; the service refuses to return `likely_unaffected` when it had to skip a changed rule.
- If the request's facts do not touch any changed rule, the response is `likely_unaffected` **for this change set only**, with `scope_note`: "This does not address other schemes, other documents, or rules not included in this change."

### 6.3 `GET /public/v1/impact/methodology`

Static, versioned description of how impact classes are computed (three-valued logic, what "unknown" means, why no eligibility determination is produced). Public and cacheable. Required by the disclaimer UI.

### 6.4 Deliberately absent endpoints

- `POST /impact/eligibility`
- `POST /schemes/{id}/check`
- `POST /chat` or any free-form assistant
- `POST /profiles/{id}/documents` (no uploads)
- Any endpoint returning "schemes you qualify for"

Absence is a design decision documented in `architecture.md` §1.2 and ADR-11.

---

## 7. Review console API (`/review/v1`)

All endpoints require OIDC + role + MFA. All responses `no-store`. Every mutation writes `audit_event`.

### 7.1 Work queue

`GET /review/v1/tasks?status=open&task_type=rule_verification&priority_max=2&assigned_to=me`

```json
{
  "data": [
    {
      "task_id": "01936a...",
      "task_type": "rule_verification",
      "target": {"type": "document_version", "id": "0192f6...", "title": "Example Scheme Guidelines", "version_no": 2},
      "priority": 1,
      "status": "open",
      "required_approvals": 1,
      "approvals_recorded": 0,
      "due_at": "2026-04-05T09:00:00Z",
      "opened_reason": "2 candidate rules require verification; 1 date claim is ambiguous.",
      "open_task_count_for_target": 2
    }
  ],
  "pagination": {"next_cursor": null, "has_more": false, "limit": 25}
}
```

### 7.2 Document/version review view

`GET /review/v1/versions/{version_id}/review-packet`

Returns everything a reviewer needs in one payload: metadata, date claims with provenance, page inventory with quality flags, candidates, existing rules and their evidence, open tasks, prior version's rules for side-by-side.

```json
{
  "version_id": "0192f6...",
  "document": {"document_id": "0192c3...", "title": "Example Scheme Guidelines", "doc_type": "notification", "identity_status": "confirmed"},
  "source": {"source_id": "0192a1...", "trust_tier": "T1", "verified_by": "user_0193...", "verified_at": "2026-02-11T00:00:00Z"},
  "fetch_provenance": {"final_url": "https://education.example.gov.in/notifications/1234.pdf", "http_status": 200, "content_sha256": "ab12...", "retrieved_at": "2026-04-01T07:12:00Z", "tls_issuer": "Example Gov CA", "redirects": 0},
  "date_claims": [
    {"claim_type": "publication", "raw_text": "...synthetic...", "parsed_date": "2026-04-01", "parse_status": "parsed", "page_no": 1, "char_start": 0, "char_end": 40},
    {"claim_type": "effective_from", "raw_text": "...synthetic ambiguous phrase...", "parsed_date": null, "parse_status": "relative", "parse_note": "Relative to publication; policy decision required.", "page_no": 1}
  ],
  "pages": [{"page_no": 1, "char_count": 2400, "quality_flags": [], "extraction_method": "pdf_text"}, {"page_no": 7, "char_count": 12, "quality_flags": ["low_text_density"], "extraction_method": "ocr", "ocr": {"engine": "example-ocr", "lang": "en", "confidence": 0.71}}],
  "candidates": [{ "...extraction_candidate...": "" }],
  "rules": [{ "...rule with evidence and revision chain...": "" }],
  "prior_version": {"version_id": "0192e5...", "rules": [{ "...": "" }], "published_at": "2025-11-20T00:00:00Z"},
  "open_tasks": [{ "task_id": "01936a...", "task_type": "rule_verification", "required_approvals": 1 }],
  "candidate_warnings": ["Page 7 is OCR-derived; verify numeric values against the original."]
}
```

### 7.3 Rule correction

`PATCH /review/v1/rules/{rule_id}`

Creates a **new revision** (`revision_no + 1`, `supersedes_rule_id = rule_id`); the original row is never mutated. Requires `extractor_reviewer` or above and a `reason`.

```json
{
  "expected_revision_no": 1,
  "changes": {
    "logic": { "...validated rule AST...": "" },
    "scope": {"category_codes": ["EXAMPLE-A"], "level": "state", "cycle": "2026-27"},
    "modality": "mandatory",
    "temporal": {"effective_from": null, "applies_to_cycle": "2026-27"}
  },
  "evidence": [{"action": "add", "page_no": 3, "char_start": 4112, "char_end": 4188, "quote": "...verbatim...", "block_id": "p3-b7"}],
  "ambiguity_flags": ["table_header_inferred"],
  "reason": "Table header maps column 2 to the income ceiling; candidate had attached it to column 3.",
  "task_id": "01936a..."
}
```

`409 stale_version` if `expected_revision_no` mismatches. `422 quote_mismatch` if the quote is not an exact slice of the page text — the API returns the actual slice boundaries to help the reviewer, never accepting a fuzzy match.

### 7.4 Date decision

`POST /review/v1/versions/{version_id}/date-decisions`

```json
{
  "claim_type": "effective_from",
  "decision": "set_unknown",
  "date": null,
  "reason": "The notification says the change applies 'from the date of issue' but does not print an issue date; treating as unknown rather than inferring from publication.",
  "policy_reference": "date-policy-2026-04-01"
}
```

Allowed decisions: `accept_parsed`, `set_explicit`, `set_derived`, `set_unknown`, `not_applicable`. `set_derived` requires `derivation_note` and is displayed with that note.

### 7.5 Verification decision

`POST /review/v1/tasks/{task_id}/decisions`

```json
{
  "decision": "approve",
  "reason": "Evidence matches page 3 and page 6; modality and scope verified against the official PDF.",
  "rule_ids": ["01931b...", "01932c..."],
  "evidence_checked": [{"evidence_id": "0192b2...", "result": "matches"}]
}
```

- `reason` minimum length enforced (e.g. 20 chars) and stored verbatim.
- Two-approval tasks reject a second approval from the same reviewer (`409 four_eyes_required`).
- Approving a task with a `validation_state='failed'` evidence span → `409 verification_required`.
- Rejecting requires `reason` and moves the target to `rejected` or back to `under_review` per decision.

### 7.6 Change set review

`GET /review/v1/change-sets/{id}` — includes raw diff internals, alignment matches with confidence, both snapshots, and all reviewer notes.

`PATCH /review/v1/change-sets/{id}/rule-changes/{rule_change_id}`

```json
{
  "expected_review_state": "pending",
  "review_state": "corrected",
  "direction": "unknown",
  "severity": "medium",
  "reviewer_note": "Modality is discretionary ('may be revised'), so no direction is claimed."
}
```

Setting `direction` requires a `reviewer_note` explaining the basis when it differs from the engine's `direction_basis`.

`POST /review/v1/change-sets/{id}/publish`

```json
{
  "expected_status": "approved",
  "approval_decision_ids": ["01937b...", "01938c..."],
  "reason": "All changes verified; fourth-eyes approval recorded.",
  "channels": ["public_feed", "notifications"]
}
```

Publication gates (evaluated server-side, cannot be overridden):

1. `to_version.status` ∈ `verified|published`.
2. All `rule_change.review_state` ∈ `confirmed|corrected`.
3. Every affected rule has valid evidence and `verification_status='verified'`.
4. Four-eyes satisfied where `requires_four_eyes`.
5. Disclaimer version is current.
6. No `alignment_unconfirmed` changes remain.

Failure → `409 verification_required` with the specific gate in `errors[]`.

`POST /review/v1/change-sets/{id}/withdraw` requires `publisher` and a reason; sets status `rejected` or withdraws the publication with a public tombstone (`410` on detail, entry retained in feed with `withdrawn: true`).

### 7.6.1 Scheme review (implemented as `/api/v1/schemes/{scheme_id}/review`)

Scheme review is the implemented decision path behind the admin Review Desk. It moves only the
editorial `review_status` (`pending_review` → `approved` → `overturned`), never the scheme
lifecycle `status`. Reviewer identity is read from the authenticated admin principal and cannot
be supplied in the body.

`POST /api/v1/schemes/{scheme_id}/review`

```json
{
  "decision": "approve",
  "reason": "Notification text and issuing authority checked against the official source.",
  "expected_review_status": "pending_review"
}
```

- `decision` ∈ `approve|overturn`; `reason` 10–2000 characters and stored with the decision.
- `overturn` requires the scheme to be currently `approved`; the earlier decision stays in the audit chain.
- `expected_review_status` is an optional compare-and-set guard against concurrent reviewers.
- `200` returns the updated scheme (including `review_status`, `previous_review_status`,
  `review_note`, `reviewed_by_ref`, `reviewed_at`), the decision and the audit event id.
- `404 scheme_not_found`; `409 already_approved`, `409 invalid_review_transition`,
  `409 review_conflict`; `401/403` for an absent or non-admin principal; `422` for an invalid body.
- Audit actions: `scheme.approved`, `scheme.overturned`.

`GET /api/v1/schemes/{scheme_id}/reviews` — append-only review history for the scheme, newest first.

`GET /api/v1/schemes?review_status=pending_review` — paginated queue used by the desk.

### 7.7 Correction reports

`POST /public/v1/correction-reports` (public, rate-limited, CAPTCHA-free but IP-throttled)

```json
{
  "target": {"type": "change_set", "id": "0192d4..."},
  "category": "wrong_value",
  "description": "The page 3 table has two columns; the ceiling appears to be the second column.",
  "reporter_email": null
}
```

Response `202` with `report_id`; creates an `intake_operator` task. It never edits content. Public response never reveals internal state beyond `accepted`.

`GET /review/v1/correction-reports` and `POST /review/v1/correction-reports/{id}/resolve` for triage.

### 7.8 Source management

`POST /review/v1/sources` (intake_operator+)

```json
{
  "name": "Example Department of Education",
  "publisher": "Example State Government",
  "jurisdiction_level": "state",
  "state_code": "XX",
  "base_url": "https://education.example.gov.in",
  "allowed_domains": ["education.example.gov.in"],
  "discovery_mode": "listing_page",
  "listing_urls": {"urls": ["https://education.example.gov.in/notifications"]},
  "poll_cadence_minutes": 720,
  "robots_policy_reviewed_at": "2026-02-10",
  "tos_notes": "Public notifications page; robots.txt permits retrieval of notification PDFs.",
  "trust_tier": "T1"
}
```

Validation:

- `allowed_domains` must be non-empty and must include the host of `base_url`.
- Private/link-local IPs rejected at registration and at fetch time.
- `is_active` defaults to `false`; activation is a separate audited action by an admin after a successful dry-run fetch.

`POST /review/v1/sources/{id}/activate` / `/deactivate` — admin; records reason.

### 7.9 Manual intake

`POST /review/v1/intake/manual-url` — for sources without a listing page. Requires a justification and an existing active source; the URL host must be in `allowed_domains`. Creates a normal ingestion run tagged `trigger=manual`.

---

## 8. Internal pipeline API (`/internal/v1`)

Not publicly routable. Used by ops tooling and cross-process coordination; workers normally call services in-process.

| Method/Path | Purpose |
|---|---|
| `POST /internal/v1/ingestion/runs` | Create a scheduled/backfill run (idempotent on `source_id` + `scheduled_for`) |
| `POST /internal/v1/ingestion/runs/{id}/discovered` | Report discovered URLs (idempotent per URL hash) |
| `POST /internal/v1/versions/{id}/extracted` | Report extraction completion with artifact digests (idempotent on run + config hash) |
| `POST /internal/v1/versions/{id}/candidates` | Submit validated candidates (rejects quote mismatches) |
| `POST /internal/v1/change-sets` | Build a change set between two versions (idempotent) |
| `POST /internal/v1/reprocess` | Create a new extraction run for a version with a specified pipeline version; **never** edits existing rules |
| `POST /internal/v1/revalidate-evidence` | Batch evidence re-validation; returns failing rule ids |
| `GET /internal/v1/queues` | Queue depth and oldest task age for autoscaling/alerting |
| `POST /internal/v1/dead-letters/{id}/replay` | Replay a dead-lettered job after inspection |

Internal mutation responses include `audit_event_id`. All internal endpoints require a signed request; unsigned requests are rejected at the proxy.

---

## 9. Operations endpoints

| Path | Auth | Purpose |
|---|---|---|
| `GET /healthz` | none, internal network | Process liveness, version, build sha |
| `GET /readyz` | none, internal network | DB/Redis/storage reachability; `503` when not ready |
| `GET /metrics` | network policy | Prometheus metrics; no high-cardinality PII labels |
| `GET /ops/v1/audit/verify` | admin + service token | Recompute audit hash chain; returns break count and first break id |

`/healthz` must not touch the database; `/readyz` must not perform writes.

---

## 10. Versioning and deprecation

- Path-based major version. Additive fields and new enum values are non-breaking; clients must tolerate unknown enum values by treating them as unknown (documented in the OpenAPI description).
- Deprecation: `Deprecation` + `Sunset` headers, minimum 90 days, changelog entry, plus email to API-key holders.
- Removing a field requires a major version.
- The public OpenAPI document is generated from Pydantic models and published at `/public/v1/openapi.json`; the review OpenAPI is not public.

---

## 11. Contract tests and guarantees

| Test | Guarantee |
|---|---|
| Snapshot tests on every response schema | No accidental removal/rename of fields |
| Schema assertion: no `eligible`/`approval`/`probability`/`score` fields anywhere | N6 enforced structurally |
| Forbidden-phrase lint over all fixture responses | "you are eligible", "guaranteed", "will be approved", "chance of selection" absent |
| Public route enumeration test | Every public response from `change_set` includes `disclaimer` and `dates` |
| Verification-state test | Requests for `candidate`/`under_review` content return `404`, not partial data |
| Evidence-integrity test | Every rule payload has ≥ 1 evidence with page or explicit unavailable reason |
| Rate-limit test | 429 includes `Retry-After`; impact preview limited tighter than read |
| Idempotency test | Same key + same body returns identical payload and `Idempotency-Replayed` |
| Date test | No endpoint returns a single unlabelled "date" for a document |
| CORS test | Review routes reject public origins; public routes reject credentialed requests |
| Authz matrix test | Each role x each mutating route returns expected 403 |

OpenAPI is the source of truth for the generated TypeScript client; hand-written fetch types are prohibited in `shared/api`.

---

## 12. Example end-to-end public flow (illustrative only)

1. `GET /public/v1/changes?scheme_key=EXAMPLE_SCHEME&sort=published_desc`
2. `GET /public/v1/changes/{id}` → summary, two changes, one unknown (effective date).
3. `GET /public/v1/versions/{to_version}/text?page=3` → verify the quoted span in context.
4. `GET /public/v1/changes/{id}/explanation?reading_level=plain` → deterministic explanation.
5. `POST /public/v1/impact/preview` with a self-declared profile → `possibly_affected` plus unknowns and next steps.
6. User follows `official_source_url` to the department's own document.

Every step after (1) carries the disclaimer and the official URL. No step tells the user whether they qualify.
