import { z } from "zod";
import { ApiError, type ApiClient } from "../../shared/api/client";

export const adminUsersPageSize = 10;
export const deletionModes = ["account_only", "with_resources"] as const;
const roleSchema = z.enum(["fisher", "author", "admin"]);
const filterSchema = z.enum(["all", ...roleSchema.options]);
const idSchema = z
  .string()
  .refine(
    (value) =>
      /^[1-9][0-9]{0,19}$/.test(value) &&
      BigInt(value) <= 18446744073709551615n,
  );
const userSchema = z
  .object({
    id: idSchema,
    first_name: z.string().min(1).max(100),
    last_name: z.string().min(1).max(100),
    email: z.string().email().max(254),
    role: roleSchema,
    created_at: z.string().datetime(),
  })
  .strict();
const pageSchema = z
  .object({
    items: z.array(userSchema).max(adminUsersPageSize),
    page: z.number().int().min(1).max(1000000),
    page_size: z.literal(adminUsersPageSize),
    total: z.number().int().nonnegative().max(Number.MAX_SAFE_INTEGER),
  })
  .strict();
const deletionSchema = z
  .object({ id: idSchema, mode: z.enum(deletionModes) })
  .strict();

export type AdminUser = z.infer<typeof userSchema>;
export type UserRoleFilter = z.infer<typeof filterSchema>;
export type DeletionMode = (typeof deletionModes)[number];

export async function loadAdminUsers(
  client: ApiClient,
  role: UserRoleFilter,
  page: number,
  signal?: AbortSignal,
) {
  if (
    !filterSchema.safeParse(role).success ||
    !pageSchema.shape.page.safeParse(page).success
  ) {
    throw new ApiError(
      "Parametri liste korisnika nisu ispravni.",
      422,
      "invalid_request",
    );
  }
  const parsed = pageSchema.safeParse(
    await client.request(
      `/api/v1/admin/users?role=${role}&page=${page}&page_size=${adminUsersPageSize}`,
      { signal },
    ),
  );
  if (
    !parsed.success ||
    parsed.data.page !== page ||
    parsed.data.items.length > parsed.data.total ||
    new Set(parsed.data.items.map((item) => item.id)).size !==
      parsed.data.items.length ||
    (role !== "all" && parsed.data.items.some((item) => item.role !== role))
  ) {
    throw new ApiError(
      "Lista korisnika nije ispravno učitana.",
      502,
      "invalid_response",
    );
  }
  return parsed.data;
}

export async function deleteAdminUser(
  client: ApiClient,
  id: string,
  mode: DeletionMode,
  signal: AbortSignal,
) {
  if (
    !idSchema.safeParse(id).success ||
    !z.enum(deletionModes).safeParse(mode).success
  ) {
    throw new ApiError(
      "Izaberite korisnika i režim brisanja.",
      422,
      "invalid_request",
    );
  }
  const parsed = deletionSchema.safeParse(
    await client.request(`/api/v1/admin/users/${id}?mode=${mode}`, {
      method: "DELETE",
      signal,
    }),
  );
  if (!parsed.success || parsed.data.id !== id || parsed.data.mode !== mode) {
    throw new ApiError(
      "Brisanje nije potvrđeno. Proverite listu pre nove radnje.",
      502,
      "invalid_response",
    );
  }
  return parsed.data;
}
