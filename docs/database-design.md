# RuleTrace — Database Design

PostgreSQL 16 + SQLAlchemy 2.x (typed, declarative) + Alembic migrations.

Status: design baseline plus implemented Alembic schema. The executable schema is in `backend/alembic/versions` and the SQLAlchemy models. All example values are **synthetic** and must never be presented as real government rules.

---

## 1. Conventions

| Concern | Decision |
|---|---|
| Primary keys | `uuid` (UUIDv7 generated in app layer for time-sortable inserts) |
| Timestamps | `timestamptz`, always UTC; `created_at`/`updated_at` on mutable tables |
| Immutability | Historical/evidence tables are append-only; triggers reject `UPDATE`/`DELETE` on protected columns and on append-only tables entirely |
| Enumerations | Native PG enums are avoided for evolving vocabularies; use `text` + `CHECK` constraint (or lookup table) so additions are migrations without type rewrites |
| Free-form structures | `jsonb` with JSON Schema validated **in the application before write**, plus a `*_schema_version` column; never store unvalidated jsonb |
| Money | `numeric(14,2)` + `currency char(3)`; never floats |
| Dates | `date` for calendar dates (publication/effective/deadline), `timestamptz` for events. Date-only government dates keep `date` to avoid timezone drift |
| Text | `text` (no length limits on extracted text); `citext` avoided; case-insensitive lookups via lower() indexes |
| Soft delete | Only for `app_user` and saved `applicant_profile` (with `deleted_at`). Content tables are never deleted; they are `withdrawn`/`superseded` |
| Naming | snake_case; join tables named `<a>_<b>`; FKs `<entity>_id` |
| Partitioning | `audit_event` and `impact_assessment` by month (range on `created_at`) once volume warrants; design assumes it is possible |
| Search | `pg_trgm` for title/quotes; optional `tsvector` generated column for public document search |

### 1.1 Why not "one big rules table"

Rules must be (a) comparable across versions, (b) individually evidenced, (c) individually verifiable, and (d) historically immutable. A normalised `rule` + `rule_evidence` + `rule_change` model gives all four. Storing a whole document's parse as one JSON blob would make verification, alignment, and audit impossible.

---

## 2. Entity-relationship overview

```mermaid
erDiagram
  SOURCE ||--o{ DOCUMENT : publishes
  SOURCE ||--o{ INGESTION_RUN : polled_by
  INGESTION_RUN ||--o{ FETCH_ATTEMPT : contains
  DOCUMENT ||--o{ DOCUMENT_VERSION : has
  DOCUMENT_VERSION ||--o{ DOCUMENT_PAGE : contains
  DOCUMENT_VERSION ||--o{ DOCUMENT_ARTIFACT : stored_as
  DOCUMENT_VERSION ||--o{ VERSION_DATE_CLAIM : claims
  DOCUMENT_VERSION ||--o{ EXTRACTION_RUN : processed_by
  DOCUMENT_VERSION ||--o{ RULE : states
  DOCUMENT_VERSION ||--o{ REQUIREMENT : states
  DOCUMENT ||--o{ DOCUMENT_RELATIONSHIP : relates
  EXTRACTION_RUN ||--o{ EXTRACTION_CANDIDATE : produces
  EXTRACTION_CANDIDATE ||--o| RULE : promotes_to
  RULE ||--o{ EVIDENCE_SPAN : evidenced_by
  RULE ||--o{ RULE : supersedes
  DOCUMENT_VERSION ||--o{ CHANGE_SET : from_version
  DOCUMENT_VERSION ||--o{ CHANGE_SET : to_version
  CHANGE_SET ||--o{ RULE_CHANGE : contains
  RULE ||--o{ RULE_CHANGE : before_side
  RULE ||--o{ RULE_CHANGE : after_side
  CHANGE_SET ||--o{ IMPACT_ASSESSMENT : assessed_by
  COHORT ||--o{ IMPACT_ASSESSMENT : scoped_to
  IMPACT_ASSESSMENT ||--o{ IMPACT_FACTOR : explains
  RULE_CHANGE ||--o{ IMPACT_FACTOR : drives
  REVIEW_TASK ||--o{ REVIEW_DECISION : decided_by
  REVIEW_TASK ||--o| DOCUMENT_VERSION : targets
  REVIEW_TASK ||--o| CHANGE_SET : targets
  REVIEW_TASK ||--o| RULE : targets
  APP_USER ||--o{ REVIEW_DECISION : makes
  APP_USER ||--o{ REVIEW_TASK : assigned
  CHANGE_SET ||--o{ PUBLICATION_EVENT : published_by
  SUBSCRIBER ||--o{ SUBSCRIPTION : has
  SOURCE ||--o{ SUBSCRIPTION : followed
  AUDIT_EVENT }o--|| APP_USER : actor
```

---

## 3. Source and ingestion

### 3.1 `source`

Registry of allowed publishers. No URL may be fetched that does not resolve to a source's allowlisted domain.

| Column | Type | Constraints / notes |
|---|---|---|
| `id` | uuid | PK |
| `slug` | text | unique, stable identifier |
| `name` | text | not null |
| `publisher` | text | department/body name |
| `jurisdiction_level` | text | CHECK in (`central`,`state`,`ut`,`institution`) |
| `state_code` | text | null for central |
| `trust_tier` | text | CHECK in (`T1`,`T2`,`T3`); T4 never stored as a pollable source |
| `base_url` | text | not null |
| `allowed_domains` | text[] | not null, non-empty; redirects re-checked against this |
| `discovery_mode` | text | CHECK in (`listing_page`,`sitemap`,`manual_url`,`feed`) |
| `listing_urls` | jsonb | validated per `discovery_mode` |
| `poll_cadence_minutes` | int | CHECK between 30 and 10080 |
| `max_concurrency` | smallint | default 1 |
| `allowed_content_types` | text[] | default `{application/pdf,text/html}` |
| `robots_policy_reviewed_at` | date | null means **not polled** |
| `tos_notes` | text | reviewer justification |
| `is_active` | boolean | default false; enabling requires `robots_policy_reviewed_at` |
| `created_by` | uuid | FK `app_user.id` |
| `created_at`/`updated_at` | timestamptz | |

Constraints: `CHECK (is_active = false OR (trust_tier IN ('T1','T2','T3') AND robots_policy_reviewed_at IS NOT NULL))`.

### 3.2 `source_check`

Health snapshots per source per run: `id`, `source_id`, `checked_at`, `http_status`, `latency_ms`, `result` (`ok`,`blocked`,`error`,`changed_structure`), `detail`. Used for circuit breaking and source-health dashboards. Append-only.

### 3.3 `ingestion_run`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `source_id` | uuid | FK, not null |
| `scheduled_for` | timestamptz | unique with source_id |
| `started_at`/`finished_at` | timestamptz | |
| `status` | text | CHECK in (`queued`,`running`,`succeeded`,`partial`,`failed`,`cancelled`) |
| `trigger` | text | CHECK in (`schedule`,`manual`,`retry`,`backfill`) |
| `stats` | jsonb | counts: discovered, fetched, duplicates, new_versions, errors |
| `error_summary` | text | |
| `pipeline_version` | text | |

Unique: `(source_id, scheduled_for)`. Index: `(source_id, started_at desc)`.

### 3.4 `fetch_attempt`

One HTTP attempt per discovered URL. Append-only.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `ingestion_run_id` | uuid | FK |
| `url` | text | as requested |
| `final_url` | text | after redirects |
| `redirect_chain` | jsonb | validated each hop |
| `method` | text | CHECK in (`GET`,`HEAD`) |
| `http_status` | int | null on transport failure |
| `content_type` | text | from magic-byte sniff, not header alone |
| `content_length` | bigint | |
| `etag` / `last_modified` | text | conditional GET support |
| `tls_subject`/`tls_issuer` | text | provenance |
| `attempt_no` | smallint | 1..3 |
| `outcome` | text | CHECK in (`ok`,`not_modified`,`not_found`,`blocked`,`too_large`,`unsupported_type`,`tls_error`,`timeout`,`error`) |
| `error_detail` | text | scrubbed |
| `content_sha256` | char(64) | null unless outcome=ok |
| `started_at`/`finished_at` | timestamptz | |
| `duration_ms` | int | |

Unique: `(ingestion_run_id, url, attempt_no)`. Index: `(content_sha256)`.

---

## 4. Documents and versions

### 4.1 `document`

The stable identity of a publication (e.g. "Scheme X guidelines"), independent of URL.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `source_id` | uuid | FK |
| `slug` | text | unique per source |
| `title` | text | as published |
| `doc_type` | text | CHECK in (`notification`,`guideline`,`corrigendum`,`amendment`,`faq`,`form`,`circular`,`order`) |
| `scheme_key` | text | nullable; FK-like to `scheme` (see 4.5); null = unclassified |
| `language` | text | BCP-47 (`en`, `hi`) |
| `identity_status` | text | CHECK in (`confirmed`,`provisional`,`split_pending`,`merged_pending`) |
| `canonical_url` | text | current best URL |
| `first_seen_at`/`last_seen_at` | timestamptz | |
| `created_at` | timestamptz | |

Indexes: `(scheme_key)`, `(source_id, doc_type)`, trigram on `title`.

**Identity resolution.** Same URL + changed content → new version of the same document. New URL + near-identical text → proposed version of the existing document pending reviewer confirmation (`identity_status=provisional`). Never auto-merge when uncertain.

### 4.2 `document_version`

Append-only. One row per observed distinct content state.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `document_id` | uuid | FK, not null |
| `version_no` | int | unique with document_id, monotonic |
| `content_sha256` | char(64) | byte hash of the raw artifact |
| `text_sha256` | char(64) | hash of normalised full text; detects format-only changes |
| `retrieved_at` | timestamptz | when RuleTrace fetched it |
| `published_at` | date | **publication** date, nullable |
| `published_at_source` | text | CHECK in (`document_metadata`,`portal_listing`,`letter_head_text`,`server_last_modified`,`reviewer_entered`,`unknown`) |
| `published_at_confidence` | numeric(3,2) | 0..1 |
| `effective_from` | date | nullable |
| `effective_to` | date | nullable |
| `effective_date_status` | text | CHECK in (`explicit`,`derived`,`unknown`,`not_applicable`) |
| `effective_date_derivation` | text | required when status=`derived`; describes the textual basis |
| `supersedes_version_id` | uuid | FK self, nullable |
| `supersession_reason` | text | |
| `status` | text | CHECK in (`fetched`,`extracting`,`extracted`,`extraction_failed`,`in_review`,`verified`,`published`,`superseded`,`withdrawn`) |
| `is_current` | boolean | exactly one true per document (partial unique index) |
| `page_count` | int | |
| `ocr_page_count` | int | |
| `pipeline_version` | text | |
| `withdrawal_reason` | text | required when status=`withdrawn` |
| `created_at` | timestamptz | |

Constraints / indexes:

```sql
CREATE UNIQUE INDEX uq_version_hash ON document_version (document_id, content_sha256);
CREATE UNIQUE INDEX uq_version_no   ON document_version (document_id, version_no);
CREATE UNIQUE INDEX uq_version_current ON document_version (document_id) WHERE is_current;
ALTER TABLE document_version ADD CONSTRAINT ck_effective_explicit
  CHECK (effective_date_status <> 'derived' OR effective_date_derivation IS NOT NULL);
ALTER TABLE document_version ADD CONSTRAINT ck_pub_source
  CHECK (published_at IS NOT NULL OR published_at_source = 'unknown');
```

Immutability trigger rejects `UPDATE` of `content_sha256`, `retrieved_at`, `version_no`, `document_id`, `text_sha256`, and rejects `DELETE`.

### 4.3 `document_artifact`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `version_id` | uuid | FK |
| `kind` | text | CHECK in (`raw`,`normalized`,`layout`,`ocr`,`thumbnail`) |
| `storage_uri` | text | `s3://bucket/key`, content-addressed |
| `sha256` | char(64) | |
| `bytes` | bigint | |
| `mime_type` | text | |
| `created_at` | timestamptz | |

Unique: `(version_id, kind, sha256)`.

### 4.4 `document_page`

| Column | Type | Notes |
|---|---|---|
| `id` | bigserial | PK |
| `version_id` | uuid | FK |
| `page_no` | int | 1-based; unique with version_id |
| `raw_text` | text | engine output before normalisation |
| `normalized_text` | text | offsets in evidence point here |
| `normalization_version` | text | |
| `blocks` | jsonb | layout blocks: `[{block_id,type,bbox,text,table?...}]` |
| `width_pt`/`height_pt` | numeric(7,2) | |
| `text_char_count` | int | |
| `extraction_method` | text | CHECK in (`pdf_text`,`ocr`,`html`,`manual`) |
| `ocr_engine` / `ocr_lang` / `ocr_confidence` | text/text/numeric(4,3) | null when not OCR |
| `quality_flags` | text[] | e.g. `low_text_density`,`table_heavy`,`ligature_heavy`,`rotated` |

Unique `(version_id, page_no)`. Index `(version_id)`.

### 4.5 `version_date_claim`

Conflicting date statements are all preserved; none is privileged by the pipeline.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `version_id` | uuid | FK |
| `claim_type` | text | CHECK in (`publication`,`effective_from`,`effective_to`,`deadline`,`last_date`,`corrigendum_date`) |
| `raw_text` | text | verbatim |
| `parsed_date` | date | nullable |
| `parse_status` | text | CHECK in (`parsed`,`ambiguous`,`unparsed`,`relative`) |
| `parse_note` | text | e.g. "from the date of publication" |
| `page_no` | int | |
| `char_start`/`char_end` | int | |
| `evidence_sha256` | char(64) | |
| `created_at` | timestamptz | |

### 4.6 `document_relationship`

Models corrigenda/amendments explicitly instead of diffing unrelated documents.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `from_document_id` | uuid | FK |
| `to_document_id` | uuid | FK |
| `relationship` | text | CHECK in (`amends`,`corrigendum_to`,`supersedes`,`clarifies`,`withdraws`,`related`) |
| `confirmed_by` | uuid | FK `app_user`, nullable until reviewer confirms |
| `confirmed_at` | timestamptz | |
| `note` | text | |

Unique `(from_document_id, to_document_id, relationship)`.

### 4.7 `scheme`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `scheme_key` | text | unique slug |
| `name` | text | |
| `administering_body` | text | |
| `level` | text | CHECK in (`central`,`state`,`ut`,`institution`) |
| `state_code` | text | |
| `status` | text | lifecycle only: CHECK in (`active`,`discontinued`,`unknown`) |
| `review_status` | text | editorial review: CHECK in (`pending_review`,`approved`,`overturned`); default `pending_review` |
| `previous_review_status` | text | the status the latest decision moved from |
| `review_note` | text | reviewer reason stored with the decision |
| `reviewed_by_ref` | text | reviewer identity taken from the authenticated principal |
| `reviewed_at` | timestamptz | decision time |
| `notes` | text | |

**`scheme` metadata is descriptive only.** It is never used as rule content, and no eligibility information is stored here. Lifecycle `status` is independent of `review_status`: a scheme can remain active in the world while its registry record is pending review or overturned. Every decision is also appended to `audit_event` (`scheme.approved`, `scheme.overturned`), which is the durable review history.

---

## 5. Extraction and rules

### 5.1 `extraction_run`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `version_id` | uuid | FK |
| `pipeline_version` | text | |
| `pdf_engine` / `pdf_engine_version` | text | |
| `ocr_engine` / `ocr_version` | text | |
| `assist_model` / `assist_model_version` | text | null when assist disabled |
| `config_hash` | char(64) | exact config used |
| `started_at`/`finished_at` | timestamptz | |
| `status` | text | CHECK in (`running`,`succeeded`,`partial`,`failed`) |
| `stats` | jsonb | pages, ocr_pages, candidates, rejected_candidates |
| `error_summary` | text | |

Unique `(version_id, config_hash)`; re-runs with new config create new rows.

### 5.2 `extraction_candidate`

Quarantine before a rule exists. Candidates are never public.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `extraction_run_id` | uuid | FK |
| `version_id` | uuid | FK (denormalised for query speed, immutable) |
| `candidate_fingerprint` | char(64) | hash of normalised concept + quote |
| `candidate_type` | text | CHECK in (`eligibility_clause`,`document_requirement`,`deadline`,`process_step`,`definition`,`fee`,`contact`) |
| `proposed_payload` | jsonb | validated against candidate schema |
| `page_no` | int | |
| `char_start`/`char_end` | int | |
| `quote` | text | verbatim from `document_page.normalized_text` |
| `quote_sha256` | char(64) | |
| `method` | text | CHECK in (`deterministic`,`assist`) |
| `confidence` | numeric(4,3) | 0..1 |
| `validation_status` | text | CHECK in (`pending`,`valid`,`invalid_quote`,`invalid_schema`,`duplicate`,`rejected`) |
| `validation_detail` | text | |
| `promoted_rule_id` | uuid | FK `rule`, nullable |
| `created_at` | timestamptz | |

Unique `(extraction_run_id, candidate_fingerprint)`. Index `(version_id, validation_status)`.

**Quote validation is a database-adjacent invariant:** the service checks `normalized_text[char_start:char_end] = quote` before insert; a mismatch sets `validation_status='invalid_quote'` and the candidate cannot be promoted. A nightly job re-validates stored quotes.

### 5.3 `rule`

The canonical structured rule. Belongs to exactly one document version. Editable only by creating a new revision.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `version_id` | uuid | FK, not null |
| `document_id` | uuid | FK, denormalised immutable |
| `scheme_key` | text | not null; scope anchor for alignment |
| `concept_key` | text | not null; e.g. `income_ceiling`, `min_age`, `required_document.x` |
| `requirement_type` | text | CHECK in (`eligibility`,`document`,`deadline`,`process`,`fee`,`definition`) |
| `rule_schema_version` | text | not null |
| `subject` | text | normalised fact path, e.g. `household.annual_income_inr` |
| `logic` | jsonb | validated rule AST (see §6) |
| `scope` | jsonb | category codes, level, cycle, geography |
| `modality` | text | CHECK in (`mandatory`,`conditional`,`discretionary`,`informational`) |
| `temporal` | jsonb | `{effective_from, effective_to, applies_to_cycle}` |
| `exceptions` | jsonb | validated array of sub-conditions, may be empty |
| `ambiguity_flags` | text[] | e.g. `discretionary_language`,`cross_reference`,`table_header_inferred`,`ocr_evidence` |
| `evidence_quality` | text | CHECK in (`text`,`table`,`ocr`,`manual`) |
| `extraction_confidence` | numeric(4,3) | |
| `extraction_method` | text | CHECK in (`deterministic`,`assist`,`reviewer_authored`) |
| `verification_status` | text | CHECK in (`candidate`,`under_review`,`verified`,`rejected`,`superseded`) |
| `supersedes_rule_id` | uuid | FK self, nullable; revision chain |
| `revision_no` | int | default 1; unique with logical rule line |
| `rule_fingerprint` | char(64) | `hash(version_id, concept_key, scope, logic)` for dedupe |
| `created_at`/`updated_at` | timestamptz | |

```sql
CREATE UNIQUE INDEX uq_rule_fingerprint ON rule (version_id, rule_fingerprint);
CREATE INDEX ix_rule_align ON rule (document_id, scheme_key, concept_key);
CREATE INDEX ix_rule_status ON rule (verification_status);
-- Published/verified rules must have evidence (enforced by deferred constraint trigger)
```

Status transitions are enforced in the `rules` service; the DB additionally rejects `verification_status='published'` (not used) and requires at least one `evidence_span` when moving to `verified` via a deferred constraint trigger.

### 5.4 `evidence_span`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `rule_id` | uuid | FK, nullable (also used by requirements) |
| `requirement_id` | uuid | FK, nullable |
| `version_id` | uuid | FK, not null |
| `page_no` | int | not null |
| `page_unavailable_reason` | text | required when page_no cannot be determined; needs verifier approval |
| `char_start`/`char_end` | int | in normalised page text |
| `quote` | text | verbatim |
| `quote_sha256` | char(64) | |
| `block_id` | text | layout block |
| `table_ref` | jsonb | `{table_block_id,row,col}` when from a table cell |
| `bbox` | jsonb | optional `[x0,y0,x1,y1]` |
| `evidence_quality` | text | CHECK in (`text`,`table`,`ocr`,`manual`) |
| `validated_at` | timestamptz | last successful re-validation |
| `validation_state` | text | CHECK in (`valid`,`stale`,`failed`) — `failed` blocks publication of the owning rule |

CHECK: exactly one of `rule_id`, `requirement_id` is non-null.
Append-only except `validated_at`/`validation_state`.

### 5.5 `requirement`

Non-condition obligations (documents, deadlines, process steps, fees).

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `version_id` | uuid | FK |
| `requirement_type` | text | CHECK in (`document`,`deadline`,`process_step`,`fee`) |
| `label` | text | verbatim short label |
| `detail` | jsonb | validated: e.g. `{document_name, issuer, copies, format, self_attestation_allowed}` or `{stage, actor, channel, ordering}` |
| `due_date` | date | nullable; deadline rows |
| `due_date_status` | text | CHECK in (`explicit`,`relative`,`unknown`) |
| `relative_expression` | text | e.g. "within 30 days of portal registration" — never converted into a date |
| `is_mandatory` | boolean | null when the document does not say |
| `verification_status` | text | CHECK in (`candidate`,`under_review`,`verified`,`rejected`,`superseded`) |
| `created_at` | timestamptz | |

### 5.6 Rule representation format (normative)

`rule.logic` is a small typed AST. It is deliberately not a general expression language.

```json
{
  "schema": "ruletrace.rule.v1",
  "operator": "ALL",
  "children": [
    {
      "fact": "applicant.age_years",
      "op": "gte",
      "value": {"type": "integer", "parsed": 18, "unit": "years", "raw": "eighteen years"},
      "modality": "mandatory"
    },
    {
      "operator": "ANY",
      "children": [
        {"fact": "household.category_code", "op": "in",
         "value": {"type": "enum_set", "parsed": ["EXAMPLE-A"], "raw": "Category A"},
         "modality": "mandatory"},
        {"fact": "household.annual_income_inr", "op": "lte",
         "value": {"type": "amount_inr", "parsed": 250000, "raw": "Rs 2.50 lakh"},
         "modality": "mandatory"}
      ]
    }
  ]
}
```

Grammar:

```
Node      ::= Group | Comparison
Group     ::= { operator: "ALL"|"ANY"|"NONE", children: [Node, ...] }   // NONE = none of
Comparison::= { fact, op, value?, range?, modality, source_kind? }
op        ::= "eq"|"neq"|"lt"|"lte"|"gt"|"gte"|"in"|"not_in"|"between"|"exists"|"matches_text"
value     ::= { type, parsed|null, raw, unit? }
type      ::= "amount_inr"|"integer"|"decimal"|"age_years"|"date"|"enum_set"|"boolean"|"duration_days"|"free_text"
modality  ::= "mandatory"|"conditional"|"discretionary"|"informational"
```

Validation rules (enforced in `rules.schema` and mirrored in DB CHECKs where feasible):

1. `ALL`/`ANY`/`NONE` require ≥ 2 children; a single-child group is flattened.
2. `fact` must come from the controlled fact vocabulary; unknown facts are rejected (a new fact requires a vocabulary migration + review).
3. `op` must be type-compatible (`in` requires `enum_set`; numeric ops require numeric types).
4. `parsed` may be `null` only when `raw` is present and the rule carries `ambiguity_flags` containing `value_unparsed`; such rules cannot produce a direction claim.
5. `modality` is mandatory at both node and rule level; the stricter of the two governs.
6. `exceptions[]` entries are themselves nodes, evaluated as `NOT (...)` in applicant terms and rendered explicitly.
7. No `default`, no implicit thresholds, no derived constants.
8. `rule.temporal.effective_from` must equal `document_version.effective_from` or be `null`; a rule cannot claim a different effective date than its document without a reviewer-authored note stored in `temporal.note`.

### 5.7 Fact vocabulary (`fact_vocabulary`)

| Column | Type | Notes |
|---|---|---|
| `fact_key` | text | PK |
| `value_type` | text | one of the value types |
| `label` | text | reviewer-facing |
| `description` | text | neutral definition, no policy guidance |
| `is_sensitive` | boolean | e.g. category, disability, income |
| `allowed_values` | jsonb | for enum facts |
| `version` | int | vocabulary changes are versioned |

Rules referencing a fact absent from the vocabulary cannot be verified. Vocabulary additions require a migration plus reviewer sign-off.

---

## 6. Version comparison

### 6.1 `change_set`

One per (document, from_version, to_version).

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `document_id` | uuid | FK |
| `from_version_id` | uuid | FK |
| `to_version_id` | uuid | FK |
| `diff_pipeline_version` | text | |
| `status` | text | CHECK in (`draft`,`blocked`,`in_review`,`approved`,`published`,`rejected`,`superseded`) |
| `blocked_reason` | text | required when blocked |
| `alignment_method` | text | CHECK in (`structured_key`,`assisted`,`reviewer`)—reviewer when any match was manual |
| `counts` | jsonb | per change_type counts |
| `has_substantive_change` | boolean | false when only metadata/format changed |
| `publication_date_change` | jsonb | `{from, to, reason}` or null |
| `effective_date_change` | jsonb | `{from, to, from_status, to_status, note}` or null |
| `requires_four_eyes` | boolean | computed at build time |
| `created_at`/`updated_at` | timestamptz | |

Unique `(document_id, from_version_id, to_version_id)`. Index `(status, created_at desc)`.

### 6.2 `rule_change`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `change_set_id` | uuid | FK |
| `change_key` | text | stable slug for the change within the set (e.g. `income_ceiling`) |
| `change_type` | text | CHECK in (`rule_added`,`rule_removed`,`threshold_changed`,`operator_changed`,`enum_set_changed`,`subject_changed`,`modality_changed`,`exception_added`,`exception_removed`,`document_requirement_added`,`document_requirement_removed`,`document_requirement_changed`,`deadline_changed`,`process_step_changed`,`scope_changed`,`cycle_changed`,`metadata_only`,`unparsed_change`,`alignment_unconfirmed`) |
| `dimension` | text | which field changed: `parsed_value`,`raw_text`,`operator`,`modality`,`scope`,`exceptions`,`due_date`,... |
| `before_rule_id` / `after_rule_id` | uuid | FK rule, nullable (null = added/removed) |
| `before_snapshot` / `after_snapshot` | jsonb | immutable copy at diff time |
| `before_quote` / `after_quote` | text | verbatim evidence excerpts |
| `before_page_no` / `after_page_no` | int | |
| `delta` | jsonb | typed: `{numeric_delta, percent_delta?, old, new, unit}` — computed only for same-unit numerics |
| `direction` | text | CHECK in (`tightened`,`relaxed`,`neutral`,`unknown`) |
| `direction_basis` | text | human-readable rule used, e.g. `ceiling_decreased` |
| `severity` | text | CHECK in (`info`,`low`,`medium`,`high`,`critical`) |
| `confidence` | numeric(4,3) | |
| `review_state` | text | CHECK in (`pending`,`confirmed`,`corrected`,`rejected`) |
| `reviewer_note` | text | |
| `affected_dimension_hint` | jsonb | which profile facts this change touches |
| `created_at` | timestamptz | |

Unique `(change_set_id, change_key)`. Index `(change_set_id)`, `(direction, severity)`.

`before_snapshot`/`after_snapshot` exist so the published change remains readable even if a rule is later superseded by a correction.

### 6.3 `change_classification_rule` (config-as-data)

Direction semantics must be auditable, not buried in code comments.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `concept_key` | text | e.g. `income_ceiling` |
| `value_semantics` | text | CHECK in (`ceiling`,`floor`,`exact`,`set`,`date`,`modality`,`boolean`) |
| `change_type` | text | matches `rule_change.change_type` |
| `direction` | text | `tightened`/`relaxed`/`neutral`/`unknown` |
| `rationale` | text | why this direction is correct for applicants |
| `version` | int | |
| `approved_by` | uuid | FK `app_user` |

The diff engine loads the active version and records `direction_basis` referencing it.

---

## 7. Impact assessment

### 7.1 `cohort`

A saved, explicit set of criteria or imported profiles. Never a claim about the population.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `name` | text | |
| `description` | text | |
| `creation_method` | text | CHECK in (`manual_criteria`,`imported_profiles`,`partner_submission`) |
| `criteria` | jsonb | filter definition used to build it |
| `member_count` | int | maintained by trigger/job |
| `recorded_from` | text | how members were recorded (method disclosure) |
| `owner_user_id` | uuid | FK |
| `retention_until` | date | |
| `created_at` | timestamptz | |

### 7.2 `applicant_profile` (optional, saved only with explicit consent)

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK, not linked to any identity document |
| `owner_user_id` | uuid | FK; nullable for anonymous saved-by-token flows |
| `consent_version` | text | |
| `consented_at` | timestamptz | |
| `facts` | jsonb | validated against fact vocabulary; no free text |
| `facts_schema_version` | text | |
| `as_of` | date | when the user says facts were true |
| `deleted_at` | timestamptz | soft delete then hard purge job |
| `created_at`/`updated_at` | timestamptz | |

**Prohibited columns (enforced by review + migration checks):** name, address, phone, email, Aadhaar/ID numbers, bank details, document scans, photograph, date of birth in full (age band only if needed), caste certificate numbers.

### 7.3 `impact_assessment`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `change_set_id` | uuid | FK |
| `scope` | text | CHECK in (`cohort`,`single_profile`) |
| `cohort_id` | uuid | FK, nullable |
| `profile_snapshot_hash` | char(64) | hash of facts used; no raw facts for single-profile previews unless saved |
| `methodology_version` | text | |
| `outcome_class` | text | CHECK in (`potentially_affected_adverse`,`potentially_affected_favourable`,`possibly_affected`,`likely_unaffected`,`undetermined`) |
| `affected_rule_change_ids` | uuid[] | |
| `unknowns` | jsonb | list of `{fact, why_it_matters, affected_change_id}` |
| `explanation_template_key` | text | deterministic copy selection |
| `cohort_size` | int | null for single profile |
| `disclaimer_version` | text | |
| `created_at` | timestamptz | |

Constraint: `CHECK (scope <> 'cohort' OR (cohort_id IS NOT NULL AND cohort_size IS NOT NULL))`.
Index `(change_set_id, outcome_class)`.

### 7.4 `impact_factor`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `assessment_id` | uuid | FK |
| `rule_change_id` | uuid | FK |
| `fact_key` | text | nullable |
| `evaluation_before` | text | CHECK in (`true`,`false`,`unknown`,`not_evaluated`) |
| `evaluation_after` | text | same |
| `contribution` | text | CHECK in (`primary`,`contributing`,`contextual`,`unknown_source`) |
| `detail` | text | deterministic explanation |

Three-valued evaluations are stored as text so `unknown` cannot be silently read as false by a client.

### 7.5 `assessment_fact_snapshot` (cohort runs only)

Aggregated, non-identifying counts per fact/value used in a cohort assessment: `assessment_id`, `fact_key`, `value_bucket`, `count`. Enables reproducing a cohort result without retaining member-level data.

---

## 8. Review, publication, audit

### 8.1 `app_user`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `subject_id` | text | OIDC `sub`, unique |
| `email` | text | unique, citext-style lower index |
| `display_name` | text | |
| `role` | text | CHECK in (`intake_operator`,`extractor_reviewer`,`verifier`,`publisher`,`admin`,`reader`) |
| `is_active` | boolean | |
| `mfa_required` | boolean | default true for privileged roles |
| `last_login_at` | timestamptz | |
| `deleted_at` | timestamptz | |
| `created_at` | timestamptz | |

Roles are deliberately coarse; per-source scoping (a reviewer limited to one department) is a future extension via `user_source_scope` (not in v1).

### 8.2 `review_task`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `task_type` | text | CHECK in (`source_verification`,`document_identity`,`date_ambiguity`,`extraction_review`,`rule_verification`,`change_verification`,`impact_review`,`correction_report`,`evidence_revalidation`) |
| `target_type` | text | CHECK in (`source`,`document`,`document_version`,`rule`,`requirement`,`change_set`,`impact_assessment`) |
| `target_id` | uuid | polymorphic; validated by trigger per type |
| `priority` | smallint | 1 highest |
| `status` | text | CHECK in (`open`,`in_progress`,`blocked`,`resolved`,`cancelled`) |
| `assigned_to` | uuid | FK `app_user`, nullable |
| `required_approvals` | smallint | 1 or 2 |
| `approvals_recorded` | smallint | maintained by decision trigger |
| `due_at` | timestamptz | SLA |
| `opened_reason` | text | |
| `closed_at` | timestamptz | |
| `created_at`/`updated_at` | timestamptz | |

Unique `(task_type, target_type, target_id, status)` where status in (`open`,`in_progress`) — prevents duplicate open tasks.

### 8.3 `review_decision`

Append-only.

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `task_id` | uuid | FK |
| `reviewer_id` | uuid | FK |
| `decision` | text | CHECK in (`approve`,`reject`,`request_changes`,`correct`,`acknowledge`) |
| `reason` | text | not null; min length enforced in app |
| `edits` | jsonb | structured diff of reviewer corrections, schema-validated |
| `decided_at` | timestamptz | |
| `decision_seq` | smallint | per task+reviewer |
| `signature_hash` | char(64) | hash of (task, reviewer, decision, reason, edits, decided_at) |

Unique `(task_id, reviewer_id, decision_seq)`. Constraint preventing the same reviewer from supplying both approvals on a `required_approvals=2` task is enforced by trigger.

### 8.4 `publication_event`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | PK |
| `target_type` | text | CHECK in (`change_set`,`document_version`,`rule`) |
| `target_id` | uuid | |
| `action` | text | CHECK in (`publish`,`unpublish`,`withdraw`,`supersede`,`restore`) |
| `actor_id` | uuid | FK |
| `reason` | text | not null |
| `approval_decision_ids` | uuid[] | must be non-empty for publish |
| `public_url` | text | |
| `created_at` | timestamptz | |

### 8.5 `audit_event`

Append-only, hash-chained per stream.

| Column | Type | Notes |
|---|---|---|
| `id` | bigserial | PK |
| `occurred_at` | timestamptz | |
| `actor_type` | text | CHECK in (`user`,`service`,`system`) |
| `actor_id` | text | user id, worker name, or `scheduler` |
| `action` | text | e.g. `rule.verify`, `change.publish`, `profile.delete` |
| `target_type`/`target_id` | text/uuid | |
| `correlation_id` | uuid | request or run id |
| `payload` | jsonb | before/after summary, no secrets, no profile values |
| `prev_hash` | char(64) | |
| `event_hash` | char(64) | `sha256(prev_hash || canonical(payload) || occurred_at || actor || action)` |

Verify job recomputes the chain daily; a break is a P1 incident. `payload` must never contain document text, only identifiers and digests.

### 8.6 `pipeline_error` / `dead_letter_job`

| Table | Columns |
|---|---|
| `pipeline_error` | `id`, `stage`, `target_type`, `target_id`, `error_code`, `error_detail` (scrubbed), `retryable`, `created_at` |
| `dead_letter_job` | `id`, `queue`, `task_name`, `task_kwargs` (no secrets/PII), `attempts`, `first_failed_at`, `last_failed_at`, `resolved_at`, `resolution_note` |

---

## 9. Notifications

| Table | Purpose | Key columns |
|---|---|---|
| `subscriber` | Email subscriber | `id`, `email` (unique, verified), `verified_at`, `unsubscribe_token`, `consent_version`, `created_at`, `deleted_at` |
| `subscription` | What to notify about | `id`, `subscriber_id`, `kind` (`source`,`scheme`,`change_type`), `target_key`, `channel` (`email`,`rss`), `created_at`; unique `(subscriber_id, kind, target_key, channel)` |
| `digest_delivery` | Delivery attempts | `id`, `subscriber_id`, `change_set_ids uuid[]`, `channel`, `status` (`queued`,`sent`,`failed`,`bounced`), `provider_message_id`, `error`, `attempts`, `created_at` |

`digest_delivery` may only reference **published** change sets; enforced by service check and a DB trigger.

---

## 10. Public projection and read models

Public APIs must be fast, cacheable, and impossible to accidentally populate with unverified data. Two views (or materialised views) do this:

```sql
CREATE VIEW v_public_rule AS
SELECT r.*, dv.document_id, dv.effective_from, dv.effective_date_status,
       d.slug AS document_slug, d.title, s.name AS source_name, s.trust_tier
FROM rule r
JOIN document_version dv ON dv.id = r.version_id
JOIN document d ON d.id = r.document_id
JOIN source s ON s.id = d.source_id
WHERE r.verification_status = 'verified'
  AND dv.status IN ('verified','published','superseded')
  AND s.trust_tier IN ('T1','T2','T3')
  AND s.is_active;

CREATE VIEW v_public_change AS
SELECT cs.*, d.title, d.doc_type, d.scheme_key, dv.published_at AS to_published_at
FROM change_set cs
JOIN document d ON d.id = cs.document_id
JOIN document_version dv ON dv.id = cs.to_version_id
WHERE cs.status = 'published';
```

API queries go through these views. A repo-level rule forbids `api` from selecting directly from `rule` or `change_set`.

---

## 11. Key indexes

| Table | Index | Reason |
|---|---|---|
| `document` | `(source_id, doc_type, first_seen_at desc)` | Source pages |
| `document` | `gin (title gin_trgm_ops)` | Title search |
| `document_version` | `(document_id, version_no desc)` | Timeline |
| `document_version` | `(status) WHERE status IN ('in_review','extracted')` | Queues |
| `document_page` | `(version_id, page_no)` unique | Evidence lookup |
| `rule` | `(document_id, scheme_key, concept_key)` | Alignment |
| `rule` | `(version_id) WHERE verification_status='candidate'` | Review queue |
| `evidence_span` | `(rule_id)`, `(version_id, page_no)` | Rendering, re-validation |
| `change_set` | `(status, created_at desc)` | Feeds |
| `rule_change` | `(change_set_id)`, `(direction, severity)` | Detail and filters |
| `review_task` | `(status, priority, due_at)` partial on open | Work queue |
| `impact_assessment` | `(change_set_id, outcome_class)` | Aggregates |
| `audit_event` | `(occurred_at)`, `(target_type,target_id)` | Investigation |

---

## 12. Integrity invariants (database-enforced where practical)

1. A `verified` rule has ≥ 1 `evidence_span` with `validation_state='valid'`.
2. `evidence_span.quote` equals the page slice at validation time (service + nightly job).
3. Every `rule` belongs to a `document_version` whose `document_id` matches `rule.document_id`.
4. `document_version` and `evidence_span` rows cannot be deleted or have protected fields updated.
5. `change_set` cannot be `published` unless all `rule_change` rows are `confirmed`/`corrected` and the `to_version` is verified/published.
6. `publication_event.action='publish'` requires non-empty `approval_decision_ids` pointing at `approve` decisions on the target's task.
7. A two-approval task's approvals come from two distinct reviewers.
8. `impact_assessment` never stores an eligibility verdict — no such column exists.
9. `applicant_profile.facts` keys must exist in `fact_vocabulary` (validated on write; a trigger can check key existence).
10. `audit_event` chain is continuous per stream; `prev_hash` equals the previous row's `event_hash`.

---

## 13. Retention, deletion, and privacy mechanics

| Data | Retention | Deletion mechanics |
|---|---|---|
| Documents, versions, pages, evidence, rules, changes | Indefinite | No delete path; `withdrawn` state only |
| Audit events | ≥ 7 years (legal sign-off) | No delete; export archive |
| Saved applicant profiles | Until user deletes or 24 months of inactivity | Soft delete → purge job hard-deletes row; `audit_event` records a tombstone with no profile content |
| Ephemeral previews | Not stored | Nothing to delete; cache keyed by hash with short TTL |
| Subscribers | Until unsubscribe + 30 days | Hard delete after grace; delivery records retained without email |
| Raw fetch logs / TLS data | 90 days | Purge job; only hashes retained long-term |
| Dead-letter payloads | 30 days | Purge after resolution |

Where a legal hold exists, purge jobs skip the affected rows and record the hold in `audit_event`.

---

## 14. Migration and evolution strategy

- **Forward-only Alembic migrations**, reviewed like code; destructive changes require a two-step deploy (add → backfill → switch reads → drop later).
- **`rule_schema_version` and `facts_schema_version`** allow old rows to be read by new code. Re-normalisation creates new rules (linked via `supersedes_rule_id`), never in-place edits.
- **Pipeline upgrades** produce new `extraction_run`s; old runs remain for repro comparison. A UI switch can show "current parse" vs "original parse".
- **Enum growth** = `CHECK` constraint replacement in a single migration; application code must tolerate unknown values defensively (read as `unknown`, never assume).
- **Partitioning** of `audit_event`, `impact_assessment`, `fetch_attempt` introduced before ~50M rows; partition key `occurred_at`/`created_at`.
- **Seeding** is gated: `seed --synthetic` only writes to non-production and sets `source.name` prefix and an `is_synthetic` flag; CI verifies no synthetic rows exist in a production dump.

---

## 15. What this schema deliberately does not have

- No `eligible` / `qualifies` / `approval_probability` column anywhere.
- No table of "government rules" imported from a third party without evidence.
- No applicant identity documents, no Aadhaar, no bank data, no uploaded certificates.
- No silent default values for thresholds or dates.
- No cross-version mutation of rules; history is additive.
- No single opaque `document_json` blob standing in for structured rules.
