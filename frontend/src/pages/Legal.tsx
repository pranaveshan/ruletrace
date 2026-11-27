import { useEffect } from "react";

import { openCookieSettings } from "../lib/consent";
import { Link } from "../lib/router";
import { LEGAL_DOCUMENTS, type LegalDocument } from "../legal/documents";

export default function Legal({ document }: { document: LegalDocument }) {
  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [document.key]);

  return (
    <article className="legal-page">
      <header className="legal-header">
        <p className="eyebrow">Legal</p>
        <h1>{document.title}</h1>
        <p className="legal-meta">
          Version {document.version} · Last updated {document.lastUpdated}
        </p>
        <p className="page-lede">{document.summary}</p>
        <div className="legal-header-actions">
          {document.key === "cookies" ? (
            <button type="button" className="btn btn-secondary btn-md" onClick={openCookieSettings}>
              Cookie settings
            </button>
          ) : null}
          <Link className="text-link" to="/privacy">
            Your privacy settings
          </Link>
        </div>
      </header>

      <p className="legal-placeholder-note">
        Items in square brackets are details the operator must supply before launch. They are
        deliberate placeholders, not legal claims.
      </p>

      <div className="legal-layout">
        <nav className="legal-toc" aria-label={`${document.title} contents`}>
          <p className="legal-toc-label">Contents</p>
          <ol>
            {document.sections.map((section) => (
              <li key={section.id}>
                <a href={`#${section.id}`}>{section.heading.replace(/^\d+\.\s*/, "")}</a>
              </li>
            ))}
          </ol>
        </nav>

        <div className="legal-body">
          {document.sections.map((section) => (
            <section key={section.id} id={section.id} className="legal-section">
              <h2>{section.heading}</h2>
              {section.paragraphs?.map((paragraph) => (
                <p key={paragraph}>{paragraph}</p>
              ))}
              {section.bullets ? (
                <ul>
                  {section.bullets.map((bullet) => (
                    <li key={bullet}>{bullet}</li>
                  ))}
                </ul>
              ) : null}
            </section>
          ))}
        </div>
      </div>

      <footer className="legal-footer">
        <p>Other documents:</p>
        <div className="legal-footer-links">
          {LEGAL_DOCUMENTS.filter((item) => item.key !== document.key).map((item) => (
            <Link key={item.key} to={item.path} className="text-link">
              {item.title}
            </Link>
          ))}
          <button type="button" className="text-link" onClick={openCookieSettings}>
            Cookie settings
          </button>
        </div>
      </footer>
    </article>
  );
}
