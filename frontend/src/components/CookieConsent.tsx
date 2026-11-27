import { useCallback, useEffect, useState } from "react";

import {
  CONSENT_CHANGED_EVENT,
  CONSENT_VERSION,
  FUNCTIONAL_STORAGE,
  OPEN_CONSENT_SETTINGS_EVENT,
  STRICTLY_NECESSARY_STORAGE,
  consumePendingCookieSettings,
  readConsent,
  saveConsent,
  type ConsentRecord,
} from "../lib/consent";
import { Link } from "../lib/router";
import { Dialog } from "./motion";

function formatDecidedAt(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function CookieConsent() {
  const [record, setRecord] = useState<ConsentRecord | null>(() => readConsent());
  const [open, setOpen] = useState(false);
  const [functional, setFunctional] = useState(false);

  useEffect(() => {
    const sync = () => setRecord(readConsent());
    window.addEventListener(CONSENT_CHANGED_EVENT, sync);
    return () => window.removeEventListener(CONSENT_CHANGED_EVENT, sync);
  }, []);

  useEffect(() => {
    const openSettings = () => {
      consumePendingCookieSettings();
      setFunctional(readConsent()?.categories.functional ?? false);
      setOpen(true);
    };
    window.addEventListener(OPEN_CONSENT_SETTINGS_EVENT, openSettings);
    if (consumePendingCookieSettings()) {
      setFunctional(readConsent()?.categories.functional ?? false);
      setOpen(true);
    }
    return () => window.removeEventListener(OPEN_CONSENT_SETTINGS_EVENT, openSettings);
  }, []);

  const decide = useCallback((categories: { functional: boolean }) => {
    setRecord(saveConsent(categories));
    setOpen(false);
  }, []);

  return (
    <>
      {record === null ? (
        <div className="consent-banner" role="region" aria-label="Cookie and storage choices">
          <div className="consent-banner-inner">
            <div className="consent-copy">
              <p className="consent-title">Your privacy choices</p>
              <p>
                RuleTrace sets no cookies. We would like to store your Discover filter preferences
                on this device. Nothing optional is stored unless you allow it.{" "}
                <Link to="/cookie-policy">Read the Cookie Policy</Link>.
              </p>
            </div>
            <div className="consent-actions">
              <button
                type="button"
                className="btn btn-secondary btn-md"
                onClick={() => decide({ functional: true })}
              >
                Accept all
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-md"
                onClick={() => decide({ functional: false })}
              >
                Reject optional
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-md"
                onClick={() => {
                  setFunctional(false);
                  setOpen(true);
                }}
              >
                Customise
              </button>
            </div>
          </div>
        </div>
      ) : null}

      <Dialog open={open} onClose={() => setOpen(false)} title="Cookie preferences">
        <div className="consent-dialog">
          <p className="consent-note">
            Consent version {CONSENT_VERSION}. You can change or withdraw this decision at any
            time. Withdrawing functional consent deletes the stored preferences.
          </p>

          <section className="consent-category" aria-labelledby="consent-necessary-heading">
            <div className="consent-category-head">
              <div>
                <h3 id="consent-necessary-heading">Strictly necessary</h3>
                <p>Required for sign-in and to remember this decision. Always on.</p>
              </div>
              <span className="consent-locked">Always on</span>
            </div>
            <ul className="consent-storage-list">
              {STRICTLY_NECESSARY_STORAGE.map((item) => (
                <li key={item.key}>
                  <code>{item.key}</code>
                  <span>{item.storage}</span>
                  <p>{item.purpose}</p>
                </li>
              ))}
            </ul>
          </section>

          <section className="consent-category" aria-labelledby="consent-functional-heading">
            <div className="consent-category-head">
              <div>
                <h3 id="consent-functional-heading">Functional</h3>
                <p>Optional. Remembers the filters you pick on Discover.</p>
              </div>
              <label className="consent-switch">
                <input
                  type="checkbox"
                  checked={functional}
                  onChange={(event) => setFunctional(event.target.checked)}
                />
                <span>{functional ? "Allowed" : "Not allowed"}</span>
              </label>
            </div>
            <ul className="consent-storage-list">
              {FUNCTIONAL_STORAGE.map((item) => (
                <li key={item.key}>
                  <code>{item.key}</code>
                  <span>{item.storage}</span>
                  <p>{item.purpose}</p>
                </li>
              ))}
            </ul>
          </section>

          <p className="consent-note">
            Analytics and marketing: none. RuleTrace has no analytics, advertising or session-replay
            technology, so there is nothing to opt into for those categories.
          </p>

          <div className="consent-dialog-actions">
            <button
              type="button"
              className="btn btn-secondary btn-md"
              onClick={() => decide({ functional })}
            >
              Save preferences
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-md"
              onClick={() => decide({ functional: false })}
            >
              Reject optional
            </button>
          </div>
          {record ? (
            <p className="consent-note">
              Last saved {formatDecidedAt(record.decidedAt)} · functional{" "}
              {record.categories.functional ? "allowed" : "not allowed"}.
            </p>
          ) : null}
        </div>
      </Dialog>
    </>
  );
}
