import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { CalendarDays } from "lucide-react";
import {
  Alert,
  Avatar,
  Box,
  Button,
  Card,
  CardActionArea,
  CardContent,
  Container,
  Grid,
  Link,
  Paper,
  Stack,
  Typography,
} from "@mui/material";
import { Link as RouterLink, useSearchParams } from "react-router-dom";
import { locationPath } from "../../app/pageRoutes";
import { ApiError } from "../../shared/api/client";
import { authorKeys } from "../../shared/queryKeys";
import { SiteFooter, SiteHeader } from "../../shared/layout/SiteChrome";
import { useAuth } from "../auth/authContext";
import { catchConfig } from "../catches/catchConfig";
import { LocationArtwork } from "../locations/LocationArtwork";
import LocationsAppContent from "../locations/LocationsAppContent";
import { fetchAuthorProfile, type AuthorProfile } from "./authorProfilesApi";
import { ratingFormat } from "./authorRating";

function AuthorSummary({ author }: { author: AuthorProfile }) {
  const record = author.largest_catch;
  const name = `${author.first_name} ${author.last_name}`;
  const labelSx = {
    color: "text.secondary",
    fontFamily: "inherit",
    fontSize: "0.62rem",
    fontWeight: 600,
    letterSpacing: ".16em",
    textTransform: "uppercase",
  } as const;
  const valueSx = {
    fontFamily: "var(--serif, Georgia, serif)",
    fontVariantNumeric: "tabular-nums",
    fontSize: "1.5rem",
    lineHeight: 1.15,
    m: 0,
    mt: 0.75,
  } as const;
  const hintSx = {
    color: "text.secondary",
    fontFamily: "inherit",
    fontSize: "0.72rem",
    m: 0,
    mt: 0.5,
  } as const;
  return (
    <Paper
      component="section"
      variant="outlined"
      sx={{
        p: { xs: 3, md: 4 },
        borderRadius: "26px",
        bgcolor: "background.paper",
      }}
    >
      <Stack spacing={3.5}>
        <Stack
          direction="row"
          useFlexGap
          spacing={2.5}
          sx={{ alignItems: "center", flexWrap: "wrap" }}
        >
          <Avatar
            alt={name}
            src={author.image_url ?? undefined}
            sx={{
              width: 80,
              height: 80,
              bgcolor: "var(--app-section)",
              color: "primary.main",
              fontFamily: "inherit",
              fontSize: 28,
            }}
          >
            {author.first_name[0]}
            {author.last_name[0]}
          </Avatar>
          <Box sx={{ minWidth: 0 }}>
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
              {name}
            </Typography>
            <Typography
              color="text.secondary"
              variant="body2"
              sx={{
                display: "flex",
                alignItems: "center",
                gap: 0.75,
                mt: 1.5,
                fontFamily: "inherit",
                fontSize: ".72rem",
              }}
            >
              <CalendarDays size={12} aria-hidden="true" /> Na platformi od{" "}
              <time dateTime={author.created_at}>
                {new Date(author.created_at).toLocaleDateString("sr-Latn-RS")}
              </time>
            </Typography>
          </Box>
        </Stack>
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
            borderTop: 1,
            borderColor: "divider",
            pt: 3,
          }}
        >
          <Box>
            <Typography component="dt" sx={labelSx}>
              Broj lokacija
            </Typography>
            <Typography component="dd" sx={valueSx}>
              {author.locations.total}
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
              {author.average_rating === null
                ? "—"
                : `${ratingFormat.format(author.average_rating)} / 5`}
            </Typography>
            {author.average_rating === null && (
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
      </Stack>
    </Paper>
  );
}

function PublishedLocations({
  locations,
  onPage,
  onOpenDetails,
}: {
  locations: AuthorProfile["locations"];
  onPage: (page: number) => void;
  onOpenDetails: (id: string) => void;
}) {
  const { items, page, total, page_size } = locations;
  const pages = Math.ceil(total / page_size);
  return (
    <Stack component="section" spacing={2} aria-labelledby="published-heading">
      <Typography component="h2" variant="h5" id="published-heading">
        Objavljene lokacije
      </Typography>
      {!total ? (
        <Alert severity="info">Autor još nema objavljenih lokacija.</Alert>
      ) : !items.length ? (
        <Alert severity="info">Nema lokacija na ovoj stranici.</Alert>
      ) : (
        <Grid container spacing={2}>
          {items.map((item) => (
            <Grid key={item.id} size={{ xs: 12, sm: 6, md: 4 }}>
              <Card className="spot-card" elevation={0} sx={{ height: "100%" }}>
                <CardActionArea
                  onClick={() => onOpenDetails(item.id)}
                  sx={{
                    height: "100%",
                    display: "block",
                    "&:focus-visible": {
                      outline: "3px solid",
                      outlineOffset: -4,
                    },
                  }}
                >
                  <LocationArtwork
                    locationId={item.id}
                    name={item.name}
                    waterType={item.water_type}
                    imageUrl={item.image_url ?? undefined}
                  />
                  <CardContent>
                    <Typography color="text.secondary" variant="body2">
                      {item.water_type}
                    </Typography>
                    <Typography component="h3" variant="h6">
                      {item.name}
                    </Typography>
                  </CardContent>
                </CardActionArea>
              </Card>
            </Grid>
          ))}
        </Grid>
      )}
      {page > pages && page > 1 ? (
        <Button onClick={() => onPage(1)}>Prva stranica</Button>
      ) : (
        pages > 1 && (
          <Stack
            direction="row"
            spacing={1}
            sx={{ alignItems: "center", justifyContent: "center" }}
          >
            <Button disabled={page === 1} onClick={() => onPage(page - 1)}>
              Prethodna
            </Button>
            <Typography>
              {page} / {pages}
            </Typography>
            <Button disabled={page === pages} onClick={() => onPage(page + 1)}>
              Sledeća
            </Button>
          </Stack>
        )
      )}
    </Stack>
  );
}

export function AuthorProfilePage({ authorId }: { authorId: string }) {
  const { client } = useAuth();
  const [selectedLocationId, setSelectedLocationId] = useState<string | null>(
    null,
  );
  const [params, setParams] = useSearchParams();
  const requested = Number(params.get("page"));
  const page = Number.isSafeInteger(requested) && requested > 0 ? requested : 1;
  const profile = useQuery({
    queryKey: authorKeys.profile(authorId, page),
    queryFn: ({ signal }) => fetchAuthorProfile(client, authorId, page, signal),
    retry: false,
  });
  const unavailable =
    profile.error instanceof ApiError &&
    [404, 422].includes(profile.error.status);
  // Recheck visibility before showing a cached profile after navigation or deletion.
  const loading =
    profile.isPending || (profile.isFetching && !profile.isFetchedAfterMount);
  return (
    <div className="angler-page">
      <SiteHeader />
      <Container
        component="main"
        id="main"
        maxWidth="lg"
        tabIndex={-1}
        sx={{ py: { xs: 4, md: 8 }, overflowWrap: "anywhere" }}
      >
        <Stack spacing={3}>
          <Link component={RouterLink} to="/authors/top" color="primary.dark">
            Najbolje ocenjeni autori
          </Link>
          {loading && (
            <Typography role="status">Učitavanje profila autora…</Typography>
          )}
          {profile.isError &&
            (unavailable ? (
              <Alert severity="info">Profil autora nije dostupan.</Alert>
            ) : (
              <Alert
                severity="error"
                action={
                  <Button
                    color="inherit"
                    onClick={() => void profile.refetch()}
                  >
                    Pokušaj ponovo
                  </Button>
                }
              >
                Profil autora trenutno nije moguće učitati.
              </Alert>
            ))}
          {profile.isSuccess && !loading && (
            <>
              <AuthorSummary author={profile.data} />
              <PublishedLocations
                locations={profile.data.locations}
                onOpenDetails={setSelectedLocationId}
                onPage={(next) => {
                  setParams(next === 1 ? {} : { page: String(next) });
                  document.getElementById("main")?.focus();
                }}
              />
            </>
          )}
        </Stack>
      </Container>
      <SiteFooter />
      <LocationsAppContent
        active={false}
        page="browse"
        externalSelectedId={selectedLocationId}
        onCloseExternalDetails={() => setSelectedLocationId(null)}
      />
    </div>
  );
}
