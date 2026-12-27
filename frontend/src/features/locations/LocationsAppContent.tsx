import { fishSpeciesQuery } from "../../shared/api/catalogs";
import { locationIdFromPath } from "../../app/pageRoutes";
import { useDeferredValue, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Alert from "@mui/material/Alert";
import Button from "@mui/material/Button";
import Dialog from "@mui/material/Dialog";
import DialogContent from "@mui/material/DialogContent";
import DialogTitle from "@mui/material/DialogTitle";
import Snackbar from "@mui/material/Snackbar";
import { createTheme, ThemeProvider } from "@mui/material/styles";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/authContext";
import { SiteFooter, SiteHeader } from "../../shared/layout/SiteChrome";
import { PageHeader } from "../../shared/layout/ContentHeading";
import { ApiError } from "../../shared/api/client";
import { theme } from "../../shared/theme/theme";
import { LocationDetailsDialog } from "./LocationDetailsDialog";
import { LocationCatches } from "../catches/LocationCatches";
import { LocationForecast } from "../forecast/LocationForecast";
import { LocationExplorer } from "./LocationExplorer";
import { LocationForm } from "./LocationForm";
import {
  fetchLocation,
  toFishingLocation,
  type LocationRecord,
  type Page,
} from "./locationsApi";
import {
  locationKeys,
  useCreateComment,
  useCreateLocation,
  useDeleteLocation,
  useLocationComments,
  useLocations,
  useRateLocation,
  useSetFavorite,
  useSetFollow,
  useUpdateLocation,
} from "./useLocationsApi";
import type {
  FishingLocation,
  LocationFormErrors,
  LocationFormValues,
} from "./locationTypes";
import { defaultLocationPageSize } from "./locationOptions";

const serif = "Georgia, 'Times New Roman', serif";
const locationsTheme = createTheme(theme, {
  shape: { borderRadius: 12 },
  typography: {
    fontFamily: "system-ui, sans-serif",
    h4: { fontFamily: serif },
    h5: { fontFamily: serif },
    h6: { fontFamily: serif },
    button: { textTransform: "none" },
  },
  components: {
    MuiPaper: {
      styleOverrides: {
        root: { backgroundColor: theme.palette.background.paper },
      },
    },
  },
});

type Props = {
  page: "browse" | "create";
  active: boolean;
  homeSelectedId?: string | null;
  onCloseHomeDetails?: () => void;
  externalSelectedId?: string | null;
  onCloseExternalDetails?: () => void;
};

function errorMessage(error: unknown) {
  return error instanceof ApiError
    ? error.message
    : "Radnja nije uspela. Pokušajte ponovo.";
}

function formErrors(error: unknown): LocationFormErrors | false {
  if (!(error instanceof ApiError)) return false;
  const names: Record<string, keyof LocationFormValues> = {
    name: "name",
    latitude: "latitude",
    longitude: "longitude",
    water_type: "waterType",
    target_species_ids: "targetSpeciesIds",
    recommended_season: "recommendedSeason",
    recommended_time_of_day: "recommendedTimeOfDay",
    duration_minutes: "durationMinutes",
    difficulty: "difficulty",
    recommended_fisher_count: "recommendedFisherCount",
    equipment_bait: "equipmentBait",
    technique_steps: "techniqueSteps",
    tag_codes: "tags",
    tags: "tags",
    image: "image",
  };
  const errors: LocationFormErrors = {};
  for (const [field, message] of Object.entries(error.fields)) {
    if (names[field]) errors[names[field]] = message;
  }
  return Object.keys(errors).length ? errors : false;
}

function formValues(location: FishingLocation): LocationFormValues {
  return {
    name: location.name,
    latitude: String(location.latitude),
    longitude: String(location.longitude),
    waterType: location.waterType,
    targetSpeciesIds: location.targetSpeciesIds ?? [],
    recommendedSeason: location.recommendedSeason,
    recommendedTimeOfDay: location.recommendedTimeOfDay,
    durationMinutes: String(location.durationMinutes),
    difficulty: location.difficulty,
    recommendedFisherCount: String(location.recommendedFisherCount),
    equipmentBait: location.equipmentBait,
    techniqueSteps: location.techniqueSteps,
    tags: location.tags,
    image: null,
  };
}

export default function LocationsAppContent({
  page,
  active,
  homeSelectedId = null,
  onCloseHomeDetails,
  externalSelectedId = null,
  onCloseExternalDetails,
}: Props) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const auth = useAuth();
  const { pathname } = useLocation();
  const routeDetailId = active ? locationIdFromPath(pathname) : undefined;
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [editingLocation, setEditingLocation] =
    useState<FishingLocation | null>(null);
  const [mapSelectedId, setMapSelectedId] = useState<string | undefined>();
  const [commentPagination, setCommentPagination] = useState<{
    locationId: string | null;
    page: number;
  }>({ locationId: null, page: 1 });
  const [notice, setNotice] = useState("");
  const [pageNumber, setPageNumber] = useState(1);
  const [search, setSearch] = useState("");
  const [waterFilter, setWaterFilter] = useState("Sve vode");
  const [list, setList] = useState<
    "all" | "favorites" | "following" | "popular"
  >("all");
  const canInteract =
    auth.user?.role === "fisher" || auth.user?.role === "author";
  const enabled = active && auth.status === "authenticated";
  const speciesQuery = useQuery({
    ...fishSpeciesQuery(auth.client, auth.sessionKey),
    enabled:
      (enabled && page === "create") ||
      (auth.status === "authenticated" && editingLocation !== null),
  });
  const deferredSearch = useDeferredValue(search);
  const locationsQuery = useLocations(
    auth.client,
    deferredSearch,
    waterFilter === "Sve vode" ? "" : waterFilter,
    pageNumber,
    enabled && page === "browse" && !routeDetailId,
    list,
    true,
  );
  const homeLocationsQuery = useLocations(
    auth.client,
    "",
    "",
    1,
    !active && homeSelectedId !== null && auth.status === "authenticated",
  );
  const detailId = active
    ? (routeDetailId ?? selectedId)
    : (externalSelectedId ?? homeSelectedId);
  const detailFetchId = routeDetailId ?? externalSelectedId;
  const detail = useQuery({
    queryKey: [...locationKeys.all, "detail", detailFetchId],
    queryFn: ({ signal }) => fetchLocation(auth.client, detailFetchId!, signal),
    enabled: auth.status === "authenticated" && !!detailFetchId,
    retry: false,
  });
  const detailReady =
    detail.isSuccess && (detail.isFetchedAfterMount || !detail.isFetching);
  const commentPage =
    commentPagination.locationId === detailId ? commentPagination.page : 1;
  const commentsQuery = useLocationComments(
    auth.client,
    detailId,
    commentPage,
    ((enabled && page === "browse") ||
      (!active && detailId !== null && auth.status === "authenticated")) &&
      (!detailFetchId || detailReady),
  );
  const createMutation = useCreateLocation(auth.client);
  const updateMutation = useUpdateLocation(auth.client);
  const favoriteMutation = useSetFavorite(auth.client);
  const followMutation = useSetFollow(auth.client);
  const ratingMutation = useRateLocation(auth.client);
  const commentMutation = useCreateComment(auth.client);
  const deleteMutation = useDeleteLocation(auth.client);

  const locations = useMemo(
    () => (locationsQuery.data?.items ?? []).map(toFishingLocation),
    [locationsQuery.data?.items],
  );
  const homeLocations = useMemo(
    () => (homeLocationsQuery.data?.items ?? []).map(toFishingLocation),
    [homeLocationsQuery.data?.items],
  );
  const detailLocations = active ? locations : homeLocations;
  const selectedLocation: FishingLocation | null = detailFetchId
    ? detailReady
      ? toFishingLocation(detail.data)
      : null
    : (detailLocations.find((location) => location.id === detailId) ?? null);
  const favoriteIds = detailLocations
    .filter((location) => location.isFavorite)
    .map((location) => location.id);

  function setCommentPage(page: number) {
    setCommentPagination({ locationId: detailId, page });
  }

  function closeDetails() {
    setCommentPage(1);
    if (active) setSelectedId(null);
    else if (externalSelectedId) onCloseExternalDetails?.();
    else onCloseHomeDetails?.();
    if (routeDetailId) navigate("/locations", { replace: true });
  }

  function restoreValidPage() {
    const result = queryClient.getQueryData<Page<LocationRecord>>(
      locationKeys.list(
        deferredSearch,
        waterFilter === "Sve vode" ? "" : waterFilter,
        pageNumber,
        list,
      ),
    );
    if (!result) return;
    const lastPage = Math.max(1, Math.ceil(result.total / result.page_size));
    if (pageNumber > lastPage) setPageNumber(lastPage);
  }

  async function addLocation(values: LocationFormValues) {
    if (!values.image) return false;
    try {
      await createMutation.mutateAsync({
        ...values,
        image: values.image,
      });
      setSearch("");
      setWaterFilter("Sve vode");
      setList("all");
      setPageNumber(1);
      setNotice("Lokacija je uspešno objavljena.");
      navigate("/locations");
      return true;
    } catch (error) {
      setNotice(errorMessage(error));
      return formErrors(error);
    }
  }

  async function toggleFavorite(locationId: string) {
    const location =
      selectedLocation?.id === locationId
        ? selectedLocation
        : detailLocations.find((item) => item.id === locationId);
    if (!location) return;
    try {
      await favoriteMutation.mutateAsync({
        locationId,
        favorite: !location.isFavorite,
      });
      restoreValidPage();
    } catch (error) {
      setNotice(errorMessage(error));
    }
  }

  async function toggleFollow(locationId: string) {
    const location =
      selectedLocation?.id === locationId
        ? selectedLocation
        : detailLocations.find((item) => item.id === locationId);
    if (!location) return;
    try {
      await followMutation.mutateAsync({
        locationId,
        following: !location.isFollowing,
      });
      restoreValidPage();
    } catch (error) {
      setNotice(errorMessage(error));
    }
  }

  async function saveLocationChanges(values: LocationFormValues) {
    if (!editingLocation) return false;
    try {
      await updateMutation.mutateAsync({
        locationId: editingLocation.id,
        values,
        initialValues: formValues(editingLocation),
      });
      setEditingLocation(null);
      setNotice("Izmene lokacije su sačuvane.");
      return true;
    } catch (error) {
      setNotice(errorMessage(error));
      return formErrors(error);
    }
  }

  async function updateRating(locationId: string, value: number | null) {
    if (value === null) return;
    try {
      await ratingMutation.mutateAsync({ locationId, score: value });
      setNotice("Ocena je sačuvana.");
    } catch (error) {
      setNotice(errorMessage(error));
    }
  }

  async function addComment(title: string, body: string, image: File | null) {
    if (!detailId) return false;
    try {
      const result = await commentMutation.mutateAsync({
        locationId: detailId,
        title,
        body,
        image,
      });
      setCommentPage(1);
      setNotice(
        !result.emailExpected || result.emailQueued
          ? "Komentar je objavljen."
          : "Komentar je objavljen, ali obaveštenje autoru nije zakazano.",
      );
      return true;
    } catch (error) {
      setNotice(errorMessage(error));
      return false;
    }
  }

  async function deleteSelectedLocation() {
    if (!detailId) return;
    try {
      await deleteMutation.mutateAsync({
        locationId: detailId,
        authorId: selectedLocation?.authorId ?? null,
      });
      restoreValidPage();
      closeDetails();
      setNotice("Lokacija je obrisana.");
    } catch (error) {
      setNotice(errorMessage(error));
    }
  }

  const currentPage = locationsQuery.data?.page ?? pageNumber;
  const total = locationsQuery.data?.total ?? 0;
  const pageSize = locationsQuery.data?.page_size ?? defaultLocationPageSize;
  const hasLocationFilters = Boolean(
    search.trim() || waterFilter !== "Sve vode",
  );
  const emptyMessage =
    list === "favorites"
      ? hasLocationFilters
        ? "Nema omiljenih lokacija koje odgovaraju filterima."
        : "Još nema lokacija u omiljenim."
      : list === "following"
        ? hasLocationFilters
          ? "Nema praćenih lokacija koje odgovaraju filterima."
          : "Još ne pratiš nijednu lokaciju."
        : list === "popular"
          ? "Trenutno nema popularnih lokacija."
          : hasLocationFilters
            ? "Nema lokacija koje odgovaraju pretrazi. Pokušaj sa drugim pojmom ili ukloni filter."
            : "Još nema objavljenih lokacija.";
  const emptyActionLabel =
    list !== "all"
      ? "Prikaži sve lokacije"
      : hasLocationFilters
        ? "Ukloni filtere"
        : undefined;

  return (
    <ThemeProvider theme={locationsTheme}>
      <div className="angler-page" hidden={!active}>
        <SiteHeader />

        <main className="locations-main" id={active ? "main" : undefined}>
          {routeDetailId ? (
            <>
              <h1>Detalji lokacije</h1>
              {detail.isError ? (
                <Alert
                  severity="error"
                  action={
                    <Button onClick={() => void detail.refetch()}>
                      Pokušaj ponovo
                    </Button>
                  }
                >
                  {errorMessage(detail.error)}
                </Alert>
              ) : (
                !detailReady && <p role="status">Učitavanje lokacije…</p>
              )}
            </>
          ) : page === "browse" && editingLocation ? (
            <>
              {speciesQuery.isError && (
                <Alert
                  action={
                    <Button onClick={() => void speciesQuery.refetch()}>
                      Pokušaj ponovo
                    </Button>
                  }
                  severity="error"
                >
                  {errorMessage(speciesQuery.error)}
                </Alert>
              )}
              <LocationForm
                key={editingLocation.id}
                existingImageUrl={editingLocation.imagePreviewUrl}
                initialValues={formValues(editingLocation)}
                onCancel={() => setEditingLocation(null)}
                onSubmit={saveLocationChanges}
                requireImage={false}
                speciesOptions={speciesQuery.data ?? []}
                submitting={updateMutation.isPending || speciesQuery.isPending}
              />
            </>
          ) : page === "browse" ? (
            <>
              <PageHeader
                eyebrow="Mesta vredna zabacivanja"
                title={
                  <>
                    Pronađi svoj <em>mir uz vodu.</em>
                  </>
                }
                description="Istraži proverena mesta, savete ribolovaca i uslove za sledeći izlazak."
                aside={
                  auth.user?.role === "author" && (
                    <Link className="join-button" to="/locations/new">
                      + Dodaj lokaciju
                    </Link>
                  )
                }
              />
              <div
                className="filter-row location-list-selector"
                role="group"
                aria-label="Izbor liste lokacija"
              >
                <button
                  className="filter-pill"
                  aria-pressed={list === "all"}
                  onClick={() => {
                    setList("all");
                    setPageNumber(1);
                  }}
                >
                  Sve lokacije
                </button>
                <button
                  className="filter-pill"
                  aria-pressed={list === "popular"}
                  onClick={() => {
                    setList("popular");
                    setPageNumber(1);
                  }}
                >
                  Popularne
                </button>
                {canInteract && (
                  <>
                    <button
                      className="filter-pill"
                      aria-pressed={list === "favorites"}
                      onClick={() => {
                        setList("favorites");
                        setPageNumber(1);
                      }}
                    >
                      Moje omiljene
                    </button>
                    <button
                      className="filter-pill"
                      aria-pressed={list === "following"}
                      onClick={() => {
                        setList("following");
                        setPageNumber(1);
                      }}
                    >
                      Moje praćene
                    </button>
                  </>
                )}
              </div>
              {locationsQuery.isError ? (
                <Alert
                  action={
                    <Button onClick={() => void locationsQuery.refetch()}>
                      Pokušaj ponovo
                    </Button>
                  }
                  severity="error"
                >
                  {errorMessage(locationsQuery.error)}
                </Alert>
              ) : (
                <LocationExplorer
                  canInteract={canInteract}
                  canGoBack={currentPage > 1}
                  canGoForward={currentPage * pageSize < total}
                  filteredLocations={locations}
                  favorites={favoriteIds}
                  loading={locationsQuery.isPending}
                  updating={locationsQuery.isPlaceholderData}
                  onChangePage={setPageNumber}
                  onOpenDetails={(location) => {
                    setSelectedId(location.id);
                    setCommentPage(1);
                  }}
                  onSelectMapLocation={setMapSelectedId}
                  onToggleFavorite={(id) => void toggleFavorite(id)}
                  page={currentPage}
                  popular={list === "popular"}
                  emptyMessage={emptyMessage}
                  emptyActionLabel={emptyActionLabel}
                  onEmptyAction={() => {
                    if (list !== "all") setList("all");
                    setSearch("");
                    setWaterFilter("Sve vode");
                    setPageNumber(1);
                  }}
                  search={search}
                  selectedId={mapSelectedId}
                  setSearch={(value) => {
                    setSearch(value);
                    setPageNumber(1);
                  }}
                  setWaterFilter={(value) => {
                    setWaterFilter(value);
                    setPageNumber(1);
                  }}
                  total={total}
                  waterFilter={waterFilter}
                />
              )}
            </>
          ) : (
            <>
              {speciesQuery.isError && (
                <Alert
                  action={
                    <>
                      <Button onClick={() => void speciesQuery.refetch()}>
                        Pokušaj ponovo
                      </Button>
                      <Button onClick={() => navigate("/locations")}>
                        Nazad na lokacije
                      </Button>
                    </>
                  }
                  severity="error"
                >
                  {errorMessage(speciesQuery.error)}
                </Alert>
              )}
              <LocationForm
                onSubmit={addLocation}
                speciesOptions={speciesQuery.data ?? []}
                submitting={createMutation.isPending || speciesQuery.isPending}
              />
            </>
          )}
        </main>
        <SiteFooter />
      </div>

      <Dialog
        open={Boolean(externalSelectedId && !detailReady)}
        onClose={closeDetails}
        fullWidth
        maxWidth="sm"
        aria-labelledby="external-location-heading"
      >
        <DialogTitle id="external-location-heading">
          Detalji lokacije
        </DialogTitle>
        <DialogContent>
          {detail.isError ? (
            <Alert
              severity="error"
              action={
                <Button onClick={() => void detail.refetch()}>
                  Pokušaj ponovo
                </Button>
              }
            >
              {errorMessage(detail.error)}
            </Alert>
          ) : (
            <p role="status">Učitavanje lokacije…</p>
          )}
          <Button onClick={closeDetails}>Zatvori</Button>
        </DialogContent>
      </Dialog>

      <Dialog
        open={Boolean(onCloseExternalDetails && editingLocation)}
        fullWidth
        maxWidth="md"
        onClose={() => {
          if (!updateMutation.isPending) setEditingLocation(null);
        }}
        aria-labelledby="external-location-edit-heading"
      >
        <DialogTitle id="external-location-edit-heading">
          Izmena lokacije
        </DialogTitle>
        <DialogContent>
          {speciesQuery.isError && (
            <Alert
              severity="error"
              action={
                <Button onClick={() => void speciesQuery.refetch()}>
                  Pokušaj ponovo
                </Button>
              }
            >
              {errorMessage(speciesQuery.error)}
            </Alert>
          )}
          {editingLocation && (
            <LocationForm
              key={editingLocation.id}
              existingImageUrl={editingLocation.imagePreviewUrl}
              initialValues={formValues(editingLocation)}
              onCancel={() => setEditingLocation(null)}
              onSubmit={saveLocationChanges}
              requireImage={false}
              speciesOptions={speciesQuery.data ?? []}
              submitting={updateMutation.isPending || speciesQuery.isPending}
            />
          )}
        </DialogContent>
      </Dialog>

      <LocationDetailsDialog
        key={selectedLocation?.id ?? "no-location"}
        closeLabel={externalSelectedId ? "Nazad na profil autora" : undefined}
        addComment={addComment}
        forecastContent={
          selectedLocation ? (
            <LocationForecast
              key={`${selectedLocation.id}:${selectedLocation.latitude}:${selectedLocation.longitude}`}
              location={{
                id: selectedLocation.id,
                name: selectedLocation.name,
                season: selectedLocation.recommendedSeason,
                timeOfDay: selectedLocation.recommendedTimeOfDay,
              }}
            />
          ) : null
        }
        catchesContent={
          selectedLocation ? (
            <LocationCatches
              key={selectedLocation.id}
              location={{
                id: selectedLocation.id,
                name: selectedLocation.name,
              }}
            />
          ) : null
        }
        canInteract={canInteract}
        followSubmitting={followMutation.isPending}
        commentError={
          commentsQuery.isError ? errorMessage(commentsQuery.error) : null
        }
        commentSubmitting={commentMutation.isPending}
        commentPage={commentPage}
        commentPageSize={
          commentsQuery.data?.page_size ?? defaultLocationPageSize
        }
        commentTotal={commentsQuery.data?.total ?? 0}
        comments={commentsQuery.data?.items ?? []}
        commentsLoading={commentsQuery.isPending}
        deleteSubmitting={deleteMutation.isPending}
        favorites={selectedLocation?.isFavorite ? [selectedLocation.id] : []}
        onDelete={() => void deleteSelectedLocation()}
        onEdit={() => {
          if (selectedLocation) {
            setEditingLocation(selectedLocation);
            closeDetails();
            if (!active && !onCloseExternalDetails) navigate("/locations");
          }
        }}
        ratingSubmitting={ratingMutation.isPending}
        selectedLocation={selectedLocation}
        setCommentPage={setCommentPage}
        setSelectedLocation={(location) => {
          if (location) setSelectedId(location.id);
          else closeDetails();
        }}
        toggleFavorite={(id) => void toggleFavorite(id)}
        toggleFollow={(id) => void toggleFollow(id)}
        updateRating={(id, value) => void updateRating(id, value)}
      />
      <Snackbar
        autoHideDuration={3500}
        message={notice}
        onClose={() => setNotice("")}
        open={Boolean(notice)}
      />
    </ThemeProvider>
  );
}
