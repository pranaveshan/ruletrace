import { useEffect } from "react";

import {
  FUNCTIONAL_STORAGE,
  STRICTLY_NECESSARY_STORAGE,
  openCookieSettings,
  readConsent,
} from "../lib/consent";
import { Link } from "../lib/router";

export default function CookieSettings() {
  useEffect(() => {
    openCookieSettings();
  }, []);

  const consent = readConsent();

  return (
    <article className="legal-page">
      <header className="legal-header">
        <p className="eyebrow">Legal</p>
        <h1>Cookie settings</h1>
        <p className="page-lede">
          RuleTrace sets no cookies. Choose whether optional functional storage may remember your
          Discover filters. Rejecting leaves every feature usable.
        </p>
        <div className="legal-header-actions">
          <button type="button" className="btn btn-secondary btn-md" onClick={openCookieSettings}>
            Open preference centre
          </button>
          <Link className="text-link" to="/cookie-policy">
            Read the Cookie Policy
          </Link>
        </div>
      </header>

      <div className="legal-layout">
        <div className="legal-body">
          <section className="legal-section">
            <h2>Current decision</h2>
            <p>
              {consent
                ? `Consent version ${consent.version}, recorded ${new Date(consent.decidedAt).toLocaleString()}. Functional storage is ${
                    consent.categories.functional ? "allowed" : "not allowed"
                  }.`
                : "No decision is stored in this browser. Only strictly necessary storage is in use."}
            </p>
          </section>

          <section className="legal-section">
            <h2>Strictly necessary</h2>
            <ul>
              {STRICTLY_NECESSARY_STORAGE.map((item) => (
                <li key={item.key}>
                  <code>{item.key}</code> ({item.storage}) — {item.purpose}
                </li>
              ))}
            </ul>
            <p>Always on, because sign-in and this decision depend on them.</p>
          </section>

          <section className="legal-section">
            <h2>Functional</h2>
            <ul>
              {FUNCTIONAL_STORAGE.map((item) => (
                <li key={item.key}>
                  <code>{item.key}</code> ({item.storage}) — {item.purpose}
                </li>
              ))}
            </ul>
            <p>Optional. Deleted when you withdraw consent.</p>
          </section>

          <section className="legal-section">
            <h2>Analytics and marketing</h2>
            <p>
              None. There are no analytics, advertising or session-replay technologies in RuleTrace,
              so no toggle is offered for those categories.
            </p>
          </section>
        </div>
      </div>
    </article>
  );
}
