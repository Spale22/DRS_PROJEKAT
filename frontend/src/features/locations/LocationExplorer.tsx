import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Grid from "@mui/material/Grid";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import { useRef } from "react";
import { ArrowRight, Compass, Search, Waves } from "lucide-react";
import { LocationsMap } from "../../shared/map/LocationsMap";
import { LocationCard } from "./LocationCard";
import { formatCoordinates } from "./locationCoordinates";
import { waterTypes } from "./locationOptions";
import type { FishingLocation } from "./locationTypes";

export function LocationExplorer({
  filteredLocations,
  favorites,
  pendingFavoriteIds,
  onToggleFavorite,
  onOpenDetails,
  selectedId,
  onSelectMapLocation,
  search,
  setSearch,
  waterFilter,
  setWaterFilter,
  total,
  page,
  canGoBack,
  canGoForward,
  onChangePage,
  loading,
  updating,
  canInteract,
  popular = false,
  emptyMessage,
  emptyActionLabel,
  onEmptyAction,
}: {
  filteredLocations: FishingLocation[];
  favorites: string[];
  pendingFavoriteIds?: ReadonlySet<string>;
  onToggleFavorite: (id: string) => void;
  onOpenDetails: (location: FishingLocation) => void;
  selectedId?: string;
  onSelectMapLocation: (id: string) => void;
  search: string;
  setSearch: (value: string) => void;
  waterFilter: string;
  setWaterFilter: (value: string) => void;
  total: number;
  page: number;
  canGoBack: boolean;
  canGoForward: boolean;
  onChangePage: (page: number) => void;
  loading: boolean;
  updating: boolean;
  canInteract: boolean;
  popular?: boolean;
  emptyMessage: string;
  emptyActionLabel?: string;
  onEmptyAction: () => void;
}) {
  const cards = useRef(new Map<string, HTMLElement>());
  const activeLocation =
    filteredLocations.find((location) => location.id === selectedId) ??
    filteredLocations[0];

  function handleSelect(id: string) {
    onSelectMapLocation(id);

    cards.current.get(id)?.scrollIntoView?.({
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "auto"
        : "smooth",
      block: "center",
    });
  }

  function selectCard(location: FishingLocation) {
    onSelectMapLocation(location.id);
    onOpenDetails(location);
  }

  return (
    <>
      {!popular && (
        <div className="locations-tools">
          <label className="search-box">
            <Search size={18} />
            <input
              aria-label="Pretraži lokacije"
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Pretraži mesto, vodu ili vrstu ribe"
              value={search}
            />
          </label>
          <div
            className="filter-row"
            role="group"
            aria-label="Filtriraj lokacije"
          >
            {["Sve vode", ...waterTypes].map((type) => (
              <button
                className="filter-pill"
                aria-pressed={waterFilter === type}
                key={type}
                onClick={() => setWaterFilter(type)}
              >
                {type}
              </button>
            ))}
          </div>
        </div>
      )}

      <Stack
        sx={{
          alignItems: "baseline",
          flexDirection: "row",
          justifyContent: "space-between",
          mb: 2,
        }}
      >
        <Typography component="h2" sx={{ fontWeight: 750 }} variant="h5">
          {popular ? "Popularne lokacije" : "Lokacije za istraživanje"}
        </Typography>
        <Typography color="text.secondary" variant="body2">
          {total} lokacija
        </Typography>
      </Stack>

      {updating && (
        <Typography role="status" variant="body2">
          Pretraživanje lokacija…
        </Typography>
      )}

      {loading ? (
        <Alert severity="info" role="status">
          Učitavanje lokacija…
        </Alert>
      ) : filteredLocations.length === 0 ? (
        <Alert
          action={
            emptyActionLabel && (
              <Button color="inherit" onClick={onEmptyAction}>
                {emptyActionLabel}
              </Button>
            )
          }
          severity="info"
        >
          {emptyMessage}
        </Alert>
      ) : (
        <Grid container spacing={2.5}>
          <Grid size={{ xs: 12, md: 6 }}>
            <Grid container spacing={2}>
              {filteredLocations.map((location) => (
                <Grid
                  key={location.id}
                  size={{ xs: 12, sm: 6 }}
                  ref={(element) => {
                    if (element) cards.current.set(location.id, element);
                    else cards.current.delete(location.id);
                  }}
                >
                  <LocationCard
                    canInteract={canInteract}
                    favorite={favorites.includes(location.id)}
                    favoriteSubmitting={pendingFavoriteIds?.has(location.id)}
                    location={location}
                    onSelect={() => selectCard(location)}
                    onToggleFavorite={() => onToggleFavorite(location.id)}
                    selected={activeLocation?.id === location.id}
                  />
                </Grid>
              ))}
            </Grid>
          </Grid>

          <Grid size={{ xs: 12, md: 6 }} sx={{ display: "flex" }}>
            <Box
              className="map-panel"
              sx={{
                width: "100%",
                height: {
                  xs: "min(420px, calc(100dvh - 32px))",
                  md: "calc(100dvh - 32px)",
                },
                position: { xs: "relative", md: "sticky" },
                top: { md: 16 },
                alignSelf: "flex-start",
                overflow: "hidden",
                "& .real-map": {
                  height: "auto !important",
                  minHeight: "0 !important",
                  width: "100%",
                },
              }}
            >
              <div className="map-topline">
                <span>
                  <Compass size={15} /> MAPA RIBOLOVNIH MEST
                </span>
                <span>{filteredLocations.length} LOKACIJA</span>
              </div>
              <LocationsMap
                locations={filteredLocations}
                onSelect={handleSelect}
                selectedId={activeLocation?.id}
              />
              {activeLocation && (
                <div className="map-selected">
                  <Waves size={18} />
                  <div>
                    <small>IZABRANO MESTO</small>
                    <strong>{activeLocation.name}</strong>
                    <span>
                      {formatCoordinates(
                        activeLocation.latitude,
                        activeLocation.longitude,
                      )}
                    </span>
                  </div>
                  <button
                    aria-label="Detalji lokacije"
                    onClick={() => onOpenDetails(activeLocation)}
                  >
                    <ArrowRight size={19} />
                  </button>
                </div>
              )}
            </Box>
          </Grid>
        </Grid>
      )}
      {!loading && (total > 0 || canGoBack) && (
        <Stack
          sx={{
            alignItems: "center",
            flexDirection: "row",
            justifyContent: "center",
            gap: 2,
            mt: 3,
          }}
        >
          <Button disabled={!canGoBack} onClick={() => onChangePage(page - 1)}>
            Prethodna
          </Button>
          <Typography aria-live="polite" variant="body2">
            Stranica {page} · {total} lokacija
          </Typography>
          <Button
            disabled={!canGoForward}
            onClick={() => onChangePage(page + 1)}
          >
            Sledeća
          </Button>
        </Stack>
      )}
    </>
  );
}
