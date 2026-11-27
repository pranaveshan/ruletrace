import { useRef, useState } from "react";

import {
  ApiError,
  adminApi,
  type AdminScheme,
  type SchemeReviewDecision,
} from "../lib/api";
import { formatDateTime } from "../lib/format";
import { errorMessage, useApi } from "../lib/useApi";
import { CheckIcon, FileSearchIcon, ShieldCheckIcon, XIcon } from "./icons";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Field,
  LoadingState,
  Pagination,
  SelectInput,
  TextareaInput,
} from "./ui";

const REVIEW_LABELS: Record<string, { label: string; tone: "good" | "warn" | "bad" }> = {
  pending_review: { label: "Pending review", tone: "warn" },
  approved: { label: "Approved", tone: "good" },
  overturned: { label: "Overturned", tone: "bad" },
};

function reviewLabel(status: string) {
  return REVIEW_LABELS[status] ?? { label: status, tone: "warn" as const };
}

export function SchemeReviewTab({ token }: { token: string }) {
  const [status, setStatus] = useState("pending_review");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  // Synchronous re-entry guard: state updates land after the click handler
  // returns, so a double click could otherwise submit twice.
  const inFlight = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [historyFor, setHistoryFor] = useState<string | null>(null);
  // Bumped after a decision so both the queue and the counts re-read the backend.
  const [version, setVersion] = useState(0);

  const schemes = useApi(
    (signal) =>
      adminApi.schemes(
        token,
        { review_status: status || undefined, limit: 25, offset },
        signal,
      ),
    [token, status, offset, version],
  );

  const counts = useApi(
    async (signal) => {
      const [pending, approved, overturned] = await Promise.all([
        adminApi.schemes(token, { review_status: "pending_review", limit: 1 }, signal),
        adminApi.schemes(token, { review_status: "approved", limit: 1 }, signal),
        adminApi.schemes(token, { review_status: "overturned", limit: 1 }, signal),
      ]);
      return {
        pending_review: pending.total,
        approved: approved.total,
        overturned: overturned.total,
      };
    },
    [token, version],
  );

  const history = useApi(
    (signal) =>
      historyFor === null
        ? Promise.resolve(null)
        : adminApi.schemeReviews(token, historyFor, signal),
    [token, historyFor, version],
  );

  const decide = async (scheme: AdminScheme, decision: "approve" | "overturn") => {
    if (inFlight.current) return; // duplicate-click guard
    setError(null);
    setNotice(null);
    if (reason.trim().length < 10) {
      setError("Record a reason of at least 10 characters.");
      return;
    }
    inFlight.current = true;
    setBusy(scheme.id);
    try {
      const result = await adminApi.reviewScheme(token, scheme.id, {
        decision,
        reason: reason.trim(),
        expected_review_status: scheme.review_status,
      });
      setSelected(null);
      setReason("");
      setNotice(
        decision === "approve"
          ? `Approved “${result.scheme.name}”.`
                                    : `Overturned “${result.scheme.name}”. The earlier decision stays in the history.`,
      );
      setVersion((value) => value + 1);
    } catch (caught) {
      setError(errorMessage(caught));
      if (caught instanceof ApiError && caught.status === 409) {
        // The queue is stale: show the backend's current state instead of the old one.
        setVersion((value) => value + 1);
      }
    } finally {
      inFlight.current = false;
      setBusy(null);
    }
  };

  return (
    <div className="stack">
      <div className="filter-bar">
        <SelectInput
          aria-label="Filter schemes by review status"
          value={status}
          onChange={(event) => {
            setStatus(event.target.value);
            setOffset(0);
            setSelected(null);
            setReason("");
          }}
        >
          <option value="">All review states</option>
          <option value="pending_review">Pending review</option>
          <option value="approved">Approved</option>
          <option value="overturned">Overturned</option>
        </SelectInput>
        <p className="admin-item-meta">
          {counts.state.status === "ready"
            ? `${counts.state.data.pending_review} pending · ${counts.state.data.approved} approved · ${counts.state.data.overturned} overturned`
            : "Counting schemes…"}
        </p>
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

      {schemes.state.status === "loading" ? <LoadingState rows={3} /> : null}
      {schemes.state.status === "error" ? (
        <ErrorState error={schemes.state.error} onRetry={schemes.reload} />
      ) : null}
      {schemes.state.status === "ready" ? (
        schemes.state.data.items.length === 0 ? (
          <EmptyState title="No schemes match this filter" icon={<FileSearchIcon size={22} />}>
            New schemes enter as pending review. Overturning keeps the earlier decision in the
            history.
          </EmptyState>
        ) : (
          <>
            <ul className="admin-list">
              {schemes.state.data.items.map((scheme) => {
                const badge = reviewLabel(scheme.review_status);
                const open = selected === scheme.id;
                return (
                  <li key={scheme.id} className="admin-item">
                    <div className="admin-item-head">
                      <div>
                        <div className="admin-item-title-line">
                          <h2>{scheme.name}</h2>
                          <Badge tone={badge.tone}>{badge.label}</Badge>
                          <Badge tone="outline">{scheme.scheme_key}</Badge>
                        </div>
                        <p className="admin-item-sub">{scheme.administering_body}</p>
                        <p className="admin-item-meta">
                          {scheme.reviewed_at
                            ? `Last decided ${formatDateTime(scheme.reviewed_at)} by ${scheme.reviewed_by_ref ?? "a reviewer"}`
                            : "No reviewer decision recorded yet"}
                          {scheme.previous_review_status
                            ? ` · previous state ${reviewLabel(scheme.previous_review_status).label.toLowerCase()}`
                            : ""}
                        </p>
                      </div>
                      <div className="admin-item-actions">
                        <Button
                          variant="secondary"
                          size="sm"
                          disabled={busy !== null}
                          onClick={() => {
                            setSelected(open ? null : scheme.id);
                            setReason("");
                            setError(null);
                            setHistoryFor(null);
                          }}
                        >
                          {scheme.review_status === "approved" ? "Review decision" : "Decide"}
                        </Button>
                      </div>
                    </div>

                    {scheme.review_note ? (
                      <p className="admin-item-meta">Recorded note: {scheme.review_note}</p>
                    ) : null}

                    {open ? (
                      <div className="admin-form">
                        <Field
                          label="Decision reason"
                          htmlFor={`scheme-reason-${scheme.id}`}
                          hint="Recorded in the audit chain. Minimum 10 characters."
                        >
                          <TextareaInput
                            id={`scheme-reason-${scheme.id}`}
                            rows={3}
                            value={reason}
                            onChange={(event) => setReason(event.target.value)}
                            placeholder="What did you verify, and why is this decision appropriate?"
                          />
                        </Field>
                        <div className="admin-form-actions">
                          {scheme.review_status !== "approved" ? (
                            <Button
                              variant="primary"
                              size="sm"
                              loading={busy === scheme.id}
                              disabled={busy !== null && busy !== scheme.id}
                              onClick={() => void decide(scheme, "approve")}
                            >
                              <CheckIcon size={15} /> Approve scheme
                            </Button>
                          ) : (
                            <Button
                              variant="danger"
                              size="sm"
                              loading={busy === scheme.id}
                              disabled={busy !== null && busy !== scheme.id}
                              onClick={() => void decide(scheme, "overturn")}
                            >
                              <XIcon size={15} /> Overturn approval
                            </Button>
                          )}
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => {
                              setHistoryFor(historyFor === scheme.id ? null : scheme.id);
                            }}
                          >
                            <ShieldCheckIcon size={15} />{" "}
                            {historyFor === scheme.id ? "Hide history" : "Review history"}
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => {
                              setSelected(null);
                              setReason("");
                              setHistoryFor(null);
                            }}
                          >
                            Cancel
                          </Button>
                        </div>

                        {historyFor === scheme.id ? (
                          <div className="review-history">
                            {history.state.status === "loading" ? (
                              <p className="admin-item-meta">Loading decisions…</p>
                            ) : null}
                            {history.state.status === "error" ? (
                              <p className="admin-item-meta">
                                {errorMessage(history.state.error)}
                              </p>
                            ) : null}
                            {history.state.status === "ready" && history.state.data ? (
                              history.state.data.items.length === 0 ? (
                                <p className="admin-item-meta">No decisions recorded yet.</p>
                              ) : (
                                <ol>
                                  {history.state.data.items.map((item: SchemeReviewDecision) => (
                                    <li key={item.id}>
                                      <strong>
                                        {item.action === "scheme.approved" ? "Approved" : "Overturned"}
                                      </strong>{" "}
                                      {formatDateTime(item.occurred_at)} · {item.actor_ref}
                                      <br />
                                      <span className="admin-item-meta">
                                        {item.reason ?? "No reason recorded."}
                                      </span>
                                    </li>
                                  ))}
                                </ol>
                              )
                            ) : null}
                          </div>
                        ) : null}
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>
            <Pagination
              total={schemes.state.data.total}
              limit={schemes.state.data.limit}
              offset={schemes.state.data.offset}
              onChange={setOffset}
            />
          </>
        )
      ) : null}
    </div>
  );
}
