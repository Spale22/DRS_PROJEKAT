import { useState } from "react";
import { Alert, Button, Paper, Stack, Typography } from "@mui/material";
import { ApiError } from "../../shared/api/client";
import { useAuth } from "../auth/authContext";
import { ForecastBoard, type ForecastLocation } from "./ForecastBoard";
import { isAvailableForecast } from "./forecastApi";
import { useForecast } from "./useForecast";

function ForecastRequest({
  location,
  onRetry,
}: {
  location: ForecastLocation;
  onRetry: () => void;
}) {
  const { query, expired, active } = useForecast(location.id);
  const retry = (
    <Button color="inherit" onClick={onRetry}>
      Proveri ponovo
    </Button>
  );
  if (
    query.error instanceof ApiError &&
    query.error.code === "forecast_deadline"
  ) {
    return (
      <Alert severity="info" action={retry}>
        Automatska provera je istekla. Prognoza još nije potvrđena.
      </Alert>
    );
  }
  if (query.isError) {
    const message =
      query.error instanceof ApiError && query.error.status === 404
        ? "Lokacija više nije dostupna."
        : "Prognoza trenutno ne može da se učita.";
    return (
      <Alert severity="warning" action={retry}>
        {message}
      </Alert>
    );
  }
  const data = query.data;
  if (!data || data.status === "pending") {
    return expired ? (
      <Alert severity="info" action={retry}>
        Automatska provera je istekla. Prognoza još nije potvrđena.
      </Alert>
    ) : (
      <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }}>
        <Typography role="status">
          {data?.status === "pending"
            ? "Prognoza je u pripremi…"
            : "Učitavanje prognoze…"}
        </Typography>
        {data?.status === "pending" && (
          <Typography variant="body2" color="text.secondary">
            Rezultati će se prikazati čim budu dostupni.
          </Typography>
        )}
      </Paper>
    );
  }
  if (!isAvailableForecast(data)) {
    return (
      <Alert severity="warning" action={retry}>
        Prognoza trenutno nije dostupna.
      </Alert>
    );
  }
  return (
    <Stack spacing={2}>
      {data.status === "stale" && (
        <Alert
          severity="warning"
          action={!active && !expired ? retry : undefined}
        >
          Prikazani su poslednji dostupni, zastareli podaci.
          {active && " Osvežavanje prognoze je u toku."}
        </Alert>
      )}
      {expired && data.status === "stale" && (
        <Alert severity="info" action={retry}>
          Automatska provera je istekla. Prikazani podaci nisu potvrđeni kao
          sveži.
        </Alert>
      )}
      {data.status === "fresh" && (
        <Stack
          direction="row"
          spacing={1}
          sx={{ alignItems: "center", justifyContent: "space-between" }}
        >
          <Typography role="status" variant="body2" color="primary.dark">
            Sveža prognoza
          </Typography>
          <Button onClick={onRetry} disabled={query.isFetching}>
            Osveži prognozu
          </Button>
        </Stack>
      )}
      <ForecastBoard data={data} location={location} />
    </Stack>
  );
}

export function ForecastPanel({ location }: { location: ForecastLocation }) {
  const { status, user, sessionKey } = useAuth();
  const [attempt, setAttempt] = useState(0);
  if (status !== "authenticated" || !user) return null;
  return (
    <Stack spacing={2}>
      <Typography
        component="h2"
        sx={{
          "&&": {
            fontFamily: "var(--serif, Georgia, serif)",
            fontSize: "1.6rem",
            m: 0,
            lineHeight: 1.25,
          },
        }}
      >
        {location.name}
      </Typography>
      <ForecastRequest
        key={`${sessionKey}:${location.id}:${attempt}`}
        location={location}
        onRetry={() => setAttempt((value) => value + 1)}
      />
    </Stack>
  );
}
