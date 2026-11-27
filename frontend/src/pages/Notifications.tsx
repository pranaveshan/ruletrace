import { useState } from "react";

import { notificationsApi } from "../lib/api";
import { useAuth } from "../lib/auth";
import { relativeTime } from "../lib/format";
import { Link } from "../lib/router";
import { errorMessage, useApi } from "../lib/useApi";
import { BellIcon } from "../components/icons";
import {
  Button,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  Pagination,
  Tabs,
} from "../components/ui";

const PAGE_SIZE = 20;

export default function Notifications() {
  const { token } = useAuth();
  const [filter, setFilter] = useState<"all" | "unread">("all");
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const notifications = useApi(
    (signal) =>
      notificationsApi.list(
        token!,
        { unread_only: filter === "unread", limit: PAGE_SIZE, offset },
        signal,
      ),
    [token, filter, offset],
  );

  const notifyChange = () => window.dispatchEvent(new Event("ruletrace:notifications-changed"));

  const markRead = async (id: string) => {
    setBusy(id);
    setError(null);
    try {
      await notificationsApi.read(token!, id);
      notifications.reload();
      notifyChange();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  };

  const markAll = async () => {
    setBusy("all");
    setError(null);
    try {
      const result = await notificationsApi.readAll(token!);
      setNotice(
        result.updated === 0
          ? "There were no unread notifications."
          : `${result.updated} notification${result.updated === 1 ? "" : "s"} marked as read.`,
      );
      notifications.reload();
      notifyChange();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="stack-lg">
      <PageHeader
        eyebrow="Mailbox"
        title="Notifications"
        description="Updates when a change set you follow is reviewed."
        actions={
          <Button variant="secondary" loading={busy === "all"} onClick={() => void markAll()}>
            Mark all as read
          </Button>
        }
      />

      <Tabs
        label="Notification filters"
        value={filter}
        onChange={(value) => {
          setFilter(value);
          setOffset(0);
        }}
        tabs={[
          { value: "all", label: "All" },
          { value: "unread", label: "Unread" },
        ]}
      />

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

      {notifications.state.status === "loading" ? <LoadingState rows={4} /> : null}
      {notifications.state.status === "error" ? (
        <ErrorState error={notifications.state.error} onRetry={notifications.reload} />
      ) : null}

      {notifications.state.status === "ready" ? (
        notifications.state.data.items.length === 0 ? (
          <EmptyState
            title={filter === "unread" ? "No unread notifications" : "No notifications yet"}
            icon={<BellIcon size={22} />}
          >
            {filter === "unread"
              ? "You are up to date."
              : "Reviewed changes to saved schemes appear here."}
          </EmptyState>
        ) : (
          <>
            <p className="result-count">
              {notifications.state.data.total} notification
              {notifications.state.data.total === 1 ? "" : "s"} ·{" "}
              {notifications.state.data.unread_count} unread
            </p>
            <ul className="notification-centre">
              {notifications.state.data.items.map((item) => (
                <li
                  key={item.id}
                  className={`notification-centre-item${item.read_at ? " is-read" : ""}`}
                >
                  <span className="notification-unread-dot" aria-hidden="true" />
                  <div className="notification-centre-body">
                    <div className="notification-centre-head">
                      <h2>{item.title}</h2>
                      <time dateTime={item.created_at}>{relativeTime(item.created_at)}</time>
                    </div>
                    <p>{item.body}</p>
                    <div className="notification-centre-actions">
                      {item.link ? (
                        <Link to={item.link} className="text-link">
                          Open change
                        </Link>
                      ) : null}
                      {!item.read_at ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          loading={busy === item.id}
                          onClick={() => void markRead(item.id)}
                        >
                          Mark as read
                        </Button>
                      ) : (
                        <span className="muted small">Read</span>
                      )}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
            <Pagination
              total={notifications.state.data.total}
              limit={notifications.state.data.limit}
              offset={notifications.state.data.offset}
              onChange={setOffset}
            />
          </>
        )
      ) : null}
    </div>
  );
}
