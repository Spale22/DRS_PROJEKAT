import { useEffect, useRef, useState } from "react";
import {
  Controller,
  useForm,
  useWatch,
  type FieldErrors,
  type ResolverResult,
} from "react-hook-form";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  Box,
  Button,
  Checkbox,
  Chip,
  Container,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControl,
  FormControlLabel,
  FormHelperText,
  FormLabel,
  MenuItem,
  Paper,
  Radio,
  RadioGroup,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { z } from "zod";
import { SiteFooter, SiteHeader } from "../../shared/layout/SiteChrome";
import { ApiError } from "../../shared/api/client";
import { adminKeys, authorKeys, locationsRoot } from "../../shared/queryKeys";
import { useAuth } from "../auth/authContext";
import {
  adminUsersPageSize,
  deleteAdminUser,
  deletionModes,
  loadAdminUsers,
  type AdminUser,
  type DeletionMode,
  type UserRoleFilter,
} from "./usersApi";

const roles = {
  fisher: "Ribolovac",
  author: "Autor",
  admin: "Administrator",
} as const;
type Confirmation = { mode: DeletionMode | ""; confirmed: boolean };
const confirmationSchema = z.object({
  mode: z.enum(deletionModes, { error: "Izaberite režim brisanja." }),
  confirmed: z
    .boolean()
    .refine((value) => value, "Potvrdite da razumete posledice."),
});

function DeleteUserDialog({
  target,
  pending,
  blocked,
  error,
  onClose,
  onSubmit,
  onRefresh,
}: {
  target: AdminUser;
  pending: boolean;
  blocked: boolean;
  error: string;
  onClose: () => void;
  onSubmit: (mode: DeletionMode) => Promise<void>;
  onRefresh: () => Promise<void>;
}) {
  const {
    control,
    handleSubmit,
    setValue,
    formState: { errors, isValid },
  } = useForm<Confirmation>({
    defaultValues: { mode: "", confirmed: false },
    mode: "onChange",
    resolver: async (values): Promise<ResolverResult<Confirmation>> => {
      const result = confirmationSchema.safeParse(values);
      if (result.success) return { values: result.data, errors: {} };
      const errors: FieldErrors<Confirmation> = {};
      for (const issue of result.error.issues) {
        const name = issue.path[0];
        if (name === "mode" || name === "confirmed")
          errors[name] = { type: "validate", message: issue.message };
      }
      return { values: {}, errors };
    },
  });
  const mode = useWatch({ control, name: "mode" });
  const disabled = pending || blocked;
  return (
    <Dialog
      open
      fullWidth
      maxWidth="sm"
      onClose={() => {
        if (!pending) onClose();
      }}
      aria-labelledby="delete-user-heading"
      aria-describedby="delete-user-description"
    >
      <Box
        component="form"
        noValidate
        aria-busy={pending}
        onSubmit={handleSubmit(async (values) => {
          if (values.mode) await onSubmit(values.mode);
        })}
      >
        <DialogTitle id="delete-user-heading">Brisanje korisnika</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            {error && <Alert severity="error">{error}</Alert>}
            <Box sx={{ overflowWrap: "anywhere" }}>
              <Typography variant="h6" component="p">
                {target.first_name} {target.last_name}
              </Typography>
              <Typography>{target.email}</Typography>
              <Typography variant="body2">{roles[target.role]}</Typography>
            </Box>
            <Typography id="delete-user-description">
              Brisanje je trajno i ne može se poništiti. U oba režima brišu se
              nalog, profilna slika, korisnikovi zahtevi za autora, ocene,
              omiljene lokacije i praćenja. Sve njegove sesije prestaju da važe.
            </Typography>
            <FormControl disabled={disabled} error={Boolean(errors.mode)}>
              <FormLabel id="delete-mode-label">
                Šta želite da obrišete?
              </FormLabel>
              <Controller
                name="mode"
                control={control}
                render={({ field }) => (
                  <RadioGroup
                    aria-labelledby="delete-mode-label"
                    name={field.name}
                    value={field.value}
                    onBlur={field.onBlur}
                    onChange={(event) => {
                      field.onChange(event.target.value);
                      setValue("confirmed", false, { shouldValidate: true });
                    }}
                  >
                    <FormControlLabel
                      value="account_only"
                      control={
                        <Radio slotProps={{ input: { ref: field.ref } }} />
                      }
                      label="Samo nalog — sačuvaj objavljeni sadržaj"
                    />
                    <FormControlLabel
                      value="with_resources"
                      control={<Radio />}
                      label="Nalog i povezani resursi"
                    />
                  </RadioGroup>
                )}
              />
              {errors.mode && (
                <FormHelperText>{errors.mode.message}</FormHelperText>
              )}
            </FormControl>
            {mode === "account_only" && (
              <Alert severity="info">
                Lokacije, ulovi i komentari ostaju bez veze sa obrisanim
                korisnikom. Njihove slike ostaju sačuvane.
              </Alert>
            )}
            {mode === "with_resources" && (
              <Alert severity="warning">
                Brišu se i korisnikove lokacije, ulovi i komentari sa slikama.
                Brisanje njegovih lokacija uklanja i tuđe ulove, komentare i
                njihove slike na tim lokacijama. Tuđi sadržaj na ostalim
                lokacijama ostaje.
              </Alert>
            )}
            <Controller
              name="confirmed"
              control={control}
              render={({ field }) => (
                <FormControlLabel
                  disabled={disabled || !mode}
                  control={
                    <Checkbox
                      name={field.name}
                      checked={field.value}
                      onBlur={field.onBlur}
                      onChange={(event) => field.onChange(event.target.checked)}
                      slotProps={{ input: { ref: field.ref } }}
                    />
                  }
                  label="Razumem posledice izabranog režima i potvrđujem brisanje ovog korisnika."
                />
              )}
            />
            {errors.confirmed && (
              <FormHelperText error>{errors.confirmed.message}</FormHelperText>
            )}
            {blocked && (
              <Alert severity="warning">
                Proverite listu pre nove radnje. Zatim ponovo izaberite
                korisnika i potvrdite željeni režim.
              </Alert>
            )}
          </Stack>
        </DialogContent>
        <DialogActions sx={{ flexWrap: "wrap", gap: 1, px: 3, pb: 2 }}>
          {blocked && (
            <Button disabled={pending} onClick={() => void onRefresh()}>
              Proveri listu korisnika
            </Button>
          )}
          <Button disabled={pending} onClick={onClose}>
            Odustani
          </Button>
          <Button
            type="submit"
            color="error"
            variant="contained"
            disabled={disabled || !isValid}
          >
            {pending ? "Brisanje…" : "Potvrdi brisanje"}
          </Button>
        </DialogActions>
      </Box>
    </Dialog>
  );
}

function AdminUsers() {
  const { client, user, sessionKey, busy } = useAuth();
  const cache = useQueryClient();
  const [role, setRole] = useState<UserRoleFilter>("all");
  const [page, setPage] = useState(1);
  const [target, setTarget] = useState<AdminUser | null>(null);
  const [pending, setPending] = useState(false);
  const [needsRefresh, setNeedsRefresh] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const running = useRef(false);
  const operation = useRef<AbortController | null>(null);
  const scope = [...adminKeys.users, user?.id, sessionKey];
  const users = useQuery({
    queryKey: [...scope, role, page],
    retry: false,
    refetchOnWindowFocus: true,
    queryFn: ({ signal }) => loadAdminUsers(client, role, page, signal),
  });
  useEffect(() => () => operation.current?.abort(), []);
  const disabled =
    pending || busy || users.isFetching || users.isError || needsRefresh;
  const pages = Math.max(
    1,
    Math.min(1000000, Math.ceil((users.data?.total ?? 0) / adminUsersPageSize)),
  );

  async function invalidateRelated() {
    await Promise.all(
      [
        adminKeys.requests,
        adminKeys.statistics,
        authorKeys.top,
        authorKeys.all,
        locationsRoot,
      ].map((queryKey) => cache.invalidateQueries({ queryKey })),
    );
  }

  async function refresh() {
    const result = await users.refetch();
    if (result.isSuccess) {
      const wasUncertain = needsRefresh;
      setNeedsRefresh(false);
      setError("");
      setTarget(null);
      if (wasUncertain) await invalidateRelated();
    }
  }

  async function remove(mode: DeletionMode) {
    if (
      !target ||
      target.id === user?.id ||
      running.current ||
      disabled ||
      !users.data
    )
      return;
    running.current = true;
    setPending(true);
    setError("");
    setNotice("");
    const controller = new AbortController();
    operation.current = controller;
    let confirmed = false;
    try {
      await cache.cancelQueries({ queryKey: scope });
      await deleteAdminUser(client, target.id, mode, controller.signal);
      if (controller.signal.aborted) return;
      confirmed = true;
      setTarget(null);
      setNotice(
        `Korisnik ${target.email} je obrisan. ${
          mode === "account_only"
            ? "Objavljeni sadržaj je sačuvan bez veze sa korisnikom."
            : "Uklonjeni su i povezani resursi."
        }`,
      );
      if (page > 1 && users.data.items.length === 1) setPage(page - 1);
      await Promise.all([
        cache.invalidateQueries({ queryKey: scope }),
        invalidateRelated(),
      ]);
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (confirmed) {
        setError(
          "Korisnik je obrisan, ali lista nije osvežena. Proverite listu korisnika.",
        );
        setNeedsRefresh(true);
      } else if (
        !(failure instanceof ApiError) ||
        failure.status === 0 ||
        failure.status >= 500
      ) {
        setNeedsRefresh(true);
        setError("Brisanje nije potvrđeno. Proverite listu pre nove radnje.");
      } else {
        setError(failure.message);
        if (failure.status === 404 || failure.status === 409)
          setNeedsRefresh(true);
      }
    } finally {
      running.current = false;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <div className="angler-page">
      <SiteHeader />
      <Container
        component="main"
        id="main"
        maxWidth="lg"
        sx={{ py: 5, minHeight: "70vh" }}
      >
        <Paper variant="outlined" sx={{ p: { xs: 2, sm: 4 }, borderRadius: 4 }}>
          <Stack spacing={3}>
            <Box>
              <Typography component="h1" variant="h4" sx={{ mb: 1 }}>
                Upravljanje korisnicima
              </Typography>
              <Typography color="text.secondary">
                Pregled naloga i administrativno brisanje korisnika.
              </Typography>
            </Box>
            <TextField
              select
              label="Uloga korisnika"
              value={role}
              disabled={pending || busy || needsRefresh}
              sx={{ maxWidth: { sm: 320 } }}
              onChange={(event) => {
                setRole(event.target.value as UserRoleFilter);
                setPage(1);
                setError("");
                setTarget(null);
              }}
            >
              <MenuItem value="all">Sve uloge</MenuItem>
              {Object.entries(roles).map(([value, label]) => (
                <MenuItem key={value} value={value}>
                  {label}
                </MenuItem>
              ))}
            </TextField>
            {notice && <Alert severity="success">{notice}</Alert>}
            {error && !target && <Alert severity="error">{error}</Alert>}
            {needsRefresh && !target && (
              <Alert severity="warning">
                Brisanje je onemogućeno dok ne proverite listu korisnika.
              </Alert>
            )}
            {users.isPending ? (
              <Typography role="status">Učitavanje korisnika…</Typography>
            ) : users.isError ? (
              <Alert severity="error">
                Lista korisnika trenutno nije dostupna. Proverite listu ponovo.
              </Alert>
            ) : (
              <>
                <Typography variant="body2">
                  Ukupno korisnika za izabranu ulogu: {users.data.total}
                </Typography>
                {!users.data.items.length ? (
                  <Typography>Nema korisnika na ovoj strani.</Typography>
                ) : (
                  <TableContainer
                    tabIndex={0}
                    role="region"
                    aria-label="Tabela korisnika — horizontalno pomeranje"
                  >
                    <Table aria-label="Korisnici" sx={{ minWidth: 650 }}>
                      <TableHead>
                        <TableRow>
                          <TableCell scope="col">Korisnik</TableCell>
                          <TableCell scope="col">Imejl</TableCell>
                          <TableCell scope="col">Uloga</TableCell>
                          <TableCell scope="col">Registrovan</TableCell>
                          <TableCell scope="col" align="right">
                            Akcije
                          </TableCell>
                        </TableRow>
                      </TableHead>
                      <TableBody>
                        {users.data.items.map((item) => (
                          <TableRow key={item.id}>
                            <TableCell
                              component="th"
                              scope="row"
                              sx={{ overflowWrap: "anywhere" }}
                            >
                              {item.first_name} {item.last_name}
                              {item.id === user?.id && (
                                <Typography
                                  variant="caption"
                                  sx={{ display: "block" }}
                                >
                                  Vaš nalog
                                </Typography>
                              )}
                            </TableCell>
                            <TableCell sx={{ overflowWrap: "anywhere" }}>
                              {item.email}
                            </TableCell>
                            <TableCell>
                              <Chip label={roles[item.role]} size="small" />
                            </TableCell>
                            <TableCell>
                              <time dateTime={item.created_at}>
                                {new Date(item.created_at).toLocaleDateString(
                                  "sr-Latn-RS",
                                )}
                              </time>
                            </TableCell>
                            <TableCell align="right">
                              <Button
                                color="error"
                                disabled={disabled || item.id === user?.id}
                                aria-label={`Obriši korisnika ${item.email}`}
                                onClick={() => {
                                  setError("");
                                  setTarget(item);
                                }}
                              >
                                Obriši
                              </Button>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </TableContainer>
                )}
                {(users.data.total > adminUsersPageSize || page > 1) && (
                  <Stack
                    direction="row"
                    spacing={2}
                    sx={{ alignItems: "center", flexWrap: "wrap", gap: 1 }}
                  >
                    <Button
                      disabled={page <= 1 || disabled}
                      onClick={() =>
                        setPage(Math.max(1, Math.min(page - 1, pages)))
                      }
                    >
                      Prethodna strana korisnika
                    </Button>
                    <Typography>
                      {page > pages
                        ? "Izabrana strana više nema korisnika."
                        : `Strana ${page} od ${pages}`}
                    </Typography>
                    <Button
                      disabled={page >= pages || disabled}
                      onClick={() => setPage(page + 1)}
                    >
                      Sledeća strana korisnika
                    </Button>
                  </Stack>
                )}
              </>
            )}
            <Box>
              <Button
                disabled={pending || busy || users.isFetching}
                onClick={() => void refresh()}
              >
                Proveri listu korisnika
              </Button>
            </Box>
          </Stack>
        </Paper>
      </Container>
      <SiteFooter />
      {target && (
        <DeleteUserDialog
          key={target.id}
          target={target}
          pending={pending}
          blocked={needsRefresh || busy || users.isError || users.isFetching}
          error={error}
          onClose={() => setTarget(null)}
          onSubmit={remove}
          onRefresh={refresh}
        />
      )}
    </div>
  );
}

export function AdminUsersPage() {
  const { user, sessionKey } = useAuth();
  if (user?.role !== "admin") return null;
  return <AdminUsers key={`${user.id}:${sessionKey}`} />;
}
