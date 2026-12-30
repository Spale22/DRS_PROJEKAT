import { useState } from "react";
import { useForm } from "react-hook-form";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Pencil } from "lucide-react";
import {
  Alert,
  Box,
  Button,
  Container,
  Grid,
  Link,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { Link as RouterLink } from "react-router-dom";
import { locationPath } from "../../app/pageRoutes";
import { SiteFooter, SiteHeader } from "../../shared/layout/SiteChrome";
import { ApiError } from "../../shared/api/client";
import { authorKeys } from "../../shared/queryKeys";
import { fetchAuthorProfile } from "../authors/authorProfilesApi";
import { PublishedLocations } from "../authors/PublishedLocations";
import LocationsAppContent from "../locations/LocationsAppContent";
import { ratingFormat } from "../authors/authorRating";
import { catchConfig } from "../catches/catchConfig";
import { useMine } from "../catches/catchQueries";
import { useLocations } from "../locations/useLocationsApi";
import { useAuth } from "./authContext";
import {
  parseProfile,
  profileResolver,
  profileSchema,
  type PrivateProfile,
  type ProfileValues,
} from "./profileSchema";
import { PasswordChangeForm } from "./PasswordChangeForm";
import { ProfileImageForm } from "./ProfileImageForm";
import { AuthorRequestsPanel } from "./AuthorRequestsPanel";

const labels: Record<keyof ProfileValues, string> = {
  first_name: "Ime",
  last_name: "Prezime",
  email: "Imejl adresa",
  birth_date: "Datum rođenja",
  gender: "Pol",
  country: "Država",
  street: "Ulica",
  street_number: "Kućni broj",
};
const editable = (profile: PrivateProfile) =>
  Object.fromEntries(
    Object.keys(profileSchema.shape).map((name) => [
      name,
      profile[name as keyof ProfileValues],
    ]),
  ) as ProfileValues;
const labelSx = {
  color: "text.secondary",
  fontSize: ".62rem",
  fontWeight: 600,
  letterSpacing: ".16em",
  textTransform: "uppercase",
} as const;
const valueSx = {
  fontFamily: "var(--serif, Georgia, serif)",
  fontSize: "1.5rem",
  lineHeight: 1.15,
  m: 0,
  mt: 0.75,
} as const;
const hintSx = {
  color: "text.secondary",
  fontSize: ".72rem",
  m: 0,
  mt: 0.5,
} as const;

function AuthorStatistics({ id }: { id: string }) {
  const { client, sessionKey } = useAuth();
  const author = useQuery({
    queryKey: authorKeys.summary(id, sessionKey),
    queryFn: ({ signal }) => fetchAuthorProfile(client, id, 1, signal),
    retry: false,
  });
  if (author.isPending)
    return <Typography role="status">Učitavanje statistike autora…</Typography>;
  if (author.isError)
    return (
      <Alert
        severity="error"
        action={
          <Button onClick={() => void author.refetch()}>Pokušaj ponovo</Button>
        }
      >
        Statistika autora trenutno nije dostupna.
      </Alert>
    );
  const record = author.data.largest_catch;
  return (
    <Box
      component="dl"
      sx={{
        display: "grid",
        gridTemplateColumns: {
          xs: "repeat(2, minmax(0, 1fr))",
          md: "repeat(3, minmax(0, 1fr))",
        },
        gap: 2.5,
        m: 0,
      }}
    >
      <Box>
        <Typography component="dt" sx={labelSx}>
          Broj lokacija
        </Typography>
        <Typography component="dd" sx={valueSx}>
          {author.data.locations.total}
        </Typography>
        <Typography component="dd" sx={hintSx}>
          objavljenih mesta
        </Typography>
      </Box>
      <Box>
        <Typography component="dt" sx={labelSx}>
          Prosečna ocena
        </Typography>
        <Typography component="dd" sx={valueSx}>
          {author.data.average_rating === null
            ? "—"
            : `${ratingFormat.format(author.data.average_rating)} / 5`}
        </Typography>
        {author.data.average_rating === null && (
          <Typography component="dd" sx={hintSx}>
            Još nema ocena.
          </Typography>
        )}
      </Box>
      <Box>
        <Typography component="dt" sx={labelSx}>
          Najveći ulov
        </Typography>
        {record ? (
          <>
            <Typography component="dd" sx={valueSx}>
              {record.weight_kg.toLocaleString("sr-Latn-RS", {
                maximumFractionDigits: catchConfig.weight.digits,
              })}{" "}
              kg
            </Typography>
            <Typography component="dd" sx={hintSx}>
              {record.species_name} ·{" "}
              <Link
                component={RouterLink}
                to={locationPath(record.location_id)}
                color="primary.dark"
              >
                {record.location_name}
              </Link>
              {" · "}
              <time dateTime={record.caught_on}>
                {record.caught_on.split("-").reverse().join(".")}.
              </time>
            </Typography>
          </>
        ) : (
          <>
            <Typography component="dd" sx={valueSx}>
              —
            </Typography>
            <Typography component="dd" sx={hintSx}>
              Još nema zabeleženih ulova.
            </Typography>
          </>
        )}
      </Box>
    </Box>
  );
}

function OwnLocations({ id }: { id: string }) {
  const { client, sessionKey } = useAuth();
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const author = useQuery({
    // The first page shares its request with the statistics above.
    queryKey:
      page === 1
        ? authorKeys.summary(id, sessionKey)
        : authorKeys.profile(id, page),
    queryFn: ({ signal }) => fetchAuthorProfile(client, id, page, signal),
    retry: false,
  });
  return (
    <>
      {author.isPending ? (
        <Typography role="status">Učitavanje lokacija…</Typography>
      ) : author.isError ? (
        <Alert
          severity="error"
          action={
            <Button
              aria-label="Ponovo učitaj lokacije"
              onClick={() => void author.refetch()}
            >
              Ponovo učitaj
            </Button>
          }
        >
          Vaše lokacije trenutno nisu dostupne.
        </Alert>
      ) : (
        <PublishedLocations
          locations={author.data.locations}
          emptyText="Još nemate objavljenih lokacija."
          onPage={setPage}
          onOpenDetails={setSelectedId}
        />
      )}
      <LocationsAppContent
        active={false}
        page="browse"
        externalSelectedId={selectedId}
        onCloseExternalDetails={() => setSelectedId(null)}
      />
    </>
  );
}

function ProfileCounts() {
  const { client } = useAuth();
  const favorites = useLocations(client, "", "", 1, true, "favorites");
  const catches = useMine(1);
  return (
    <>
      {[
        { label: "Omiljenih lokacija", query: favorites },
        { label: "Ulovi u dnevniku", query: catches },
      ].map(({ label, query }) => (
        <Box key={label}>
          <Typography component="dt" sx={labelSx}>
            {label}
          </Typography>
          <Typography component="dd" sx={valueSx}>
            {query.isPending ? (
              "Učitavanje…"
            ) : query.isError ? (
              <Button
                size="small"
                onClick={() => void query.refetch()}
                aria-label={`Ponovo učitaj: ${label}`}
              >
                Nije dostupno · Pokušaj ponovo
              </Button>
            ) : (
              query.data.total
            )}
          </Typography>
        </Box>
      ))}
    </>
  );
}

function ProfileForm({
  initial,
  saved,
  editing,
  startEditing,
  stopEditing,
  imageBusy,
  imageSelected,
  onSavingChange,
}: {
  initial: PrivateProfile;
  saved: (profile: PrivateProfile) => void;
  editing: boolean;
  startEditing: () => void;
  stopEditing: () => void;
  imageBusy: boolean;
  imageSelected: boolean;
  onSavingChange: (saving: boolean) => void;
}) {
  const { client, busy } = useAuth();
  const [success, setSuccess] = useState(false);
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isSubmitting, dirtyFields },
  } = useForm<ProfileValues>({
    defaultValues: editable(initial),
    resolver: profileResolver,
  });
  async function submit(values: ProfileValues) {
    setSuccess(false);
    const changes = Object.fromEntries(
      Object.keys(dirtyFields).map((name) => [
        name,
        values[name as keyof ProfileValues],
      ]),
    );
    if (!Object.keys(changes).length || imageBusy || imageSelected) return;
    onSavingChange(true);
    try {
      const profile = parseProfile(await client.updateProfile(changes));
      reset(editable(profile));
      saved(profile);
      setSuccess(true);
      stopEditing();
    } catch (error) {
      const failure =
        error instanceof ApiError
          ? error
          : new ApiError(
              "Profil nije potvrđeno sačuvan. Proverite podatke pre ponovnog pokušaja.",
            );
      for (const [name, message] of Object.entries(failure.fields)) {
        if (name in labels) setError(name as keyof ProfileValues, { message });
      }
      if (failure.status === 409 && failure.message.includes("imejl"))
        setError("email", { message: failure.message });
      setError("root.server", { message: failure.message });
    } finally {
      onSavingChange(false);
    }
  }
  return (
    <Box
      component="form"
      noValidate
      aria-label="Izmena profila"
      aria-busy={isSubmitting}
      onSubmit={handleSubmit(submit)}
    >
      <Stack spacing={3}>
        <Stack
          direction="row"
          sx={{ alignItems: "center", justifyContent: "space-between", gap: 2 }}
        >
          <Typography component="h2" variant="h5" className="card-title">
            Podaci profila
          </Typography>
          {!editing && (
            <Button
              variant="outlined"
              disabled={busy}
              startIcon={<Pencil size={14} />}
              onClick={() => {
                reset(editable(initial));
                setSuccess(false);
                startEditing();
              }}
              sx={{ borderRadius: 99, textTransform: "none" }}
            >
              Izmeni
            </Button>
          )}
        </Stack>
        {success && <Alert severity="success">Profil je sačuvan.</Alert>}
        {errors.root?.server?.message && (
          <Alert severity="error">{errors.root.server.message}</Alert>
        )}
        {editing ? (
          <Grid container spacing={2.5}>
            {(Object.keys(labels) as (keyof ProfileValues)[]).map((name) => {
              const { ref, ...binding } = register(name);
              return (
                <Grid key={name} size={{ xs: 12, sm: 6 }}>
                  <TextField
                    {...binding}
                    inputRef={ref}
                    id={`profile-${name}`}
                    label={labels[name]}
                    fullWidth
                    required
                    disabled={isSubmitting || busy}
                    type={
                      name === "birth_date"
                        ? "date"
                        : name === "email"
                          ? "email"
                          : "text"
                    }
                    slotProps={
                      name === "birth_date"
                        ? { inputLabel: { shrink: true } }
                        : undefined
                    }
                    error={Boolean(errors[name])}
                    helperText={errors[name]?.message}
                  />
                </Grid>
              );
            })}
          </Grid>
        ) : (
          <Box
            component="dl"
            sx={{
              display: "grid",
              gridTemplateColumns: {
                xs: "1fr",
                sm: "repeat(2, minmax(0, 1fr))",
              },
              gap: 2.5,
              m: 0,
            }}
          >
            {(Object.keys(labels) as (keyof ProfileValues)[]).map((name) => (
              <Box key={name}>
                <Typography
                  component="dt"
                  color="text.secondary"
                  sx={{
                    fontSize: ".68rem",
                    letterSpacing: ".12em",
                    textTransform: "uppercase",
                  }}
                >
                  {labels[name]}
                </Typography>
                <Typography
                  component="dd"
                  sx={{ m: 0, mt: 0.5, overflowWrap: "anywhere" }}
                >
                  {name === "birth_date"
                    ? `${initial.birth_date.split("-").reverse().join(".")}.`
                    : initial[name]}
                </Typography>
              </Box>
            ))}
          </Box>
        )}
        {editing && imageSelected && (
          <Typography variant="body2">
            Sačuvajte sliku ili odustanite od njenog izbora pre čuvanja profila.
          </Typography>
        )}
        {editing && (
          <Stack direction="row" spacing={2} sx={{ flexWrap: "wrap" }}>
            <Button
              type="submit"
              variant="contained"
              disabled={
                isSubmitting ||
                busy ||
                imageBusy ||
                imageSelected ||
                !Object.keys(dirtyFields).length
              }
            >
              {isSubmitting ? "Čuvanje…" : "Sačuvaj profil"}
            </Button>
            <Button
              type="button"
              variant="outlined"
              disabled={isSubmitting || busy || imageBusy}
              onClick={() => {
                reset(editable(initial));
                setSuccess(false);
                stopEditing();
              }}
            >
              Otkaži
            </Button>
          </Stack>
        )}
      </Stack>
    </Box>
  );
}

export function ProfilePage() {
  const auth = useAuth();
  const cache = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [editSession, setEditSession] = useState(0);
  const [imageBusy, setImageBusy] = useState(false);
  const [imageSelected, setImageSelected] = useState(false);
  const [profileSaving, setProfileSaving] = useState(false);
  const key = ["me", auth.user?.id, auth.sessionKey];
  const profile = useQuery({
    queryKey: key,
    retry: false,
    refetchOnWindowFocus: false,
    queryFn: async ({ signal }) =>
      parseProfile(await auth.client.request("/api/v1/me", { signal })),
  });
  return (
    <div className="angler-page">
      <SiteHeader />
      <Container
        component="main"
        id="main"
        maxWidth="lg"
        sx={{ py: { xs: 4, md: 6 } }}
      >
        <Stack spacing={3}>
          {profile.isPending ? (
            <Typography role="status">Učitavanje profila…</Typography>
          ) : profile.isError ? (
            <Alert
              severity="error"
              action={
                <Button onClick={() => void profile.refetch()}>
                  Pokušaj ponovo
                </Button>
              }
            >
              Profil trenutno nije dostupan.
            </Alert>
          ) : (
            <>
              <Paper
                component="section"
                aria-label="Pregled profila"
                variant="outlined"
                sx={{
                  p: { xs: 3, md: 4 },
                  borderRadius: "26px",
                  bgcolor: "background.paper",
                  overflowWrap: "anywhere",
                  "& .MuiButton-root": {
                    textTransform: "none",
                    borderRadius: 99,
                  },
                }}
              >
                <ProfileImageForm
                  key={`${auth.user?.id}:${auth.sessionKey}:${editSession}`}
                  showControls={editing}
                  locked={profileSaving}
                  onBusyChange={setImageBusy}
                  onFileChange={setImageSelected}
                  identity={
                    <Box sx={{ flex: "1 1 130px", minWidth: 0 }}>
                      <Typography
                        component="h1"
                        sx={{
                          "&&": {
                            fontSize: "clamp(1.8rem, 3.4vw, 2.6rem)",
                            lineHeight: 1,
                            letterSpacing: "-.02em",
                            m: 0,
                          },
                        }}
                      >
                        {profile.data.first_name} {profile.data.last_name}
                      </Typography>
                      <Typography
                        component="span"
                        sx={{
                          display: "inline-block",
                          mt: 1,
                          px: 1.5,
                          py: 0.5,
                          borderRadius: 99,
                          bgcolor: "var(--app-section)",
                          color: "primary.main",
                          fontSize: ".75rem",
                        }}
                      >
                        {profile.data.role === "fisher"
                          ? "Ribolovac"
                          : profile.data.role === "author"
                            ? "Autor"
                            : "Administrator"}
                      </Typography>
                      <Typography
                        color="text.secondary"
                        variant="body2"
                        sx={{
                          display: "flex",
                          alignItems: "center",
                          gap: 0.75,
                          mt: 1.5,
                          fontSize: ".72rem",
                        }}
                      >
                        <CalendarDays size={12} aria-hidden="true" /> Na
                        platformi od{" "}
                        <time dateTime={profile.data.created_at}>
                          {new Date(profile.data.created_at).toLocaleDateString(
                            "sr-Latn-RS",
                          )}
                        </time>
                      </Typography>
                    </Box>
                  }
                />
                {(auth.user?.role === "fisher" ||
                  auth.user?.role === "author") && (
                  <Box
                    sx={{ mt: 3, pt: 3, borderTop: 1, borderColor: "divider" }}
                  >
                    {auth.user.role === "author" ? (
                      <AuthorStatistics id={auth.user.id} />
                    ) : (
                      <Box
                        component="dl"
                        sx={{
                          display: "grid",
                          gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
                          gap: 2.5,
                          m: 0,
                        }}
                      >
                        <ProfileCounts />
                      </Box>
                    )}
                  </Box>
                )}
              </Paper>
              <Paper
                component="section"
                variant="outlined"
                sx={{
                  p: { xs: 2.5, sm: 4 },
                  borderRadius: 4,
                  bgcolor: "background.paper",
                }}
              >
                <ProfileForm
                  initial={profile.data}
                  saved={(data) => cache.setQueryData(key, data)}
                  editing={editing}
                  startEditing={() => {
                    setEditSession((session) => session + 1);
                    setEditing(true);
                  }}
                  stopEditing={() => {
                    setImageSelected(false);
                    setEditing(false);
                  }}
                  imageBusy={imageBusy}
                  imageSelected={imageSelected}
                  onSavingChange={setProfileSaving}
                />
              </Paper>
              {auth.user?.role === "author" && (
                <OwnLocations id={auth.user.id} />
              )}
              <Grid
                container
                spacing={3}
                sx={{ justifyContent: "center", alignItems: "stretch" }}
              >
                <Grid size={{ xs: 12, md: 6 }}>
                  <Paper
                    variant="outlined"
                    sx={{
                      height: "100%",
                      boxSizing: "border-box",
                      p: { xs: 2.5, sm: 4 },
                      borderRadius: 4,
                      bgcolor: "background.paper",
                    }}
                  >
                    <PasswordChangeForm />
                  </Paper>
                </Grid>
                {auth.user?.role !== "admin" && (
                  <Grid size={{ xs: 12, md: 6 }}>
                    <Paper
                      variant="outlined"
                      sx={{
                        height: "100%",
                        boxSizing: "border-box",
                        p: { xs: 2.5, sm: 4 },
                        borderRadius: 4,
                        bgcolor: "background.paper",
                      }}
                    >
                      <AuthorRequestsPanel compact />
                      {auth.user?.role === "author" && (
                        <Box
                          component="section"
                          aria-label="Aktivnost"
                          sx={{
                            mt: 3,
                            pt: 3,
                            borderTop: 1,
                            borderColor: "divider",
                          }}
                        >
                          <Typography
                            component="h2"
                            variant="h5"
                            className="card-title"
                          >
                            Aktivnost
                          </Typography>
                          <Box
                            component="dl"
                            sx={{
                              display: "grid",
                              gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
                              gap: 2.5,
                              m: 0,
                              mt: 3,
                            }}
                          >
                            <ProfileCounts />
                          </Box>
                        </Box>
                      )}
                    </Paper>
                  </Grid>
                )}
              </Grid>
            </>
          )}
        </Stack>
      </Container>
      <SiteFooter />
    </div>
  );
}
