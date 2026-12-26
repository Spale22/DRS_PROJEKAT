import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Box, Button, Chip, Stack, Typography } from "@mui/material";
import { ApiError } from "../../shared/api/client";
import { useAuth } from "./authContext";
import {
  authorRequestPageSize,
  loadAuthorRequests,
  submitAuthorRequest,
  type AuthorRequestHistory,
} from "./authorRequestsApi";

const statuses = {
  pending: "Na čekanju",
  approved: "Odobren",
  rejected: "Odbijen",
} as const;
const date = (value: string) => new Date(value).toLocaleString("sr-Latn-RS");

function RequestHistory({ compact }: { compact: boolean }) {
  const { client, user, sessionKey, busy, reload } = useAuth();
  const cache = useQueryClient();
  const [page, setPage] = useState(1);
  const [pending, setPending] = useState(false);
  const [needsRefresh, setNeedsRefresh] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);
  const running = useRef(false);
  const operation = useRef<AbortController | null>(null);
  const scope = ["author-requests", user?.id, sessionKey];
  const history = useQuery({
    queryKey: [...scope, page],
    retry: false,
    refetchOnWindowFocus: true,
    queryFn: ({ signal }) => loadAuthorRequests(client, page, signal),
  });
  useEffect(() => () => operation.current?.abort(), []);

  async function refresh() {
    setSuccess(false);
    const result = await history.refetch();
    if (result.isSuccess) {
      setNeedsRefresh(false);
      setError("");
      // Permissions come from /me, never from a historical request status.
      await reload();
    }
  }

  async function submit() {
    if (
      running.current ||
      busy ||
      history.isFetching ||
      !history.data ||
      history.isError ||
      history.data.has_pending ||
      needsRefresh ||
      user?.role !== "fisher"
    )
      return;
    running.current = true;
    setPending(true);
    setError("");
    setSuccess(false);
    const controller = new AbortController();
    operation.current = controller;
    try {
      await cache.cancelQueries({ queryKey: scope });
      await submitAuthorRequest(client, controller.signal);
      if (controller.signal.aborted) return;
      // This flag is confirmed by POST; cancel older reads before updating it.
      cache.setQueriesData<AuthorRequestHistory>({ queryKey: scope }, (old) =>
        old ? { ...old, has_pending: true } : old,
      );
      setSuccess(true);
      setPage(1);
      await cache.invalidateQueries({ queryKey: scope });
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (
        !(failure instanceof ApiError) ||
        [0, 502, 503].includes(failure.status)
      ) {
        setNeedsRefresh(true);
        setError(
          "Slanje zahteva nije potvrđeno. Proverite status pre ponovnog slanja.",
        );
      } else {
        setError(failure.message);
        if (failure.status === 409) {
          setNeedsRefresh(true);
          await cache.invalidateQueries({ queryKey: scope });
        }
      }
    } finally {
      running.current = false;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <Box
      component="section"
      aria-labelledby="author-requests-heading"
      aria-busy={pending}
    >
      <Stack spacing={2}>
        <Typography
          component="h2"
          variant="h6"
          id="author-requests-heading"
          sx={
            compact
              ? {
                  "&&": {
                    fontSize: ".68rem",
                    letterSpacing: ".12em",
                    textTransform: "uppercase",
                    m: 0,
                  },
                }
              : undefined
          }
        >
          {compact ? "Uloga" : "Zahtev za ulogu autora"}
        </Typography>
        <Typography variant="body2">
          {compact
            ? user?.role === "author"
              ? "Objavljujete lokacije i uređujete one koje ste dodali."
              : "Možete da ocenjujete, komentarišete i vodite dnevnik ulova. Za objavljivanje lokacija potrebna je uloga autora."
            : "Autor može da objavljuje ribolovne lokacije. Zahtev razmatra administrator."}
        </Typography>
        {success && (
          <Alert severity="success">
            Zahtev je poslat i čeka odluku administratora.
          </Alert>
        )}
        {error && <Alert severity="error">{error}</Alert>}
        {user?.role === "fisher" && (
          <Button
            variant="contained"
            fullWidth={compact}
            onClick={() => void submit()}
            disabled={
              pending ||
              busy ||
              history.isFetching ||
              history.isError ||
              !history.data ||
              history.data.has_pending ||
              needsRefresh
            }
          >
            {pending
              ? "Slanje zahteva…"
              : compact
                ? "Zatraži ulogu autora"
                : "Pošalji zahtev za autora"}
          </Button>
        )}
        {history.isPending ? (
          <Typography role="status">Učitavanje zahteva…</Typography>
        ) : history.isError ? (
          <Alert severity="error">
            Istorija zahteva trenutno nije dostupna.
          </Alert>
        ) : (
          <>
            {user?.role === "author" && (
              <Alert severity="info">Već imate ulogu autora.</Alert>
            )}
            {history.data.has_pending && (
              <Alert severity="info">
                Imate zahtev na čekanju. Novi zahtev možete poslati nakon
                odbijanja.
              </Alert>
            )}
            {!history.data.items.length ? (
              !compact && (
                <Typography>
                  Još nemate podnetih zahteva na ovoj strani.
                </Typography>
              )
            ) : (
              <Stack
                component="ol"
                aria-label="Istorija zahteva"
                spacing={2}
                sx={{ pl: 3 }}
              >
                {history.data.items.map((item) => (
                  <Box component="li" key={item.id}>
                    <Stack spacing={1}>
                      <Chip
                        label={statuses[item.status]}
                        size="small"
                        sx={{ alignSelf: "flex-start" }}
                      />
                      <Typography variant="body2">
                        Podnet:{" "}
                        <time dateTime={item.created_at}>
                          {date(item.created_at)}
                        </time>
                      </Typography>
                      {item.decided_at && (
                        <Typography variant="body2">
                          Odluka:{" "}
                          <time dateTime={item.decided_at}>
                            {date(item.decided_at)}
                          </time>
                        </Typography>
                      )}
                      {item.rejection_reason && (
                        <Typography
                          sx={{
                            overflowWrap: "anywhere",
                            whiteSpace: "pre-wrap",
                          }}
                        >
                          Razlog odbijanja: {item.rejection_reason}
                        </Typography>
                      )}
                    </Stack>
                  </Box>
                ))}
              </Stack>
            )}
            {history.data.total > authorRequestPageSize && (
              <Stack
                direction="row"
                spacing={2}
                useFlexGap
                sx={{ alignItems: "center", flexWrap: "wrap" }}
              >
                <Button
                  disabled={page <= 1 || pending || busy || history.isFetching}
                  onClick={() => setPage(page - 1)}
                >
                  Prethodna strana zahteva
                </Button>
                <Typography>
                  Strana {page} od{" "}
                  {Math.max(
                    1,
                    Math.ceil(history.data.total / authorRequestPageSize),
                  )}
                </Typography>
                <Button
                  disabled={
                    page * authorRequestPageSize >= history.data.total ||
                    pending ||
                    busy ||
                    history.isFetching
                  }
                  onClick={() => setPage(page + 1)}
                >
                  Sledeća strana zahteva
                </Button>
              </Stack>
            )}
          </>
        )}
        <Button
          disabled={pending || busy || history.isFetching}
          onClick={() => void refresh()}
        >
          Proveri status zahteva
        </Button>
      </Stack>
    </Box>
  );
}

export function AuthorRequestsPanel({
  compact = false,
}: {
  compact?: boolean;
}) {
  const { user, sessionKey } = useAuth();
  if (!user || !["fisher", "author"].includes(user.role)) return null;
  return <RequestHistory key={`${user.id}:${sessionKey}`} compact={compact} />;
}
