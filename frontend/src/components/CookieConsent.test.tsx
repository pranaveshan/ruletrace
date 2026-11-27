import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { CookieConsent } from "./CookieConsent";
import { CONSENT_VERSION, openCookieSettings, readConsent } from "../lib/consent";
import { RouterProvider } from "../lib/router";

function renderConsent() {
  return render(
    <RouterProvider>
      <CookieConsent />
    </RouterProvider>,
  );
}

const CONSENT_KEY = "ruletrace.cookie-consent.v1";
const PREFS_KEY = "ruletrace.prefs.v1";

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
});

describe("CookieConsent", () => {
  it("shows equal-weight accept, reject and customise actions", () => {
    renderConsent();
    const accept = screen.getByRole("button", { name: "Accept all" });
    const reject = screen.getByRole("button", { name: "Reject optional" });
    const customise = screen.getByRole("button", { name: "Customise" });
    expect(accept.className).toBe(reject.className);
    expect(accept.className).toBe(customise.className);
  });

  it("rejects optional storage and hides the banner", () => {
    renderConsent();
    fireEvent.click(screen.getByRole("button", { name: "Reject optional" }));
    expect(screen.queryByRole("region", { name: "Cookie and storage choices" })).toBeNull();
    expect(readConsent()?.categories.functional).toBe(false);
  });

  it("accepts all optional storage and persists the decision", () => {
    renderConsent();
    fireEvent.click(screen.getByRole("button", { name: "Accept all" }));
    expect(readConsent()?.categories.functional).toBe(true);
    expect(window.localStorage.getItem(CONSENT_KEY)).not.toBeNull();
  });

  it("does not show the banner again after a current stored decision", () => {
    window.localStorage.setItem(
      CONSENT_KEY,
      JSON.stringify({
        version: CONSENT_VERSION,
        decidedAt: new Date().toISOString(),
        categories: { functional: false },
      }),
    );
    renderConsent();
    expect(screen.queryByRole("region", { name: "Cookie and storage choices" })).toBeNull();
  });

  it("re-prompts when a stored decision uses an older consent version", () => {
    window.localStorage.setItem(
      CONSENT_KEY,
      JSON.stringify({
        version: "2020-01-01",
        decidedAt: new Date().toISOString(),
        categories: { functional: true },
      }),
    );
    renderConsent();
    expect(screen.getByRole("region", { name: "Cookie and storage choices" })).toBeTruthy();
  });

  it("opens the preference centre with necessary storage locked and functional opt-in", async () => {
    renderConsent();
    openCookieSettings();
    expect(await screen.findByRole("dialog", { name: "Cookie preferences" })).toBeTruthy();
    expect(screen.getByText("Always on")).toBeTruthy();
    const toggle = screen.getByRole("checkbox") as HTMLInputElement;
    expect(toggle.checked).toBe(false);
  });

  it("saves customised preferences from the dialog", async () => {
    renderConsent();
    fireEvent.click(screen.getByRole("button", { name: "Customise" }));
    fireEvent.click(await screen.findByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Save preferences" }));
    expect(readConsent()?.categories.functional).toBe(true);
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Cookie preferences" })).toBeNull(),
    );
  });

  it("withdrawing functional consent removes stored preferences", () => {
    window.localStorage.setItem(PREFS_KEY, JSON.stringify({ level: "state", status: "active" }));
    renderConsent();
    fireEvent.click(screen.getByRole("button", { name: "Reject optional" }));
    expect(window.localStorage.getItem(PREFS_KEY)).toBeNull();
    expect(readConsent()?.categories.functional).toBe(false);
  });
});
