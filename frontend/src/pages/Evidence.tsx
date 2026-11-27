import { useEffect, useState } from "react";

import { catalogApi } from "../lib/api";
import { useAuth } from "../lib/auth";
import { categoryLabel, conceptLabel, percent, titleCase } from "../lib/format";
import { useQueryParams, useRouter } from "../lib/router";
import { useApi, useDebounced } from "../lib/useApi";
import { FileSearchIcon, SearchIcon } from "../components/icons";
import {
  Badge,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  Panel,
  QuoteBlock,
  SelectInput,
  SourceCitation,
  TextInput,
  VerificationBadge,
} from "../components/ui";

const CATEGORIES = [
  "income_threshold",
  "education_requirement",
  "minimum_marks",
  "eligible_courses",
  "eligible_institutions",
  "age_requirement",
  "category_condition",
  "required_documents",
  "application_opening_date",
  "application_deadline",
  "renewal_condition",
  "benefit_amount",
];

export default function EvidenceViewer() {
  const { token } = useAuth();
  const params = useQueryParams();
  const { navigate } = useRouter();
  const scheme = params.get("scheme") ?? "";
  const selectedFromUrl = params.get("rule");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(selectedFromUrl);
  const debounced = useDebounced(query.trim(), 300);

  const rules = useApi(
    (signal) =>
      catalogApi.rules(
        token!,
        {
          q: debounced || undefined,
          category: category || undefined,
          scheme_key: scheme || undefined,
          limit: 20,
          offset,
        },
        signal,
      ),
    [token, debounced, category, scheme, offset],
  );

  useEffect(() => {
    if (selected) return;
    if (rules.state.status === "ready" && rules.state.data.items.length > 0) {
      const first = rules.state.data.items[0];
      if (first) setSelected(first.id);
    }
  }, [rules.state, selected]);

  const detail = useApi(
    async (signal) => (selected ? catalogApi.rule(token!, selected, signal) : null),
    [token, selected],
  );

  const choose = (id: string) => {
    setSelected(id);
    const next = new URLSearchParams();
    if (scheme) next.set("scheme", scheme);
    next.set("rule", id);
    navigate(`/evidence?${next.toString()}`, { replace: true });
  };

  return (
    <div className="stack-lg">
      <PageHeader
        eyebrow="Evidence"
        title="Evidence viewer"
        description="Each verified rule links to the page text that supports it."
      />

      <div className="evidence-layout">
        <div className="evidence-index">
          <div className="filter-bar filter-bar-stack">
            <div className="search-field">
              <SearchIcon size={16} />
              <TextInput
                aria-label="Search verified rules"
                placeholder="Search concept or subject"
                value={query}
                onChange={(event) => {
                  setQuery(event.target.value);
                  setOffset(0);
                  setSelected(null);
                }}
              />
            </div>
            <SelectInput
              aria-label="Filter by category"
              value={category}
              onChange={(event) => {
                setCategory(event.target.value);
                setOffset(0);
                setSelected(null);
              }}
            >
              <option value="">All categories</option>
              {CATEGORIES.map((item) => (
                <option key={item} value={item}>
                  {categoryLabel(item)}
                </option>
              ))}
            </SelectInput>
          </div>

          {rules.state.status === "loading" ? <LoadingState rows={4} /> : null}
          {rules.state.status === "error" ? (
            <ErrorState error={rules.state.error} onRetry={rules.reload} compact />
          ) : null}
          {rules.state.status === "ready" ? (
            rules.state.data.items.length === 0 ? (
              <EmptyState title="No verified rules found" icon={<FileSearchIcon size={22} />}>
                Try a broader search or clear the category filter.
              </EmptyState>
            ) : (
              <>
                <p className="result-count">
                  {rules.state.data.total} verified rule
                  {rules.state.data.total === 1 ? "" : "s"}
                </p>
                <ul className="evidence-rule-list">
                  {rules.state.data.items.map((rule) => (
                    <li key={rule.id}>
                      <button
                        type="button"
                        className={`evidence-rule${selected === rule.id ? " evidence-rule-active" : ""}`}
                        onClick={() => choose(rule.id)}
                        aria-pressed={selected === rule.id}
                      >
                        <span className="evidence-rule-top">
                          <span className="evidence-rule-category">{categoryLabel(rule.category)}</span>
                          <VerificationBadge status={rule.verification_status} />
                        </span>
                        <span className="evidence-rule-title">{conceptLabel(rule.concept_key)}</span>
                        <span className="evidence-rule-meta">
                          {rule.source_name} · v{rule.version_no} ·{" "}
                          {percent(rule.extraction_confidence)} confidence
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
                {rules.state.data.total > rules.state.data.limit ? (
                  <div className="mini-pagination">
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={offset === 0}
                      onClick={() => {
                        setOffset(Math.max(0, offset - 20));
                        setSelected(null);
                      }}
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={offset + 20 >= rules.state.data.total}
                      onClick={() => {
                        setOffset(offset + 20);
                        setSelected(null);
                      }}
                    >
                      Next
                    </button>
                  </div>
                ) : null}
              </>
            )
          ) : null}
        </div>

        <div className="evidence-detail">
          {detail.state.status === "loading" ? <LoadingState rows={4} /> : null}
          {detail.state.status === "error" ? (
            <ErrorState error={detail.state.error} onRetry={detail.reload} />
          ) : null}
          {detail.state.status === "ready" && detail.state.data === null ? (
            <EmptyState title="Select a rule" icon={<FileSearchIcon size={22} />}>
              Choose a rule to read its source evidence.
            </EmptyState>
          ) : null}
          {detail.state.status === "ready" && detail.state.data ? (
            <article className="evidence-sheet">
              <header className="evidence-sheet-head">
                <div>
                  <p className="eyebrow">{categoryLabel(detail.state.data.category)}</p>
                  <h2>{conceptLabel(detail.state.data.concept_key)}</h2>
                  <p className="page-lede">
                    <span className="mono-note">{detail.state.data.subject}</span> ·{" "}
                    {titleCase(detail.state.data.modality)}
                  </p>
                </div>
                <VerificationBadge status={detail.state.data.verification_status} />
              </header>

              <div className="evidence-sheet-meta">
                <div>
                  <span className="value-label">Document</span>
                  <span>{detail.state.data.document_title}</span>
                </div>
                <div>
                  <span className="value-label">Version</span>
                  <span>v{detail.state.data.version_no}</span>
                </div>
                <div>
                  <span className="value-label">Confidence</span>
                  <span>{percent(detail.state.data.extraction_confidence)}</span>
                </div>
                <div>
                  <span className="value-label">Method</span>
                  <span>Deterministic extraction</span>
                </div>
              </div>

              <SourceCitation
                sourceName={detail.state.data.source_name}
                documentTitle={detail.state.data.document_title}
                versionLabel={`Version ${detail.state.data.version_no}`}
                url={detail.state.data.document_url}
              />

              <section className="evidence-spans">
                <div className="section-line">
                  <h3>Verbatim evidence</h3>
                  <Badge tone="neutral">
                    {detail.state.data.evidence.length} span
                    {detail.state.data.evidence.length === 1 ? "" : "s"}
                  </Badge>
                </div>
                {detail.state.data.evidence.length === 0 ? (
                  <EmptyState title="No evidence spans returned">
                    A verified rule should carry at least one span. Treat the absence as a data
                    quality issue and do not rely on the condition.
                  </EmptyState>
                ) : (
                  detail.state.data.evidence.map((item) => (
                    <div key={item.id} className="evidence-span">
                      <QuoteBlock label={`Page ${item.page_no}`}>{item.quote}</QuoteBlock>
                      <dl className="evidence-span-meta">
                        <div>
                          <dt>Validation</dt>
                          <dd>
                            <Badge tone={item.validation_state === "valid" ? "good" : "warn"}>
                              {titleCase(item.validation_state)}
                            </Badge>
                          </dd>
                        </div>
                        <div>
                          <dt>Quality</dt>
                          <dd>{titleCase(item.evidence_quality)}</dd>
                        </div>
                        <div>
                          <dt>Character span</dt>
                          <dd className="mono-note">
                            {item.char_start}–{item.char_end}
                          </dd>
                        </div>
                        <div>
                          <dt>SHA-256</dt>
                          <dd className="mono-note break-all">{item.quote_sha256}</dd>
                        </div>
                      </dl>
                    </div>
                  ))
                )}
              </section>

              <section className="evidence-structure">
                <div className="section-line">
                  <h3>Structured condition</h3>
                  <Badge tone="outline">Reproduced from the document</Badge>
                </div>
                <dl className="data-list">
                  <div>
                    <dt>Extracted logic</dt>
                    <dd className="mono-note break-all">
                      {JSON.stringify(detail.state.data.logic, null, 2)}
                    </dd>
                  </div>
                  <div>
                    <dt>Scope</dt>
                    <dd className="mono-note break-all">
                      {JSON.stringify(detail.state.data.scope, null, 2)}
                    </dd>
                  </div>
                  <div>
                    <dt>Amendments</dt>
                    <dd>
                      {detail.state.data.exceptions.length === 0
                        ? "No recorded exceptions"
                        : `${detail.state.data.exceptions.length} recorded exception(s)`}
                    </dd>
                  </div>
                  <div>
                    <dt>Ambiguity flags</dt>
                    <dd>
                      {detail.state.data.ambiguity_flags.length === 0
                        ? "None"
                        : detail.state.data.ambiguity_flags.join(", ")}
                    </dd>
                  </div>
                </dl>
              </section>

              <p className="sheet-footnote">
                Shown as recorded at extraction. Confirm against the linked document.
              </p>
            </article>
          ) : null}
        </div>
      </div>

      <Panel title="What appears here">
        <p className="body-copy">
          Only documents from approved sources and rules a reviewer has verified. Unapproved
          sources and unreviewed observations are not shown.
        </p>
      </Panel>
    </div>
  );
}
