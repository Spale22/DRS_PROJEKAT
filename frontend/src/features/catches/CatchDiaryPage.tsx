import { useDeferredValue, useId, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Container,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  List,
  ListItemButton,
  ListItemText,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { Link } from "react-router-dom";
import { SiteFooter, SiteHeader } from "../../shared/layout/SiteChrome";
import { useAuth } from "../auth/authContext";
import { useLocations } from "../locations/useLocationsApi";
import { catchConfig, mayWriteCatches } from "./catchConfig";
import { useMine } from "./catchQueries";
import { CatchEditor, type CatchLocation } from "./CatchEditor";
import { CatchList } from "./CatchList";
import { DiarySummary } from "./DiarySummary";
import { Plus } from "lucide-react";

function LocationPicker({
  onClose,
  onChoose,
}: {
  onClose: () => void;
  onChoose: (location: CatchLocation) => void;
}) {
  const titleId = useId();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState<number>(catchConfig.firstPage);
  const deferredSearch = useDeferredValue(search);
  const { client } = useAuth();
  const locations = useLocations(client, deferredSearch, "", page, true);
  return (
    <Dialog
      open
      fullWidth
      maxWidth="sm"
      aria-labelledby={titleId}
      onClose={onClose}
    >
      <DialogTitle id={titleId}>Izaberite lokaciju ulova</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          <TextField
            label="Pretraži lokacije"
            value={search}
            fullWidth
            onChange={(event) => {
              setSearch(event.target.value);
              setPage(catchConfig.firstPage);
            }}
          />
          {locations.isPending && (
            <Typography role="status">Učitavanje lokacija…</Typography>
          )}
          {locations.isError && (
            <Alert
              severity="error"
              action={
                <Button onClick={() => void locations.refetch()}>
                  Pokušaj ponovo
                </Button>
              }
            >
              Lokacije nisu dostupne.
            </Alert>
          )}
          {locations.isSuccess && locations.data.items.length === 0 && (
            <Typography>Nema lokacija za prikaz.</Typography>
          )}
          {locations.isSuccess && (
            <List aria-label="Dostupne lokacije" disablePadding>
              {locations.data.items.map((location) => (
                <ListItemButton
                  key={location.id}
                  disabled={search !== deferredSearch || locations.isFetching}
                  onClick={() =>
                    onChoose({ id: location.id, name: location.name })
                  }
                >
                  <ListItemText primary={location.name} />
                </ListItemButton>
              ))}
            </List>
          )}
          {(page > catchConfig.firstPage ||
            (locations.data &&
              page * locations.data.page_size < locations.data.total)) && (
            <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
              <Button
                disabled={page <= catchConfig.firstPage || locations.isFetching}
                onClick={() => setPage(page - 1)}
              >
                Prethodna
              </Button>
              <Typography variant="body2">Stranica {page}</Typography>
              <Button
                disabled={
                  !locations.data ||
                  locations.isFetching ||
                  page * locations.data.page_size >= locations.data.total
                }
                onClick={() => setPage(page + 1)}
              >
                Sledeća
              </Button>
            </Stack>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Odustani</Button>
      </DialogActions>
    </Dialog>
  );
}

export function CatchDiaryPage() {
  const { user, busy } = useAuth();
  const [page, setPage] = useState<number>(catchConfig.firstPage);
  const [choosing, setChoosing] = useState(false);
  const [location, setLocation] = useState<CatchLocation | null>(null);
  const [created, setCreated] = useState(false);
  const catches = useMine(page);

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
            direction={{ xs: "column", md: "row" }}
            spacing={2.5}
            sx={{
              alignItems: { xs: "stretch", md: "flex-end" },
              justifyContent: "space-between",
            }}
          >
            <Box>
              <Typography component="h1" variant="h4" sx={{ mb: 1 }}>
                Dnevnik ulova
              </Typography>
              <Typography color="text.secondary">
                Svi vaši zabeleženi ulovi.
              </Typography>
            </Box>
            <Stack
              direction={{ xs: "column", sm: "row" }}
              spacing={1.25}
              sx={{
                flexShrink: 0,
                alignItems: { xs: "stretch", sm: "center" },
              }}
            >
              <Button
                variant="contained"
                startIcon={<Plus size={18} aria-hidden="true" />}
                disableElevation
                sx={{
                  borderRadius: 99,
                  px: 2.5,
                  py: 1.1,
                  textTransform: "none",
                }}
                disabled={busy || !mayWriteCatches(user?.role)}
                onClick={() => {
                  setCreated(false);
                  setChoosing(true);
                }}
              >
                Dodaj ulov
              </Button>
              <Button
                component={Link}
                to="/locations"
                variant="outlined"
                sx={{
                  borderRadius: 99,
                  px: 2.5,
                  py: 1.1,
                  textTransform: "none",
                }}
              >
                Pregledaj lokacije
              </Button>
            </Stack>
          </Stack>
          {created && (
            <Alert severity="success" onClose={() => setCreated(false)}>
              Ulov je sačuvan.
            </Alert>
          )}
          <Box
            sx={{
              display: "grid",
              gridTemplateColumns: {
                xs: "minmax(0, 1fr)",
                md: "minmax(0, 1fr) minmax(260px, 330px)",
              },
              alignItems: "start",
              gap: { xs: 3, md: 4 },
            }}
          >
            <CatchList
              query={catches}
              page={page}
              setPage={setPage}
              showLocation
            />
            <DiarySummary
              data={catches.isSuccess ? catches.data : undefined}
              pending={catches.isPending}
              failed={catches.isError}
            />
          </Box>
        </Stack>
      </Container>
      <SiteFooter />
      {choosing && (
        <LocationPicker
          onClose={() => setChoosing(false)}
          onChoose={(selected) => {
            setChoosing(false);
            setLocation(selected);
          }}
        />
      )}
      {location && (
        <CatchEditor
          location={location}
          onClose={() => setLocation(null)}
          onSaved={() => {
            setLocation(null);
            setCreated(true);
            setPage(catchConfig.firstPage);
          }}
        />
      )}
    </div>
  );
}
