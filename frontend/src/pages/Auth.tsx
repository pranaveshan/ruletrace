import { useEffect, useState, type FormEvent } from "react";

import { Link, useQueryParams, useRouter } from "../lib/router";
import { legalApi, type LegalVersions } from "../lib/api";
import { useAuth } from "../lib/auth";
import { errorMessage } from "../lib/useApi";
import { AlertIcon, ArrowRightIcon, ShieldCheckIcon } from "../components/icons";
import { Field, Notice, TextInput } from "../components/ui";

export default function AuthPage({ mode }: { mode: "login" | "register" }) {
  const { session, login, register } = useAuth();
  const { navigate, search } = useRouter();
  const params = useQueryParams();
  const next = params.get("next");
  const safeNext = next && next.startsWith("/") ? next : "/app";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [acceptedLegal, setAcceptedLegal] = useState(false);
  const [legalVersions, setLegalVersions] = useState<LegalVersions | null>(null);
  const [legalLoadError, setLegalLoadError] = useState<string | null>(null);

  useEffect(() => {
    if (mode !== "register") return;
    let active = true;
    const controller = new AbortController();
    setLegalLoadError(null);
    legalApi
      .documents(controller.signal)
      .then((documents) => {
        if (!active) return;
        setLegalVersions({
          terms_of_service_version: documents.terms_of_service_version,
          privacy_policy_version: documents.privacy_policy_version,
        });
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        if (active) setLegalLoadError(errorMessage(error));
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [mode]);

  useEffect(() => {
    if (session) navigate(safeNext, { replace: true });
  }, [session, navigate, safeNext]);

  useEffect(() => {
    setError(null);
    setFieldErrors({});
    setPassword("");
  }, [mode]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    const problems: Record<string, string> = {};
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim())) {
      problems.email = "Enter a valid email address.";
    }
    if (mode === "register" && password.length < 10) {
      problems.password = "Use at least 10 characters.";
    }
    if (mode === "login" && password.length < 1) {
      problems.password = "Enter your password.";
    }
    if (mode === "register" && !acceptedLegal) {
      problems.legal = "Please accept the Terms of Service and Privacy Policy to continue.";
    }
    setFieldErrors(problems);
    if (Object.keys(problems).length) return;
    if (mode === "register" && !legalVersions) {
      setError("The legal documents could not be loaded. Check your connection and try again.");
      return;
    }

    setBusy(true);
    try {
      if (mode === "login") {
        await login(email.trim(), password);
      } else {
        if (!legalVersions) return;
        await register(email.trim(), password, displayName, legalVersions);
      }
      navigate(safeNext, { replace: true });
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="auth-page">
      <div className="auth-panel">
        <p className="eyebrow">{mode === "login" ? "Welcome back" : "Create a workspace"}</p>
        <h1>{mode === "login" ? "Sign in." : "Create your workspace."}</h1>
        <p className="page-lede">
          {mode === "login"
            ? "Your saved schemes, notifications and reports are tied to this account."
            : "Save schemes, follow verified changes, and build private impact reports."}
        </p>

        <div className="auth-switch" role="tablist" aria-label="Authentication">
          <Link
            to={`/login${search}`}
            role="tab"
            aria-selected={mode === "login"}
            className={mode === "login" ? "auth-switch-active" : ""}
          >
            Sign in
          </Link>
          <Link
            to={`/register${search}`}
            role="tab"
            aria-selected={mode === "register"}
            className={mode === "register" ? "auth-switch-active" : ""}
          >
            Create account
          </Link>
        </div>

        {error ? (
          <Notice tone="bad" title="We could not complete that">
            <p>{error}</p>
          </Notice>
        ) : null}

        <form className="form-stack" onSubmit={submit} noValidate>
          {mode === "register" ? (
            <Field
              label="Display name"
              htmlFor="display-name"
              optional
              hint="Shown only inside your workspace."
            >
              <TextInput
                id="display-name"
                name="display_name"
                autoComplete="name"
                maxLength={200}
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                placeholder="How should we address you?"
              />
            </Field>
          ) : null}

          <Field label="Email" htmlFor="email" error={fieldErrors.email}>
            <TextInput
              id="email"
              name="email"
              type="email"
              inputMode="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="you@example.com"
              aria-invalid={Boolean(fieldErrors.email)}
            />
          </Field>

          <Field
            label="Password"
            htmlFor="password"
            error={fieldErrors.password}
                          hint={mode === "register" ? "At least 10 characters." : undefined}
          >
            <TextInput
              id="password"
              name="password"
              type="password"
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              required
              minLength={mode === "register" ? 10 : 1}
              maxLength={128}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder={mode === "register" ? "Choose a password" : "Your password"}
              aria-invalid={Boolean(fieldErrors.password)}
            />
          </Field>

          {mode === "register" ? (
            <div className="legal-acceptance">
              <label htmlFor="legal-accept" className="legal-acceptance-row">
                <input
                  id="legal-accept"
                  name="legal_accept"
                  type="checkbox"
                  checked={acceptedLegal}
                  onChange={(event) => setAcceptedLegal(event.target.checked)}
                  aria-invalid={Boolean(fieldErrors.legal)}
                  aria-describedby={fieldErrors.legal ? "legal-accept-error" : undefined}
                />
                <span>
                  I have read and agree to the{" "}
                  <a href="/terms-of-service" target="_blank" rel="noreferrer">
                    Terms of Service
                  </a>{" "}
                  and{" "}
                  <a href="/privacy-policy" target="_blank" rel="noreferrer">
                    Privacy Policy
                  </a>
                  .
                </span>
              </label>
              {fieldErrors.legal ? (
                <p className="field-error" id="legal-accept-error">
                  {fieldErrors.legal}
                </p>
              ) : null}
              {legalLoadError ? (
                <p className="field-hint">
                  Current document versions could not be loaded. Reload the page to try again.
                </p>
              ) : (
                <p className="field-hint">
                  Optional cookie storage is separate and asks for its own consent.
                </p>
              )}
            </div>
          ) : null}

          <button type="submit" className="btn btn-primary btn-md auth-submit" disabled={busy}>
            {busy ? <span className="spinner" aria-hidden="true" /> : null}
            {mode === "login" ? "Sign in" : "Create account"}
            {!busy ? <ArrowRightIcon size={16} /> : null}
          </button>
        </form>

        <p className="auth-footnote">
          RuleTrace is informational. It does not determine eligibility.
        </p>
      </div>

      <aside className="auth-aside" aria-label="Why RuleTrace">
        <div className="auth-aside-mark">
          <ShieldCheckIcon size={24} />
        </div>
        <h2>Every claim keeps its receipt.</h2>
        <p>
          Each verified condition links to the official document, the page, and the exact text
          behind it.
        </p>
        <ul className="auth-principles">
          <li>
            <span>01</span>
            <div>
              <strong>Human verification</strong>
              <p>Published rules carry a reviewer decision.</p>
            </div>
          </li>
          <li>
            <span>02</span>
            <div>
              <strong>Two-sided comparison</strong>
              <p>You see the replaced condition, not only the new one.</p>
            </div>
          </li>
          <li>
            <span>03</span>
            <div>
              <strong>No verdicts</strong>
              <p>Reports explain context; they never decide eligibility.</p>
            </div>
          </li>
        </ul>
        <div className="auth-aside-footer">
          <AlertIcon size={16} />
          <p>Not affiliated with any government department. Confirm against the notification.</p>
        </div>
      </aside>
    </section>
  );
}
