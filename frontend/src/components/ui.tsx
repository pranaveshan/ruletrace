import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
  useRef,
  useState,
} from "react";

import { ApiError } from "../lib/api";
import type { Loadable } from "../lib/useApi";
import { Link } from "../lib/router";
import {
  AlertIcon,
  ArrowUpRightIcon,
  ChevronDownIcon,
  FileSearchIcon,
  InfoIcon,
  LeafMark,
  XIcon,
} from "./icons";

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <span className={`brand${compact ? " brand-compact" : ""}`}>
      <LeafMark size={compact ? 26 : 30} />
      <span className="brand-word">RuleTrace</span>
    </span>
  );
}

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "quiet";
type ButtonSize = "md" | "sm";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
}

export function Button({
  variant = "primary",
  size = "md",
  loading = false,
  className = "",
  children,
  disabled,
  type = "button",
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      className={`btn btn-${variant} btn-${size} ${className}`.trim()}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? <span className="spinner" aria-hidden="true" /> : null}
      {children}
    </button>
  );
}

interface LinkButtonProps {
  to: string;
  children: ReactNode;
  variant?: ButtonVariant;
  size?: ButtonSize;
  className?: string;
  external?: boolean;
}

export function LinkButton({
  to,
  children,
  variant = "primary",
  size = "md",
  className = "",
  external = false,
}: LinkButtonProps) {
  if (external) {
    return (
      <a
        className={`btn btn-${variant} btn-${size} ${className}`.trim()}
        href={to}
        target="_blank"
        rel="noreferrer"
      >
        {children}
      </a>
    );
  }
  return (
    <Link className={`btn btn-${variant} btn-${size} ${className}`.trim()} to={to}>
      {children}
    </Link>
  );
}

export type BadgeTone = "good" | "warn" | "bad" | "info" | "neutral" | "navy" | "outline";

export function Badge({
  children,
  tone = "neutral",
  className = "",
}: {
  children: ReactNode;
  tone?: BadgeTone;
  className?: string;
}) {
  return <span className={`badge badge-${tone} ${className}`.trim()}>{children}</span>;
}

const VERIFICATION: Record<string, { label: string; tone: BadgeTone; help: string }> = {
  verified: {
    label: "Verified",
    tone: "good",
    help: "A reviewer checked this against the quoted official evidence.",
  },
  needs_review: {
    label: "Awaiting review",
    tone: "warn",
    help: "Extracted but not yet confirmed by a human reviewer.",
  },
  candidate: {
    label: "Candidate",
    tone: "warn",
    help: "A candidate observation that has not been reviewed.",
  },
  under_review: {
    label: "In review",
    tone: "info",
    help: "Review is in progress; do not rely on this yet.",
  },
  rejected: {
    label: "Rejected",
    tone: "bad",
    help: "A reviewer rejected this observation.",
  },
  superseded: {
    label: "Superseded",
    tone: "neutral",
    help: "A newer revision replaced this record.",
  },
};

export function VerificationBadge({
  status,
  showDescription = false,
}: {
  status: string;
  showDescription?: boolean;
}) {
  const meta = VERIFICATION[status] ?? {
    label: status.replace(/_/g, " "),
    tone: "neutral" as BadgeTone,
    help: "",
  };
  return (
    <span className="verification" title={meta.help} data-tooltip={meta.help || undefined}>
      <AnimatePresence mode="wait" initial={false}>
        <motion.span
          key={status}
          className="verification-motion"
          initial={{ opacity: 0, y: 3 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -3 }}
          transition={{ duration: 0.18 }}
        >
          <Badge tone={meta.tone}>{meta.label}</Badge>
        </motion.span>
      </AnimatePresence>
      {showDescription && meta.help ? (
        <span className="verification-help">{meta.help}</span>
      ) : null}
    </span>
  );
}

const DIRECTION: Record<string, { label: string; tone: BadgeTone }> = {
  tightened: { label: "Tightened", tone: "warn" },
  relaxed: { label: "Relaxed", tone: "info" },
  neutral: { label: "Neutral", tone: "neutral" },
  unknown: { label: "Direction unknown", tone: "outline" },
};

export function DirectionBadge({ direction }: { direction: string }) {
  const meta = DIRECTION[direction] ?? { label: direction, tone: "neutral" as BadgeTone };
  return <Badge tone={meta.tone}>{meta.label}</Badge>;
}

const SEVERITY: Record<string, BadgeTone> = {
  critical: "bad",
  high: "warn",
  medium: "info",
  low: "neutral",
  info: "outline",
};

export function SeverityBadge({ severity }: { severity: string }) {
  return <Badge tone={SEVERITY[severity] ?? "neutral"}>{severity} severity</Badge>;
}

export function FictionalTag({ show = true }: { show?: boolean }) {
  if (!show) return null;
  return (
    <Badge tone="outline" className="fictional-tag">
      Fictional fixture
    </Badge>
  );
}

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
  meta,
}: {
  eyebrow?: ReactNode;
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  meta?: ReactNode;
}) {
  return (
    <header className="page-header">
      <div className="page-header-main">
        {eyebrow ? <p className="eyebrow">{eyebrow}</p> : null}
        <h1>{title}</h1>
        {description ? <p className="page-lede">{description}</p> : null}
        {meta ? <div className="page-meta">{meta}</div> : null}
      </div>
      {actions ? <div className="page-actions">{actions}</div> : null}
    </header>
  );
}

export function Panel({
  title,
  eyebrow,
  action,
  children,
  className = "",
  id,
}: {
  title?: ReactNode;
  eyebrow?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  id?: string;
}) {
  return (
    <section className={`panel ${className}`.trim()} id={id}>
      {title || eyebrow || action ? (
        <div className="panel-head">
          <div>
            {eyebrow ? <p className="panel-eyebrow">{eyebrow}</p> : null}
            {title ? <h2>{title}</h2> : null}
          </div>
          {action ? <div className="panel-action">{action}</div> : null}
        </div>
      ) : null}
      {children}
    </section>
  );
}

export function SourceCitation({
  sourceName,
  pageNo,
  url,
  documentTitle,
  versionLabel,
}: {
  sourceName?: string;
  pageNo?: number | null;
  url?: string | null;
  documentTitle?: string;
  versionLabel?: string;
}) {
  return (
    <div className="citation">
      <FileSearchIcon size={15} />
      <span className="citation-text">
        <strong>{sourceName || "Official source"}</strong>
        {documentTitle ? <span> · {documentTitle}</span> : null}
        {versionLabel ? <span> · {versionLabel}</span> : null}
        {pageNo ? <span> · page {pageNo}</span> : null}
      </span>
      {url ? (
        <a className="citation-link" href={url} target="_blank" rel="noreferrer">
          Open source
          <ArrowUpRightIcon size={13} />
        </a>
      ) : null}
    </div>
  );
}

export function QuoteBlock({
  children,
  label,
  pageNo,
}: {
  children: ReactNode;
  label?: string;
  pageNo?: number | null;
}) {
  return (
    <figure className="quote">
      {label ? <figcaption>{label}</figcaption> : null}
      <blockquote>{children}</blockquote>
      {pageNo && !label ? <p className="quote-page">Verbatim span · page {pageNo}</p> : null}
    </figure>
  );
}

export type NoticeTone = "info" | "warn" | "good" | "bad";

export function Notice({
  tone = "info",
  title,
  children,
}: {
  tone?: NoticeTone;
  title?: ReactNode;
  children: ReactNode;
}) {
  const Icon = tone === "bad" || tone === "warn" ? AlertIcon : tone === "good" ? InfoIcon : InfoIcon;
  return (
    <div className={`notice notice-${tone}`} role={tone === "bad" ? "alert" : undefined}>
      <Icon size={17} />
      <div>
        {title ? <p className="notice-title">{title}</p> : null}
        <div className="notice-body">{children}</div>
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  children,
  action,
  icon,
}: {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <div className="empty-icon" aria-hidden="true">
        {icon ?? <FileSearchIcon size={22} />}
      </div>
      <h3>{title}</h3>
      {children ? <p>{children}</p> : null}
      {action ? <div className="empty-action">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  error,
  onRetry,
  compact = false,
}: {
  error: ApiError;
  onRetry?: () => void;
  compact?: boolean;
}) {
  return (
    <div className={`error-state${compact ? " error-compact" : ""}`} role="alert">
      <AlertIcon size={20} />
      <div>
        <h3>{error.status === 403 ? "You do not have access" : "That did not load"}</h3>
        <p>{error.detail}</p>
        {error.requestId ? <p className="mono-note">Request {error.requestId}</p> : null}
      </div>
      {onRetry ? (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Try again
        </Button>
      ) : null}
    </div>
  );
}

export function LoadingState({ rows = 3, label = "Loading" }: { rows?: number; label?: string }) {
  return (
    <div className="loading-state" aria-busy="true" aria-label={label}>
      {Array.from({ length: rows }, (_, index) => (
        <div className="skeleton-row" key={index}>
          <span className="skeleton skeleton-title" />
          <span className="skeleton skeleton-line" />
          <span className="skeleton skeleton-line short" />
        </div>
      ))}
    </div>
  );
}

export function QueryState<T>({
  state,
  children,
  onRetry,
  rows,
  loadingLabel,
}: {
  state: Loadable<T>;
  children: (data: T) => ReactNode;
  onRetry?: () => void;
  rows?: number;
  loadingLabel?: string;
}) {
  if (state.status === "loading") return <LoadingState rows={rows} label={loadingLabel} />;
  if (state.status === "error")
    return <ErrorState error={state.error} onRetry={onRetry} />;
  return <>{children(state.data)}</>;
}

export function Pagination({
  total,
  limit,
  offset,
  onChange,
}: {
  total: number;
  limit: number;
  offset: number;
  onChange: (offset: number) => void;
}) {
  if (total <= limit) return null;
  const from = offset + 1;
  const to = Math.min(offset + limit, total);
  const hasPrevious = offset > 0;
  const hasNext = to < total;
  return (
    <nav className="pagination" aria-label="Pagination">
      <p>
        {from}–{to} of {total}
      </p>
      <div className="pagination-actions">
        <Button
          variant="secondary"
          size="sm"
          disabled={!hasPrevious}
          onClick={() => onChange(Math.max(0, offset - limit))}
        >
          Previous
        </Button>
        <Button
          variant="secondary"
          size="sm"
          disabled={!hasNext}
          onClick={() => onChange(offset + limit)}
        >
          Next
        </Button>
      </div>
    </nav>
  );
}

export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
  label,
}: {
  tabs: Array<{ value: T; label: string; count?: number }>;
  value: T;
  onChange: (value: T) => void;
  label: string;
}) {
  const buttons = useRef<Array<HTMLButtonElement | null>>([]);

  function handleKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>, index: number) {
    const last = tabs.length - 1;
    const next =
      event.key === "ArrowRight"
        ? (index + 1) % tabs.length
        : event.key === "ArrowLeft"
          ? (index - 1 + tabs.length) % tabs.length
          : event.key === "Home"
            ? 0
            : event.key === "End"
              ? last
              : null;
    if (next === null) return;
    const target = tabs[next];
    if (!target) return;
    event.preventDefault();
    onChange(target.value);
    buttons.current[next]?.focus();
  }

  return (
    <div className="tabs" role="tablist" aria-label={label} aria-orientation="horizontal">
      {tabs.map((tab, index) => (
        <button
          key={tab.value}
          ref={(node) => {
            buttons.current[index] = node;
          }}
          type="button"
          role="tab"
          aria-selected={value === tab.value}
          tabIndex={value === tab.value ? 0 : -1}
          className={`tab${value === tab.value ? " tab-active" : ""}`}
          onClick={() => onChange(tab.value)}
          onKeyDown={(event) => handleKeyDown(event, index)}
        >
          {tab.label}
          {typeof tab.count === "number" ? <span className="tab-count">{tab.count}</span> : null}
        </button>
      ))}
    </div>
  );
}

export function Field({
  label,
  htmlFor,
  hint,
  error,
  children,
  optional,
}: {
  label: string;
  htmlFor: string;
  hint?: ReactNode;
  error?: string | null;
  children: ReactNode;
  optional?: boolean;
}) {
  return (
    <div className="field">
      <label htmlFor={htmlFor}>
        {label}
        {optional ? <span className="field-optional">Optional</span> : null}
      </label>
      {children}
      {error ? (
        <p className="field-error" role="alert">
          {error}
        </p>
      ) : hint ? (
        <p className="field-hint">{hint}</p>
      ) : null}
    </div>
  );
}

export function TextInput({ className = "", ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={`input ${className}`.trim()} {...props} />;
}

export function SelectInput({
  className = "",
  children,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <span className="select-wrap">
      <select className={`input select ${className}`.trim()} {...props}>
        {children}
      </select>
      <ChevronDownIcon size={15} />
    </span>
  );
}

export function TextareaInput({
  className = "",
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={`input textarea ${className}`.trim()} {...props} />;
}

export function Dismissible({
  children,
  onDismiss,
  tone = "good",
}: {
  children: ReactNode;
  onDismiss: () => void;
  tone?: NoticeTone;
}) {
  const [visible, setVisible] = useState(true);
  const reduced = useReducedMotion();
  return (
    <AnimatePresence onExitComplete={onDismiss}>
      {visible ? (
        <motion.div
          key="flash"
          className={`flash flash-${tone}`}
          role="status"
          initial={reduced ? false : { opacity: 0, y: -6 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -4 }}
          transition={{ duration: 0.22 }}
        >
          <span>{children}</span>
          <button
            type="button"
            className="icon-button"
            aria-label="Dismiss"
            onClick={() => setVisible(false)}
          >
            <XIcon size={15} />
          </button>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}

export function InlineLoading({ label = "Working" }: { label?: string }) {
  return (
    <span className="inline-loading">
      <span className="spinner spinner-dark" aria-hidden="true" />
      {label}
    </span>
  );
}
