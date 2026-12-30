import Button from "@mui/material/Button";
import Card from "@mui/material/Card";
import CardActionArea from "@mui/material/CardActionArea";
import CardActions from "@mui/material/CardActions";
import CardContent from "@mui/material/CardContent";
import Chip from "@mui/material/Chip";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import { LocationArtwork } from "./LocationArtwork";
import { tagOptions } from "./locationOptions";
import type { FishingLocation } from "./locationTypes";

export function LocationCard({
  location,
  favorite,
  selected,
  onSelect,
  onToggleFavorite,
  canInteract = true,
  favoriteSubmitting = false,
}: {
  location: FishingLocation;
  favorite: boolean;
  selected: boolean;
  onSelect: () => void;
  onToggleFavorite: () => void;
  canInteract?: boolean;
  favoriteSubmitting?: boolean;
}) {
  return (
    <Card
      className={`spot-card ${selected ? "selected" : ""}`}
      elevation={0}
      sx={{
        height: "100%",
        aspectRatio: { xs: "auto", sm: "1 / 1" },
        display: "flex",
        flexDirection: "column",
        minWidth: 0,
      }}
    >
      <CardActionArea
        onClick={onSelect}
        sx={{
          textAlign: "left",
          display: "flex",
          flexDirection: "column",
          alignItems: "stretch",
          flex: 1,
          minHeight: 0,
        }}
      >
        <LocationArtwork
          locationId={location.id}
          imageUrl={location.imagePreviewUrl}
          name={location.name}
          waterType={location.waterType}
          large={false}
        />

        <CardContent
          sx={{
            flex: 1,
            minHeight: 0,
            overflow: "hidden",
            width: "100%",
            boxSizing: "border-box",
            p: 1.5,
            "&:last-child": { pb: 1.5 },
          }}
        >
          <Stack
            sx={{
              alignItems: "center",
              flexDirection: "row",
              justifyContent: "space-between",
              gap: 0.5,
              mb: 0.75,
            }}
          >
            <Chip
              label={location.waterType}
              size="small"
              sx={{
                bgcolor:
                  "color-mix(in srgb, var(--mui-palette-primary-main) 10%, transparent)",
                color: "primary.dark",
                maxWidth: "45%",
              }}
            />

            <Stack
              sx={{
                alignItems: "center",
                flexDirection: "row",
                gap: 0.4,
                minWidth: 0,
              }}
            >
              <Typography aria-label={`${location.rating} od 5`}>★</Typography>
              <Typography sx={{ fontWeight: 700 }} variant="body2">
                {location.rating.toFixed(1)}
              </Typography>
              <Typography color="text.secondary" variant="caption">
                ({location.ratingCount})
              </Typography>
            </Stack>
          </Stack>

          <Typography
            className="card-title"
            component="h2"
            variant="h6"
            sx={{
              fontWeight: 700,
              whiteSpace: { xs: "normal", sm: "nowrap" },
              overflowWrap: "anywhere",
              overflow: "hidden",
              textOverflow: "ellipsis",
              lineHeight: 1.2,
              mb: 0.5,
              width: "100%",
            }}
          >
            {location.name}
          </Typography>

          <Typography
            color="text.secondary"
            variant="body2"
            sx={{
              display: "-webkit-box",
              WebkitBoxOrient: "vertical",
              WebkitLineClamp: 2,
              overflow: "hidden",
              overflowWrap: "anywhere",
            }}
          >
            {location.targetSpecies.join(" · ")}
          </Typography>

          <Stack
            sx={{
              flexDirection: "row",
              flexWrap: "wrap",
              gap: 0.5,
              mt: 1,
              overflow: "hidden",
            }}
          >
            {location.tags.slice(0, 2).map((tag) => (
              <Chip
                key={tag}
                label={tagOptions.find((option) => option.code === tag)?.label}
                size="small"
                variant="outlined"
                sx={{ maxWidth: "100%" }}
              />
            ))}
          </Stack>
        </CardContent>
      </CardActionArea>

      <CardActions
        sx={{
          justifyContent: "space-between",
          flexShrink: 0,
          minHeight: 42,
          px: 1.25,
          py: 0.5,
          gap: 0.5,
          "& .MuiButton-root": { minHeight: { xs: 44, sm: 32 } },
        }}
      >
        <Button onClick={onSelect} size="small" sx={{ fontSize: "0.75rem" }}>
          Detalji
        </Button>

        <Button
          aria-pressed={favorite}
          disabled={!canInteract || favoriteSubmitting}
          onClick={onToggleFavorite}
          size="small"
          sx={{
            minWidth: 0,
            whiteSpace: "nowrap",
            fontSize: "0.75rem",
          }}
        >
          {favorite ? "♥ Sačuvano" : "♡ Sačuvaj"}
        </Button>
      </CardActions>
    </Card>
  );
}
