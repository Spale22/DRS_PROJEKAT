import {
  Alert,
  Button,
  Card,
  CardActionArea,
  CardContent,
  Grid,
  Stack,
  Typography,
} from "@mui/material";
import { LocationArtwork } from "../locations/LocationArtwork";
import type { AuthorProfile } from "./authorProfilesApi";

export function PublishedLocations({
  locations,
  emptyText = "Autor još nema objavljenih lokacija.",
  onPage,
  onOpenDetails,
}: {
  locations: AuthorProfile["locations"];
  emptyText?: string;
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
        <Alert severity="info">{emptyText}</Alert>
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
