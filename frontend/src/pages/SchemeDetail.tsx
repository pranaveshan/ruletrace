import { useState } from "react";

import { catalogApi, schemesApi } from "../lib/api";
import { useAuth } from "../lib/auth";
import {
  categoryLabel,
  changeTypeLabel,
  conceptLabel,
  formatDate,
  percent,
  titleCase,
} from "../lib/format";
import { Link } from "../lib/router";
import { errorMessage, useApi } from "../lib/useApi";
import {
  ArrowRightIcon,
  BookmarkIcon,
  ClockIcon,
  FileSearchIcon,
  ScaleIcon,
  ShieldCheckIcon,
} from "../components/icons";
import {
  Badge,
  Button,
  DirectionBadge,
  EmptyState,
  ErrorState,
  FictionalTag,
  LinkButton,
  LoadingState,
  PageHeader,
  Panel,
  SourceCitation,
  VerificationBadge,
} from "../components/ui";

export default function SchemeDetail({ schemeId }: { schemeId: string }) {
  const { token } = useAuth();
  const scheme = useApi((signal) => schemesApi.get(token!, schemeId, signal), [token, schemeId]);
  const schemeKey = scheme.state.status === "ready" ? scheme.state.data.scheme_key : null;
  const documents = useApi(
    async (signal) =>
      schemeKey
        ? catalogApi.documents(token!, { scheme_key: schemeKey, limit: 6 }, signal)
        : { items: [], total: 0, limit: 6, offset: 0 },
    [token, schemeKey],
  );
  const rules = useApi(
    async (signal) =>
      schemeKey
        ? catalogApi.rules(token!, { scheme_key: schemeKey, limit: 8 }, signal)
        : { items: [], total: 0, limit: 8, offset: 0 },
    [token, schemeKey],
  );
  const changes = useApi(
    async (signal) =>
      schemeKey
        ? catalogApi.changes(token!, { scheme_key: schemeKey, limit: 6 }, signal)
        : { items: [], total: 0, limit: 6, offset: 0 },
    [token, schemeKey],
  );

  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const toggleSave = async () => {
    if (scheme.state.status !== "ready") return;
    setSaving(true);
    setSaveError(null);
    try {
      if (scheme.state.data.saved) {
        await schemesApi.unsave(token!, schemeId);
      } else {
        await schemesApi.save(token!, schemeId);
      }
      scheme.setData({ ...scheme.state.data, saved: !scheme.state.data.saved });
    } catch (error) {
      setSaveError(errorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  if (scheme.state.status === "loading") {
    return (
      <div className="stack-lg">
        <LoadingState rows={2} />
        <LoadingState rows={3} />
      </div>
    );
  }
  if (scheme.state.status === "error") {
    return <ErrorState error={scheme.state.error} onRetry={scheme.reload} />;
  }

  const data = scheme.state.data;

  return (
    <div className="stack-lg">
      <PageHeader
        eyebrow={
          <span className="crumb">
            <Link to="/schemes">Directory</Link> / <span>{data.scheme_key}</span>
          </span>
        }
        title={
          <span className="title-with-tag">
            {data.name} <FictionalTag show={data.is_fictional} />
          </span>
        }
        description={data.administering_body}
        actions={
          <Button
            variant={data.saved ? "secondary" : "primary"}
            loading={saving}
            aria-pressed={data.saved}
            onClick={() => void toggleSave()}
          >
            <BookmarkIcon size={16} />
            {data.saved ? "Saved" : "Save scheme"}
          </Button>
        }
        meta={
          <div className="meta-line">
            <Badge tone="neutral">{titleCase(data.level)}</Badge>
            {data.state_code ? <Badge tone="outline">{data.state_code}</Badge> : null}
            <Badge tone={data.status === "active" ? "good" : "neutral"}>
              {titleCase(data.status)}
            </Badge>
            <span>
              {data.document_count} document{data.document_count === 1 ? "" : "s"}
            </span>
            <span>{data.source_count} approved source{data.source_count === 1 ? "" : "s"}</span>
          </div>
        }
      />

      {saveError ? (
        <div className="flash flash-bad" role="alert">
          <span>{saveError}</span>
          <button type="button" className="flash-close" onClick={() => setSaveError(null)}>
            Dismiss
          </button>
        </div>
      ) : null}

      <div className="detail-grid">
        <div className="detail-main">
          <Panel
            title="Verified rule conditions"
            action={
              <Link to={`/evidence?scheme=${encodeURIComponent(data.scheme_key)}`} className="text-link">
                Evidence viewer
              </Link>
            }
          >
            {rules.state.status === "loading" ? <LoadingState rows={3} /> : null}
            {rules.state.status === "error" ? (
              <ErrorState error={rules.state.error} onRetry={rules.reload} compact />
            ) : null}
            {rules.state.status === "ready" ? (
              rules.state.data.items.length === 0 ? (
                <EmptyState title="No verified rules yet" icon={<ShieldCheckIcon size={22} />}>
                  Rules appear after a reviewer confirms the extracted condition.
                </EmptyState>
              ) : (
                <ul className="rule-list">
                  {rules.state.data.items.map((rule) => (
                    <li key={rule.id}>
                      <Link to={`/evidence?rule=${rule.id}`} className="rule-row">
                        <div>
                          <p className="rule-category">{categoryLabel(rule.category)}</p>
                          <h3>{conceptLabel(rule.concept_key)}</h3>
                          <p className="rule-subject">
                            <span className="mono-note">{rule.subject}</span> · {titleCase(rule.modality)}
                          </p>
                        </div>
                        <div className="rule-row-side">
                          <VerificationBadge status={rule.verification_status} />
                          <span className="confidence">{percent(rule.extraction_confidence)} confidence</span>
                          <ArrowRightIcon size={15} />
                        </div>
                      </Link>
                    </li>
                  ))}
                </ul>
              )
            ) : null}
          </Panel>

          <Panel
            title="Rule changes"
            action={
              <Link to={`/timeline?scheme=${encodeURIComponent(data.scheme_key)}`} className="text-link">
                Open timeline
              </Link>
            }
          >
            {changes.state.status === "loading" ? <LoadingState rows={2} /> : null}
            {changes.state.status === "error" ? (
              <ErrorState error={changes.state.error} onRetry={changes.reload} compact />
            ) : null}
            {changes.state.status === "ready" ? (
              changes.state.data.items.length === 0 ? (
                <EmptyState title="No verified changes" icon={<ClockIcon size={22} />}>
                  Reviewed comparisons appear here with both quotations.
                </EmptyState>
              ) : (
                <ul className="change-list">
                  {changes.state.data.items.map((change) => (
                    <li key={change.id}>
                      <Link to={`/changes/${change.id}`} className="change-row">
                        <div className="change-row-main">
                          <div className="change-row-badges">
                            <DirectionBadge direction={change.direction} />
                            <Badge tone="outline">{changeTypeLabel(change.change_type)}</Badge>
                          </div>
                          <span className="change-row-title">{conceptLabel(change.concept_key)}</span>
                          <span className="change-row-source">
                            v{change.from_version_no} → v{change.to_version_no} ·{" "}
                            {change.source_name}
                            {change.after_page_no ? ` · page ${change.after_page_no}` : ""}
                          </span>
                        </div>
                        <time className="change-row-date" dateTime={change.created_at}>
                          {formatDate(change.created_at)}
                        </time>
                      </Link>
                    </li>
                  ))}
                </ul>
              )
            ) : null}
          </Panel>

          <Panel title="Official documents">
            {documents.state.status === "loading" ? <LoadingState rows={2} /> : null}
            {documents.state.status === "error" ? (
              <ErrorState error={documents.state.error} onRetry={documents.reload} compact />
            ) : null}
            {documents.state.status === "ready" ? (
              documents.state.data.items.length === 0 ? (
                <EmptyState title="No documents for this scheme" icon={<FileSearchIcon size={22} />}>
                  Documents appear once an approved source publishes a notification.
                </EmptyState>
              ) : (
                <ul className="document-list">
                  {documents.state.data.items.map((doc) => (
                    <li key={doc.id} className="document-row">
                      <div>
                        <p className="document-title">{doc.title}</p>
                        <p className="document-meta">
                          {doc.source_name} · {titleCase(doc.doc_type)} ·{" "}
                          {doc.version_count} version{doc.version_count === 1 ? "" : "s"}
                          {doc.current_version ? ` · current v${doc.current_version.version_no}` : ""}
                        </p>
                        <SourceCitation
                          sourceName={doc.source_name}
                          url={doc.canonical_url}
                          versionLabel={
                            doc.current_version ? `Version ${doc.current_version.version_no}` : undefined
                          }
                        />
                      </div>
                      <Badge tone={doc.current_version?.status === "extracted" ? "good" : "neutral"}>
                        {titleCase(doc.current_version?.status ?? "unknown")}
                      </Badge>
                    </li>
                  ))}
                </ul>
              )
            ) : null}
          </Panel>
        </div>

        <aside className="detail-side">
          <Panel title="Approved sources">
            {data.sources.length === 0 ? (
              <EmptyState title="No approved source" icon={<ScaleIcon size={22} />}>
                Without an approved source, this scheme cannot publish evidence.
              </EmptyState>
            ) : (
              <ul className="source-mini-list">
                {data.sources.map((source) => (
                  <li key={source.id}>
                    <p className="source-mini-name">{source.name}</p>
                    <p className="source-mini-meta">
                      Trust tier {source.trust_tier} · approved {formatDate(source.approved_at)}
                    </p>
                    <a href={source.base_url} target="_blank" rel="noreferrer" className="text-link">
                      Visit official site
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel title="Not an eligibility decision">
            <p className="body-copy">
              Conditions are reproduced from official documents with their review status. This page
              does not determine whether you qualify.
            </p>
            <LinkButton to="/impact" variant="secondary" size="sm">
              Open impact report
            </LinkButton>
          </Panel>
        </aside>
      </div>

    </div>
  );
}
