import { Box } from "@mui/material";
import { keyframes } from "@mui/material/styles";
import { ForecastBoard, type ForecastLocation } from "./ForecastBoard";
import type { AvailableForecast } from "./forecastApi";
import { forecastConfig } from "./forecastConfig";

const pulse = keyframes`
  50% { opacity: 0.45; }
`;

function placeholderForecast(): AvailableForecast {
  const now = new Date();
  return {
    status: "fresh",
    fetched_at: now.toISOString(),
    timezone: "UTC",
    message: null,
    refresh_pending: false,
    days: Array.from({ length: forecastConfig.maxDays }, (_, offset) => ({
      date: new Date(now.getTime() + offset * 86_400_000)
        .toISOString()
        .slice(0, 10),
      valid_hours: 0,
      expected_hours: 0,
      weather: {
        temperature_mean_c: 18,
        temperature_min_c: 12,
        temperature_max_c: 24,
        wind_max_kmh: 10,
        wind_direction_deg: 180,
        pressure_mean_hpa: 1013,
        pressure_range_hpa: 4,
      },
      // A zero score keeps the ring and bars empty.
      suitability: {
        score: 0,
        category: "moderate",
        recommendation: "Preporuka se priprema na osnovu vremenskih uslova.",
        temperature_score: 0,
        wind_score: 0,
        pressure_score: 0,
        formula_version: forecastConfig.formulaVersion,
      },
    })),
  };
}

export function ForecastPlaceholder({
  location,
}: {
  location: ForecastLocation;
}) {
  return (
    <Box
      data-testid="forecast-placeholder"
      aria-hidden="true"
      inert
      sx={{
        userSelect: "none",
        // Each text is drawn as a soft, pulsing bar.
        "& .MuiTypography-root": {
          color: "transparent !important",
          bgcolor: "rgba(125, 145, 140, 0.24)",
          borderRadius: 1.5,
          width: "fit-content",
          maxWidth: "100%",
          transform: "scaleY(0.72)",
          animation: `${pulse} 1.6s ease-in-out infinite`,
          "@media (prefers-reduced-motion: reduce)": { animation: "none" },
        },
      }}
    >
      <ForecastBoard data={placeholderForecast()} location={location} />
    </Box>
  );
}
