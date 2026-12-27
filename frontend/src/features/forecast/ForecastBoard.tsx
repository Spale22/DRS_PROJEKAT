import { Box, Button, Paper, Stack, Typography } from "@mui/material";
import {
  Droplets,
  Thermometer,
  Wind,
  Compass,
  CalendarDays,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import type { AvailableForecast, ForecastDay } from "./forecastApi";
import {
  forecastConfig,
  recommendationTranslations,
  suitabilityLabels,
} from "./forecastConfig";
import { colors } from "../../shared/theme/colors";

export type ForecastLocation = {
  id: string;
  name: string;
  season?: string;
  timeOfDay?: string;
};

const serif = "var(--serif, Georgia, serif)";
const formatNumber = (value: number) =>
  value.toLocaleString(forecastConfig.locale, { maximumFractionDigits: 1 });
const formatScore = (value: number) => {
  const scale = 10 ** forecastConfig.scoreDisplayDigits;
  return (Math.trunc(value * scale) / scale).toLocaleString(
    forecastConfig.locale,
    { maximumFractionDigits: forecastConfig.scoreDisplayDigits },
  );
};
const formatDay = (day: string) =>
  new Intl.DateTimeFormat(forecastConfig.locale, {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  }).format(new Date(`${day}T00:00:00Z`));

function recommendation(value: string) {
  return Object.entries(recommendationTranslations).reduce(
    (text, [source, translated]) => text.replace(source, translated),
    value,
  );
}

function Metric({
  icon,
  label,
  children,
}: {
  icon: ReactNode;
  label: string;
  children: ReactNode;
}) {
  return (
    <Stack
      direction="row"
      spacing={1.25}
      sx={{ alignItems: "center", minWidth: 0 }}
    >
      <Box
        sx={{
          width: 36,
          height: 36,
          borderRadius: "50%",
          flexShrink: 0,
          display: "grid",
          placeItems: "center",
          border: "1px solid",
          borderColor: colors.footerBorder,
          color: colors.accent,
        }}
      >
        {icon}
      </Box>
      <Box sx={{ minWidth: 0 }}>
        <Typography variant="caption" sx={{ color: colors.footerText }}>
          {label}
        </Typography>
        <Typography sx={{ overflowWrap: "anywhere", fontWeight: 500 }}>
          {children}
        </Typography>
      </Box>
    </Stack>
  );
}

function DetailCard({
  day,
  location,
}: {
  day: ForecastDay;
  location: ForecastLocation;
}) {
  const weather = day.weather;
  const suitability = day.suitability;
  return (
    <Box
      sx={{
        display: "grid",
        gridTemplateColumns: { xs: "1fr", lg: "1.1fr 1fr" },
        gap: 2,
      }}
    >
      <Paper
        component="section"
        elevation={0}
        sx={{
          p: { xs: 2.5, md: 3.5 },
          borderRadius: 5,
          bgcolor: "primary.main",
          color: "primary.contrastText",
        }}
        aria-label="Vremenski uslovi izabranog dana"
      >
        <Typography variant="caption" sx={{ color: colors.footerText }}>
          {formatDay(day.date)} · {location.name}
        </Typography>
        {weather && suitability ? (
          <>
            <Stack
              direction="row"
              spacing={2.5}
              sx={{ alignItems: "center", mt: 2.5, flexWrap: "wrap" }}
            >
              <Box
                role="img"
                aria-label={`Ocena povoljnosti ${formatScore(suitability.score)} od 100`}
                sx={{
                  width: 104,
                  height: 104,
                  borderRadius: "50%",
                  flexShrink: 0,
                  display: "grid",
                  placeItems: "center",
                  background: `conic-gradient(${colors.accent} ${suitability.score}%,
                ${colors.footerBorder} 0)`,
                }}
              >
                <Box
                  sx={{
                    width: 84,
                    height: 84,
                    borderRadius: "50%",
                    bgcolor: "primary.main",
                    display: "grid",
                    placeContent: "center",
                    textAlign: "center",
                  }}
                >
                  <Typography
                    sx={{
                      fontFamily: serif,
                      fontSize: "1.65rem",
                      lineHeight: 1.1,
                    }}
                  >
                    {formatScore(suitability.score)}
                  </Typography>
                  <Typography
                    variant="caption"
                    sx={{ color: colors.footerText }}
                  >
                    / 100
                  </Typography>
                </Box>
              </Box>
              <Box>
                <Typography
                  sx={{
                    fontFamily: serif,
                    fontSize: "2.65rem",
                    lineHeight: 1.15,
                  }}
                >
                  {formatNumber(weather.temperature_mean_c)}°C
                </Typography>
                <Typography variant="body2">
                  Prosečna temperatura vazduha
                </Typography>
                <Typography
                  variant="body2"
                  sx={{ color: colors.accent, mt: 0.75 }}
                >
                  {suitabilityLabels[suitability.category]}
                </Typography>
              </Box>
            </Stack>
            <Box
              sx={{
                mt: 3,
                display: "grid",
                gap: 2,
                gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" },
              }}
            >
              <Metric
                icon={<Thermometer size={17} aria-hidden="true" />}
                label="Temperatura min / max"
              >
                {formatNumber(weather.temperature_min_c)} /{" "}
                {formatNumber(weather.temperature_max_c)} °C
              </Metric>
              <Metric
                icon={<Wind size={17} aria-hidden="true" />}
                label="Maksimalni vetar"
              >
                {formatNumber(weather.wind_max_kmh)} km/h
              </Metric>
              <Metric
                icon={<Compass size={17} aria-hidden="true" />}
                label="Pravac vetra"
              >
                {formatNumber(weather.wind_direction_deg)}°
              </Metric>
              <Metric
                icon={<Droplets size={17} aria-hidden="true" />}
                label="Prosečan pritisak / raspon"
              >
                {formatNumber(weather.pressure_mean_hpa)} /{" "}
                {formatNumber(weather.pressure_range_hpa)} hPa
              </Metric>
            </Box>
          </>
        ) : (
          <Typography sx={{ mt: 2 }}>
            Nema dovoljno vremenskih podataka za ovaj dan.
          </Typography>
        )}
        <Typography
          variant="caption"
          component="p"
          sx={{ mt: 2, color: colors.footerText }}
        >
          Dostupni sati: {day.valid_hours} / {day.expected_hours}
        </Typography>
      </Paper>
      <Paper
        component="section"
        aria-label="Preporuka za ribolov"
        variant="outlined"
        sx={{
          p: { xs: 2.5, md: 3.5 },
          borderRadius: 5,
          bgcolor: "background.paper",
        }}
      >
        <Typography variant="overline" color="text.secondary">
          Preporuka za ribolov
        </Typography>
        <Typography
          component="h3"
          sx={{
            "&&": {
              fontFamily: serif,
              color: "primary.dark",
              fontSize: "1.8rem",
              mt: 0.5,
              lineHeight: 1.2,
            },
          }}
        >
          {suitability
            ? suitabilityLabels[suitability.category]
            : "Procena nije dostupna"}
        </Typography>
        <Typography variant="body2" sx={{ mt: 1.5 }}>
          {suitability
            ? recommendation(suitability.recommendation)
            : "Za ovaj dan nije moguće izračunati povoljnost."}
        </Typography>
        {suitability && (
          <Box component="dl" sx={{ m: 0, mt: 2, display: "grid", gap: 1 }}>
            {(
              [
                [
                  "Temperatura",
                  forecastConfig.temperatureWeight,
                  suitability.temperature_score,
                ],
                ["Vetar", forecastConfig.windWeight, suitability.wind_score],
                [
                  "Stabilnost pritiska",
                  forecastConfig.pressureWeight,
                  suitability.pressure_score,
                ],
              ] as const
            ).map(([label, weight, value]) => (
              <Box
                key={label}
                sx={{
                  display: "flex",
                  justifyContent: "space-between",
                  gap: 1,
                }}
              >
                <Typography
                  component="dt"
                  variant="body2"
                  color="text.secondary"
                >
                  {label}
                  {suitability.formula_version === forecastConfig.formulaVersion
                    ? ` (${weight}%)`
                    : ""}
                </Typography>
                <Typography
                  component="dd"
                  variant="body2"
                  sx={{ m: 0, fontWeight: 600 }}
                >
                  {formatScore(value)} / 100
                </Typography>
              </Box>
            ))}
          </Box>
        )}
        {(location.season || location.timeOfDay) && (
          <Box
            sx={{
              mt: 2.5,
              pt: 2,
              borderTop: "1px solid",
              borderColor: "divider",
            }}
          >
            <Typography variant="caption" color="text.secondary">
              Savet autora lokacije (nije deo prognoze)
            </Typography>
            <Typography variant="body2">
              {[location.season, location.timeOfDay]
                .filter(Boolean)
                .join(" · ")}
            </Typography>
          </Box>
        )}
      </Paper>
    </Box>
  );
}

export function ForecastBoard({
  data,
  location,
}: {
  data: AvailableForecast;
  location: ForecastLocation;
}) {
  const [selectedDate, setSelectedDate] = useState<string>();
  const selected =
    data.days.find((day) => day.date === selectedDate) ?? data.days[0];
  const best = data.days.reduce<ForecastDay | undefined>(
    (current, day) =>
      day.suitability &&
      (!current?.suitability ||
        day.suitability.score > current.suitability.score)
        ? day
        : current,
    undefined,
  );
  const fetchedAt = new Intl.DateTimeFormat(forecastConfig.locale, {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: data.timezone,
  }).format(new Date(data.fetched_at));

  return (
    <Stack spacing={2.5}>
      <Typography variant="caption" color="text.secondary">
        Podaci od {fetchedAt} ({data.timezone})
      </Typography>
      {best?.suitability && (
        <Stack
          direction="row"
          spacing={1}
          sx={{
            alignItems: "center",
            bgcolor: colors.section,
            borderRadius: 3,
            px: 2,
            py: 1.25,
          }}
        >
          <CalendarDays size={19} color={colors.primary} aria-hidden="true" />
          <Typography variant="body2">
            Najviša ocena među dostupnim danima:{" "}
            <strong>
              {formatDay(best.date)} ({formatScore(best.suitability.score)} /
              100)
            </strong>
          </Typography>
        </Stack>
      )}
      <DetailCard day={selected} location={location} />
      <Box component="section" aria-label="Dnevna prognoza">
        <Typography
          component="h3"
          sx={{
            "&&": {
              fontFamily: serif,
              fontSize: "1.4rem",
              m: 0,
              mb: 1.5,
              lineHeight: 1.25,
            },
          }}
        >
          Prognoza po danima
        </Typography>
        <Box
          sx={{
            display: "grid",
            gap: 1.5,
            gridTemplateColumns: {
              xs: "repeat(2, minmax(0, 1fr))",
              md: "repeat(5, minmax(0, 1fr))",
            },
          }}
        >
          {data.days.map((day) => {
            const active = selected.date === day.date;
            const weather = day.weather;
            const assessment = day.suitability;
            return (
              <Button
                key={day.date}
                aria-pressed={active}
                onClick={() => setSelectedDate(day.date)}
                sx={{
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "stretch",
                  justifyContent: "flex-start",
                  gap: 1,
                  p: 1.5,
                  minWidth: 0,
                  borderRadius: 3,
                  border: "1px solid",
                  textTransform: "none",
                  borderColor: active ? "primary.main" : colors.border,
                  bgcolor: active ? colors.section : "background.paper",
                  color: "text.primary",
                  textAlign: "left",
                }}
              >
                <Typography variant="body2" sx={{ fontWeight: 600 }}>
                  {formatDay(day.date)}
                </Typography>
                {weather && assessment ? (
                  <>
                    <Typography sx={{ fontFamily: serif, fontSize: "1.4rem" }}>
                      {formatNumber(weather.temperature_mean_c)}°C
                    </Typography>
                    <Typography variant="caption">
                      {formatNumber(weather.wind_max_kmh)} km/h ·{" "}
                      {formatNumber(weather.wind_direction_deg)}°
                    </Typography>
                    <Typography variant="caption">
                      {formatNumber(weather.pressure_mean_hpa)} hPa
                    </Typography>
                    <Box
                      sx={{
                        height: 5,
                        borderRadius: 2,
                        bgcolor: colors.border,
                        overflow: "hidden",
                      }}
                    >
                      <Box
                        sx={{
                          width: `${assessment.score}%`,
                          height: "100%",
                          bgcolor: "primary.main",
                        }}
                      />
                    </Box>
                    <Typography variant="caption" color="primary.dark">
                      {formatScore(assessment.score)} / 100 ·{" "}
                      {suitabilityLabels[assessment.category]}
                    </Typography>
                  </>
                ) : (
                  <Typography variant="caption" color="text.secondary">
                    Nedovoljno podataka
                  </Typography>
                )}
              </Button>
            );
          })}
        </Box>
      </Box>
      <Typography variant="caption" color="text.secondary">
        Ocena je procena meteoroloških uslova, a ne verovatnoća ulova. Izvor
        vremenskih podataka: Open-Meteo.
      </Typography>
    </Stack>
  );
}
