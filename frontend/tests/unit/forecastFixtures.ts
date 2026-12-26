import type {
  AvailableForecast,
  ForecastDay,
} from "../../src/features/forecast/forecastApi";

export const forecastDay: ForecastDay = {
  date: "2026-12-26",
  valid_hours: 24,
  expected_hours: 24,
  weather: {
    temperature_mean_c: 18,
    temperature_min_c: 12,
    temperature_max_c: 22,
    wind_max_kmh: 8,
    wind_direction_deg: 180,
    pressure_mean_hpa: 1013,
    pressure_range_hpa: 3,
  },
  suitability: {
    score: 100,
    category: "favorable",
    recommendation: "Conditions are favorable by this heuristic.",
    temperature_score: 100,
    wind_score: 100,
    pressure_score: 100,
    formula_version: 1,
  },
};

export const freshForecast: AvailableForecast = {
  status: "fresh",
  fetched_at: "2026-12-26T08:00:00Z",
  timezone: "Europe/Belgrade",
  days: [
    forecastDay,
    {
      date: "2026-12-27",
      valid_hours: 8,
      expected_hours: 24,
      weather: null,
      suitability: null,
    },
    ...["2026-12-28", "2026-12-29", "2026-12-30"].map((date) => ({
      ...forecastDay,
      date,
    })),
  ],
  message: null,
  refresh_pending: false,
};

export const pendingForecast = {
  status: "pending",
  retry_after_seconds: 2,
} as const;
export const unavailableForecast = {
  status: "unavailable",
  fetched_at: null,
  timezone: null,
  days: [],
  message: "Prognoza trenutno nije dostupna.",
  refresh_pending: false,
} as const;
