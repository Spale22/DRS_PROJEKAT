import { useEffect, useId, useRef, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Stack,
  Typography,
} from "@mui/material";
import type { UseQueryResult } from "@tanstack/react-query";
import { useAuth } from "../auth/authContext";
import { catchConfig, mayWriteCatches } from "./catchConfig";
import {
  catchFailure,
  deleteCatch,
  type CatchPage,
  type CatchRecord,
} from "./catchesApi";
import { useRefreshCatches } from "./catchQueries";
import { CatchCard } from "./CatchCard";
import { CatchEditor } from "./CatchEditor";

function formatDate(value: string) {
  const [year, month, day] = value.split("-");
  return `${day}.${month}.${year}.`;
}

function DeleteCatchDialog({
  item,
  onClose,
  onDeleted,
}: {
  item: CatchRecord;
  onClose: () => void;
  onDeleted: () => void;
}) {
  const { client, busy, user } = useAuth();
  const refresh = useRefreshCatches();
  const titleId = useId();
  const operation = useRef<AbortController | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [uncertain, setUncertain] = useState(false);
  useEffect(() => () => operation.current?.abort(), []);
  const allowed =
    mayWriteCatches(user?.role) && item.can_delete && item.user_id === user?.id;

  async function remove() {
    if (operation.current || busy || !allowed || uncertain) return;
    const controller = new AbortController();
    operation.current = controller;
    setPending(true);
    setError("");
    try {
      await deleteCatch(client, item.id, controller.signal);
      refresh(item.location_id);
      if (!controller.signal.aborted) onDeleted();
    } catch (failure) {
      const result = catchFailure(failure);
      if (result.uncertain) refresh(item.location_id);
      if (!controller.signal.aborted) {
        setUncertain(result.uncertain);
        setError(result.message);
      }
    } finally {
      operation.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <Dialog
      open
      aria-labelledby={titleId}
      onClose={() => {
        if (!operation.current) onClose();
      }}
    >
      <DialogTitle id={titleId}>Obriši ulov?</DialogTitle>
      <DialogContent>
        <Stack spacing={2}>
          <Typography>
            {item.species_name} · {formatDate(item.caught_on)} ·{" "}
            {item.location_name}
          </Typography>
          <Typography>Ulov i njegova slika će biti trajno obrisani.</Typography>
          {error && (
            <Alert severity={uncertain ? "warning" : "error"}>{error}</Alert>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={pending}>
          {uncertain ? "Zatvori" : "Odustani"}
        </Button>
        <Button
          variant="contained"
          color="error"
          disabled={busy || pending || uncertain || !allowed}
          onClick={() => void remove()}
        >
          {pending ? "Brisanje…" : "Potvrdi brisanje"}
        </Button>
      </DialogActions>
    </Dialog>
  );
}

export function CatchList({
  query,
  page,
  setPage,
  showLocation = false,
}: {
  query: UseQueryResult<CatchPage, Error>;
  page: number;
  setPage: (page: number) => void;
  showLocation?: boolean;
}) {
  const { user, busy } = useAuth();
  const [edit, setEdit] = useState<CatchRecord | null>(null);
  const [remove, setRemove] = useState<CatchRecord | null>(null);
  const [notice, setNotice] = useState("");
  return (
    <Stack spacing={2}>
      {notice && (
        <Alert severity="success" onClose={() => setNotice("")}>
          {notice}
        </Alert>
      )}
      <Box>
        <Button
          size="small"
          variant="outlined"
          sx={{ borderRadius: 99, textTransform: "none" }}
          disabled={query.isFetching}
          onClick={() => void query.refetch()}
        >
          Osveži ulove
        </Button>
      </Box>
      {query.isPending && (
        <Typography role="status">Učitavanje ulova…</Typography>
      )}
      {query.isError && (
        <Alert severity="error">
          Lista ulova trenutno nije dostupna. Pokušajte ponovo.
        </Alert>
      )}
      {query.isSuccess && query.data.total === 0 && (
        <Typography color="text.secondary">
          Još nema zabeleženih ulova.
        </Typography>
      )}
      {query.isSuccess &&
        query.data.total > 0 &&
        query.data.items.length === 0 && (
          <Typography>
            Nema ulova na ovoj stranici. Vratite se na prethodnu.
          </Typography>
        )}
      {query.isSuccess && (
        <Stack spacing={1.5}>
          {query.data.items.map((item) => {
            const owned =
              mayWriteCatches(user?.role) && item.user_id === user?.id;
            return (
              <CatchCard
                key={item.id}
                item={item}
                showLocation={showLocation}
                imageVersion={query.dataUpdatedAt}
                actions={
                  owned && (item.can_edit || item.can_delete) ? (
                    <Stack
                      direction="row"
                      useFlexGap
                      spacing={1}
                      sx={{ flexWrap: "wrap", alignItems: "center", mt: 0.5 }}
                    >
                      {item.can_edit && (
                        <Button
                          size="small"
                          variant="outlined"
                          sx={{ borderRadius: 99, textTransform: "none" }}
                          disabled={busy}
                          onClick={() => {
                            setNotice("");
                            setEdit(item);
                          }}
                        >
                          Izmeni
                        </Button>
                      )}
                      {item.can_delete && (
                        <Button
                          size="small"
                          color="error"
                          sx={{ borderRadius: 99, textTransform: "none" }}
                          disabled={busy}
                          onClick={() => {
                            setNotice("");
                            setRemove(item);
                          }}
                        >
                          Obriši
                        </Button>
                      )}
                    </Stack>
                  ) : undefined
                }
              />
            );
          })}
        </Stack>
      )}
      {(page > catchConfig.firstPage ||
        (query.data && page * query.data.page_size < query.data.total)) && (
        <Stack
          direction="row"
          spacing={1}
          sx={{ alignItems: "center", flexWrap: "wrap" }}
        >
          <Button
            disabled={page <= catchConfig.firstPage || query.isFetching}
            onClick={() => setPage(page - 1)}
          >
            Prethodna
          </Button>
          <Typography variant="body2">
            Stranica {page}
            {query.data ? ` · ${query.data.total} ulova` : ""}
          </Typography>
          <Button
            disabled={
              !query.data ||
              query.isFetching ||
              page * query.data.page_size >= query.data.total
            }
            onClick={() => setPage(page + 1)}
          >
            Sledeća
          </Button>
        </Stack>
      )}
      {edit && (
        <CatchEditor
          item={edit}
          location={{ id: edit.location_id, name: edit.location_name }}
          onClose={() => setEdit(null)}
          onSaved={() => {
            setEdit(null);
            setNotice("Izmene ulova su sačuvane.");
          }}
        />
      )}
      {remove && (
        <DeleteCatchDialog
          item={remove}
          onClose={() => setRemove(null)}
          onDeleted={() => {
            setRemove(null);
            setNotice("Ulov je obrisan.");
            if (page > catchConfig.firstPage && query.data?.items.length === 1)
              setPage(page - 1);
          }}
        />
      )}
    </Stack>
  );
}
