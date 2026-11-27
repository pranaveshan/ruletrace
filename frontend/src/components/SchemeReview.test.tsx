import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, adminApi, type AdminScheme, type SchemeReviewResult } from "../lib/api";
import { SchemeReviewTab } from "./SchemeReview";

vi.mock("../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../lib/api")>("../lib/api");
  return {
    ...actual,
    adminApi: {
      ...actual.adminApi,
      schemes: vi.fn(),
      reviewScheme: vi.fn(),
      schemeReviews: vi.fn(),
    },
  };
});

const schemesMock = vi.mocked(adminApi.schemes);
const reviewMock = vi.mocked(adminApi.reviewScheme);
const reviewsMock = vi.mocked(adminApi.schemeReviews);

const REASON = "Notification text and issuing authority checked against the source.";

function makeScheme(overrides: Partial<AdminScheme> = {}): AdminScheme {
  return {
    id: "a931f238-96b9-4f4c-8f34-123456789abc",
    scheme_key: "merit-support-grant",
    name: "[FICTIONAL TEST FIXTURE] Merit Support Grant",
    administering_body: "[FICTIONAL TEST FIXTURE] Example Department",
    level: "central",
    state_code: null,
    status: "active",
    is_fictional: true,
    review_status: "pending_review",
    previous_review_status: null,
    review_note: null,
    reviewed_by_ref: null,
    reviewed_at: null,
    ...overrides,
  };
}

function useQueue(scheme: AdminScheme, pending = 1) {
  schemesMock.mockImplementation(async (_token, params) => {
    if (params.limit === 1) {
      const totals: Record<string, number> = {
        pending_review: pending,
        approved: scheme.review_status === "approved" ? 1 : 0,
        overturned: scheme.review_status === "overturned" ? 1 : 0,
      };
      return {
        items: [],
        total: totals[params.review_status ?? ""] ?? 0,
        limit: 1,
        offset: 0,
      };
    }
    return { items: [scheme], total: 1, limit: 25, offset: 0 };
  });
}

async function openDecision() {
  const decide = await screen.findByRole("button", { name: /decide|review decision/i });
  fireEvent.click(decide);
  const input = await screen.findByLabelText("Decision reason");
  fireEvent.change(input, { target: { value: REASON } });
  return input;
}

beforeEach(() => {
  schemesMock.mockReset();
  reviewMock.mockReset();
  reviewsMock.mockReset();
  reviewsMock.mockResolvedValue({
    scheme_id: makeScheme().id,
    review_status: "pending_review",
    items: [],
  });
});

afterEach(cleanup);

describe("scheme review queue", () => {
  it("renders pending schemes with live counts", async () => {
    useQueue(makeScheme());
    render(<SchemeReviewTab token="admin-token" />);

    expect(await screen.findByText("[FICTIONAL TEST FIXTURE] Merit Support Grant")).toBeTruthy();
    expect(await screen.findByText("1 pending · 0 approved · 0 overturned")).toBeTruthy();
    expect(document.querySelector(".badge-warn")?.textContent).toBe("Pending review");
  });

  it("shows a persisted approved decision after a fresh load", async () => {
    useQueue(
      makeScheme({
        review_status: "approved",
        previous_review_status: "pending_review",
        reviewed_by_ref: "admin-token:abc123",
        reviewed_at: "2026-11-27T14:27:00Z",
        review_note: REASON,
      }),
      0,
    );
    render(<SchemeReviewTab token="admin-token" />);

    expect(await screen.findByText("Approved")).toBeTruthy();
    expect(screen.getByText(/admin-token:abc123/)).toBeTruthy();
    expect(screen.getByText(/Recorded note:/)).toBeTruthy();
    expect(document.querySelector(".badge-warn")).toBeNull();
    expect(document.querySelector(".badge-good")?.textContent).toBe("Approved");
  });

  it("sends an approve decision, shows success and refreshes the queue", async () => {
    useQueue(makeScheme());
    reviewMock.mockResolvedValue({
      scheme: makeScheme({ review_status: "approved" }),
      decision: "approve",
      audit_event_id: 7,
    } satisfies SchemeReviewResult);

    render(<SchemeReviewTab token="admin-token" />);
    await openDecision();
    fireEvent.click(screen.getByRole("button", { name: /approve scheme/i }));

    await waitFor(() => expect(reviewMock).toHaveBeenCalledTimes(1));
    expect(reviewMock).toHaveBeenCalledWith("admin-token", makeScheme().id, {
      decision: "approve",
      reason: REASON,
      expected_review_status: "pending_review",
    });
    expect(await screen.findByText(/Approved “[^”]+”\./)).toBeTruthy();
    await waitFor(() =>
      expect(schemesMock.mock.calls.filter(([, params]) => params.limit === 25).length).toBeGreaterThan(1),
    );
  });

  it("sends an overturn decision for an approved scheme", async () => {
    useQueue(
      makeScheme({
        review_status: "approved",
        previous_review_status: "pending_review",
        reviewed_by_ref: "admin-token:abc123",
        reviewed_at: "2026-11-27T14:27:00Z",
      }),
    );
    reviewMock.mockResolvedValue({
      scheme: makeScheme({ review_status: "overturned", previous_review_status: "approved" }),
      decision: "overturn",
      audit_event_id: 8,
    });

    render(<SchemeReviewTab token="admin-token" />);
    await openDecision();
    fireEvent.click(screen.getByRole("button", { name: /overturn approval/i }));

    await waitFor(() => expect(reviewMock).toHaveBeenCalledTimes(1));
    expect(reviewMock).toHaveBeenCalledWith("admin-token", makeScheme().id, {
      decision: "overturn",
      reason: REASON,
      expected_review_status: "approved",
    });
    expect(await screen.findByText(/Overturned “[^”]+”\./)).toBeTruthy();
  });

  it("prevents duplicate submissions and shows a loading state", async () => {
    useQueue(makeScheme());
    let resolveDecision: ((value: SchemeReviewResult) => void) | undefined;
    reviewMock.mockReturnValue(
      new Promise<SchemeReviewResult>((resolve) => {
        resolveDecision = resolve;
      }),
    );

    render(<SchemeReviewTab token="admin-token" />);
    await openDecision();
    const approve = screen.getByRole("button", { name: /approve scheme/i });
    fireEvent.click(approve);
    fireEvent.click(approve);

    await waitFor(() => expect((approve as HTMLButtonElement).disabled).toBe(true));
    expect(approve.getAttribute("aria-busy")).toBe("true");
    expect(reviewMock).toHaveBeenCalledTimes(1);

    resolveDecision?.({
      scheme: makeScheme({ review_status: "approved" }),
      decision: "approve",
      audit_event_id: 9,
    });
    expect(await screen.findByText(/Approved “[^”]+”\./)).toBeTruthy();
    expect(reviewMock).toHaveBeenCalledTimes(1);
  });

  it("keeps the item and reports a conflict when the backend rejects the decision", async () => {
    useQueue(makeScheme());
    reviewMock.mockRejectedValue(
      new ApiError(409, "review_conflict", "Another reviewer already decided this scheme."),
    );

    render(<SchemeReviewTab token="admin-token" />);
    await openDecision();
    fireEvent.click(screen.getByRole("button", { name: /approve scheme/i }));

    expect(
      await screen.findByText("Another reviewer already decided this scheme."),
    ).toBeTruthy();
    expect(screen.queryByText(/Approved “/)).toBeNull();
    // The stale queue is re-read so the reviewer sees the current status.
    await waitFor(() =>
      expect(schemesMock.mock.calls.filter(([, params]) => params.limit === 25).length).toBeGreaterThan(1),
    );
  });

  it("refuses an empty reason without calling the API", async () => {
    useQueue(makeScheme());
    render(<SchemeReviewTab token="admin-token" />);

    const decide = await screen.findByRole("button", { name: /decide/i });
    fireEvent.click(decide);
    fireEvent.click(await screen.findByRole("button", { name: /approve scheme/i }));

    expect(await screen.findByText("Record a reason of at least 10 characters.")).toBeTruthy();
    expect(reviewMock).not.toHaveBeenCalled();
  });
});
