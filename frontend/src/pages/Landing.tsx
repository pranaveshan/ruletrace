import { motion, type Variants } from "motion/react";

import { Link } from "../lib/router";
import {
  ArrowRightIcon,
  CheckIcon,
  FileSearchIcon,
  ScaleIcon,
  ShieldCheckIcon,
  ClockIcon,
  XIcon,
} from "../components/icons";
import { Badge, LinkButton, SourceCitation, VerificationBadge } from "../components/ui";
import { EASE_OUT, fadeUp, staggerParent } from "../lib/motion";
import { Reveal, StaggerGroup } from "../components/motion";

const METHOD_STEPS = [
  {
    step: "01",
    title: "Collect",
    body: "Fetched from approved official sources, with timestamp and content hash.",
  },
  {
    step: "02",
    title: "Extract",
    body: "Every condition is tied to a verbatim span of page text.",
  },
  {
    step: "03",
    title: "Verify",
    body: "A reviewer confirms or rejects each observation.",
  },
  {
    step: "04",
    title: "Compare",
    body: "Old and new conditions side by side, with both quotations.",
  },
];

const specimenParent: Variants = {
  hidden: {},
  visible: { transition: { staggerChildren: 0.09, delayChildren: 0.22 } },
};

export default function Landing() {
  return (
    <>
      <section className="hero">
        <div className="hero-flow" aria-hidden="true">
          <svg viewBox="0 0 900 620" fill="none">
            <motion.path
              d="M-20 472C118 472 154 338 292 338S434 222 574 222 708 126 920 126"
              stroke="currentColor"
              strokeWidth="1.2"
              initial={{ pathLength: 0, opacity: 0 }}
              animate={{ pathLength: 1, opacity: 1 }}
              transition={{ duration: 1.6, delay: 0.18, ease: EASE_OUT }}
            />
            <motion.path
              d="M120 604C244 604 286 512 404 512S548 410 672 410 790 318 948 318"
              stroke="currentColor"
              strokeWidth="1"
              initial={{ pathLength: 0, opacity: 0 }}
              animate={{ pathLength: 1, opacity: 1 }}
              transition={{ duration: 1.8, delay: 0.36, ease: EASE_OUT }}
            />
            <motion.rect
              x="686"
              y="62"
              width="126"
              height="158"
              rx="10"
              stroke="currentColor"
              strokeWidth="1"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.7, delay: 0.6, ease: EASE_OUT }}
            />
            <motion.path
              d="M706 96H790M706 120H770M706 144H782M706 176H756"
              stroke="currentColor"
              strokeWidth="1"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ duration: 0.6, delay: 0.9 }}
            />
          </svg>
        </div>
        <div className="hero-inner">
          <motion.div
            className="hero-copy"
            initial="hidden"
            animate="visible"
            variants={staggerParent}
          >
            <motion.p className="eyebrow" variants={fadeUp}>
              Evidence-first rule intelligence
            </motion.p>
            <motion.h1 variants={fadeUp}>
              Know what changed.
              <br />
              See the evidence.
            </motion.h1>
            <motion.p className="hero-lede" variants={fadeUp}>
              Official scholarship notifications, the condition that changed, and the page that
              proves it.
            </motion.p>
            <motion.div className="hero-actions" variants={fadeUp}>
              <LinkButton to="/register" variant="primary">
                Start a workspace <ArrowRightIcon size={16} />
              </LinkButton>
              <LinkButton to="/login" variant="secondary">
                Sign in
              </LinkButton>
            </motion.div>
            <motion.p className="hero-footnote" variants={fadeUp}>
              No eligibility verdicts. No approval predictions.
            </motion.p>
          </motion.div>

          <motion.div
            className="hero-specimen"
            aria-label="Anatomy of a verified change record"
            initial="hidden"
            animate="visible"
            variants={specimenParent}
          >
            <motion.div className="specimen-top" variants={fadeUp}>
              <Badge tone="outline">Illustrative values</Badge>
            </motion.div>
            <motion.div className="specimen-card" variants={fadeUp}>
              <div className="specimen-record-head">
                <div>
                  <p className="specimen-label">Verified rule change</p>
                  <h2>Income ceiling</h2>
                </div>
                <VerificationBadge status="verified" />
              </div>
              <div className="specimen-comparison">
                <motion.div
                  initial={{ opacity: 0, x: -8 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ duration: 0.45, delay: 0.55, ease: EASE_OUT }}
                >
                  <p className="specimen-label">Previous condition</p>
                  <p className="specimen-value specimen-value-old">≤ previous limit</p>
                </motion.div>
                <div className="specimen-divider" aria-hidden="true" />
                <motion.div
                  initial={{ opacity: 0, x: 8 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ duration: 0.45, delay: 0.72, ease: EASE_OUT }}
                >
                  <p className="specimen-label">Revised condition</p>
                  <p className="specimen-value specimen-value-new">≤ revised limit</p>
                </motion.div>
                <motion.span
                  className="specimen-scan"
                  aria-hidden="true"
                  initial={{ x: "-110%" }}
                  animate={{ x: "110%" }}
                  transition={{ duration: 1.1, delay: 1.05, ease: EASE_OUT }}
                />
              </div>
              <motion.div
                className="specimen-evidence"
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.45, delay: 0.95, ease: EASE_OUT }}
              >
                <p className="specimen-label">Verbatim evidence</p>
                <p className="specimen-quote">
                  The exact sentence from the notification appears here, not a paraphrase.
                </p>
                <SourceCitation
                  sourceName="Official source"
                  documentTitle="Notification"
                  pageNo={2}
                />
              </motion.div>
              <div className="specimen-meta">
                <span>Both versions retained</span>
                <span aria-hidden="true">·</span>
                <span>Human decision recorded</span>
              </div>
            </motion.div>
            <motion.p className="specimen-caption" variants={fadeUp}>
              Every record carries the official source, the page and the review decision.
            </motion.p>
          </motion.div>
        </div>
      </section>

      <section className="landing-band" id="product">
        <div className="landing-inner">
          <Reveal className="section-intro">
            <p className="eyebrow">What it does</p>
            <h2>A reading desk for rules that move.</h2>
            <p>The official record, the change and the evidence in one place.</p>
          </Reveal>
          <StaggerGroup className="feature-grid">
            <motion.article className="feature" variants={fadeUp}>
              <ClockIcon size={22} />
              <h3>Watch a scheme</h3>
              <p>Save schemes and follow their verified changes.</p>
              <Link to="/register" className="text-link">
                Browse schemes
              </Link>
            </motion.article>
            <motion.article className="feature" variants={fadeUp}>
              <FileSearchIcon size={22} />
              <h3>Read the exact change</h3>
              <p>Both conditions, both quotations, page numbers.</p>
              <Link to="/register" className="text-link">
                See a comparison
              </Link>
            </motion.article>
            <motion.article className="feature" variants={fadeUp}>
              <ScaleIcon size={22} />
              <h3>Place it in context</h3>
              <p>Compare declared facts with one verified change set.</p>
              <Link to="/register" className="text-link">
                Build a report
              </Link>
            </motion.article>
          </StaggerGroup>
        </div>
      </section>

      <section className="method-section" id="method">
        <div className="landing-inner method-grid">
          <Reveal className="section-intro method-intro">
            <p className="eyebrow">Chain of custody</p>
            <h2>Nothing becomes a fact without review.</h2>
            <p>The system proposes; a reviewer verifies. Every step leaves an audit record.</p>
            <div className="method-note">
              <ShieldCheckIcon size={18} />
              <p>
                <strong>Verified</strong> means a person checked it against the quoted evidence.
              </p>
            </div>
          </Reveal>
          <motion.ol
            className="method-list"
            variants={staggerParent}
            initial="hidden"
            whileInView="visible"
            viewport={{ once: true, margin: "-50px" }}
          >
            {METHOD_STEPS.map((item) => (
              <motion.li key={item.step} variants={fadeUp}>
                <span className="method-number">{item.step}</span>
                <div>
                  <h3>{item.title}</h3>
                  <p>{item.body}</p>
                </div>
              </motion.li>
            ))}
          </motion.ol>
        </div>
      </section>

      <section className="principles-section" id="principles">
        <div className="landing-inner">
          <Reveal className="section-intro">
            <p className="eyebrow">Principles</p>
            <h2>Built for scrutiny.</h2>
          </Reveal>
          <div className="principles-grid">
            <Reveal className="principle-column" delay={0.04}>
              <h3>What every screen shows</h3>
              <ul className="icon-list icon-list-check">
                <li>
                  <CheckIcon size={16} />
                  Source, document and page beside each claim.
                </li>
                <li>
                  <CheckIcon size={16} />
                  Review status on every rule and change.
                </li>
                <li>
                  <CheckIcon size={16} />
                  Both sides of a change, including the replaced wording.
                </li>
                <li>
                  <CheckIcon size={16} />
                  Known gaps, stated explicitly.
                </li>
              </ul>
            </Reveal>
            <Reveal className="principle-column principle-column-muted" delay={0.1}>
              <h3>What RuleTrace will not do</h3>
              <ul className="icon-list icon-list-x">
                <li>
                  <XIcon size={16} />
                  Decide eligibility or predict approval.
                </li>
                <li>
                  <XIcon size={16} />
                  Present unverified extraction as fact.
                </li>
                <li>
                  <XIcon size={16} />
                  Invent statistics, charts or trends.
                </li>
                <li>
                  <XIcon size={16} />
                  Hide the source behind a summary.
                </li>
              </ul>
              <p className="principle-footnote">
                Informational tool. Not a government service and not legal or eligibility advice.
              </p>
            </Reveal>
          </div>
        </div>
      </section>

      <section className="closing-band">
        <Reveal className="landing-inner closing-inner">
          <div>
            <p className="eyebrow">Start here</p>
            <h2>Follow the rule, keep the receipt.</h2>
            <p>Save schemes, inspect verified changes, and build a report from a profile you control.</p>
          </div>
          <div className="closing-actions">
            <LinkButton to="/register" variant="primary">
              Create account
            </LinkButton>
            <LinkButton to="/login" variant="ghost">
              I already have one
            </LinkButton>
          </div>
        </Reveal>
      </section>
    </>
  );
}
