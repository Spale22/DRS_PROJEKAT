import { Box, Button, Paper, Stack, Typography } from "@mui/material";
import { ArrowRight, Wind } from "lucide-react";
import { Link } from "react-router-dom";
import { catchConfig } from "./catchConfig";
import type { CatchPage, CatchRecord } from "./catchesApi";

export function DiarySummary({
  data,
  pending = false,
  failed = false,
}: {
  data?: CatchPage;
  pending?: boolean;
  failed?: boolean;
}) {
  const entries = data?.items ?? [];
  const isPartial = !!data && entries.length < data.total;
  const heaviest = entries.reduce<CatchRecord | null>((best, item) => {
    if (
      !best ||
      item.weight_kg > best.weight_kg ||
      (item.weight_kg === best.weight_kg && BigInt(item.id) < BigInt(best.id))
    )
      return item;
    return best;
  }, null);
  const stats = data
    ? [
        {
          label: "Ulova u dnevniku",
          value: data.total.toLocaleString("sr-Latn-RS"),
        },
        {
          label: isPartial ? "Najteži ulov na strani" : "Najteži ulov",
          value: heaviest
            ? `${heaviest.weight_kg.toLocaleString("sr-Latn-RS", { maximumFractionDigits: catchConfig.weight.digits })} kg`
            : "—",
        },
        {
          label: isPartial ? "Vrsta ribe na strani" : "Vrsta ribe",
          value: new Set(
            entries.map((item) => item.species_id),
          ).size.toLocaleString("sr-Latn-RS"),
        },
      ]
    : [];

  return (
    <Stack spacing={2} component="aside" aria-label="Sažetak dnevnika">
      <Paper
        variant="outlined"
        sx={{
          p: { xs: 2.5, sm: 3 },
          borderRadius: 5,
          bgcolor: "background.paper",
        }}
      >
        <Typography
          component="h2"
          sx={{
            "&&": {
              fontFamily: "var(--serif, Georgia, serif)",
              fontSize: "1.45rem",
              lineHeight: 1.3,
              m: 0,
              mb: 2,
            },
          }}
        >
          Sažetak dnevnika
        </Typography>
        {pending ? (
          <Typography role="status" variant="body2">
            Učitavanje sažetka…
          </Typography>
        ) : failed || !data ? (
          <Typography variant="body2" color="text.secondary">
            Sažetak trenutno nije dostupan.
          </Typography>
        ) : (
          <>
            <Stack component="dl" spacing={0} sx={{ m: 0 }}>
              {stats.map((stat, index) => (
                <Box
                  key={stat.label}
                  sx={{
                    display: "flex",
                    alignItems: "baseline",
                    justifyContent: "space-between",
                    gap: 1,
                    py: 1.5,
                    borderBottom: index === stats.length - 1 ? 0 : "1px solid",
                    borderColor: "divider",
                  }}
                >
                  <Typography
                    component="dt"
                    variant="body2"
                    color="text.secondary"
                  >
                    {stat.label}
                  </Typography>
                  <Typography
                    component="dd"
                    sx={{
                      m: 0,
                      color: "primary.dark",
                      fontFamily: "var(--serif, Georgia, serif)",
                      fontSize: { xs: "1.3rem", sm: "1.45rem" },
                      flexShrink: 0,
                    }}
                  >
                    {stat.value}
                  </Typography>
                </Box>
              ))}
            </Stack>
            {heaviest && (
              <Typography
                variant="body2"
                color="text.secondary"
                sx={{ mt: 2, overflowWrap: "anywhere" }}
              >
                {isPartial ? "Najveći ulov na ovoj strani" : "Najveći ulov"}:{" "}
                {heaviest.species_name} na lokaciji {heaviest.location_name}.
              </Typography>
            )}
          </>
        )}
      </Paper>
      <Button
        component={Link}
        to="/forecast"
        variant="contained"
        disableElevation
        sx={{
          display: "flex",
          justifyContent: "space-between",
          textAlign: "left",
          textTransform: "none",
          gap: 2,
          p: { xs: 2.5, sm: 3 },
          borderRadius: 5,
        }}
      >
        <Stack spacing={0.75} sx={{ minWidth: 0 }}>
          <Stack direction="row" spacing={0.75} sx={{ alignItems: "center" }}>
            <Wind size={16} aria-hidden="true" />
            <Typography variant="body2">Prognoza</Typography>
          </Stack>
          <Typography
            sx={{
              fontFamily: "var(--serif, Georgia, serif)",
              fontSize: "1.25rem",
            }}
          >
            Pogledaj uslove za ribolov
          </Typography>
        </Stack>
        <ArrowRight size={20} aria-hidden="true" style={{ flexShrink: 0 }} />
      </Button>
    </Stack>
  );
}
