import { useDeferredValue, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Container,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { MapPin } from "lucide-react";
import { Link } from "react-router-dom";
import { SiteFooter, SiteHeader } from "../../shared/layout/SiteChrome";
import { colors } from "../../shared/theme/colors";
import { useAuth } from "../auth/authContext";
import { useLocations } from "../locations/useLocationsApi";
import type { LocationRecord } from "../locations/locationsApi";
import { ForecastPanel } from "./ForecastPanel";
import { forecastConfig } from "./forecastConfig";

export function ForecastPage() {
  const { client } = useAuth();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState<number>(forecastConfig.firstPage);
  const [selected, setSelected] = useState<LocationRecord | null>(null);
  const deferredSearch = useDeferredValue(search);
  const locations = useLocations(
    client,
    deferredSearch,
    "",
    page,
    true,
    "all",
    false,
    forecastConfig.locationPageSize,
  );
  const ready = search === deferredSearch && !locations.isFetching;

  return (
    <div className="angler-page">
      <SiteHeader />
      <Container
        component="main"
        id="main"
        maxWidth="lg"
        sx={{ py: { xs: 4, md: 7 }, minHeight: "65vh" }}
      >
        <Stack spacing={3}>
          <Stack
            direction={{ xs: "column", sm: "row" }}
            spacing={1.5}
            sx={{
              alignItems: { sm: "flex-end" },
              justifyContent: "space-between",
            }}
          >
            <Box>
              <Typography component="h1" variant="h4" sx={{ mb: 1 }}>
                Prognoza
              </Typography>
              <Typography color="text.secondary">
                Vremenski uslovi i povoljnost ribolova za izabranu lokaciju.
              </Typography>
            </Box>
            <Button component={Link} to="/locations" variant="outlined">
              Pregledaj lokacije
            </Button>
          </Stack>
          <Paper
            variant="outlined"
            sx={{
              borderRadius: 4,
              p: { xs: 2, md: 2.5 },
              bgcolor: "background.paper",
            }}
          >
            <Stack spacing={1.5}>
              <TextField
                label="Pretraži lokacije"
                fullWidth
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setPage(forecastConfig.firstPage);
                }}
              />
              {locations.isPending && (
                <Typography role="status">Učitavanje lokacija…</Typography>
              )}
              {locations.isError && (
                <Alert
                  severity="warning"
                  action={
                    <Button
                      color="inherit"
                      onClick={() => void locations.refetch()}
                    >
                      Pokušaj ponovo
                    </Button>
                  }
                >
                  Lokacije trenutno nisu dostupne.
                </Alert>
              )}
              {locations.isSuccess && locations.data.items.length === 0 && (
                <Typography>Nema lokacija za prikaz.</Typography>
              )}
              {locations.isSuccess && (
                <Box
                  role="group"
                  aria-label="Izbor lokacije za prognozu"
                  sx={{
                    display: "grid",
                    gridTemplateColumns: {
                      xs: "minmax(0, 1fr)",
                      sm: "repeat(2, minmax(0, 1fr))",
                      lg: "repeat(4, minmax(0, 1fr))",
                    },
                    gridAutoRows: "1fr",
                    gap: 1.25,
                  }}
                >
                  {locations.data.items.map((location) => (
                    <Button
                      key={location.id}
                      variant={
                        selected?.id === location.id ? "contained" : "outlined"
                      }
                      aria-pressed={selected?.id === location.id}
                      disabled={!ready}
                      onClick={() => setSelected(location)}
                      startIcon={<MapPin size={18} aria-hidden="true" />}
                      disableElevation
                      sx={{
                        justifyContent: "flex-start",
                        alignItems: "center",
                        minWidth: 0,
                        minHeight: 52,
                        border: "1px solid",
                        borderColor:
                          selected?.id === location.id
                            ? "primary.main"
                            : colors.borderStrong,
                        bgcolor:
                          selected?.id === location.id
                            ? "primary.main"
                            : colors.white,
                        borderRadius: 2.5,
                        px: 1.5,
                        py: 1,
                        textTransform: "none",
                        fontWeight: 400,
                        whiteSpace: "normal",
                        textAlign: "left",
                        lineHeight: 1.4,
                        "& .MuiButton-startIcon": {
                          flexShrink: 0,
                          ml: 0,
                          mr: 1,
                        },
                        "&:hover": {
                          bgcolor:
                            selected?.id === location.id
                              ? "primary.dark"
                              : colors.section,
                        },
                      }}
                    >
                      <Box
                        component="span"
                        sx={{ minWidth: 0, overflowWrap: "anywhere" }}
                      >
                        {location.name}
                      </Box>
                    </Button>
                  ))}
                </Box>
              )}
              {(page > forecastConfig.firstPage ||
                (locations.data &&
                  page * locations.data.page_size < locations.data.total)) && (
                <Stack
                  direction="row"
                  spacing={1}
                  sx={{ alignItems: "center", justifyContent: "space-between" }}
                >
                  <Button
                    disabled={page <= forecastConfig.firstPage || !ready}
                    onClick={() => setPage((value) => value - 1)}
                  >
                    Prethodna
                  </Button>
                  <Typography variant="body2">
                    Stranica {page}
                    {locations.data &&
                      ` od ${Math.max(forecastConfig.firstPage, Math.ceil(locations.data.total / locations.data.page_size))}`}
                  </Typography>
                  <Button
                    disabled={
                      !ready ||
                      !locations.data ||
                      page * locations.data.page_size >= locations.data.total
                    }
                    onClick={() => setPage((value) => value + 1)}
                  >
                    Sledeća
                  </Button>
                </Stack>
              )}
            </Stack>
          </Paper>
          {selected ? (
            <ForecastPanel
              key={`${selected.id}:${selected.latitude}:${selected.longitude}`}
              location={{
                id: selected.id,
                name: selected.name,
                season: selected.recommended_season,
                timeOfDay: selected.recommended_time_of_day,
              }}
            />
          ) : (
            <Paper variant="outlined" sx={{ p: 3, borderRadius: 4 }}>
              <Typography>
                Izaberite lokaciju da biste videli njenu prognozu.
              </Typography>
            </Paper>
          )}
        </Stack>
      </Container>
      <SiteFooter />
    </div>
  );
}
