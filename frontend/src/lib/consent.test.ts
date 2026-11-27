import { beforeEach, describe, expect, it } from "vitest";

import {
  CONSENT_VERSION,
  clearFunctionalPreferences,
  hasFunctionalConsent,
  readConsent,
  readDisplayPreferences,
  saveConsent,
  writeDisplayPreferences,
} from "./consent";

const CONSENT_KEY = "ruletrace.cookie-consent.v1";
const PREFS_KEY = "ruletrace.prefs.v1";

beforeEach(() => {
  window.localStorage.clear();
});

describe("cookie consent", () => {
  it("starts with no decision", () => {
    expect(readConsent()).toBeNull();
    expect(hasFunctionalConsent()).toBe(false);
  });

  it("stores version, timestamp and categories", () => {
    const decidedAt = new Date("2026-11-27T10:00:00Z");
    const record = saveConsent({ functional: true }, decidedAt);
    expect(record.version).toBe(CONSENT_VERSION);
    expect(record.decidedAt).toBe(decidedAt.toISOString());
    expect(readConsent()).toEqual(record);
    expect(hasFunctionalConsent()).toBe(true);
  });

  it("treats a record from an older consent version as no decision", () => {
    window.localStorage.setItem(
      CONSENT_KEY,
      JSON.stringify({
        version: "2020-01-01",
        decidedAt: new Date().toISOString(),
        categories: { functional: true },
      }),
    );
    expect(readConsent()).toBeNull();
    expect(hasFunctionalConsent()).toBe(false);
  });

  it("never stores display preferences without functional consent", () => {
    writeDisplayPreferences({ level: "state", status: "active" });
    expect(window.localStorage.getItem(PREFS_KEY)).toBeNull();
    expect(readDisplayPreferences()).toBeNull();

    saveConsent({ functional: true });
    writeDisplayPreferences({ level: "state", status: "active" });
    expect(readDisplayPreferences()).toEqual({ level: "state", status: "active" });
  });

  it("deletes stored preferences when functional consent is withdrawn", () => {
    saveConsent({ functional: true });
    writeDisplayPreferences({ level: "central", status: "discontinued" });
    expect(readDisplayPreferences()).toEqual({ level: "central", status: "discontinued" });

    saveConsent({ functional: false });
    expect(window.localStorage.getItem(PREFS_KEY)).toBeNull();
    expect(readDisplayPreferences()).toBeNull();
  });

  it("ignores malformed storage", () => {
    window.localStorage.setItem(CONSENT_KEY, "{not json");
    expect(readConsent()).toBeNull();
    clearFunctionalPreferences();
  });

  it("emits a change event on every decision", () => {
    let events = 0;
    const listener = () => {
      events += 1;
    };
    window.addEventListener("ruletrace:consent-changed", listener);
    saveConsent({ functional: false });
    saveConsent({ functional: true });
    window.removeEventListener("ruletrace:consent-changed", listener);
    expect(events).toBe(2);
  });
});
