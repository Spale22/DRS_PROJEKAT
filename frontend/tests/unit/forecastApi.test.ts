import { expect, it, vi } from "vitest";
import { ApiClient, ApiError } from "../../src/shared/api/client";
import {
  fetchForecast,
  forecastIsRefreshing,
  forecastPollDelay,
} from "../../src/features/forecast/forecastApi";
import { forecastConfig } from "../../src/features/forecast/forecastConfig";
import {
  forecastDay,
  freshForecast,
  pendingForecast,
  unavailableForecast,
} from "./forecastFixtures";

it("loads a real location forecast through the shared authenticated client and keeps string IDs", async () => {
  const client = new ApiClient();
  const request = vi.spyOn(client, "request").mockResolvedValue(freshForecast);
  const signal = new AbortController().signal;
  expect(await fetchForecast(client, "18446744073709551615", signal)).toEqual(
    freshForecast,
  );
  expect(request).toHaveBeenCalledWith(
    "/api/v1/locations/18446744073709551615/forecast",
    { signal },
  );
});

it.each([
  pendingForecast,
  unavailableForecast,
  { ...freshForecast, status: "stale", refresh_pending: true },
])(
  "preserves the server status and does not substitute data (%j)",
  async (raw) => {
    const client = new ApiClient();
    vi.spyOn(client, "request").mockResolvedValue(raw);
    expect(await fetchForecast(client, "1")).toEqual(raw);
  },
);

it.each([
  { status: "pending", retry_after_seconds: 0 },
  { ...freshForecast, fetched_at: null },
  { ...freshForecast, timezone: "invalid/zone" },
  { ...freshForecast, days: [] },
  { ...freshForecast, days: [{ ...forecastDay, valid_hours: 25 }] },
  { ...freshForecast, days: [{ ...forecastDay, suitability: null }] },
  {
    ...freshForecast,
    days: [
      {
        ...forecastDay,
        suitability: { ...forecastDay.suitability, score: 120 },
      },
    ],
  },
  { ...unavailableForecast, days: [forecastDay] },
])(
  "rejects a malformed forecast rather than displaying invented data",
  async (raw) => {
    const client = new ApiClient();
    vi.spyOn(client, "request").mockResolvedValue(raw);
    await expect(fetchForecast(client, "1")).rejects.toMatchObject({
      status: 502,
      code: "invalid_response",
    });
  },
);

it("preserves authentication and server errors", async () => {
  const client = new ApiClient();
  const failure = new ApiError("Unavailable", 503, "unavailable");
  vi.spyOn(client, "request").mockRejectedValue(failure);
  await expect(fetchForecast(client, "1")).rejects.toBe(failure);
});

it("polls only active pending or stale refreshes, honoring the 2–5 second range and deadline", () => {
  expect(forecastPollDelay(pendingForecast, forecastConfig.deadlineMs)).toBe(
    2_000,
  );
  expect(
    forecastPollDelay({ status: "pending", retry_after_seconds: 1 }, 10_000),
  ).toBe(2_000);
  expect(
    forecastPollDelay({ status: "pending", retry_after_seconds: 15 }, 10_000),
  ).toBe(5_000);
  expect(forecastPollDelay(pendingForecast, 2_000)).toBe(false);
  expect(forecastPollDelay(pendingForecast, 0)).toBe(false);
  expect(forecastPollDelay(freshForecast, 10_000)).toBe(false);
  expect(
    forecastPollDelay(
      { ...freshForecast, status: "stale", refresh_pending: false },
      10_000,
    ),
  ).toBe(false);
  expect(
    forecastPollDelay(
      { ...freshForecast, status: "stale", refresh_pending: true },
      10_000,
    ),
  ).toBe(2_000);
  expect(forecastPollDelay({ ...unavailableForecast, days: [] }, 10_000)).toBe(
    false,
  );
  expect(forecastIsRefreshing(undefined)).toBe(false);
});
