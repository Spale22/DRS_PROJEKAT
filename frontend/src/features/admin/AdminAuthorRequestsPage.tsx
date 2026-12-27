import { useEffect, useRef, useState } from "react";
import { useForm, type ResolverResult } from "react-hook-form";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Box,
  Button,
  Chip,
  Container,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  MenuItem,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { z } from "zod";
import { SiteFooter, SiteHeader } from "../../shared/layout/SiteChrome";
import { ApiError } from "../../shared/api/client";
import { adminKeys, authorKeys } from "../../shared/queryKeys";
import { useAuth } from "../auth/authContext";
import {
  adminRequestPageSize,
  decideAuthorRequest,
  loadAdminRequests,
  type AdminAuthorRequest,
  type Decision,
  type RequestStatus,
} from "./authorRequestsApi";

const statuses = {
  pending: "Na čekanju",
  approved: "Odobren",
  rejected: "Odbijen",
} as const;
const date = (value: string) => new Date(value).toLocaleString("sr-Latn-RS");
type Selection = { request: AdminAuthorRequest; decision: Decision };

function DecisionDialog({
  selection,
  pending,
  blocked,
  error,
  onClose,
  onSubmit,
  onRefresh,
}: {
  selection: Selection;
  pending: boolean;
  blocked: boolean;
  error: string;
  onClose: () => void;
  onSubmit: (reason: string) => Promise<void>;
  onRefresh: () => Promise<void>;
}) {
  const rejecting = selection.decision === "rejected";
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<{ reason: string }>({
    defaultValues: { reason: "" },
    resolver: async (values): Promise<ResolverResult<{ reason: string }>> => {
      const result = z
        .object({
          reason: rejecting
            ? z
                .string()
                .trim()
                .min(1, "Unesite razlog odbijanja.")
                .max(1000, "Dozvoljeno je najviše 1000 znakova.")
            : z.string(),
        })
        .safeParse(values);
      return result.success
        ? { values: result.data, errors: {} }
        : {
            values: {},
            errors: {
              reason: {
                type: "validate",
                message: result.error.issues[0].message,
              },
            },
          };
    },
  });
  return (
    <Dialog
      open
      onClose={() => {
        if (!pending) onClose();
      }}
      fullWidth
      maxWidth="sm"
      aria-labelledby="decision-heading"
    >
      <Box
        component="form"
        noValidate
        onSubmit={handleSubmit((values) => onSubmit(values.reason))}
      >
        <DialogTitle id="decision-heading">
          {rejecting ? "Odbijanje zahteva" : "Odobravanje zahteva"}
        </DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            <Typography>
              {selection.request.requester.first_name}{" "}
              {selection.request.requester.last_name} —{" "}
              {selection.request.requester.email}
            </Typography>
            <Typography>
              {rejecting
                ? "Korisnik ostaje ribolovac. Razlog odbijanja biće uključen u imejl."
                : "Korisnik dobija ulogu autora i mogućnost objavljivanja lokacija."}
            </Typography>
            {rejecting && (
              <TextField
                {...register("reason")}
                label="Razlog odbijanja"
                required
                multiline
                minRows={3}
                disabled={pending || blocked}
                error={Boolean(errors.reason)}
                helperText={errors.reason?.message}
              />
            )}
            {blocked && (
              <Alert severity="warning">Proverite listu pre nove odluke.</Alert>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          {blocked && (
            <Button disabled={pending} onClick={() => void onRefresh()}>
              Proveri listu zahteva
            </Button>
          )}
          <Button disabled={pending} onClick={onClose}>
            Odustani
          </Button>
          <Button
            type="submit"
            variant="contained"
            disabled={pending || blocked}
          >
            {pending
              ? "Čuvanje odluke…"
              : rejecting
                ? "Potvrdi odbijanje"
                : "Potvrdi odobravanje"}
          </Button>
        </DialogActions>
      </Box>
    </Dialog>
  );
}

function AdminRequests() {
  const { client, user, sessionKey, busy } = useAuth();
  const cache = useQueryClient();
  const [status, setStatus] = useState<RequestStatus>("pending");
  const [page, setPage] = useState(1);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [pending, setPending] = useState(false);
  const [needsRefresh, setNeedsRefresh] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<{
    text: string;
    warning: boolean;
  } | null>(null);
  const running = useRef(false);
  const operation = useRef<AbortController | null>(null);
  const scope = [...adminKeys.requests, user?.id, sessionKey];
  const requests = useQuery({
    queryKey: [...scope, status, page],
    retry: false,
    refetchOnWindowFocus: true,
    queryFn: ({ signal }) => loadAdminRequests(client, status, page, signal),
  });
  useEffect(() => () => operation.current?.abort(), []);
  const disabled =
    pending || busy || requests.isFetching || requests.isError || needsRefresh;

  async function refresh() {
    const result = await requests.refetch();
    if (result.isSuccess) {
      setNeedsRefresh(false);
      setError("");
      setSelection(null);
    }
  }

  async function decide(reason: string) {
    if (!selection || running.current || disabled || !requests.data) return;
    running.current = true;
    setPending(true);
    setError("");
    setNotice(null);
    const controller = new AbortController();
    operation.current = controller;
    try {
      await cache.cancelQueries({ queryKey: scope });
      const result = await decideAuthorRequest(
        client,
        selection.request.id,
        selection.decision,
        reason,
        controller.signal,
      );
      if (controller.signal.aborted) return;
      setSelection(null);
      setPage(1);
      setNotice({
        warning: !result.email_queued,
        text: result.email_queued
          ? "Odluka je sačuvana. Imejl obaveštenje je zakazano."
          : "Odluka je sačuvana, ali imejl obaveštenje nije potvrđeno zakazano.",
      });
      await cache.invalidateQueries({ queryKey: scope });
      if (selection.decision === "approved")
        await Promise.all([
          cache.invalidateQueries({ queryKey: authorKeys.top }),
          cache.invalidateQueries({
            queryKey: authorKeys.profile(selection.request.requester.id),
          }),
        ]);
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (
        !(failure instanceof ApiError) ||
        failure.status === 0 ||
        failure.status >= 500
      ) {
        setNeedsRefresh(true);
        setError("Odluka nije potvrđena. Proverite listu pre ponavljanja.");
      } else {
        setError(failure.message);
        if (failure.status === 409 || failure.status === 404) {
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
    <div className="angler-page">
      <SiteHeader />
      <Container component="main" id="main" maxWidth="md" sx={{ py: 5 }}>
        <Paper variant="outlined" sx={{ p: { xs: 3, sm: 5 }, borderRadius: 4 }}>
          <Stack spacing={3}>
            <Typography component="h1" variant="h4">
              Zahtevi za ulogu autora
            </Typography>
            <TextField
              select
              label="Status zahteva"
              value={status}
              disabled={pending || busy || needsRefresh}
              onChange={(event) => {
                setStatus(event.target.value as RequestStatus);
                setPage(1);
              }}
            >
              {Object.entries(statuses).map(([value, label]) => (
                <MenuItem key={value} value={value}>
                  {label}
                </MenuItem>
              ))}
            </TextField>
            {notice && (
              <Alert severity={notice.warning ? "warning" : "success"}>
                {notice.text}
              </Alert>
            )}
            {error && !selection && <Alert severity="error">{error}</Alert>}
            {requests.isPending ? (
              <Typography role="status">Učitavanje zahteva…</Typography>
            ) : requests.isError ? (
              <Alert severity="error">
                Lista zahteva trenutno nije dostupna.
              </Alert>
            ) : (
              <>
                {!requests.data.items.length ? (
                  <Typography>Nema zahteva na ovoj strani.</Typography>
                ) : (
                  <Stack
                    component="ul"
                    aria-label="Zahtevi korisnika"
                    spacing={3}
                    sx={{ pl: 3 }}
                  >
                    {requests.data.items.map((item) => (
                      <Box component="li" key={item.id}>
                        <Stack spacing={1}>
                          <Typography component="h2" variant="h6">
                            {item.requester.first_name}{" "}
                            {item.requester.last_name}
                          </Typography>
                          <Typography sx={{ overflowWrap: "anywhere" }}>
                            {item.requester.email}
                          </Typography>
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
                              {item.decided_by
                                ? ` · Administrator #${item.decided_by}`
                                : " · Nalog administratora je obrisan"}
                            </Typography>
                          )}
                          {item.rejection_reason && (
                            <Typography
                              sx={{
                                whiteSpace: "pre-wrap",
                                overflowWrap: "anywhere",
                              }}
                            >
                              Razlog odbijanja: {item.rejection_reason}
                            </Typography>
                          )}
                          {item.status === "pending" && (
                            <Stack direction="row" spacing={2}>
                              <Button
                                variant="contained"
                                disabled={disabled}
                                onClick={() => {
                                  setError("");
                                  setSelection({
                                    request: item,
                                    decision: "approved",
                                  });
                                }}
                              >
                                Odobri zahtev
                              </Button>
                              <Button
                                disabled={disabled}
                                onClick={() => {
                                  setError("");
                                  setSelection({
                                    request: item,
                                    decision: "rejected",
                                  });
                                }}
                              >
                                Odbij zahtev
                              </Button>
                            </Stack>
                          )}
                        </Stack>
                      </Box>
                    ))}
                  </Stack>
                )}
                {(requests.data.total > adminRequestPageSize || page > 1) && (
                  <Stack
                    direction="row"
                    spacing={2}
                    sx={{ alignItems: "center" }}
                  >
                    <Button
                      disabled={page <= 1 || disabled}
                      onClick={() => setPage(page - 1)}
                    >
                      Prethodna strana zahteva
                    </Button>
                    <Typography>
                      {page >
                      Math.max(
                        1,
                        Math.ceil(requests.data.total / adminRequestPageSize),
                      )
                        ? "Izabrana strana više nema zahteva."
                        : `Strana ${page} od ${Math.max(1, Math.ceil(requests.data.total / adminRequestPageSize))}`}
                    </Typography>
                    <Button
                      disabled={
                        page * adminRequestPageSize >= requests.data.total ||
                        disabled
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
              disabled={pending || busy || requests.isFetching}
              onClick={() => void refresh()}
            >
              Proveri listu zahteva
            </Button>
          </Stack>
        </Paper>
      </Container>
      <SiteFooter />
      {selection && (
        <DecisionDialog
          key={`${selection.request.id}:${selection.decision}`}
          selection={selection}
          pending={pending}
          blocked={
            needsRefresh || busy || requests.isError || requests.isFetching
          }
          error={error}
          onClose={() => setSelection(null)}
          onSubmit={decide}
          onRefresh={refresh}
        />
      )}
    </div>
  );
}

export function AdminAuthorRequestsPage() {
  const { user, sessionKey } = useAuth();
  if (user?.role !== "admin") return null;
  return <AdminRequests key={`${user.id}:${sessionKey}`} />;
}
