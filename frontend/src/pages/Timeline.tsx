import { useState } from "react";
import { motion } from "motion/react";

import { catalogApi } from "../lib/api";
import { useAuth } from "../lib/auth";
import {
  changeTypeLabel,
  conceptLabel,
  formatDate,
  formatMonth,
  formatValue,
} from "../lib/format";
import { Link, useQueryParams } from "../lib/router";
import { useApi } from "../lib/useApi";
import { ArrowRightIcon, ClockIcon } from "../components/icons";
import { EASE_OUT } from "../lib/motion";
import {
  Badge,
  DirectionBadge,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  Pagination,
  SelectInput,
  SourceCitation,
  TextInput,
  VerificationBadge,
} from "../components/ui";

const PAGE_SIZE = 15;

const CHANGE_TYPES = [
  "threshold_changed",
  "deadline_changed",
  "requirement_added",
  "requirement_removed",
  "document_requirement_added",
  "document_requirement_removed",
  "document_requirement_changed",
  "benefit_amount_changed",
  "scope_changed",
  "logic_changed",
  "editorial_change",
];

function groupByMonth<T extends { created_at: string }>(items: T[]) {
  const groups: Array<{ month: string; items: T[] }> = [];
  for (const item of items) {
    const month = item.created_at.slice(0, 7);
    const last = groups[groups.length - 1];
    if (last && last.month === month) last.items.push(item);
    else groups.push({ month, items: [item] });
  }
  return groups;
}

export default function Timeline() {
  const { token } = useAuth();
  const params = useQueryParams();
  const [scheme, setScheme] = useState(params.get("scheme") ?? "");
  const [direction, setDirection] = useState("");
  const [changeType, setChangeType] = useState("");
  const [concept, setConcept] = useState("");
  const [offset, setOffset] = useState(0);

  const changes = useApi(
    (signal) =>
      catalogApi.changes(
        token!,
        {
          scheme_key: scheme.trim() || undefined,
          direction: direction || undefined,
          change_type: changeType || undefined,
          concept_key: concept.trim() || undefined,
          limit: PAGE_SIZE,
          offset,
        },
        signal,
      ),
    [token, scheme, direction, changeType, concept, offset],
  );

  const groups = changes.state.status === "ready" ? groupByMonth(changes.state.data.items) : [];

  return (
    <div className="stack-lg">
      <PageHeader
        eyebrow="Register"
        title="Rule changes"
        description="Verified changes, newest first, with the wording that was replaced."
      />

      <div className="filter-bar filter-bar-wrap">
        <div className="search-field">
          <TextInput
            aria-label="Filter by scheme key"
            placeholder="Scheme key (exact)"
            value={scheme}
            onChange={(event) => {
              setScheme(event.target.value);
              setOffset(0);
            }}
          />
        </div>
        <div className="search-field">
          <TextInput
            aria-label="Filter by concept key"
            placeholder="Concept key (exact)"
            value={concept}
            onChange={(event) => {
              setConcept(event.target.value);
              setOffset(0);
            }}
          />
        </div>
        <SelectInput
          aria-label="Filter by direction"
          value={direction}
          onChange={(event) => {
            setDirection(event.target.value);
            setOffset(0);
          }}
        >
          <option value="">Any direction</option>
          <option value="tightened">Tightened</option>
          <option value="relaxed">Relaxed</option>
          <option value="neutral">Neutral</option>
          <option value="unknown">Unknown</option>
        </SelectInput>
        <SelectInput
          aria-label="Filter by change type"
          value={changeType}
          onChange={(event) => {
            setChangeType(event.target.value);
            setOffset(0);
          }}
        >
          <option value="">Any change type</option>
          {CHANGE_TYPES.map((type) => (
            <option key={type} value={type}>
              {changeTypeLabel(type)}
            </option>
          ))}
        </SelectInput>
      </div>

      {changes.state.status === "loading" ? <LoadingState rows={5} /> : null}
      {changes.state.status === "error" ? (
        <ErrorState error={changes.state.error} onRetry={changes.reload} />
      ) : null}

      {changes.state.status === "ready" ? (
        changes.state.data.items.length === 0 ? (
          <EmptyState
            title="No verified changes match these filters"
            icon={<ClockIcon size={22} />}
          >
            Adjust the filters. Only verified changes appear here.
          </EmptyState>
        ) : (
          <>
            <p className="result-count">
              {changes.state.data.total} verified change
              {changes.state.data.total === 1 ? "" : "s"}
            </p>
            <div className="timeline">
              {groups.map((group) => (
                <section key={group.month} className="timeline-group">
                  <h2 className="timeline-month">{formatMonth(`${group.month}-01`)}</h2>
                  <ol className="timeline-items">
                    {group.items.map((change, index) => (
                      <motion.li
                        key={change.id}
                        className="timeline-item"
                        initial={{ opacity: 0, y: 14 }}
                        whileInView={{ opacity: 1, y: 0 }}
                        viewport={{ once: true, margin: "-40px" }}
                        transition={{
                          duration: 0.42,
                          delay: Math.min(index * 0.045, 0.22),
                          ease: EASE_OUT,
                        }}
                      >
                        <motion.span
                          className="timeline-marker"
                          aria-hidden="true"
                          initial={{ scale: 0.4, opacity: 0 }}
                          whileInView={{ scale: 1, opacity: 1 }}
                          viewport={{ once: true, margin: "-40px" }}
                          transition={{ duration: 0.32, delay: 0.08, ease: EASE_OUT }}
                        />
                        <div className="timeline-card">
                          <div className="timeline-card-head">
                            <div className="timeline-badges">
                              <DirectionBadge direction={change.direction} />
                              <Badge tone="outline">{changeTypeLabel(change.change_type)}</Badge>
                              {!change.substantive ? (
                                <Badge tone="neutral">No rule change</Badge>
                              ) : null}
                              <VerificationBadge status={change.verification_status} />
                            </div>
                            <time dateTime={change.created_at}>{formatDate(change.created_at)}</time>
                          </div>
                          <Link to={`/changes/${change.id}`} className="timeline-title">
                            {conceptLabel(change.concept_key)}
                          </Link>
                          <div className="timeline-values">
                            <div>
                              <span className="value-label">Before</span>
                              <span className="value-old">{formatValue(change.old_value)}</span>
                            </div>
                            <ArrowRightIcon size={15} />
                            <div>
                              <span className="value-label">After</span>
                              <span className="value-new">{formatValue(change.new_value)}</span>
                            </div>
                          </div>
                          <SourceCitation
                            sourceName={change.source_name}
                            documentTitle={change.document_title}
                            versionLabel={`v${change.from_version_no} → v${change.to_version_no}`}
                            pageNo={change.after_page_no}
                            url={change.document_url}
                          />
                          <Link to={`/changes/${change.id}`} className="timeline-open">
                            View details <ArrowRightIcon size={14} />
                          </Link>
                        </div>
                      </motion.li>
                    ))}
                  </ol>
                </section>
              ))}
            </div>
            <Pagination
              total={changes.state.data.total}
              limit={changes.state.data.limit}
              offset={changes.state.data.offset}
              onChange={setOffset}
            />
          </>
        )
      ) : null}
    </div>
  );
}
