import { useState } from "react";

import { schemesApi } from "../lib/api";
import { useAuth } from "../lib/auth";
import { formatDate } from "../lib/format";
import { Link } from "../lib/router";
import { errorMessage, useApi } from "../lib/useApi";
import { ArrowRightIcon, BookmarkIcon } from "../components/icons";
import {
  Button,
  EmptyState,
  ErrorState,
  LinkButton,
  LoadingState,
  PageHeader,
} from "../components/ui";

export default function Saved() {
  const { token } = useAuth();
  const saved = useApi((signal) => schemesApi.saved(token!, signal), [token]);
  const [removing, setRemoving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const remove = async (id: string, name: string) => {
    setRemoving(id);
    setError(null);
    setNotice(null);
    try {
      await schemesApi.unsave(token!, id);
      saved.reload();
      setNotice(`Removed “${name}” from your watchlist.`);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setRemoving(null);
    }
  };

  return (
    <div className="stack-lg">
      <PageHeader
        eyebrow="Watchlist"
        title="Saved schemes"
        description="Schemes you follow. Reviewed changes appear as notifications."
        actions={
          <LinkButton to="/schemes" variant="secondary">
            Add a scheme
          </LinkButton>
        }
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

      {saved.state.status === "loading" ? <LoadingState rows={3} /> : null}
      {saved.state.status === "error" ? (
        <ErrorState error={saved.state.error} onRetry={saved.reload} />
      ) : null}

      {saved.state.status === "ready" ? (
        saved.state.data.length === 0 ? (
          <EmptyState
            title="Your watchlist is empty"
            icon={<BookmarkIcon size={22} />}
            action={
              <LinkButton to="/schemes" variant="primary" size="sm">
                Browse schemes
              </LinkButton>
            }
          >
            Follow a scheme to keep its verified changes in one place.
          </EmptyState>
        ) : (
          <ul className="saved-grid">
            {saved.state.data.map((item) => (
              <li key={item.id} className="saved-card">
                <div>
                  <p className="mono-note">{item.scheme_key}</p>
                  <Link to={`/schemes/${item.scheme_id}`} className="saved-title">
                    {item.name}
                  </Link>
                  <p className="saved-date">Saved {formatDate(item.created_at)}</p>
                </div>
                <div className="saved-actions">
                  <Link to={`/schemes/${item.scheme_id}`} className="text-link">
                    Open <ArrowRightIcon size={14} />
                  </Link>
                  <Button
                    variant="ghost"
                    size="sm"
                    loading={removing === item.scheme_id}
                    onClick={() => void remove(item.scheme_id, item.name)}
                  >
                    Remove
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )
      ) : null}
    </div>
  );
}
