import { useEffect, useMemo, useState, type FormEvent } from "react";
import { AnimatePresence, motion } from "motion/react";

import {
  catalogApi,
  impactApi,
  type ImpactAssessment,
  type ImpactFactor,
  type Profile,
  type RuleChange,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import {
  categoryLabel,
  changeTypeLabel,
  conceptLabel,
  evaluationLabel,
  formatDate,
  formatValue,
} from "../lib/format";
import { useQueryParams } from "../lib/router";
import { errorMessage, useApi } from "../lib/useApi";
import { AlertIcon, ScaleIcon } from "../components/icons";
import { Dialog } from "../components/motion";
import { EASE_OUT } from "../lib/motion";
import {
  Badge,
  Button,
  Dismissible,
  EmptyState,
  ErrorState,
  Field,
  LoadingState,
  Notice,
  PageHeader,
  Panel,
  SelectInput,
  TextInput,
  VerificationBadge,
} from "../components/ui";

const FACT_LABELS: Record<string, string> = {
  "household.annual_income_inr": "Annual household income (INR)",
  "applicant.category": "Applicant category",
  "household.state_code": "State code",
  "course.level": "Course level",
};

const OUTCOME_TONE: Record<string, "good" | "warn" | "bad" | "neutral" | "info"> = {
  likely_unaffected: "good",
  possibly_affected: "info",
  potentially_affected_favourable: "info",
  potentially_affected_adverse: "warn",
  undetermined: "neutral",
};

function factLabel(key: string): string {
  return FACT_LABELS[key] ?? conceptLabel(key);
}

function EvaluationBadge({ value }: { value: string }) {
  const tone =
    value === "true" ? "good" : value === "false" ? "bad" : value === "unknown" ? "warn" : "neutral";
  return <Badge tone={tone}>{evaluationLabel(value)}</Badge>;
}

function FactorTable({ factors }: { factors: ImpactFactor[] }) {
  if (factors.length === 0) {
    return <p className="body-copy">No individual factors were evaluated for this report.</p>;
  }
  return (
    <div className="table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">Fact</th>
            <th scope="col">Before</th>
            <th scope="col">After</th>
            <th scope="col">Contribution</th>
            <th scope="col">Explanation</th>
          </tr>
        </thead>
        <tbody>
          {factors.map((factor, index) => (
            <motion.tr
              key={factor.id}
              initial={{ opacity: 0 }}
              whileInView={{ opacity: 1 }}
              viewport={{ once: true, margin: "-30px" }}
              transition={{ duration: 0.35, delay: Math.min(index * 0.04, 0.2) }}
            >
              <td>{factor.fact_key ? factLabel(factor.fact_key) : "Change condition"}</td>
              <td>
                <EvaluationBadge value={factor.evaluation_before} />
              </td>
              <td>
                <EvaluationBadge value={factor.evaluation_after} />
              </td>
              <td className="cell-muted">{factor.contribution}</td>
              <td>{factor.detail}</td>
            </motion.tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AffectedChanges({ changes }: { changes: Array<Record<string, unknown>> }) {
  if (changes.length === 0) {
    return <p className="body-copy">No changed condition intersected the declared facts.</p>;
  }
  return (
    <ul className="affected-list">
      {changes.map((raw, index) => {
        const concept = typeof raw.concept_key === "string" ? raw.concept_key : "";
        const category = typeof raw.category === "string" ? raw.category : "";
        const changeType = typeof raw.change_type === "string" ? raw.change_type : "";
        const direction = typeof raw.direction === "string" ? raw.direction : "unknown";
        const before = Array.isArray(raw.before_evidence) ? raw.before_evidence : [];
        const after = Array.isArray(raw.after_evidence) ? raw.after_evidence : [];
        return (
          <motion.li
            key={String(raw.id ?? index)}
            className="affected-item"
            initial={{ opacity: 0, x: -8 }}
            whileInView={{ opacity: 1, x: 0 }}
            viewport={{ once: true, margin: "-30px" }}
            transition={{ duration: 0.38, delay: Math.min(index * 0.06, 0.24), ease: EASE_OUT }}
          >
            <motion.span
              className="affected-link"
              aria-hidden="true"
              initial={{ scaleY: 0 }}
              whileInView={{ scaleY: 1 }}
              viewport={{ once: true }}
              transition={{ duration: 0.4, delay: 0.12, ease: EASE_OUT }}
            />
            <div className="affected-head">
              <div>
                <p className="affected-category">
                  {category ? categoryLabel(category) : "Changed condition"}
                </p>
                <h3>{concept ? conceptLabel(concept) : "Change"}</h3>
              </div>
              <Badge tone="outline">{changeType ? changeTypeLabel(changeType) : direction}</Badge>
            </div>
            <div className="affected-values">
              <div>
                <span className="value-label">Before</span>
                <span className="value-old">{formatValue(raw.old_value)}</span>
              </div>
              <div>
                <span className="value-label">After</span>
                <span className="value-new">{formatValue(raw.new_value)}</span>
              </div>
            </div>
            <div className="affected-evidence">
              {[...before, ...after].slice(0, 2).map((item, evidenceIndex) => {
                const evidence = item as Record<string, unknown>;
                const quote = typeof evidence.quote === "string" ? evidence.quote : null;
                return quote ? (
                  <blockquote key={evidenceIndex}>
                    “{quote}”
                    {typeof evidence.page_no === "number" ? (
                      <cite>page {evidence.page_no}</cite>
                    ) : null}
                  </blockquote>
                ) : null;
              })}
            </div>
          </motion.li>
        );
      })}
    </ul>
  );
}

function Report({ report }: { report: ImpactAssessment }) {
  const [methodologyOpen, setMethodologyOpen] = useState(false);
  const disclaimerText =
    typeof report.disclaimer.text === "string"
      ? report.disclaimer.text
      : "This report explains context and does not determine eligibility.";
  return (
    <article className="report">
      <motion.header
        className={`report-head report-head-${OUTCOME_TONE[report.outcome_class] ?? "neutral"}`}
        initial={{ opacity: 0.65 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 0.4, ease: EASE_OUT }}
      >
        <div>
          <p className="eyebrow">Impact report · {formatDate(report.created_at)}</p>
          <h2>{report.outcome_label}</h2>
          <p>{report.outcome_reason}</p>
        </div>
        <Badge tone={report.requires_review ? "warn" : "good"}>
          {report.requires_review ? "Human review needed" : "No automatic review flag"}
        </Badge>
      </motion.header>

      <motion.section
        className="report-section"
        initial={{ opacity: 0, y: 10 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, margin: "-40px" }}
        transition={{ duration: 0.4, delay: 0.06, ease: EASE_OUT }}
      >
        <h3>What this means</h3>
        <p className="report-prose">{report.explanation}</p>
      </motion.section>

      <motion.section
        className="report-section"
        initial={{ opacity: 0, y: 10 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, margin: "-40px" }}
        transition={{ duration: 0.4, delay: 0.08, ease: EASE_OUT }}
      >
        <div className="section-line">
          <h3>Factors considered</h3>
          <span className="muted small">
            {report.rules_evaluated} evaluated · {report.rules_unknown} unknown
          </span>
        </div>
        <FactorTable factors={report.factors} />
      </motion.section>

      <motion.section
        className="report-section"
        initial={{ opacity: 0, y: 10 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, margin: "-40px" }}
        transition={{ duration: 0.4, delay: 0.08, ease: EASE_OUT }}
      >
        <h3>Changed conditions in scope</h3>
        <AffectedChanges changes={report.affected_changes} />
      </motion.section>

      {report.unknowns.length > 0 ? (
        <motion.section
          className="report-section"
          initial={{ opacity: 0, y: 10 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, margin: "-40px" }}
          transition={{ duration: 0.4, delay: 0.08, ease: EASE_OUT }}
        >
          <h3>What is not known</h3>
          <ul className="plain-list">
            {report.unknowns.map((unknown, index) => (
              <li key={index}>
                <AlertIcon size={15} />
                <span>
                  {typeof unknown.fact_key === "string" ? factLabel(unknown.fact_key) : "Unknown"} —{" "}
                  {typeof unknown.reason === "string"
                    ? unknown.reason
                    : typeof unknown.detail === "string"
                      ? unknown.detail
                      : "Not enough declared information."}
                </span>
              </li>
            ))}
          </ul>
        </motion.section>
      ) : null}

      {report.next_steps.length > 0 ? (
        <motion.section
          className="report-section"
          initial={{ opacity: 0, y: 10 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, margin: "-40px" }}
          transition={{ duration: 0.4, delay: 0.08, ease: EASE_OUT }}
        >
          <h3>Practical next steps</h3>
          <ol className="number-list">
            {report.next_steps.map((step, index) => (
              <li key={index}>{step}</li>
            ))}
          </ol>
        </motion.section>
      ) : null}

      <motion.section
        className="report-section report-source"
        initial={{ opacity: 0, y: 10 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, margin: "-40px" }}
        transition={{ duration: 0.4, delay: 0.08, ease: EASE_OUT }}
      >
        <h3>Primary source</h3>
        {report.official_source_url ? (
          <a href={report.official_source_url} target="_blank" rel="noreferrer" className="text-link">
            Open the official document
          </a>
        ) : (
          <p>No source URL was recorded for this change set.</p>
        )}
        <p className="muted small">{report.scope_note}</p>
      </motion.section>

      <footer className="report-footer">
        <AlertIcon size={17} />
        <div>
          <p>{disclaimerText}</p>
          <p className="muted small">
            <button
              type="button"
              className="methodology-link"
              onClick={() => setMethodologyOpen(true)}
            >
              Methodology {report.methodology_version}
            </button>
            . This is not a government service and not an eligibility decision.
          </p>
        </div>
      </footer>

      <Dialog
        open={methodologyOpen}
        onClose={() => setMethodologyOpen(false)}
        title="How this report is computed"
      >
        <div className="stack-sm">
          <p>
            Declared facts are compared with the before and after conditions in one verified change
            set. No score, rank or approval prediction is produced.
          </p>
          <dl className="data-list data-list-tight">
            <div>
              <dt>Inputs</dt>
              <dd>Your consented profile and the selected verified change set.</dd>
            </div>
            <div>
              <dt>Comparison</dt>
              <dd>Each condition is evaluated before and after the change.</dd>
            </div>
            <div>
              <dt>Unknowns</dt>
              <dd>Missing facts are reported as unknown, never assumed.</dd>
            </div>
            <div>
              <dt>Method version</dt>
              <dd className="mono-note">{report.methodology_version}</dd>
            </div>
          </dl>
          <p className="muted small">
            Always check the linked official document before acting on a reported change.
          </p>
        </div>
      </Dialog>
    </article>
  );
}

interface ChangeSetOption {
  id: string;
  label: string;
  date: string;
  changes: RuleChange[];
}

function buildChangeSetOptions(changes: RuleChange[]): ChangeSetOption[] {
  const map = new Map<string, ChangeSetOption>();
  for (const change of changes) {
    const existing = map.get(change.change_set_id);
    if (existing) {
      existing.changes.push(change);
    } else {
      map.set(change.change_set_id, {
        id: change.change_set_id,
        label: `${change.document_title} · v${change.from_version_no} → v${change.to_version_no}`,
        date: change.created_at,
        changes: [change],
      });
    }
  }
  return [...map.values()];
}

export default function Impact() {
  const { token } = useAuth();
  const params = useQueryParams();
  const assessmentParam = params.get("assessment");

  const profiles = useApi((signal) => impactApi.profiles(token!, signal), [token]);
  const assessments = useApi((signal) => impactApi.assessments(token!, signal), [token]);
  const changes = useApi(
    (signal) => catalogApi.changes(token!, { limit: 100 }, signal),
    [token],
  );
  const deepLink = useApi(
    async (signal) =>
      assessmentParam ? impactApi.assessment(token!, assessmentParam, signal) : null,
    [token, assessmentParam],
  );

  const [selectedProfile, setSelectedProfile] = useState("");
  const [selectedChangeSet, setSelectedChangeSet] = useState("");
  const [income, setIncome] = useState("");
  const [category, setCategory] = useState("");
  const [stateCode, setStateCode] = useState("");
  const [courseLevel, setCourseLevel] = useState("");
  const [consent, setConsent] = useState(false);
  const [showForm, setShowForm] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [runError, setRunError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<ImpactAssessment | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (profiles.state.status !== "ready") return;
    if (selectedProfile) return;
    const first = profiles.state.data.items[0];
    if (first) setSelectedProfile(first.id);
  }, [profiles.state, selectedProfile]);

  const changeSets = useMemo(
    () => (changes.state.status === "ready" ? buildChangeSetOptions(changes.state.data.items) : []),
    [changes.state],
  );

  useEffect(() => {
    if (!selectedChangeSet && changeSets[0]) setSelectedChangeSet(changeSets[0].id);
  }, [changeSets, selectedChangeSet]);

  const activeProfiles = profiles.state.status === "ready" ? profiles.state.data.items : [];
  const needsProfileForm = activeProfiles.length === 0;

  const createProfile = async (event: FormEvent) => {
    event.preventDefault();
    setFormError(null);
    if (!consent) {
      setFormError("You must provide consent before saving a profile.");
      return;
    }
    const facts: Record<string, unknown> = {};
    const parsedIncome = income.trim() ? Number(income.replace(/[^0-9.]/g, "")) : null;
    if (parsedIncome !== null && (!Number.isFinite(parsedIncome) || parsedIncome < 0)) {
      setFormError("Enter the annual income as a non-negative number.");
      return;
    }
    if (parsedIncome !== null) facts["household.annual_income_inr"] = parsedIncome;
    if (category.trim()) facts["applicant.category"] = category.trim();
    if (stateCode.trim()) facts["household.state_code"] = stateCode.trim().toUpperCase();
    if (courseLevel.trim()) facts["course.level"] = courseLevel.trim();
    if (Object.keys(facts).length === 0) {
      setFormError("Declare at least one fact so the report has something to compare.");
      return;
    }

    setBusy(true);
    try {
      const profile = await impactApi.createProfile(token!, {
        facts,
        as_of: new Date().toISOString().slice(0, 10),
        consent_version: "applicant-v1",
        declared: true,
        consent: true,
      });
      setSelectedProfile(profile.id);
      setShowForm(false);
      setIncome("");
      setCategory("");
      setStateCode("");
      setCourseLevel("");
      setConsent(false);
      setNotice("Profile saved. You can now run an impact report.");
      profiles.reload();
    } catch (caught) {
      setFormError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  };

  const runAssessment = async (event: FormEvent) => {
    event.preventDefault();
    setRunError(null);
    setNotice(null);
    if (!selectedProfile || !selectedChangeSet) {
      setRunError("Choose a saved profile and a verified change set.");
      return;
    }
    setBusy(true);
    try {
      const result = await impactApi.assess(token!, {
        profile_id: selectedProfile,
        change_set_id: selectedChangeSet,
      });
      setReport(result);
      assessments.reload();
      setNotice("Impact report generated from the selected verified change set.");
    } catch (caught) {
      setRunError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  };

  const displayedReport =
    report ??
    (deepLink.state.status === "ready" ? deepLink.state.data : null) ??
    (assessments.state.status === "ready" && assessmentParam
      ? (assessments.state.data.items.find((item) => item.id === assessmentParam) ?? null)
      : null);

  return (
    <div className="stack-lg">
      <PageHeader
        eyebrow="Your context"
        title="Impact report"
        description="Compare a profile you control with one verified change set. The report never decides eligibility."
      />

      {notice ? (
        <Dismissible tone="good" onDismiss={() => setNotice(null)}>
          {notice}
        </Dismissible>
      ) : null}

      <div className="impact-layout">
        <div className="impact-controls">
          <Panel eyebrow="Step 1" title="Your declared profile">
            {profiles.state.status === "loading" ? <LoadingState rows={2} /> : null}
            {profiles.state.status === "error" ? (
              <ErrorState error={profiles.state.error} onRetry={profiles.reload} compact />
            ) : null}
            {profiles.state.status === "ready" ? (
              activeProfiles.length === 0 ? (
                <p className="body-copy">
                  Only the facts needed for comparison. No name, contact details or identity numbers.
                </p>
              ) : (
                <div className="stack-sm">
                  <Field label="Saved profile" htmlFor="profile-select">
                    <SelectInput
                      id="profile-select"
                      value={selectedProfile}
                      onChange={(event) => setSelectedProfile(event.target.value)}
                    >
                      {activeProfiles.map((profile) => (
                        <option key={profile.id} value={profile.id}>
                          {profileLabel(profile)}
                        </option>
                      ))}
                    </SelectInput>
                  </Field>
                  <Button variant="ghost" size="sm" onClick={() => setShowForm((value) => !value)}>
                    {showForm ? "Cancel" : "Add another profile"}
                  </Button>
                </div>
              )
            ) : null}

            {needsProfileForm || showForm ? (
              <form className="form-stack profile-form" onSubmit={createProfile}>
                <div className="form-grid">
                  <Field
                    label="Annual household income"
                    htmlFor="income"
                    hint="In INR. Used only as a declared fact."
                  >
                    <TextInput
                      id="income"
                      inputMode="numeric"
                      placeholder="e.g. 240000"
                      value={income}
                      onChange={(event) => setIncome(event.target.value)}
                    />
                  </Field>
                  <Field label="Applicant category" htmlFor="category" optional>
                    <TextInput
                      id="category"
                      placeholder="e.g. general, obc, sc, st"
                      value={category}
                      onChange={(event) => setCategory(event.target.value)}
                    />
                  </Field>
                  <Field label="State code" htmlFor="state-code" optional>
                    <TextInput
                      id="state-code"
                      maxLength={8}
                      placeholder="e.g. KA"
                      value={stateCode}
                      onChange={(event) => setStateCode(event.target.value)}
                    />
                  </Field>
                  <Field label="Course level" htmlFor="course-level" optional>
                    <TextInput
                      id="course-level"
                      placeholder="e.g. undergraduate"
                      value={courseLevel}
                      onChange={(event) => setCourseLevel(event.target.value)}
                    />
                  </Field>
                </div>
                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={consent}
                    onChange={(event) => setConsent(event.target.checked)}
                  />
                  <span>
                    I consent to storing these declared facts for impact comparison. I understand
                    this is not an eligibility decision and that I can delete the profile at any
                    time.
                  </span>
                </label>
                {formError ? (
                  <p className="field-error" role="alert">
                    {formError}
                  </p>
                ) : null}
                <Button type="submit" loading={busy}>
                  Save profile
                </Button>
              </form>
            ) : null}
          </Panel>

          <Panel eyebrow="Step 2" title="Verified change set">
            <form className="form-stack" onSubmit={runAssessment}>
              {changes.state.status === "loading" ? <LoadingState rows={2} /> : null}
              {changes.state.status === "error" ? (
                <ErrorState error={changes.state.error} onRetry={changes.reload} compact />
              ) : null}
              {changes.state.status === "ready" ? (
                changeSets.length === 0 ? (
                  <EmptyState title="No verified change sets available">
                    Reviewed comparisons appear here.
                  </EmptyState>
                ) : (
                  <>
                    <Field label="Change set" htmlFor="change-set-select">
                      <SelectInput
                        id="change-set-select"
                        value={selectedChangeSet}
                        onChange={(event) => setSelectedChangeSet(event.target.value)}
                      >
                        {changeSets.map((option) => (
                          <option key={option.id} value={option.id}>
                            {option.label} · {formatDate(option.date)}
                          </option>
                        ))}
                      </SelectInput>
                    </Field>
                    {changeSets.find((option) => option.id === selectedChangeSet) ? (
                      <ul className="change-set-preview">
                        {changeSets
                          .find((option) => option.id === selectedChangeSet)!
                          .changes.slice(0, 4)
                          .map((change) => (
                            <li key={change.id}>
                              <VerificationBadge status={change.verification_status} />
                              <span>{conceptLabel(change.concept_key)}</span>
                            </li>
                          ))}
                      </ul>
                    ) : null}
                    <Button type="submit" loading={busy} disabled={!selectedProfile}>
                      Generate impact report
                    </Button>
                    {!selectedProfile ? (
                      <p className="field-hint">Save a profile before generating a report.</p>
                    ) : null}
                  </>
                )
              ) : null}
              {runError ? (
                <p className="field-error" role="alert">
                  {runError}
                </p>
              ) : null}
            </form>
          </Panel>

          <Panel eyebrow="History" title="Your reports">
            {assessments.state.status === "loading" ? <LoadingState rows={2} /> : null}
            {assessments.state.status === "error" ? (
              <ErrorState error={assessments.state.error} onRetry={assessments.reload} compact />
            ) : null}
            {assessments.state.status === "ready" ? (
              assessments.state.data.items.length === 0 ? (
                <p className="body-copy">No reports generated yet.</p>
              ) : (
                <ul className="assessment-list">
                  {assessments.state.data.items.map((item) => (
                    <li key={item.id}>
                      <button
                        type="button"
                        className="assessment-link"
                        onClick={() => {
                          setReport(item);
                          window.scrollTo({ top: 0, behavior: "smooth" });
                        }}
                      >
                        <span>
                          <Badge tone={OUTCOME_TONE[item.outcome_class] ?? "neutral"}>
                            {item.outcome_label}
                          </Badge>
                          <span className="assessment-row-title">{item.outcome_reason}</span>
                        </span>
                        <time dateTime={item.created_at}>{formatDate(item.created_at)}</time>
                      </button>
                    </li>
                  ))}
                </ul>
              )
            ) : null}
          </Panel>
        </div>

        <div className="impact-report">
          {deepLink.state.status === "loading" ? <LoadingState rows={4} /> : null}
          {deepLink.state.status === "error" ? (
            <ErrorState error={deepLink.state.error} onRetry={deepLink.reload} />
          ) : null}
          <AnimatePresence mode="wait" initial={false}>
            {displayedReport ? (
              <motion.div
                key={displayedReport.id}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -6 }}
                transition={{ duration: 0.3, ease: EASE_OUT }}
              >
                <Report report={displayedReport} />
              </motion.div>
            ) : (
              <motion.div
                key="placeholder"
                className="report-placeholder"
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -4 }}
                transition={{ duration: 0.25, ease: EASE_OUT }}
              >
                <EmptyState title="Your report will appear here" icon={<ScaleIcon size={24} />}>
                  Choose a profile and a change set, then generate a report.
                </EmptyState>
                <Notice tone="info" title="What this report is not">
                  A differential explanation of a rule change, not an approval prediction or rank.
                </Notice>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>
    </div>
  );

  function profileLabel(profile: Profile): string {
    const facts = Object.entries(profile.facts)
      .slice(0, 2)
      .map(([key, value]) => `${factLabel(key)}: ${formatValue(value)}`);
    return facts.join(" · ") || `Profile ${profile.id.slice(0, 8)}`;
  }
}
