import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Star } from "lucide-react";
import { Link as RouterLink } from "react-router-dom";
import { authorPath } from "../../app/pageRoutes";
import { ratingFormat } from "../authors/authorRating";
import {
  Alert,
  Avatar,
  Box,
  Button,
  Container,
  Link,
  Stack,
  Typography,
} from "@mui/material";
import { SiteFooter, SiteHeader } from "../../shared/layout/SiteChrome";
import { authorKeys } from "../../shared/queryKeys";
import { PageHeader } from "../../shared/layout/ContentHeading";
import { useAuth } from "../auth/authContext";
import { fetchTopAuthors } from "./reportsApi";

export function TopAuthorsPage() {
  const { client } = useAuth();
  const authors = useQuery({
    queryKey: authorKeys.top,
    queryFn: ({ signal }) => fetchTopAuthors(client, signal),
  });

  return (
    <div className="angler-page">
      <SiteHeader />
      <Container
        component="main"
        id="main"
        maxWidth="md"
        sx={{ py: { xs: 4, md: 8 } }}
      >
        <Stack spacing={3}>
          <PageHeader
            eyebrow="Iskustva zajednice"
            title={
              <>
                Najbolje ocenjeni <em>autori</em>
              </>
            }
            description="Upoznaj autore čije lokacije zajednica najviše ceni."
          />
          {authors.isPending && (
            <Typography role="status">Učitavanje autora…</Typography>
          )}
          {authors.isError && (
            <Alert
              severity="error"
              action={
                <Button color="inherit" onClick={() => void authors.refetch()}>
                  Pokušaj ponovo
                </Button>
              }
            >
              {authors.error.message}
            </Alert>
          )}
          {authors.isSuccess &&
            (authors.data.length === 0 ? (
              <Alert severity="info">Još nema ocenjenih autora.</Alert>
            ) : (
              <Stack
                component="ol"
                aria-label="Najbolje ocenjeni autori"
                spacing={2}
                sx={{ listStyle: "none", p: 0, m: 0 }}
              >
                {authors.data.map((author, index) => (
                  <Box component="li" key={author.id}>
                    <Link
                      component={RouterLink}
                      to={authorPath(author.id)}
                      underline="none"
                      sx={{
                        display: "flex",
                        flexWrap: "wrap",
                        alignItems: "center",
                        gap: { xs: 2, sm: 2.5 },
                        p: { xs: 2, sm: 2.5 },
                        border: 1,
                        borderColor: "divider",
                        borderRadius: "20px",
                        bgcolor: "background.paper",
                        transition:
                          "transform .2s, border-color .2s, box-shadow .2s",
                        "&:hover": {
                          transform: "translateY(-2px)",
                          borderColor: "primary.main",
                          boxShadow: "0 22px 50px -36px rgba(20, 83, 63, 0.6)",
                        },
                        "&:hover .author-arrow": {
                          transform: "translateX(4px)",
                          color: "primary.main",
                        },
                      }}
                    >
                      <Typography
                        component="span"
                        sx={{
                          width: 24,
                          flexShrink: 0,
                          color: "primary.main",
                          fontFamily: "var(--serif, Georgia, serif)",
                          fontSize: "1.25rem",
                        }}
                      >
                        {index + 1}
                      </Typography>
                      <Avatar
                        aria-hidden="true"
                        sx={{
                          width: 48,
                          height: 48,
                          bgcolor: "var(--app-section)",
                          color: "primary.main",
                          fontFamily: "var(--serif, Georgia, serif)",
                        }}
                      >
                        {author.first_name.charAt(0)}
                        {author.last_name.charAt(0)}
                      </Avatar>
                      <Typography
                        component="span"
                        sx={{
                          minWidth: "8rem",
                          flex: 1,
                          overflowWrap: "anywhere",
                          fontFamily: "var(--serif, Georgia, serif)",
                          fontSize: "1.15rem",
                        }}
                      >
                        {author.first_name} {author.last_name}
                      </Typography>
                      <Box
                        component="dl"
                        sx={{
                          display: "grid",
                          gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
                          gap: { xs: 2, sm: 4 },
                          width: { xs: "100%", sm: "auto" },
                          m: 0,
                        }}
                      >
                        <Box sx={{ textAlign: { sm: "right" } }}>
                          <Typography
                            component="dt"
                            color="text.secondary"
                            sx={{
                              fontSize: ".6rem",
                              letterSpacing: ".12em",
                              textTransform: "uppercase",
                            }}
                          >
                            Ocenjene lokacije
                          </Typography>
                          <Typography
                            component="dd"
                            sx={{
                              m: 0,
                              mt: 0.5,
                              fontFamily: "var(--serif, Georgia, serif)",
                              fontSize: "1.1rem",
                            }}
                          >
                            {author.rated_location_count}
                          </Typography>
                        </Box>
                        <Box sx={{ textAlign: { sm: "right" } }}>
                          <Typography
                            component="dt"
                            color="text.secondary"
                            sx={{
                              fontSize: ".6rem",
                              letterSpacing: ".12em",
                              textTransform: "uppercase",
                            }}
                          >
                            Prosečna ocena
                          </Typography>
                          <Typography
                            component="dd"
                            sx={{
                              m: 0,
                              mt: 0.5,
                              display: "flex",
                              alignItems: "center",
                              justifyContent: { sm: "flex-end" },
                              gap: 0.5,
                              fontFamily: "var(--serif, Georgia, serif)",
                              fontSize: "1.1rem",
                            }}
                          >
                            <Star
                              size={12}
                              aria-hidden="true"
                              fill="var(--app-accent)"
                              color="var(--app-accent)"
                            />
                            {ratingFormat.format(author.average_rating)}
                          </Typography>
                        </Box>
                      </Box>
                      <Box
                        className="author-arrow"
                        sx={{
                          display: { xs: "none", sm: "flex" },
                          color: "text.secondary",
                          transition: "transform .2s, color .2s",
                        }}
                      >
                        <ArrowRight size={16} aria-hidden="true" />
                      </Box>
                    </Link>
                  </Box>
                ))}
              </Stack>
            ))}
        </Stack>
      </Container>
      <SiteFooter />
    </div>
  );
}
