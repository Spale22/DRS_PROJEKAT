import { z } from "zod";
import { ApiError, type ApiClient } from "../../shared/api/client";
import { requestSchema } from "../auth/authorRequestsApi";

export type RequestStatus = "pending" | "approved" | "rejected";
export type Decision = Exclude<RequestStatus, "pending">;
export const adminRequestPageSize = 10;
const adminRequestSchema = requestSchema
  .safeExtend({
    requester: z
      .object({
        id: requestSchema.shape.id,
        first_name: z.string().min(1).max(100),
        last_name: z.string().min(1).max(100),
        email: z.string().email().max(254),
        role: z.enum(["fisher", "author", "admin"]),
      })
      .strict(),
    decided_by: requestSchema.shape.id.nullable(),
  })
  .refine((item) => item.status !== "pending" || item.decided_by === null);
const pageSchema = z
  .object({
    items: z.array(adminRequestSchema).max(50),
    page: z.number().int().min(1).max(1000000),
    page_size: z.number().int().min(1).max(50),
    total: z.number().int().nonnegative().max(Number.MAX_SAFE_INTEGER),
  })
  .strict();
export type AdminAuthorRequest = z.infer<typeof adminRequestSchema>;

export async function loadAdminRequests(
  client: ApiClient,
  status: RequestStatus,
  page: number,
  signal?: AbortSignal,
) {
  const parsed = pageSchema.safeParse(
    await client.request(
      `/api/v1/admin/author-requests?status=${status}&page=${page}&page_size=${adminRequestPageSize}`,
      { signal },
    ),
  );
  if (
    !parsed.success ||
    parsed.data.page !== page ||
    parsed.data.page_size !== adminRequestPageSize ||
    parsed.data.items.length > adminRequestPageSize ||
    parsed.data.items.length > parsed.data.total ||
    parsed.data.items.some((item) => item.status !== status)
  ) {
    throw new ApiError(
      "Lista zahteva nije ispravno učitana.",
      502,
      "invalid_response",
    );
  }
  return parsed.data;
}

export async function decideAuthorRequest(
  client: ApiClient,
  requestId: string,
  decision: Decision,
  reason: string,
  signal: AbortSignal,
) {
  const parsed = z
    .object({ request: adminRequestSchema, email_queued: z.boolean() })
    .strict()
    .safeParse(
      await client.request(
        `/api/v1/admin/author-requests/${requestId}/decision`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(
            decision === "approved"
              ? { decision }
              : { decision, reason: reason.trim() },
          ),
          signal,
        },
      ),
    );
  if (
    !parsed.success ||
    parsed.data.request.id !== requestId ||
    parsed.data.request.status !== decision ||
    parsed.data.request.decided_by === null ||
    parsed.data.request.requester.role !==
      (decision === "approved" ? "author" : "fisher")
  ) {
    throw new ApiError(
      "Odluka nije potvrđena. Proverite listu pre ponavljanja.",
      502,
      "invalid_response",
    );
  }
  return parsed.data;
}
