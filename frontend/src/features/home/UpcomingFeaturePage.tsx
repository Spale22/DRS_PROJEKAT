import { Button, Container, Stack, Typography } from "@mui/material";
import { Link } from "react-router-dom";
import { SiteFooter, SiteHeader } from "../../shared/layout/SiteChrome";

export function UpcomingFeaturePage({
  feature,
}: {
  feature: "catches" | "forecast";
}) {
  const title = feature === "catches" ? "Dnevnik ulova" : "Prognoza";

  return (
    <div className="angler-page">
      <SiteHeader />
      <Container
        component="main"
        id="main"
        maxWidth="md"
        sx={{ py: { xs: 4, md: 8 } }}
      >
        <Stack spacing={2} sx={{ alignItems: "flex-start" }}>
          <Typography component="h1" variant="h4">
            {title}
          </Typography>
          <Typography>
            Ova funkcionalnost je u pripremi i trenutno nije dostupna.
          </Typography>
          <Stack
            direction={{ xs: "column", sm: "row" }}
            spacing={2}
            sx={{ alignItems: { xs: "flex-start", sm: "center" } }}
          >
            <Button component={Link} to="/locations" variant="contained">
              Pregledaj lokacije
            </Button>
            <Button component={Link} to="/">
              Povratak na početnu
            </Button>
          </Stack>
        </Stack>
      </Container>
      <SiteFooter />
    </div>
  );
}
