import { Box, Card, Stack, Typography } from "@mui/material";
import { CalendarDays, Fish, MapPin } from "lucide-react";
import type { ReactNode } from "react";
import { catchConfig } from "./catchConfig";
import { CatchImage } from "./CatchImage";
import type { CatchRecord } from "./catchesApi";

export function CatchCard({
  item,
  showLocation = false,
  imageVersion,
  actions,
  highlight = false,
}: {
  item: CatchRecord;
  showLocation?: boolean;
  imageVersion: number;
  actions?: ReactNode;
  highlight?: boolean;
}) {
  const [year, month, day] = item.caught_on.split("-");
  const weight = item.weight_kg.toLocaleString("sr-Latn-RS", {
    maximumFractionDigits: catchConfig.weight.digits,
  });
  const length = item.length_cm.toLocaleString("sr-Latn-RS", {
    maximumFractionDigits: catchConfig.length.digits,
  });
  const fisher =
    item.user_id === null
      ? "Anonimni ribolovac"
      : [item.fisher_first_name, item.fisher_last_name]
          .filter(Boolean)
          .join(" ");

  return (
    <Card
      component="article"
      variant="outlined"
      sx={{
        display: "flex",
        alignItems: "flex-start",
        gap: { xs: 1.5, sm: 2.5 },
        p: { xs: 1.5, sm: 2.5 },
        minWidth: 0,
        borderRadius: 5,
        bgcolor: "background.paper",
        borderColor: highlight ? "primary.main" : "divider",
        transition: "border-color 160ms ease, box-shadow 160ms ease",
        "&:hover": { borderColor: "primary.main", boxShadow: 1 },
      }}
    >
      <Box
        sx={{
          width: { xs: 88, sm: 128 },
          minHeight: { xs: 112, sm: 128 },
          height: { xs: 112, sm: 128 },
          flexShrink: 0,
          overflow: "hidden",
          borderRadius: 4,
          bgcolor: "action.hover",
          display: "grid",
          placeItems: "center",
        }}
      >
        {item.image_url ? (
          <CatchImage
            key={`${item.id}:${imageVersion}`}
            item={item}
            thumbnail
          />
        ) : (
          <Stack
            spacing={0.5}
            sx={{ alignItems: "center", color: "text.secondary", px: 0.5 }}
          >
            <Fish size={25} aria-hidden="true" />
            <Typography variant="caption" sx={{ textAlign: "center" }}>
              Bez slike
            </Typography>
          </Stack>
        )}
      </Box>

      <Stack
        spacing={1.2}
        sx={{ minWidth: 0, flex: 1, overflowWrap: "anywhere" }}
      >
        <Box
          sx={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "baseline",
            justifyContent: "space-between",
            gap: 1,
          }}
        >
          <Typography
            component="h3"
            variant="h6"
            sx={{
              "&&": {
                m: 0,
                fontFamily: "var(--serif, Georgia, serif)",
                fontSize: { xs: "1.2rem", sm: "1.5rem" },
                lineHeight: 1.2,
              },
            }}
          >
            {item.species_name}
          </Typography>
          <Typography
            sx={{
              color: "primary.dark",
              fontFamily: "var(--serif, Georgia, serif)",
              fontSize: { xs: "1rem", sm: "1.25rem" },
              fontWeight: 600,
            }}
          >
            {weight} kg · {length} cm
          </Typography>
        </Box>

        <Box
          sx={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            gap: 1.5,
            color: "text.secondary",
          }}
        >
          {showLocation && (
            <Stack
              direction="row"
              spacing={0.5}
              sx={{ alignItems: "center", minWidth: 0 }}
            >
              <MapPin size={15} aria-hidden="true" style={{ flexShrink: 0 }} />
              <Typography variant="body2">{item.location_name}</Typography>
            </Stack>
          )}
          <Stack direction="row" spacing={0.5} sx={{ alignItems: "center" }}>
            <CalendarDays
              size={15}
              aria-hidden="true"
              style={{ flexShrink: 0 }}
            />
            <Typography variant="body2">
              {day}.{month}.{year}.
            </Typography>
          </Stack>
        </Box>
        {fisher && (
          <Typography variant="body2" color="text.secondary">
            {fisher}
          </Typography>
        )}
        {actions}
      </Stack>
    </Card>
  );
}
