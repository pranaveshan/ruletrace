import { useEffect, useState } from "react";

import { schemesApi, type SchemeSummary } from "../lib/api";
import {
  CONSENT_CHANGED_EVENT,
  readDisplayPreferences,
  writeDisplayPreferences,
} from "../lib/consent";
import { useAuth } from "../lib/auth";
import { titleCase } from "../lib/format";
import { Link } from "../lib/router";
import { errorMessage, useApi, useDebounced } from "../lib/useApi";
import { ArrowRightIcon, BookmarkIcon, CompassIcon, SearchIcon } from "../components/icons";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  FictionalTag,
  LoadingState,
  PageHeader,
  Pagination,
  SelectInput,
  TextInput,
} from "../components/ui";

const PAGE_SIZE = 12;

export default function Schemes({ initialQuery = "" }: { initialQuery?: string }) {
  const { token } = useAuth();
  const [query, setQuery] = useState(initialQuery);
  const [level, setLevel] = useState(() => readDisplayPreferences()?.level ?? "");
  const [status, setStatus] = useState(() => readDisplayPreferences()?.status ?? "");
  const [offset, setOffset] = useState(0);
  const [savingId, setSavingId] = useState<string | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  const [flashError, setFlashError] = useState<string | null>(null);
  const debounced = useDebounced(query.trim(), 300);

  useEffect(() => {
    setQuery(initialQuery);
    setOffset(0);
  }, [initialQuery]);

  // Optional storage: the consent helper writes nothing without functional consent.
  useEffect(() => {
    writeDisplayPreferences({ level, status });
  }, [level, status]);

  useEffect(() => {
    const sync = () => writeDisplayPreferences({ level, status });
    window.addEventListener(CONSENT_CHANGED_EVENT, sync);
    return () => window.removeEventListener(CONSENT_CHANGED_EVENT, sync);
  }, [level, status]);

  const results = useApi(
    (signal) =>
      schemesApi.list(
        token!,
        {
          q: debounced || undefined,
          level: level || undefined,
          status: status || undefined,
          limit: PAGE_SIZE,
          offset,
        },
        signal,
      ),
    [token, debounced, level, status, offset],
  );

  const updateSaved = (id: string, saved: boolean) => {
    if (results.state.status !== "ready") return;
    results.setData({
      ...results.state.data,
      items: results.state.data.items.map((item) =>
        item.id === id ? { ...item, saved } : item,
      ),
    });
  };

  const toggleSave = async (scheme: SchemeSummary) => {
    setSavingId(scheme.id);
    setFlash(null);
    setFlashError(null);
    try {
      if (scheme.saved) {
        await schemesApi.unsave(token!, scheme.id);
        updateSaved(scheme.id, false);
        setFlash(`Removed “${scheme.name}” from your watchlist.`);
      } else {
        await schemesApi.save(token!, scheme.id);
        updateSaved(scheme.id, true);
        setFlash(`Saved “${scheme.name}”.`);
        window.dispatchEvent(new Event("ruletrace:notifications-changed"));
      }
    } catch (error) {
      setFlashError(errorMessage(error));
    } finally {
      setSavingId(null);
    }
  };

  return (
    <div className="stack-lg">
      <PageHeader
        eyebrow="Directory"
        title="Discover schemes"
        description="Search tracked scholarships and open their official records."
      />

      <div className="filter-bar">
        <div className="search-field">
          <SearchIcon size={17} />
          <TextInput
            aria-label="Search schemes"
            placeholder="Search schemes"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setOffset(0);
            }}
          />
        </div>
        <SelectInput
          aria-label="Filter by level"
          value={level}
          onChange={(event) => {
            setLevel(event.target.value);
            setOffset(0);
          }}
        >
          <option value="">All levels</option>
          <option value="central">Central</option>
          <option value="state">State</option>
          <option value="ut">Union territory</option>
          <option value="institution">Institution</option>
        </SelectInput>
        <SelectInput
          aria-label="Filter by status"
          value={status}
          onChange={(event) => {
            setStatus(event.target.value);
            setOffset(0);
          }}
        >
          <option value="">Any status</option>
          <option value="active">Active</option>
          <option value="discontinued">Discontinued</option>
          <option value="unknown">Unknown</option>
        </SelectInput>
      </div>

      {flash ? (
        <div className="flash flash-good" role="status">
          <span>{flash}</span>
          <button type="button" className="flash-close" onClick={() => setFlash(null)}>
            Dismiss
          </button>
        </div>
      ) : null}
      {flashError ? (
        <div className="flash flash-bad" role="alert">
          <span>{flashError}</span>
          <button type="button" className="flash-close" onClick={() => setFlashError(null)}>
            Dismiss
          </button>
        </div>
      ) : null}

      {results.state.status === "loading" ? <LoadingState rows={5} /> : null}
      {results.state.status === "error" ? (
        <ErrorState error={results.state.error} onRetry={results.reload} />
      ) : null}

      {results.state.status === "ready" ? (
        results.state.data.items.length === 0 ? (
          <EmptyState
            title={debounced ? "No schemes match that search" : "No schemes are published yet"}
            icon={<CompassIcon size={22} />}
          >
            {debounced
              ? "Try a shorter phrase, or clear the filters."
              : "Schemes appear once registered with an official document."}
          </EmptyState>
        ) : (
          <>
            <p className="result-count">
              {results.state.data.total} scheme{results.state.data.total === 1 ? "" : "s"}
              {debounced ? ` matching “${debounced}”` : ""}
            </p>
            <ul className="scheme-directory">
              {results.state.data.items.map((scheme) => (
                <li key={scheme.id} className="directory-row">
                  <div className="directory-main">
                    <div className="directory-title-line">
                      <Link to={`/schemes/${scheme.id}`} className="directory-title">
                        {scheme.name}
                      </Link>
                      <FictionalTag show={scheme.is_fictional} />
                    </div>
                    <p className="directory-body">{scheme.administering_body}</p>
                    <div className="directory-meta">
                      <Badge tone="neutral">{titleCase(scheme.level)}</Badge>
                      {scheme.state_code ? <Badge tone="outline">{scheme.state_code}</Badge> : null}
                      <Badge tone={scheme.status === "active" ? "good" : "neutral"}>
                        {titleCase(scheme.status)}
                      </Badge>
                      <span className="mono-note">{scheme.scheme_key}</span>
                    </div>
                  </div>
                  <div className="directory-actions">
                    <Button
                      variant={scheme.saved ? "secondary" : "ghost"}
                      size="sm"
                      loading={savingId === scheme.id}
                      aria-pressed={scheme.saved}
                      onClick={() => void toggleSave(scheme)}
                    >
                      <BookmarkIcon size={15} />
                      {scheme.saved ? "Saved" : "Save"}
                    </Button>
                    <Link to={`/schemes/${scheme.id}`} className="icon-button" aria-label={`Open ${scheme.name}`}>
                      <ArrowRightIcon size={17} />
                    </Link>
                  </div>
                </li>
              ))}
            </ul>
            <Pagination
              total={results.state.data.total}
              limit={results.state.data.limit}
              offset={results.state.data.offset}
              onChange={setOffset}
            />
          </>
        )
      ) : null}
    </div>
  );
}
