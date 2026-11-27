const dateFormatter = new Intl.DateTimeFormat("en-IN", {
  day: "2-digit",
  month: "short",
  year: "numeric",
});

const dateTimeFormatter = new Intl.DateTimeFormat("en-IN", {
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

const monthFormatter = new Intl.DateTimeFormat("en-IN", {
  month: "long",
  year: "numeric",
});

function parseDate(value: string): Date {
  if (value.length === 10) return new Date(`${value}T00:00:00`);
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(value);
  return new Date(hasZone ? value : `${value}Z`);
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = parseDate(value);
  return Number.isNaN(date.getTime()) ? "—" : dateFormatter.format(date);
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = parseDate(value);
  return Number.isNaN(date.getTime()) ? "—" : dateTimeFormatter.format(date);
}

export function formatMonth(value: string): string {
  const date = parseDate(value);
  return Number.isNaN(date.getTime()) ? value : monthFormatter.format(date);
}

export function relativeTime(value: string): string {
  const date = parseDate(value).getTime();
  if (Number.isNaN(date)) return "—";
  const seconds = Math.round((date - Date.now()) / 1000);
  const formatter = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  const units: Array<[Intl.RelativeTimeFormatUnit, number]> = [
    ["year", 31_536_000],
    ["month", 2_592_000],
    ["week", 604_800],
    ["day", 86_400],
    ["hour", 3_600],
    ["minute", 60],
  ];
  for (const [unit, size] of units) {
    if (Math.abs(seconds) >= size) {
      return formatter.format(Math.round(seconds / size), unit);
    }
  }
  return "just now";
}

export function titleCase(value: string): string {
  return value
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export const CATEGORY_LABELS: Record<string, string> = {
  income_threshold: "Income threshold",
  education_requirement: "Education requirement",
  minimum_marks: "Minimum marks",
  eligible_courses: "Eligible courses",
  eligible_institutions: "Eligible institutions",
  age_requirement: "Age requirement",
  category_condition: "Category condition",
  required_documents: "Required documents",
  application_opening_date: "Application opening date",
  application_deadline: "Application deadline",
  renewal_condition: "Renewal condition",
  benefit_amount: "Benefit amount",
};

export const CHANGE_TYPE_LABELS: Record<string, string> = {
  requirement_added: "Requirement added",
  requirement_removed: "Requirement removed",
  threshold_changed: "Threshold changed",
  deadline_changed: "Deadline changed",
  document_requirement_added: "Document added",
  document_requirement_removed: "Document removed",
  document_requirement_changed: "Document changed",
  course_changed: "Course scope changed",
  education_condition_changed: "Education condition changed",
  benefit_amount_changed: "Benefit amount changed",
  effective_date_changed: "Effective date changed",
  operator_changed: "Operator changed",
  enum_set_changed: "Allowed set changed",
  category_changed: "Category changed",
  institution_changed: "Institution changed",
  subject_changed: "Subject changed",
  modality_changed: "Obligation changed",
  scope_changed: "Scope changed",
  logic_changed: "Logic changed",
  exception_added: "Exception added",
  exception_removed: "Exception removed",
  editorial_change: "Editorial change",
  alignment_unconfirmed: "Alignment unconfirmed",
  unparsed_change: "Unparsed change",
};

export function categoryLabel(value: string): string {
  return CATEGORY_LABELS[value] ?? titleCase(value);
}

export function changeTypeLabel(value: string): string {
  return CHANGE_TYPE_LABELS[value] ?? titleCase(value);
}

export function conceptLabel(value: string): string {
  return value
    .replace(/\./g, " · ")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function evaluationLabel(value: string): string {
  switch (value) {
    case "true":
      return "Met";
    case "false":
      return "Not met";
    case "unknown":
      return "Unknown";
    case "not_evaluated":
      return "Not evaluated";
    default:
      return titleCase(value);
  }
}

export function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value || "—";
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) {
    return value.length ? value.map(formatValue).join(", ") : "—";
  }
  if (typeof value === "object") {
    const record = value as Record<string, unknown>;
    if (typeof record.raw === "string" && record.raw.trim()) return record.raw;
    if (record.parsed !== undefined && record.parsed !== null) {
      const parsed = record.parsed;
      const unit = typeof record.unit === "string" ? ` ${record.unit}` : "";
      if (typeof parsed === "number") {
        return `${parsed.toLocaleString("en-IN")}${unit}`;
      }
      return `${String(parsed)}${unit}`;
    }
    if (record.value !== undefined) return formatValue(record.value);
    if (record.fact !== undefined) {
      const fact = String(record.fact);
      const op = record.op ? ` ${String(record.op)}` : "";
      return `${fact}${op} ${formatValue(record.value ?? record.range)}`.trim();
    }
    if (record.range !== undefined) return formatValue(record.range);
    if (record.lower !== undefined || record.upper !== undefined) {
      return `${formatValue(record.lower)} to ${formatValue(record.upper)}`;
    }
    return Object.entries(record)
      .map(([key, item]) => `${titleCase(key)}: ${formatValue(item)}`)
      .join(" · ");
  }
  return String(value);
}

export function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}
