import { z } from "zod";
import { ApiError, type ApiClient } from "../../shared/api/client";

const id = z
  .string()
  .refine(
    (value) =>
      /^[1-9][0-9]{0,19}$/.test(value) &&
      BigInt(value) <= 18446744073709551615n,
  );
export const requestSchema = z
  .object({
    id,
    status: z.enum(["pending", "approved", "rejected"]),
    rejection_reason: z.string().trim().min(1).max(1000).nullable(),
    created_at: z.string().datetime(),
    decided_at: z.string().datetime().nullable(),
  })
  .strict()
  .refine((item) =>
    item.status === "rejected"
      ? item.rejection_reason !== null
      : item.rejection_reason === null,
  )
  .refine((item) =>
    item.status === "pending"
      ? item.decided_at === null
      : item.decided_at !== null,
  );

const historySchema = z
  .object({
    items: z.array(requestSchema).max(50),
    page: z.number().int().min(1).max(1000000),
    page_size: z.number().int().min(1).max(50),
    total: z.number().int().nonnegative().max(Number.MAX_SAFE_INTEGER),
    has_pending: z.boolean(),
  })
  .strict();

export type AuthorRequestHistory = z.infer<typeof historySchema>;
export const authorRequestPageSize = 10;

export async function loadAuthorRequests(
  client: ApiClient,
  page: number,
  signal?: AbortSignal,
): Promise<AuthorRequestHistory> {
  const response = historySchema.safeParse(
    await client.request(
      `/api/v1/me/author-requests?page=${page}&page_size=${authorRequestPageSize}`,
      { signal },
    ),
  );
  if (
    !response.success ||
    response.data.page !== page ||
    response.data.page_size !== authorRequestPageSize ||
    response.data.items.length > response.data.page_size ||
    response.data.items.length > response.data.total ||
    (!response.data.has_pending &&
      response.data.items.some((item) => item.status === "pending"))
  ) {
    throw new ApiError(
      "Istorija zahteva nije ispravno učitana.",
      502,
      "invalid_response",
    );
  }
  return response.data;
}

export async function submitAuthorRequest(
  client: ApiClient,
  signal: AbortSignal,
) {
  const response = z
    .object({ request: requestSchema })
    .strict()
    .safeParse(
      await client.request("/api/v1/me/author-requests", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
        signal,
      }),
    );
  if (!response.success || response.data.request.status !== "pending") {
    throw new ApiError(
      "Slanje zahteva nije potvrđeno. Proverite status pre ponavljanja.",
      502,
      "invalid_response",
    );
  }
  return response.data.request;
}
