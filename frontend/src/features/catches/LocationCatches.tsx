import { useState } from "react";
import { Alert, Box, Button, Divider, Stack, Typography } from "@mui/material";
import { useAuth } from "../auth/authContext";
import { catchConfig, mayWriteCatches } from "./catchConfig";
import { useLocationCatchPage, useLocationRecord } from "./catchQueries";
import { CatchEditor, type CatchLocation } from "./CatchEditor";
import { CatchList } from "./CatchList";
import { CatchCard } from "./CatchCard";

export function LocationCatches({ location }: { location: CatchLocation }) {
  const { user, busy } = useAuth();
  const [page, setPage] = useState<number>(catchConfig.firstPage);
  const [adding, setAdding] = useState(false);
  const [created, setCreated] = useState(false);
  const record = useLocationRecord(location.id);
  const catches = useLocationCatchPage(location.id, page);

  return (
    <Box component="section" aria-label="Ulovi i rekord lokacije">
      <Stack spacing={2}>
        <Divider />
        <Typography component="h2" variant="h5">
          Rekord lokacije
        </Typography>
        {record.isPending && (
          <Typography role="status">Učitavanje rekorda…</Typography>
        )}
        {record.isError && (
          <Alert
            severity="error"
            action={
              <Button onClick={() => void record.refetch()}>
                Pokušaj ponovo
              </Button>
            }
          >
            Rekord trenutno nije dostupan.
          </Alert>
        )}
        {record.isSuccess &&
          (record.data ? (
            <CatchCard
              key={record.data.id}
              item={record.data}
              imageVersion={record.dataUpdatedAt}
              highlight
            />
          ) : (
            <Typography color="text.secondary">
              Još nema rekorda na ovoj lokaciji.
            </Typography>
          ))}
        <Typography component="h2" variant="h5">
          Ulovi na lokaciji
        </Typography>
        {created && (
          <Alert severity="success" onClose={() => setCreated(false)}>
            Ulov je sačuvan.
          </Alert>
        )}
        {mayWriteCatches(user?.role) && (
          <Box>
            <Button
              variant="contained"
              disabled={busy}
              sx={{ borderRadius: 99, px: 2.5, py: 1.1, textTransform: "none" }}
              onClick={() => {
                setCreated(false);
                setAdding(true);
              }}
            >
              Dodaj ulov
            </Button>
          </Box>
        )}
        <CatchList query={catches} page={page} setPage={setPage} />
        {adding && (
          <CatchEditor
            location={location}
            onClose={() => setAdding(false)}
            onSaved={() => {
              setAdding(false);
              setCreated(true);
              setPage(catchConfig.firstPage);
            }}
          />
        )}
      </Stack>
    </Box>
  );
}
