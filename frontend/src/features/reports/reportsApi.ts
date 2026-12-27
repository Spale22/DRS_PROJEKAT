import { z } from "zod";
import { ApiError, type ApiClient } from "../../shared/api/client";
import { resourceId as id } from "../../shared/api/resourceId";

const count = z.number().int().nonnegative();
const rankedAuthors = z.object({
  items: z.array(
    z.object({
      id,
      first_name: z.string(),
      last_name: z.string(),
      average_rating: z.number(),
      rated_location_count: count,
    }),
  ),
});
const statistics = z.object({
  authors: count,
  fishers: count,
  total_users: count,
  locations: count,
  total_catches: count,
  most_common_species: z
    .object({
      species_id: id,
      species_name: z.string(),
      catch_count: count,
    })
    .nullable(),
});
const reportJob = z.object({
  id: z.string().regex(/^[0-9a-f]{32}$/),
  status: z.enum([
    "queued",
    "started",
    "finished",
    "failed",
    "canceled",
    "stopped",
  ]),
});

export type ReportJob = z.infer<typeof reportJob>;
export const reportPending = (status: ReportJob["status"]) =>
  status === "queued" || status === "started";

const reportPath = "/api/v1/admin/reports";

function read<T>(schema: z.ZodType<T>, value: unknown): T {
  const result = schema.safeParse(value);
  if (!result.success)
    throw new ApiError(
      "Odgovor servera nije ispravan.",
      502,
      "invalid_response",
    );
  return result.data;
}

export async function fetchTopAuthors(client: ApiClient, signal: AbortSignal) {
  return read(
    rankedAuthors,
    await client.request("/api/v1/authors/top", { signal }),
  ).items;
}

export async function fetchStatistics(client: ApiClient, signal: AbortSignal) {
  return read(
    statistics,
    await client.request("/api/v1/admin/statistics", { signal }),
  );
}

export async function requestReport(client: ApiClient) {
  return read(reportJob, await client.request(reportPath, { method: "POST" }));
}

export async function fetchReportStatus(
  client: ApiClient,
  jobId: string,
  signal: AbortSignal,
) {
  return read(
    reportJob,
    await client.request(`${reportPath}/${jobId}`, { signal }),
  );
}

export function downloadReport(
  client: ApiClient,
  jobId: string,
  signal: AbortSignal,
) {
  return client.downloadPdf(`${reportPath}/${jobId}/download`, signal);
}
