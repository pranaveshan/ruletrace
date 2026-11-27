import { motion } from "motion/react";

import { catalogApi } from "../lib/api";
import { useAuth } from "../lib/auth";
import {
  categoryLabel,
  changeTypeLabel,
  conceptLabel,
  formatDate,
  formatValue,
  percent,
  titleCase,
} from "../lib/format";
import { Link } from "../lib/router";
import { useApi } from "../lib/useApi";
import { AlertIcon, ArrowRightIcon, ShieldCheckIcon } from "../components/icons";
import { EASE_OUT } from "../lib/motion";
import { Disclosure } from "../components/motion";
import {
  Badge,
  DirectionBadge,
  ErrorState,
  LinkButton,
  LoadingState,
  Notice,
  PageHeader,
  Panel,
  QuoteBlock,
  SeverityBadge,
  SourceCitation,
  VerificationBadge,
} from "../components/ui";

export default function ChangeDetail({ changeId }: { changeId: string }) {
  const { token } = useAuth();
  const change = useApi((signal) => catalogApi.change(token!, changeId, signal), [token, changeId]);

  if (change.state.status === "loading") {
    return (
      <div className="stack-lg">
        <LoadingState rows={2} />
        <LoadingState rows={3} />
      </div>
    );
  }
  if (change.state.status === "error") {
    return <ErrorState error={change.state.error} onRetry={change.reload} />;
  }

  const data = change.state.data;
  const hasBothQuotes = Boolean(data.before_quote && data.after_quote);

  return (
    <div className="stack-lg">
      <PageHeader
        eyebrow={
          <span className="crumb">
            <Link to="/timeline">Rule changes</Link> / <span>{changeTypeLabel(data.change_type)}</span>
          </span>
        }
        title={conceptLabel(data.concept_key)}
        description={`${categoryLabel(data.category)} · ${data.document_title}`}
        actions={
          <div className="header-badges">
            <VerificationBadge status={data.verification_status} />
            <DirectionBadge direction={data.direction} />
          </div>
        }
        meta={
          <div className="meta-line">
            <span>Recorded {formatDate(data.created_at)}</span>
            <span>Confidence {percent(data.confidence)}</span>
            <SeverityBadge severity={data.severity} />
            {data.substantive ? (
              <Badge tone="outline">Substantive</Badge>
            ) : (
              <Badge tone="neutral">No rule change</Badge>
            )}
          </div>
        }
      />

      <div className="comparison">
        <motion.article
          className="comparison-side comparison-before"
          initial={{ opacity: 0, x: -12 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ duration: 0.45, ease: EASE_OUT }}
        >
          <div className="comparison-head">
            <span className="comparison-version">Version {data.from_version_no}</span>
            <Badge tone="neutral">Previous</Badge>
          </div>
          <p className="value-label">Recorded condition</p>
          <p className="comparison-value">{formatValue(data.old_value)}</p>
          <QuoteBlock label="Official wording" pageNo={data.before_page_no}>
            {data.before_quote ?? "No quotation was recorded for the previous side."}
          </QuoteBlock>
          <SourceCitation
            sourceName={data.source_name}
            documentTitle={data.document_title}
            versionLabel={`Version ${data.from_version_no}`}
            pageNo={data.before_page_no}
            url={data.document_url}
          />
        </motion.article>

        <motion.div
          className="comparison-divider"
          aria-hidden="true"
          initial={{ opacity: 0, scale: 0.85 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ duration: 0.35, delay: 0.16, ease: EASE_OUT }}
        >
          <span>
            <ArrowRightIcon size={18} />
          </span>
        </motion.div>

        <motion.article
          className="comparison-side comparison-after"
          initial={{ opacity: 0, x: 12 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ duration: 0.45, delay: 0.08, ease: EASE_OUT }}
        >
          <div className="comparison-head">
            <span className="comparison-version">Version {data.to_version_no}</span>
            <Badge tone="info">Revised</Badge>
          </div>
          <p className="value-label">Recorded condition</p>
          <p className="comparison-value comparison-value-revised">
            <motion.span
              className="comparison-highlight"
              aria-hidden="true"
              initial={{ scaleX: 0 }}
              animate={{ scaleX: 1 }}
              transition={{ duration: 0.55, delay: 0.42, ease: EASE_OUT }}
            />
            <span className="comparison-value-text">{formatValue(data.new_value)}</span>
          </p>
          <QuoteBlock label="Official wording" pageNo={data.after_page_no}>
            {data.after_quote ?? "No quotation was recorded for the revised side."}
          </QuoteBlock>
          <SourceCitation
            sourceName={data.source_name}
            documentTitle={data.document_title}
            versionLabel={`Version ${data.to_version_no}`}
            pageNo={data.after_page_no}
            url={data.document_url}
          />
        </motion.article>
      </div>

      <div className="evidence-trace" aria-hidden="true">
        <motion.span
          className="evidence-trace-line"
          initial={{ scaleX: 0, opacity: 0 }}
          animate={{ scaleX: 1, opacity: 1 }}
          transition={{ duration: 0.6, delay: 0.45, ease: EASE_OUT }}
        />
        <motion.span
          className="evidence-trace-label"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 0.4, delay: 0.72 }}
        >
          Both quotations traced
        </motion.span>
      </div>

      {!hasBothQuotes ? (
        <Notice tone="warn" title="One side has no recorded quotation">
          A comparison without both verbatim spans is not sufficient on its own. Treat the missing
          side as unknown and check the official document before relying on this change.
        </Notice>
      ) : null}

      <div className="detail-grid">
        <div className="detail-main">
          <Panel title="What changed">
            <dl className="data-list">
              <div>
                <dt>Change type</dt>
                <dd>{changeTypeLabel(data.change_type)}</dd>
              </div>
              <div>
                <dt>Category</dt>
                <dd>{categoryLabel(data.category)}</dd>
              </div>
              <div>
                <dt>Direction</dt>
                <dd>{titleCase(data.direction)}</dd>
              </div>
              <div>
                <dt>Effective date</dt>
                <dd>{data.effective_date ? formatDate(data.effective_date) : "Not stated"}</dd>
              </div>
              <div>
                <dt>Reviewed</dt>
                <dd>
                  {data.verification_status === "verified" ? "Verified against evidence" : "Not verified"}
                </dd>
              </div>

            </dl>
          </Panel>

          <Panel title="Evidence">
            <Disclosure title="Both source quotations" defaultOpen>
              <div className="evidence-pair">
                <div>
                  <p className="evidence-side-label">Before · page {data.before_page_no ?? "—"}</p>
                  <QuoteBlock>{data.before_quote ?? "No quotation recorded."}</QuoteBlock>
                </div>
                <div>
                  <p className="evidence-side-label">After · page {data.after_page_no ?? "—"}</p>
                  <QuoteBlock>{data.after_quote ?? "No quotation recorded."}</QuoteBlock>
                </div>
              </div>
            </Disclosure>
            <div className="evidence-actions">
              <LinkButton to="/evidence" variant="secondary" size="sm">
                Open evidence viewer
              </LinkButton>
            </div>
          </Panel>
        </div>

        <aside className="detail-side">
          <Panel title="Official document">
            <dl className="data-list data-list-tight">
              <div>
                <dt>Source</dt>
                <dd>{data.source_name}</dd>
              </div>
              <div>
                <dt>Document</dt>
                <dd>{data.document_title}</dd>
              </div>
              <div>
                <dt>Versions compared</dt>
                <dd>
                  v{data.from_version_no} → v{data.to_version_no}
                </dd>
              </div>
              <div>
                <dt>Pages cited</dt>
                <dd>
                  {data.before_page_no ?? "—"} → {data.after_page_no ?? "—"}
                </dd>
              </div>
            </dl>
            {data.document_url ? (
              <a href={data.document_url} target="_blank" rel="noreferrer" className="text-link">
                Open official document
              </a>
            ) : null}
          </Panel>

          <Panel title="Reading key">
            <div className="reading-key">
              <div>
                <VerificationBadge status="verified" />
                <p>A reviewer confirmed this change against both quotations.</p>
              </div>
              <div>
                <ShieldCheckIcon size={17} />
                <p>“Before” is the replaced condition, not an earlier prediction.</p>
              </div>
            </div>
            <div className="panel-warning">
              <AlertIcon size={15} />
              <p>Not an eligibility decision. Confirm the change in the original notification.</p>
            </div>
          </Panel>
        </aside>
      </div>
    </div>
  );
}
