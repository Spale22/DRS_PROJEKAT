import { z } from "zod";
import { ApiError, type ApiClient } from "../../shared/api/client";
import { forecastConfig } from "./forecastConfig";

const score = z.number().min(0).max(forecastConfig.scoreMax);
const weatherSchema = z.object({
  temperature_mean_c: z.number(),
  temperature_min_c: z.number(),
  temperature_max_c: z.number(),
  wind_max_kmh: z.number().nonnegative(),
  wind_direction_deg: z.number().min(0).lt(forecastConfig.degreesPerCircle),
  pressure_mean_hpa: z.number().positive(),
  pressure_range_hpa: z.number().nonnegative(),
});
const suitabilitySchema = z.object({
  score,
  category: z.enum(["unfavorable", "moderate", "favorable"]),
  recommendation: z.string().min(1),
  temperature_score: score,
  wind_score: score,
  pressure_score: score,
  formula_version: z.number().int().positive(),
});
const daySchema = z
  .object({
    date: z.iso.date(),
    valid_hours: z.number().int().min(0).max(forecastConfig.maxHoursPerDay),
    expected_hours: z.number().int().min(0).max(forecastConfig.maxHoursPerDay),
    weather: weatherSchema.nullable(),
    suitability: suitabilitySchema.nullable(),
  })
  .refine(
    (day) =>
      day.valid_hours <= day.expected_hours &&
      (day.weather === null) === (day.suitability === null),
  );

const timezoneSchema = z
  .string()
  .min(1)
  .refine((value) => {
    try {
      new Intl.DateTimeFormat(forecastConfig.locale, { timeZone: value });
      return true;
    } catch {
      return false;
    }
  });
const availableSchema = z.object({
  status: z.enum(["fresh", "stale"]),
  fetched_at: z.iso.datetime({ offset: true }),
  timezone: timezoneSchema,
  days: z
    .array(daySchema)
    .min(1)
    .max(forecastConfig.maxDays)
    .refine((days) =>
      days.every((day, i) => i === 0 || day.date > days[i - 1].date),
    ),
  message: z.string().nullable(),
  refresh_pending: z.boolean(),
});
const unavailableSchema = z.object({
  status: z.literal("unavailable"),
  fetched_at: z.null(),
  timezone: z.null(),
  days: z.array(daySchema).length(0),
  message: z.string().nullable(),
  refresh_pending: z.literal(false),
});
const pendingSchema = z.object({
  status: z.literal("pending"),
  retry_after_seconds: z.number().positive(),
});
const forecastSchema = z.union([
  availableSchema,
  unavailableSchema,
  pendingSchema,
]);

export type ForecastDay = z.infer<typeof daySchema>;
export type AvailableForecast = z.infer<typeof availableSchema>;
export type ForecastResponse = z.infer<typeof forecastSchema>;

export async function fetchForecast(
  client: ApiClient,
  locationId: string,
  signal?: AbortSignal,
): Promise<ForecastResponse> {
  const raw = await client.request(
    `/api/v1/locations/${encodeURIComponent(locationId)}/forecast`,
    { signal },
  );
  const parsed = forecastSchema.safeParse(raw);
  if (!parsed.success)
    throw new ApiError(
      "Odgovor prognoze nije ispravan.",
      502,
      "invalid_response",
    );
  return parsed.data;
}

export function isAvailableForecast(
  data: ForecastResponse,
): data is AvailableForecast {
  return data.status === "fresh" || data.status === "stale";
}

export function forecastIsRefreshing(data: ForecastResponse | undefined) {
  return (
    data?.status === "pending" ||
    (data?.status === "stale" && data.refresh_pending)
  );
}

export function forecastPollDelay(
  data: ForecastResponse | undefined,
  remainingMs: number,
): number | false {
  if (!forecastIsRefreshing(data)) return false;
  const requested =
    data?.status === "pending"
      ? data.retry_after_seconds * forecastConfig.millisecondsPerSecond
      : forecastConfig.minPollMs;
  const delay = Math.max(
    forecastConfig.minPollMs,
    Math.min(forecastConfig.maxPollMs, requested),
  );
  return remainingMs > delay ? delay : false;
}
