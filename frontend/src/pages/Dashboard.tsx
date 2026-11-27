import { catalogApi, impactApi, notificationsApi, schemesApi } from "../lib/api";
import { useAuth } from "../lib/auth";
import { conceptLabel, formatDate, relativeTime } from "../lib/format";
import { Link } from "../lib/router";
import { useApi } from "../lib/useApi";
import {
  ArrowRightIcon,
  BellIcon,
  BookmarkIcon,
  ClockIcon,
  FileSearchIcon,
  ScaleIcon,
} from "../components/icons";
import {
  Badge,
  DirectionBadge,
  EmptyState,
  LinkButton,
  PageHeader,
  Panel,
  QueryState,
  VerificationBadge,
} from "../components/ui";
import { AnimatedNumber, Reveal } from "../components/motion";

export default function Dashboard() {
  const { token, user } = useAuth();
  const saved = useApi((signal) => schemesApi.saved(token!, signal), [token]);
  const notifications = useApi(
    (signal) => notificationsApi.list(token!, { limit: 4 }, signal),
    [token],
  );
  const changes = useApi((signal) => catalogApi.changes(token!, { limit: 5 }, signal), [token]);
  const assessments = useApi((signal) => impactApi.assessments(token!, signal), [token]);

  const savedCount = saved.state.status === "ready" ? saved.state.data.length : null;
  const unreadCount =
    notifications.state.status === "ready" ? notifications.state.data.unread_count : null;
  const changeTotal = changes.state.status === "ready" ? changes.state.data.total : null;

  const today = new Intl.DateTimeFormat("en-IN", {
    weekday: "long",
    day: "numeric",
    month: "long",
  }).format(new Date());

  return (
    <div className="stack-lg">
      <PageHeader
        eyebrow={today}
        title={
          <>
            Your evidence desk
            {user?.display_name ? <span className="title-soft">, {user.display_name}</span> : null}
          </>
        }
        description="Followed schemes, reviewed changes and reports in one place."
        actions={
          <LinkButton to="/schemes" variant="primary">
            Discover schemes <ArrowRightIcon size={16} />
          </LinkButton>
        }
        meta={
          <p className="signal-line">
            <span>
              <AnimatedNumber value={savedCount} /> followed
            </span>
            <span aria-hidden="true">·</span>
            <span>
              <AnimatedNumber value={unreadCount} /> unread
            </span>
            <span aria-hidden="true">·</span>
            <span>
              <AnimatedNumber value={changeTotal} /> verified changes on record
            </span>
          </p>
        }
      />

      <div className="dashboard-grid">
        <div className="dashboard-main">
          <Reveal className="dashboard-card">
            <Panel
              title="Schemes you follow"
            action={
              savedCount && savedCount > 0 ? (
                <Link to="/saved" className="text-link">
                  View all
                </Link>
              ) : null
            }
          >
            <QueryState state={saved.state} onRetry={saved.reload} rows={2}>
              {(items) =>
                items.length === 0 ? (
                  <EmptyState
                    title="No followed schemes yet"
                    icon={<BookmarkIcon size={22} />}
                    action={
                      <LinkButton to="/schemes" variant="secondary" size="sm">
                        Browse the directory
                      </LinkButton>
                    }
                  >
                    Save a scheme to follow its verified changes.
                  </EmptyState>
                ) : (
                  <ul className="scheme-list compact">
                    {items.slice(0, 4).map((item) => (
                      <li key={item.id}>
                        <Link to={`/schemes/${item.scheme_id}`} className="scheme-row">
                          <span>
                            <span className="scheme-row-title">{item.name}</span>
                            <span className="scheme-row-meta">
                              <span className="mono-note">{item.scheme_key}</span>
                              <span>Saved {formatDate(item.created_at)}</span>
                            </span>
                          </span>
                          <ArrowRightIcon size={16} />
                        </Link>
                      </li>
                    ))}
                  </ul>
                )
              }
              </QueryState>
            </Panel>
          </Reveal>

          <Reveal className="dashboard-card" delay={0.06}>
            <Panel
              title="Recent verified changes"
            action={
              <Link to="/timeline" className="text-link">
                Full timeline
              </Link>
            }
          >
            <QueryState state={changes.state} onRetry={changes.reload} rows={3}>
              {(data) =>
                data.items.length === 0 ? (
                  <EmptyState title="No verified changes yet" icon={<ClockIcon size={22} />}>
                    Reviewed changes appear here with both quotations.
                  </EmptyState>
                ) : (
                  <ul className="change-list compact">
                    {data.items.map((change) => (
                      <li key={change.id}>
                        <Link to={`/changes/${change.id}`} className="change-row">
                          <div className="change-row-main">
                            <div className="change-row-badges">
                              <VerificationBadge status={change.verification_status} />
                              <DirectionBadge direction={change.direction} />
                            </div>
                            <span className="change-row-title">{conceptLabel(change.concept_key)}</span>
                            <span className="change-row-source">
                              {change.source_name}
                              {change.after_page_no ? ` · page ${change.after_page_no}` : ""} ·{" "}
                              {change.document_title}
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
              }
              </QueryState>
            </Panel>
          </Reveal>
        </div>

        <aside className="dashboard-side">
          <Reveal className="dashboard-card" delay={0.04}>
            <Panel
              title="Notifications"
            action={
              <Link to="/notifications" className="text-link">
                Open
              </Link>
            }
          >
            <QueryState state={notifications.state} onRetry={notifications.reload} rows={2}>
              {(data) =>
                data.items.length === 0 ? (
                  <EmptyState title="Nothing new" icon={<BellIcon size={22} />}>
                    Reviewed changes to saved schemes appear here.
                  </EmptyState>
                ) : (
                  <ul className="notification-list compact">
                    {data.items.map((item) => (
                      <li key={item.id} className={item.read_at ? "notification-read" : ""}>
                        <Link to={item.link ?? "/notifications"} className="notification-row">
                          <span className="notification-unread-dot" aria-hidden="true" />
                          <span>
                            <span className="notification-title">{item.title}</span>
                            <span className="notification-time">
                              {relativeTime(item.created_at)}
                            </span>
                          </span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )
              }
              </QueryState>
            </Panel>
          </Reveal>

          <Reveal className="dashboard-card" delay={0.1}>
            <Panel
              title="Impact reports"
            action={
              <Link to="/impact" className="text-link">
                Open
              </Link>
            }
          >
            <QueryState state={assessments.state} onRetry={assessments.reload} rows={2}>
              {(data) =>
                data.items.length === 0 ? (
                  <EmptyState title="No reports yet" icon={<ScaleIcon size={22} />}>
                    Compare your profile with one verified change set.
                  </EmptyState>
                ) : (
                  <ul className="assessment-list compact">
                    {data.items.slice(0, 3).map((item) => (
                      <li key={item.id}>
                        <Link to={`/impact?assessment=${item.id}`} className="assessment-row">
                          <span>
                            <Badge
                              tone={
                                item.outcome_class === "likely_unaffected"
                                  ? "good"
                                  : item.outcome_class === "undetermined"
                                    ? "neutral"
                                    : "warn"
                              }
                            >
                              {item.outcome_label}
                            </Badge>
                            <span className="assessment-row-title">{item.outcome_reason}</span>
                          </span>
                          <time dateTime={item.created_at}>{formatDate(item.created_at)}</time>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )
              }
              </QueryState>
            </Panel>
          </Reveal>

          <Reveal className="dashboard-card" delay={0.16}>
            <Panel title="Verified and reviewed">
            <div className="reading-key">
              <div>
                <VerificationBadge status="verified" />
                <p>Checked by a reviewer against the quoted source.</p>
              </div>
              <div>
                <VerificationBadge status="needs_review" />
                <p>Extracted but not confirmed. Never treated as fact.</p>
              </div>
            </div>
            <p className="panel-footnote">
              <FileSearchIcon size={14} /> Only approved sources supply evidence.
              </p>
            </Panel>
          </Reveal>
        </aside>
      </div>
    </div>
  );
}
