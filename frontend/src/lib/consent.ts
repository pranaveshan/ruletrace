/**
 * Cookie and storage consent.
 *
 * RuleTrace sets no HTTP cookies. Optional browser storage exists only for the
 * Discover filter preference, which is written only after functional consent is
 * granted. Everything else (session token, admin token, this consent record) is
 * strictly necessary storage.
 */

export const CONSENT_VERSION = "2026-11-27";

const CONSENT_KEY = "ruletrace.cookie-consent.v1";
const PREFERENCES_KEY = "ruletrace.prefs.v1";
export const CONSENT_CHANGED_EVENT = "ruletrace:consent-changed";
export const OPEN_CONSENT_SETTINGS_EVENT = "ruletrace:open-cookie-settings";

let pendingOpen = false;

/** Opens the preference centre from anywhere (footer, cookie policy, privacy settings). */
export function openCookieSettings(): void {
  pendingOpen = true;
  window.dispatchEvent(new Event(OPEN_CONSENT_SETTINGS_EVENT));
}

/**
 * Consumes a request made before the consent component mounted (child effects run
 * before the provider's, so a route can request the dialogue first).
 */
export function consumePendingCookieSettings(): boolean {
  const pending = pendingOpen;
  pendingOpen = false;
  return pending;
}

export interface ConsentCategories {
  functional: boolean;
}

export interface ConsentRecord {
  version: string;
  decidedAt: string;
  categories: ConsentCategories;
}

export const STRICTLY_NECESSARY_STORAGE = [
  {
    key: "ruletrace.session.v1",
    storage: "localStorage",
    purpose: "Keeps you signed in for the life of the session token (7 days).",
  },
  {
    key: "ruletrace.admin-token.v1",
    storage: "sessionStorage",
    purpose: "Holds an administrator token for this browser tab only.",
  },
  {
    key: CONSENT_KEY,
    storage: "localStorage",
    purpose: "Remembers this consent decision so the banner is not shown repeatedly.",
  },
];

export const FUNCTIONAL_STORAGE = [
  {
    key: PREFERENCES_KEY,
    storage: "localStorage",
    purpose: "Remembers the level and status filters you selected on Discover.",
  },
];

function isConsentRecord(value: unknown): value is ConsentRecord {
  if (!value || typeof value !== "object") return false;
  const record = value as Partial<ConsentRecord>;
  return (
    typeof record.version === "string" &&
    typeof record.decidedAt === "string" &&
    typeof record.categories === "object" &&
    record.categories !== null &&
    typeof record.categories.functional === "boolean"
  );
}

/** Returns the stored decision only when it matches the current consent version. */
export function readConsent(): ConsentRecord | null {
  try {
    const raw = window.localStorage.getItem(CONSENT_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!isConsentRecord(parsed)) return null;
    if (parsed.version !== CONSENT_VERSION) return null;
    return parsed;
  } catch {
    return null;
  }
}

export function hasCurrentConsent(): boolean {
  return readConsent() !== null;
}

function dispatchConsentChanged(): void {
  window.dispatchEvent(new Event(CONSENT_CHANGED_EVENT));
}

export function saveConsent(categories: ConsentCategories, decidedAt = new Date()): ConsentRecord {
  const record: ConsentRecord = {
    version: CONSENT_VERSION,
    decidedAt: decidedAt.toISOString(),
    categories: { functional: categories.functional },
  };
  try {
    window.localStorage.setItem(CONSENT_KEY, JSON.stringify(record));
  } catch {
    // Storage can be unavailable; the in-memory session still works.
  }
  if (!categories.functional) clearFunctionalPreferences();
  dispatchConsentChanged();
  return record;
}

export function hasFunctionalConsent(): boolean {
  return readConsent()?.categories.functional === true;
}

export interface DisplayPreferences {
  level: string;
  status: string;
}

/** Display preferences are optional storage and require functional consent. */
export function readDisplayPreferences(): DisplayPreferences | null {
  if (!hasFunctionalConsent()) return null;
  try {
    const raw = window.localStorage.getItem(PREFERENCES_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<DisplayPreferences>;
    if (typeof parsed.level !== "string" || typeof parsed.status !== "string") return null;
    return { level: parsed.level, status: parsed.status };
  } catch {
    return null;
  }
}

export function writeDisplayPreferences(preferences: DisplayPreferences): void {
  if (!hasFunctionalConsent()) return;
  try {
    window.localStorage.setItem(PREFERENCES_KEY, JSON.stringify(preferences));
  } catch {
    // Ignore storage failures.
  }
}

export function clearFunctionalPreferences(): void {
  try {
    window.localStorage.removeItem(PREFERENCES_KEY);
  } catch {
    // Ignore storage failures.
  }
}
