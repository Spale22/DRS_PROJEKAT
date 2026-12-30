import { act, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { ApiError } from "../../src/shared/api/client";
import { PdfReportControls } from "../../src/features/reports/PdfReportControls";
import { appConfig } from "../../src/app/config";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../src/features/auth/authContext", () => ({
  useAuth: () => ({ client: { request }, sessionKey: 1 }),
}));
const id = "a".repeat(32);

beforeEach(() => { request.mockReset(); });

function show(deadline: number) {
  const cache = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  cache.setQueryData(["admin", "report-selection", 1], {
    job: { id, status: "queued" }, deadline,
  });
  render(<QueryClientProvider client={cache}><PdfReportControls /></QueryClientProvider>);
  return cache;
}

it("announces automatic completion in the same polite status region", async () => {
  vi.useFakeTimers();
  try {
    request.mockResolvedValue({ id, status: "finished" });
    show(Date.now() + appConfig.reports.pollDeadlineMs);
    const region = screen.getByRole("status");
    expect(region).toHaveTextContent("Izveštaj je u pripremi");
    expect(region).toHaveAttribute("aria-live", "polite");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(appConfig.reports.pollIntervalMs + 100);
    });
    expect(screen.getByRole("status")).toBe(region);
    expect(region).toHaveTextContent("PDF izveštaj je spreman za preuzimanje.");
    expect(screen.getByRole("button", { name: "Preuzmi PDF" })).toBeEnabled();
  } finally {
    vi.useRealTimers();
  }
});

it("announces manual completion without removing focus from the status check", async () => {
  request.mockResolvedValue({ id, status: "finished" });
  show(Date.now() - 1);
  const region = screen.getByRole("status");
  const check = await screen.findByRole("button", { name: "Proveri status" });
  const user = userEvent.setup();
  await user.click(check);
  await screen.findByRole("button", { name: "Preuzmi PDF" });
  expect(screen.getByRole("status")).toBe(region);
  expect(region).toHaveTextContent("PDF izveštaj je spreman za preuzimanje.");
  expect(check).toHaveFocus();
});

it.each(["failed", "expired"])("never announces readiness after %s", async (outcome) => {
  if (outcome === "expired") request.mockRejectedValue(new ApiError("Izveštaj nije dostupan.", 404, "not_found"));
  else request.mockResolvedValue({ id, status: "failed" });
  show(Date.now() - 1);
  const region = screen.getByRole("status");
  await userEvent.click(await screen.findByRole("button", { name: "Proveri status" }));
  await waitFor(() => expect(screen.getByRole("alert")).toBeVisible());
  expect(screen.getByRole("status")).toBe(region);
  expect(region).not.toHaveTextContent("spreman za preuzimanje");
  expect(screen.queryByRole("button", { name: "Preuzmi PDF" })).not.toBeInTheDocument();
});
