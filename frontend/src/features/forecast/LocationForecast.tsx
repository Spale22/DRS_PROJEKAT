import { useState } from "react";
import { Button, Paper, Stack, Typography } from "@mui/material";
import { Wind } from "lucide-react";
import { ForecastPanel } from "./ForecastPanel";
import type { ForecastLocation } from "./ForecastBoard";

export function LocationForecast({ location }: { location: ForecastLocation }) {
  const [open, setOpen] = useState(false);
  return (
    <Paper
      component="section"
      variant="outlined"
      sx={{ mt: 3, p: { xs: 2, sm: 3 }, borderRadius: 4 }}
    >
      <Stack spacing={2}>
        <Stack
          direction={{ xs: "column", sm: "row" }}
          spacing={1}
          sx={{ alignItems: { sm: "center" }, justifyContent: "space-between" }}
        >
          <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
            <Wind size={20} aria-hidden="true" />
            <Typography
              component="h2"
              sx={{
                "&&": {
                  fontFamily: "var(--serif, Georgia, serif)",
                  fontSize: "1.5rem",
                  m: 0,
                  lineHeight: 1.25,
                },
              }}
            >
              Prognoza za lokaciju
            </Typography>
          </Stack>
          <Button
            variant={open ? "outlined" : "contained"}
            aria-expanded={open}
            onClick={() => setOpen((value) => !value)}
          >
            {open ? "Sakrij prognozu" : "Prikaži prognozu"}
          </Button>
        </Stack>
        {open && <ForecastPanel location={location} />}
      </Stack>
    </Paper>
  );
}
