import { useEffect, useState } from "react";

import { legalApi, type LegalAcceptanceStatus } from "../lib/api";
import { useAuth } from "../lib/auth";
import {
  CONSENT_CHANGED_EVENT,
  FUNCTIONAL_STORAGE,
  STRICTLY_NECESSARY_STORAGE,
  openCookieSettings,
  readConsent,
  type ConsentRecord,
} from "../lib/consent";
import { Link, useRouter } from "../lib/router";
import { errorMessage } from "../lib/useApi";
import { Dialog } from "../components/motion";
import { Badge, Button, Field, Notice, PageHeader, TextInput } from "../components/ui";

const DOCUMENT_LABELS: Record<string, string> = {
  terms_of_service: "Terms of Service",
  privacy_policy: "Privacy Policy",
};

function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export default function Privacy() {
  const { token, user, logout } = useAuth();
  const { navigate } = useRouter();

  const [acceptance, setAcceptance] = useState<LegalAcceptanceStatus | null>(null);
  const [acceptanceError, setAcceptanceError] = useState<string | null>(null);
  const [accepting, setAccepting] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [exported, setExported] = useState(false);
  const [consent, setConsent] = useState<ConsentRecord | null>(() => readConsent());

  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteConfirm, setDeleteConfirm] = useState("");
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    const sync = () => setConsent(readConsent());
    window.addEventListener(CONSENT_CHANGED_EVENT, sync);
    return () => window.removeEventListener(CONSENT_CHANGED_EVENT, sync);
  }, []);

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    setAcceptanceError(null);
    legalApi
      .acceptance(token, controller.signal)
      .then(setAcceptance)
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setAcceptanceError(errorMessage(error));
      });
    return () => controller.abort();
  }, [token]);

  const acceptCurrent = async () => {
    if (!token || !acceptance) return;
    setAccepting(true);
    setAcceptanceError(null);
    try {
      const next = await legalApi.accept(token, {
        terms_of_service_version: acceptance.current_versions.terms_of_service ?? "",
        privacy_policy_version: acceptance.current_versions.privacy_policy ?? "",
      });
      setAcceptance(next);
      window.dispatchEvent(new Event("ruletrace:legal-acceptance-changed"));
    } catch (error) {
      setAcceptanceError(errorMessage(error));
    } finally {
      setAccepting(false);
    }
  };

  const downloadExport = async () => {
    if (!token) return;
    setExporting(true);
    setExportError(null);
    setExported(false);
    try {
      const file = await legalApi.exportData(token);
      const blob = new Blob([file.text], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = file.filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setExported(true);
    } catch (error) {
      setExportError(errorMessage(error));
    } finally {
      setExporting(false);
    }
  };

  const deleteAccount = async () => {
    if (!token) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      await legalApi.deleteAccount(token, { password: deletePassword, confirm: "DELETE" });
      await logout();
      navigate("/", { replace: true });
    } catch (error) {
      setDeleteError(errorMessage(error));
      setDeleting(false);
    }
  };

  const latestAcceptance = new Map(
    (acceptance?.accepted ?? []).map((item) => [item.document, item]),
  );

  return (
    <div className="stack-lg">
      <PageHeader
        eyebrow="Account"
        title="Privacy and data"
        description="Review what RuleTrace stores, accept current documents, export your data, or delete your account."
      />

      <section className="card privacy-card" aria-labelledby="privacy-account-heading">
        <div className="privacy-card-head">
          <div>
            <h2 id="privacy-account-heading">Account</h2>
            <p className="muted-line">Signed in as {user?.email}</p>
          </div>
          <Badge tone="navy">{user?.role ?? "reader"}</Badge>
        </div>
        <dl className="privacy-facts">
          <div>
            <dt>Display name</dt>
            <dd>{user?.display_name || "Not set"}</dd>
          </div>
          <div>
            <dt>Account created</dt>
            <dd>{formatDate(user?.created_at)}</dd>
          </div>
          <div>
            <dt>Password</dt>
            <dd>Stored as a salted hash, never in plain text.</dd>
          </div>
        </dl>
        <p className="muted-line">
          Read the <Link to="/privacy-policy">Privacy Policy</Link>,{" "}
          <Link to="/terms-of-service">Terms of Service</Link> and{" "}
          <Link to="/cookie-policy">Cookie Policy</Link>.
        </p>
      </section>

      <section className="card privacy-card" aria-labelledby="privacy-acceptance-heading">
        <div className="privacy-card-head">
          <div>
            <h2 id="privacy-acceptance-heading">Legal documents</h2>
            <p className="muted-line">
              Acceptance of a specific version is recorded with a timestamp.
            </p>
          </div>
          {acceptance ? (
            <Badge tone={acceptance.up_to_date ? "good" : "warn"}>
              {acceptance.up_to_date ? "Up to date" : "Action needed"}
            </Badge>
          ) : null}
        </div>

        {acceptanceError ? (
          <Notice tone="bad" title="Could not load acceptance status">
            <p>{acceptanceError}</p>
          </Notice>
        ) : null}

        {acceptance ? (
          <>
            <ul className="privacy-doc-list">
              {Object.entries(acceptance.current_versions).map(([document, version]) => {
                const record = latestAcceptance.get(document);
                const current = record?.document_version === version;
                return (
                  <li key={document}>
                    <div>
                      <strong>{DOCUMENT_LABELS[document] ?? document}</strong>
                      <span className="muted-line">Current version {version}</span>
                    </div>
                    <div className="privacy-doc-status">
                      {current && record ? (
                        <>
                          <Badge tone="good">Accepted</Badge>
                          <span className="muted-line">
                            Version {record.document_version} · {formatDate(record.accepted_at)}
                          </span>
                        </>
                      ) : (
                        <>
                          <Badge tone="warn">Not accepted</Badge>
                          <span className="muted-line">
                            {record
                              ? `Accepted version ${record.document_version}; current version is ${version}.`
                              : "No acceptance recorded."}
                          </span>
                        </>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
            {!acceptance.up_to_date ? (
              <Button variant="primary" size="sm" onClick={() => void acceptCurrent()} disabled={accepting}>
                {accepting ? "Recording…" : "Accept current documents"}
              </Button>
            ) : null}
          </>
        ) : (
          <p className="muted-line">Loading acceptance status…</p>
        )}
      </section>

      <section className="card privacy-card" aria-labelledby="privacy-export-heading">
        <div className="privacy-card-head">
          <div>
            <h2 id="privacy-export-heading">Export your data</h2>
            <p className="muted-line">
              Download a JSON file containing your account, saved schemes, notifications, impact
              profiles, assessments and recorded acceptances.
            </p>
          </div>
        </div>
        {exportError ? (
          <Notice tone="bad" title="Export failed">
            <p>{exportError}</p>
          </Notice>
        ) : null}
        {exported ? (
          <Notice tone="good" title="Export downloaded">
            <p>The JSON file was generated from your authenticated session.</p>
          </Notice>
        ) : null}
        <div className="privacy-actions">
          <Button variant="secondary" size="sm" onClick={() => void downloadExport()} disabled={exporting}>
            {exporting ? "Preparing…" : "Download my data"}
          </Button>
        </div>
        <p className="muted-line">
          Cookie consent and filter preferences live only in this browser and are not part of the
          server-side export.
        </p>
      </section>

      <section className="card privacy-card" aria-labelledby="privacy-cookies-heading">
        <div className="privacy-card-head">
          <div>
            <h2 id="privacy-cookies-heading">Cookies and storage</h2>
            <p className="muted-line">
              RuleTrace sets no cookies. Optional functional storage is used only with consent.
            </p>
          </div>
          <Badge tone={consent?.categories.functional ? "good" : "navy"}>
            {consent
              ? consent.categories.functional
                ? "Functional allowed"
                : "Functional off"
              : "No decision yet"}
          </Badge>
        </div>
        {consent ? (
          <p className="muted-line">
            Consent version {consent.version} · decided {formatDate(consent.decidedAt)}
          </p>
        ) : (
          <p className="muted-line">No consent decision is stored in this browser.</p>
        )}
        <div className="privacy-storage-grid">
          <div>
            <h3>Strictly necessary</h3>
            <ul>
              {STRICTLY_NECESSARY_STORAGE.map((item) => (
                <li key={item.key}>
                  <code>{item.key}</code> — {item.purpose}
                </li>
              ))}
            </ul>
          </div>
          <div>
            <h3>Functional (optional)</h3>
            <ul>
              {FUNCTIONAL_STORAGE.map((item) => (
                <li key={item.key}>
                  <code>{item.key}</code> — {item.purpose}
                </li>
              ))}
            </ul>
            <p className="muted-line">Analytics and marketing: none.</p>
          </div>
        </div>
        <div className="privacy-actions">
          <Button variant="secondary" size="sm" onClick={openCookieSettings}>
            Cookie settings
          </Button>
          <Link className="text-link" to="/cookie-policy">
            Read the Cookie Policy
          </Link>
        </div>
      </section>

      <section className="card privacy-card privacy-danger" aria-labelledby="privacy-delete-heading">
        <div className="privacy-card-head">
          <div>
            <h2 id="privacy-delete-heading">Delete your account</h2>
            <p className="muted-line">
              Removes your account, sessions, saved schemes, notifications, profiles, assessments
              and acceptance records.
            </p>
          </div>
        </div>
        <ul className="privacy-delete-list">
          <li>Kept: pseudonymous audit entries (user reference, role, action, reason) for integrity.</li>
          <li>Not immediate: hosting-provider backups, which rotate on their own schedule.</li>
          <li>This cannot be undone. Export your data first if you need a copy.</li>
        </ul>
        <Button variant="secondary" size="sm" onClick={() => setDeleteOpen(true)}>
          Delete account…
        </Button>
      </section>

      <Dialog open={deleteOpen} onClose={() => setDeleteOpen(false)} title="Delete your account">
        <div className="privacy-delete-dialog">
          <Notice tone="bad" title="This permanently removes your account data">
            <p>
              Audit entries are retained in pseudonymous form, and backups expire on the hosting
              provider's schedule.
            </p>
          </Notice>
          {deleteError ? (
            <Notice tone="bad" title="Deletion failed">
              <p>{deleteError}</p>
            </Notice>
          ) : null}
          <Field label="Password" htmlFor="delete-password" hint="Confirms it is really you.">
            <TextInput
              id="delete-password"
              name="delete_password"
              type="password"
              autoComplete="current-password"
              value={deletePassword}
              onChange={(event) => setDeletePassword(event.target.value)}
            />
          </Field>
          <Field
            label="Type DELETE to confirm"
            htmlFor="delete-confirm"
            hint="Confirmation must match exactly."
          >
            <TextInput
              id="delete-confirm"
              name="delete_confirm"
              value={deleteConfirm}
              onChange={(event) => setDeleteConfirm(event.target.value)}
              autoComplete="off"
            />
          </Field>
          <div className="consent-dialog-actions">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void deleteAccount()}
              disabled={deleting || !deletePassword || deleteConfirm !== "DELETE"}
            >
              {deleting ? "Deleting…" : "Delete my account"}
            </Button>
            <button type="button" className="btn btn-ghost btn-md" onClick={() => setDeleteOpen(false)}>
              Cancel
            </button>
          </div>
        </div>
      </Dialog>
    </div>
  );
}
