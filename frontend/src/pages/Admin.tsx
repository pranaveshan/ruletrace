import { useEffect, useState, type FormEvent } from "react";

import {
  adminApi,
  type AdminChange,
  type AdminRule,
  type AdminSource,
  type AuditEvent,
  type ChangeSetDetail,
  type ChangeSetSummary,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import {
  categoryLabel,
  changeTypeLabel,
  conceptLabel,
  formatDate,
  formatDateTime,
  formatValue,
  percent,
  titleCase,
} from "../lib/format";
import { errorMessage, useApi } from "../lib/useApi";
import { CheckIcon, FileSearchIcon, ShieldCheckIcon, XIcon } from "../components/icons";
import { SchemeReviewTab } from "../components/SchemeReview";
import {
  Badge,
  Button,
  DirectionBadge,
  EmptyState,
  ErrorState,
  Field,
  LoadingState,
  Notice,
  PageHeader,
  Pagination,
  Panel,
  QuoteBlock,
  SelectInput,
  Tabs,
  TextareaInput,
  TextInput,
  VerificationBadge,
} from "../components/ui";

type AdminTab = "schemes" | "sources" | "rules" | "changes" | "audit";

export default function Admin() {
  const { user, token, adminToken, setAdminToken, clearAdminToken } = useAuth();
  const [tab, setTab] = useState<AdminTab>("schemes");
  const [tokenDraft, setTokenDraft] = useState("");
  const [tokenError, setTokenError] = useState<string | null>(null);

  const roleAdmin = user?.role === "admin";
  const accessToken = roleAdmin ? token : adminToken;

  if (!roleAdmin && !accessToken) {
    return (
      <div className="stack-lg admin-gate">
        <PageHeader
          eyebrow="Restricted"
          title="Administrator review desk"
          description="Administrator access only."
        />
        <Panel title="Administrator access">
          <form
            className="form-stack"
            onSubmit={(event: FormEvent) => {
              event.preventDefault();
              if (tokenDraft.trim().length < 8) {
                setTokenError("Enter the administrator token.");
                return;
              }
              setTokenError(null);
              setAdminToken(tokenDraft);
            }}
          >
            <Field
              label="Administrator token"
              htmlFor="admin-token"
              hint="Held for this browser tab only and never written to the applicant session."
              error={tokenError}
            >
              <TextInput
                id="admin-token"
                type="password"
                autoComplete="off"
                value={tokenDraft}
                onChange={(event) => setTokenDraft(event.target.value)}
                placeholder="Bearer token"
              />
            </Field>
            <Button type="submit">Enter review desk</Button>
          </form>
          <div className="admin-gate-note">
            <ShieldCheckIcon size={17} />
            <p>
              Enforced on the server: a reader session receives{" "}
              <span className="mono-note">403</span>.
            </p>
          </div>
        </Panel>
      </div>
    );
  }

  return (
    <div className="stack-lg">
      <PageHeader
        eyebrow={roleAdmin ? "Administrator session" : "Administrator token"}
        title="Review desk"
        description="Review schemes, sources, rules and comparisons. Every decision is recorded in the audit chain."
        actions={
          <div className="header-actions">
            <Badge tone="navy">
              <ShieldCheckIcon size={14} /> {roleAdmin ? "Admin role" : "Token session"}
            </Badge>
            {!roleAdmin ? (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  clearAdminToken();
                  setTokenDraft("");
                }}
              >
                Clear token
              </Button>
            ) : null}
          </div>
        }
      />

      <Tabs
        label="Administrator sections"
        value={tab}
        onChange={setTab}
        tabs={[
          { value: "schemes", label: "Scheme review" },
          { value: "sources", label: "Sources" },
          { value: "rules", label: "Rule review" },
          { value: "changes", label: "Change review" },
          { value: "audit", label: "Audit log" },
        ]}
      />

      {accessToken ? (
        <>
          {tab === "schemes" ? <SchemeReviewTab token={accessToken} /> : null}
          {tab === "sources" ? <SourcesTab token={accessToken} /> : null}
          {tab === "rules" ? <RulesTab token={accessToken} /> : null}
          {tab === "changes" ? <ChangesTab token={accessToken} /> : null}
          {tab === "audit" ? <AuditTab token={accessToken} /> : null}
        </>
      ) : null}
    </div>
  );
}

// --- sources ---------------------------------------------------------------

function SourcesTab({ token }: { token: string }) {
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [robotsDate, setRobotsDate] = useState("");
  const [termsNotes, setTermsNotes] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const sources = useApi(
    (signal) => adminApi.sources(token, { status: status || undefined, limit: 25, offset }, signal),
    [token, status, offset],
  );

  const approve = async (source: AdminSource) => {
    setError(null);
    if (reason.trim().length < 10) {
      setError("Record a reason of at least 10 characters.");
      return;
    }
    setBusy(source.id);
    try {
      await adminApi.approveSource(token, source.id, {
        reason: reason.trim(),
        robots_policy_reviewed_at: robotsDate || undefined,
        terms_review_notes: termsNotes.trim() || undefined,
      });
      setExpanded(null);
      setReason("");
      setRobotsDate("");
      setTermsNotes("");
      setNotice(`Approved “${source.name}”.`);
      sources.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  };

  const disable = async (source: AdminSource) => {
    setError(null);
    if (reason.trim().length < 10) {
      setError("Record a reason of at least 10 characters.");
      return;
    }
    setBusy(source.id);
    try {
      await adminApi.setSourceStatus(token, source.id, "disabled", reason.trim());
      setExpanded(null);
      setReason("");
      setNotice(`Monitoring disabled for “${source.name}”.`);
      sources.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="stack">
      <div className="filter-bar">
        <SelectInput
          aria-label="Filter sources by status"
          value={status}
          onChange={(event) => {
            setStatus(event.target.value);
            setOffset(0);
          }}
        >
          <option value="">All monitoring states</option>
          <option value="review_required">Review required</option>
          <option value="enabled">Enabled</option>
          <option value="disabled">Disabled</option>
        </SelectInput>
      </div>

      {notice ? (
        <div className="flash flash-good" role="status">
          <span>{notice}</span>
          <button type="button" className="flash-close" onClick={() => setNotice(null)}>
            Dismiss
          </button>
        </div>
      ) : null}
      {error ? (
        <div className="flash flash-bad" role="alert">
          <span>{error}</span>
          <button type="button" className="flash-close" onClick={() => setError(null)}>
            Dismiss
          </button>
        </div>
      ) : null}

      {sources.state.status === "loading" ? <LoadingState rows={4} /> : null}
      {sources.state.status === "error" ? (
        <ErrorState error={sources.state.error} onRetry={sources.reload} />
      ) : null}
      {sources.state.status === "ready" ? (
        sources.state.data.items.length === 0 ? (
          <EmptyState title="No sources match this filter" icon={<FileSearchIcon size={22} />}>
            Nothing is enabled without an explicit approval and robots/terms review.
          </EmptyState>
        ) : (
          <>
            <ul className="admin-list">
              {sources.state.data.items.map((source) => (
                <li key={source.id} className="admin-item">
                  <div className="admin-item-head">
                    <div>
                      <div className="admin-item-title-line">
                        <h2>{source.name}</h2>
                        <Badge
                          tone={
                            source.monitoring_status === "enabled"
                              ? "good"
                              : source.monitoring_status === "review_required"
                                ? "warn"
                                : "neutral"
                          }
                        >
                          {titleCase(source.monitoring_status)}
                        </Badge>
                        <Badge tone="outline">Tier {source.trust_tier}</Badge>
                      </div>
                      <p className="admin-item-sub">
                        {source.issuing_authority} · {source.base_url}
                      </p>
                      <p className="admin-item-meta">
                        {source.schemes.length} linked scheme
                        {source.schemes.length === 1 ? "" : "s"} ·{" "}
                        {source.approved_at
                          ? `approved ${formatDate(source.approved_at)}`
                          : "not approved"}
                      </p>
                    </div>
                    <div className="admin-item-actions">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => {
                          setExpanded(expanded === source.id ? null : source.id);
                          setReason("");
                          setError(null);
                        }}
                      >
                        {source.monitoring_status === "enabled" ? "Change status" : "Review approval"}
                      </Button>
                    </div>
                  </div>

                  {expanded === source.id ? (
                    <div className="admin-form">
                      <Field
                        label="Decision reason"
                        htmlFor={`reason-${source.id}`}
                        hint="Recorded in the audit log. Minimum 10 characters."
                      >
                        <TextareaInput
                          id={`reason-${source.id}`}
                          rows={3}
                          value={reason}
                          onChange={(event) => setReason(event.target.value)}
                          placeholder="What did you review, and why is this decision appropriate?"
                        />
                      </Field>
                      {source.monitoring_status !== "enabled" ? (
                        <div className="form-grid">
                          <Field
                            label="Robots policy reviewed on"
                            htmlFor={`robots-${source.id}`}
                            optional
                          >
                            <TextInput
                              id={`robots-${source.id}`}
                              type="date"
                              value={robotsDate}
                              onChange={(event) => setRobotsDate(event.target.value)}
                            />
                          </Field>
                          <Field
                            label="Terms review notes"
                            htmlFor={`terms-${source.id}`}
                            optional
                          >
                            <TextInput
                              id={`terms-${source.id}`}
                              value={termsNotes}
                              onChange={(event) => setTermsNotes(event.target.value)}
                              placeholder="Record the terms-review outcome"
                            />
                          </Field>
                        </div>
                      ) : null}
                      <div className="admin-form-actions">
                        {source.monitoring_status !== "enabled" ? (
                          <Button
                            variant="primary"
                            size="sm"
                            loading={busy === source.id}
                            onClick={() => void approve(source)}
                          >
                            <CheckIcon size={15} /> Approve and enable
                          </Button>
                        ) : (
                          <Button
                            variant="danger"
                            size="sm"
                            loading={busy === source.id}
                            onClick={() => void disable(source)}
                          >
                            <XIcon size={15} /> Disable monitoring
                          </Button>
                        )}
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            setExpanded(null);
                            setReason("");
                          }}
                        >
                          Cancel
                        </Button>
                      </div>
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
            <Pagination
              total={sources.state.data.total}
              limit={sources.state.data.limit}
              offset={sources.state.data.offset}
              onChange={setOffset}
            />
          </>
        )
      ) : null}
    </div>
  );
}

// --- rules -----------------------------------------------------------------

function RulesTab({ token }: { token: string }) {
  const [status, setStatus] = useState("needs_review");
  const [offset, setOffset] = useState(0);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const rules = useApi(
    (signal) =>
      adminApi.rules(
        token,
        { verification_status: status || undefined, limit: 25, offset },
        signal,
      ),
    [token, status, offset],
  );

  useEffect(() => {
    setExpanded(null);
    setReason("");
  }, [status]);

  const decide = async (rule: AdminRule, decision: "verified" | "rejected") => {
    setError(null);
    if (reason.trim().length < 10) {
      setError("Record a decision reason of at least 10 characters.");
      return;
    }
    setBusy(rule.id);
    try {
      await adminApi.decideRule(token, rule.id, decision, reason.trim());
      setExpanded(null);
      setReason("");
      setNotice(
        `${decision === "verified" ? "Verified" : "Rejected"} “${conceptLabel(rule.concept_key)}”.`,
      );
      rules.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="stack">
      <div className="filter-bar">
        <SelectInput
          aria-label="Filter rules by status"
          value={status}
          onChange={(event) => {
            setStatus(event.target.value);
            setOffset(0);
          }}
        >
          <option value="">All rule states</option>
          <option value="needs_review">Awaiting review</option>
          <option value="candidate">Candidate</option>
          <option value="under_review">In review</option>
          <option value="verified">Verified</option>
          <option value="rejected">Rejected</option>
        </SelectInput>
      </div>

      {notice ? (
        <div className="flash flash-good" role="status">
          <span>{notice}</span>
          <button type="button" className="flash-close" onClick={() => setNotice(null)}>
            Dismiss
          </button>
        </div>
      ) : null}
      {error ? (
        <div className="flash flash-bad" role="alert">
          <span>{error}</span>
          <button type="button" className="flash-close" onClick={() => setError(null)}>
            Dismiss
          </button>
        </div>
      ) : null}

      {rules.state.status === "loading" ? <LoadingState rows={4} /> : null}
      {rules.state.status === "error" ? (
        <ErrorState error={rules.state.error} onRetry={rules.reload} />
      ) : null}
      {rules.state.status === "ready" ? (
        rules.state.data.items.length === 0 ? (
          <EmptyState title="No rules in this state" icon={<ShieldCheckIcon size={22} />}>
            Nothing is published without a reviewer decision.
          </EmptyState>
        ) : (
          <>
            <ul className="admin-list">
              {rules.state.data.items.map((rule) => (
                <li key={rule.id} className="admin-item">
                  <div className="admin-item-head">
                    <div>
                      <div className="admin-item-title-line">
                        <h2>{conceptLabel(rule.concept_key)}</h2>
                        <VerificationBadge status={rule.verification_status} />
                      </div>
                      <p className="admin-item-sub">
                        {categoryLabel(rule.category)} · <span className="mono-note">{rule.subject}</span>{" "}
                        · {titleCase(rule.modality)}
                      </p>
                      <p className="admin-item-meta">
                        Document {rule.document_id.slice(0, 8)} · confidence{" "}
                        {percent(rule.extraction_confidence)} · revision {rule.revision_no}
                      </p>
                      {rule.evidence[0] ? (
                        <div className="admin-evidence">
                          <QuoteBlock pageNo={rule.evidence[0].page_no}>
                            {rule.evidence[0].quote}
                          </QuoteBlock>
                        </div>
                      ) : (
                        <p className="admin-item-meta">No evidence spans recorded.</p>
                      )}
                    </div>
                    <div className="admin-item-actions">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => {
                          setExpanded(expanded === rule.id ? null : rule.id);
                          setReason("");
                          setError(null);
                        }}
                      >
                        Review decision
                      </Button>
                    </div>
                  </div>

                  {expanded === rule.id ? (
                    <div className="admin-form">
                      <Field
                        label="Decision reason"
                        htmlFor={`rule-reason-${rule.id}`}
                        hint="Recorded in the audit chain. Minimum 10 characters."
                      >
                        <TextareaInput
                          id={`rule-reason-${rule.id}`}
                          rows={3}
                          value={reason}
                          onChange={(event) => setReason(event.target.value)}
                          placeholder="Describe what you checked against the quoted evidence."
                        />
                      </Field>
                      <div className="admin-form-actions">
                        <Button
                          variant="primary"
                          size="sm"
                          loading={busy === rule.id}
                          onClick={() => void decide(rule, "verified")}
                        >
                          <CheckIcon size={15} /> Verify rule
                        </Button>
                        <Button
                          variant="danger"
                          size="sm"
                          loading={busy === rule.id}
                          onClick={() => void decide(rule, "rejected")}
                        >
                          <XIcon size={15} /> Reject rule
                        </Button>
                        <Button variant="ghost" size="sm" onClick={() => setExpanded(null)}>
                          Cancel
                        </Button>
                      </div>
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
            <Pagination
              total={rules.state.data.total}
              limit={rules.state.data.limit}
              offset={rules.state.data.offset}
              onChange={setOffset}
            />
          </>
        )
      ) : null}
    </div>
  );
}

// --- comparisons -----------------------------------------------------------

function ChangesTab({ token }: { token: string }) {
  const [status, setStatus] = useState("draft");
  const [offset, setOffset] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const sets = useApi(
    (signal) =>
      adminApi.changeSets(
        token,
        { status: status || undefined, limit: 20, offset },
        signal,
      ),
    [token, status, offset],
  );

  useEffect(() => {
    if (sets.state.status !== "ready") return;
    if (selectedId && sets.state.data.items.some((item) => item.id === selectedId)) return;
    const first = sets.state.data.items[0];
    setSelectedId(first ? first.id : null);
  }, [sets.state, selectedId]);

  const detail = useApi<ChangeSetDetail | null>(
    async (signal) =>
      selectedId ? adminApi.changeSet(token, selectedId, signal) : null,
    [token, selectedId],
  );

  const review = async (
    change: AdminChange,
    decision: "confirm" | "reject",
  ) => {
    setError(null);
    if (reason.trim().length < 10) {
      setError("Record a decision reason of at least 10 characters.");
      return;
    }
    setBusy(change.id);
    try {
      await adminApi.reviewChange(token, change.id, decision, reason.trim());
      setExpanded(null);
      setReason("");
      setNotice(
        `Comparison ${decision === "confirm" ? "confirmed" : "rejected"} for “${conceptLabel(
          change.concept_key,
        )}”.`,
      );
      detail.reload();
      sets.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="stack">
      <div className="filter-bar">
        <SelectInput
          aria-label="Filter change sets by status"
          value={status}
          onChange={(event) => {
            setStatus(event.target.value);
            setOffset(0);
          }}
        >
          <option value="">All change sets</option>
          <option value="draft">Draft</option>
          <option value="blocked">Blocked</option>
          <option value="reviewed">Reviewed</option>
        </SelectInput>
      </div>

      {notice ? (
        <div className="flash flash-good" role="status">
          <span>{notice}</span>
          <button type="button" className="flash-close" onClick={() => setNotice(null)}>
            Dismiss
          </button>
        </div>
      ) : null}
      {error ? (
        <div className="flash flash-bad" role="alert">
          <span>{error}</span>
          <button type="button" className="flash-close" onClick={() => setError(null)}>
            Dismiss
          </button>
        </div>
      ) : null}

      <div className="admin-change-layout">
        <div className="admin-change-index">
          {sets.state.status === "loading" ? <LoadingState rows={4} /> : null}
          {sets.state.status === "error" ? (
            <ErrorState error={sets.state.error} onRetry={sets.reload} compact />
          ) : null}
          {sets.state.status === "ready" ? (
            sets.state.data.items.length === 0 ? (
              <EmptyState title="No change sets in this state">
                Comparisons appear here after two document versions are compared.
              </EmptyState>
            ) : (
              <ul className="changeset-list">
                {sets.state.data.items.map((item: ChangeSetSummary) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      className={`changeset-button${selectedId === item.id ? " changeset-button-active" : ""}`}
                      onClick={() => setSelectedId(item.id)}
                    >
                      <span className="changeset-key">
                        {item.scheme_key ?? `Document ${item.document_id.slice(0, 8)}`}
                      </span>
                      <span className="changeset-meta">
                        {formatDate(item.created_at)} ·{" "}
                        <Badge tone={item.requires_review ? "warn" : item.status === "reviewed" ? "good" : "neutral"}>
                          {titleCase(item.status)}
                        </Badge>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )
          ) : null}
        </div>

        <div className="admin-change-detail">
          {detail.state.status === "loading" ? <LoadingState rows={5} /> : null}
          {detail.state.status === "error" ? (
            <ErrorState error={detail.state.error} onRetry={detail.reload} />
          ) : null}
          {detail.state.status === "ready" && !detail.state.data ? (
            <EmptyState title="Select a comparison">
              Choose a change set to inspect and review each typed change.
            </EmptyState>
          ) : null}
          {detail.state.status === "ready" && detail.state.data ? (
            <div className="stack">
              <Panel
                eyebrow="Change set"
                title={detail.state.data.scheme_key ?? "Comparison detail"}
                action={
                  <Badge tone={detail.state.data.requires_review ? "warn" : "good"}>
                    {detail.state.data.requires_review ? "Review required" : "Review complete"}
                  </Badge>
                }
              >
                <dl className="data-list data-list-tight">
                  <div>
                    <dt>Document</dt>
                    <dd className="mono-note">{detail.state.data.document_id}</dd>
                  </div>
                  <div>
                    <dt>Versions</dt>
                    <dd className="mono-note">
                      {detail.state.data.from_version_id.slice(0, 8)} →{" "}
                      {detail.state.data.to_version_id.slice(0, 8)}
                    </dd>
                  </div>
                  <div>
                    <dt>Status</dt>
                    <dd>{titleCase(detail.state.data.status)}</dd>
                  </div>
                </dl>
              </Panel>

              <ul className="admin-list">
                {detail.state.data.changes.map((change) => (
                  <li key={change.id} className="admin-item">
                    <div className="admin-item-head">
                      <div>
                        <div className="admin-item-title-line">
                          <h2>{conceptLabel(change.concept_key)}</h2>
                          <VerificationBadge status={change.verification_status} />
                          <DirectionBadge direction={change.direction} />
                        </div>
                        <p className="admin-item-sub">
                          {changeTypeLabel(change.change_type)} · {categoryLabel(change.category)}
                        </p>
                        <div className="admin-comparison">
                          <div>
                            <span className="value-label">Before</span>
                            <span className="value-old">{formatValue(change.old_value)}</span>
                          </div>
                          <div>
                            <span className="value-label">After</span>
                            <span className="value-new">{formatValue(change.new_value)}</span>
                          </div>
                        </div>
                        {change.before_quote || change.after_quote ? (
                          <div className="admin-quotes">
                            <QuoteBlock label="Before" pageNo={change.before_page_no}>
                              {change.before_quote ?? "No quotation recorded."}
                            </QuoteBlock>
                            <QuoteBlock label="After" pageNo={change.after_page_no}>
                              {change.after_quote ?? "No quotation recorded."}
                            </QuoteBlock>
                          </div>
                        ) : null}
                      </div>
                      <div className="admin-item-actions">
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => {
                            setExpanded(expanded === change.id ? null : change.id);
                            setReason("");
                            setError(null);
                          }}
                        >
                          Decide
                        </Button>
                      </div>
                    </div>

                    {expanded === change.id ? (
                      <div className="admin-form">
                        <Field
                          label="Decision reason"
                          htmlFor={`change-reason-${change.id}`}
                          hint="Recorded in the audit chain. Minimum 10 characters."
                        >
                          <TextareaInput
                            id={`change-reason-${change.id}`}
                            rows={3}
                            value={reason}
                            onChange={(event) => setReason(event.target.value)}
                            placeholder="Why is this comparison correct or incorrect?"
                          />
                        </Field>
                        <div className="admin-form-actions">
                          <Button
                            variant="primary"
                            size="sm"
                            loading={busy === change.id}
                            onClick={() => void review(change, "confirm")}
                          >
                            <CheckIcon size={15} /> Confirm change
                          </Button>
                          <Button
                            variant="danger"
                            size="sm"
                            loading={busy === change.id}
                            onClick={() => void review(change, "reject")}
                          >
                            <XIcon size={15} /> Reject change
                          </Button>
                          <Button variant="ghost" size="sm" onClick={() => setExpanded(null)}>
                            Cancel
                          </Button>
                        </div>
                      </div>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      </div>
      <Pagination
        total={sets.state.status === "ready" ? sets.state.data.total : 0}
        limit={sets.state.status === "ready" ? sets.state.data.limit : 20}
        offset={offset}
        onChange={setOffset}
      />
    </div>
  );
}

// --- audit -----------------------------------------------------------------

function AuditTab({ token }: { token: string }) {
  const [action, setAction] = useState("");
  const [actor, setActor] = useState("");
  const [offset, setOffset] = useState(0);

  const events = useApi(
    (signal) =>
      adminApi.audit(
        token,
        {
          action: action.trim() || undefined,
          actor_ref: actor.trim() || undefined,
          limit: 50,
          offset,
        },
        signal,
      ),
    [token, action, actor, offset],
  );

  return (
    <div className="stack">
      <div className="filter-bar">
        <TextInput
          aria-label="Filter by action"
          placeholder="Action, e.g. rule.verified"
          value={action}
          onChange={(event) => {
            setAction(event.target.value);
            setOffset(0);
          }}
        />
        <TextInput
          aria-label="Filter by actor reference"
          placeholder="Actor reference"
          value={actor}
          onChange={(event) => {
            setActor(event.target.value);
            setOffset(0);
          }}
        />
      </div>

      {events.state.status === "loading" ? <LoadingState rows={5} /> : null}
      {events.state.status === "error" ? (
        <ErrorState error={events.state.error} onRetry={events.reload} />
      ) : null}
      {events.state.status === "ready" ? (
        events.state.data.items.length === 0 ? (
          <EmptyState title="No audit events match" icon={<FileSearchIcon size={22} />}>
            The append-only audit chain records approvals, verification decisions and review
            outcomes.
          </EmptyState>
        ) : (
          <>
            <div className="table-scroll">
              <table className="data-table audit-table">
                <thead>
                  <tr>
                    <th scope="col">When</th>
                    <th scope="col">Actor</th>
                    <th scope="col">Action</th>
                    <th scope="col">Target</th>
                    <th scope="col">Reason</th>
                    <th scope="col">Details</th>
                  </tr>
                </thead>
                <tbody>
                  {events.state.data.items.map((event: AuditEvent) => (
                    <tr key={event.id}>
                      <td className="cell-nowrap">{formatDateTime(event.occurred_at)}</td>
                      <td>
                        <span className="mono-note">{event.actor_type}</span>
                        <br />
                        {event.actor_ref}
                      </td>
                      <td>
                        <Badge tone="outline">{event.action}</Badge>
                      </td>
                      <td className="cell-muted">
                        {event.target_type}
                        {event.target_id ? (
                          <>
                            <br />
                            <span className="mono-note">{event.target_id.slice(0, 8)}</span>
                          </>
                        ) : null}
                      </td>
                      <td>{event.reason ?? "—"}</td>
                      <td>
                        <details>
                          <summary>View</summary>
                          <pre className="json-block">{JSON.stringify(event.changes, null, 2)}</pre>
                        </details>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              total={events.state.data.total}
              limit={events.state.data.limit}
              offset={events.state.data.offset}
              onChange={setOffset}
            />
          </>
        )
      ) : null}
      <Notice tone="info" title="Append-only record">
        Audit events are hash-chained. This view is read-only; decisions themselves are recorded
        when you make them.
      </Notice>
    </div>
  );
}
