import { useEffect, useRef, useState } from "react";
import {
  useIsMutating,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { Alert, Button, Stack, Typography } from "@mui/material";
import { appConfig } from "../../app/config";
import { ApiError } from "../../shared/api/client";
import { useAuth } from "../auth/authContext";
import {
  downloadReport,
  fetchReportStatus,
  reportPending,
  requestReport,
  type ReportJob,
} from "./reportsApi";

type Selection = { job: ReportJob; deadline: number; expired?: boolean };
const { pollIntervalMs, pollDeadlineMs } = appConfig.reports;
const reportKey = (jobId: string | undefined) => ["report", jobId] as const;

function isMissing(error: unknown) {
  return error instanceof ApiError && error.status === 404;
}

export function PdfReportControls() {
  const { client, sessionKey } = useAuth();
  const cache = useQueryClient();
  const selectionKey = ["admin", "report-selection", sessionKey] as const;
  const requestKey = ["admin", "request-report", sessionKey] as const;
  const { data: selection } = useQuery<Selection>({
    queryKey: selectionKey,
    enabled: false,
    gcTime: Infinity,
  });
  const submitting = useIsMutating({ mutationKey: requestKey }) > 0;
  const [pausedJob, setPausedJob] = useState<string>();
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState("");
  const download = useRef<AbortController | null>(null);
  const create = useMutation({
    mutationKey: requestKey,
    mutationFn: () => requestReport(client),
    onSuccess: (job) => {
      if (cache.getQueryState(selectionKey)) {
        cache.setQueryData<Selection>(selectionKey, {
          job,
          deadline: Date.now() + pollDeadlineMs,
        });
      }
    },
  });

  const jobId = selection?.job.id;
  const deadline = selection?.deadline;
  const status = useQuery({
    queryKey: reportKey(jobId),
    queryFn: ({ signal }) => fetchReportStatus(client, jobId!, signal),
    initialData: selection?.job,
    enabled: jobId !== undefined && !selection?.expired,
    refetchOnMount: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    retry: false,
    refetchInterval: (query) => {
      const state = query.state.data?.status;
      if (
        deadline === undefined ||
        deadline - Date.now() < pollIntervalMs ||
        isMissing(query.state.error) ||
        !state ||
        !reportPending(state)
      )
        return false;
      return pollIntervalMs;
    },
  });
  const expired = selection?.expired || isMissing(status.error);
  const pending =
    !expired && status.data !== undefined && reportPending(status.data.status);

  useEffect(() => {
    if (!jobId || deadline === undefined || !pending) return;
    const timer = window.setTimeout(
      () => {
        void cache.cancelQueries({ queryKey: reportKey(jobId), exact: true });
        setPausedJob(jobId);
      },
      Math.max(0, deadline - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [cache, deadline, jobId, pending]);

  useEffect(() => () => download.current?.abort(), []);

  async function savePdf(id: string) {
    if (download.current) return;
    const controller = new AbortController();
    download.current = controller;
    setDownloading(true);
    setDownloadError("");
    try {
      const blob = await downloadReport(client, id, controller.signal);
      if (controller.signal.aborted) return;
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "izvestaj-o-ribolovu.pdf";
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (error) {
      if (controller.signal.aborted) return;
      if (isMissing(error)) {
        cache.setQueryData<Selection>(selectionKey, (current) =>
          current?.job.id === id ? { ...current, expired: true } : current,
        );
      } else {
        setDownloadError(
          error instanceof Error ? error.message : "Preuzimanje nije uspelo.",
        );
      }
    } finally {
      download.current = null;
      if (!controller.signal.aborted) setDownloading(false);
    }
  }

  return (
    <Stack
      component="section"
      spacing={2}
      sx={{ alignItems: "flex-start" }}
      aria-labelledby="pdf-report"
    >
      <Typography id="pdf-report" component="h2" variant="h5">
        PDF izveštaj
      </Typography>
      {create.isError && <Alert severity="error">{create.error.message}</Alert>}
      {expired && (
        <Alert severity="info">
          Izveštaj više nije dostupan. Generišite novi.
        </Alert>
      )}
      {!expired && status.isError && (
        <Alert severity="warning">{status.error.message}</Alert>
      )}
      {pending &&
        (pausedJob === jobId ? (
          <Alert
            severity="info"
            action={
              <Button
                color="inherit"
                disabled={status.isFetching}
                onClick={() => void status.refetch()}
              >
                Proveri status
              </Button>
            }
          >
            Automatska provera je završena.
          </Alert>
        ) : (
          <Typography role="status">Izveštaj je u pripremi…</Typography>
        ))}
      {jobId && !expired && status.data?.status === "finished" && (
        <Button
          variant="outlined"
          disabled={downloading}
          onClick={() => void savePdf(jobId)}
        >
          Preuzmi PDF
        </Button>
      )}
      {!expired &&
        status.data &&
        !pending &&
        status.data.status !== "finished" && (
          <Alert severity="error">
            Generisanje izveštaja nije uspelo. Pokušajte ponovo.
          </Alert>
        )}
      {downloadError && <Alert severity="error">{downloadError}</Alert>}
      <Button
        variant="contained"
        disabled={submitting || pending || downloading}
        onClick={() => {
          setDownloadError("");
          create.mutate();
        }}
      >
        {submitting ? "Zakazivanje…" : "Generiši PDF"}
      </Button>
    </Stack>
  );
}
