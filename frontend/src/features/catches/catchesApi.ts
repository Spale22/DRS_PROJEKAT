import { z } from "zod";
import { ApiError, type ApiClient } from "../../shared/api/client";
import { resourceId as catchId } from "../../shared/api/resourceId";
import { catchConfig } from "./catchConfig";
import { validCatchDate, type catchPayload } from "./catchValidation";

const base = "/api/v1";
const recordSchema = z
  .object({
    id: catchId,
    location_id: catchId,
    location_name: z.string(),
    species_id: catchId,
    species_name: z.string(),
    user_id: catchId.nullable(),
    fisher_first_name: z.string().nullable(),
    fisher_last_name: z.string().nullable(),
    weight_kg: z.number().positive().max(catchConfig.weight.max),
    length_cm: z.number().positive().max(catchConfig.length.max),
    caught_on: z.string().refine(validCatchDate),
    image_url: z.string().nullable(),
    can_edit: z.boolean(),
    can_delete: z.boolean(),
  })
  .refine(
    (item) =>
      item.image_url === null ||
      item.image_url === `${base}/catches/${item.id}/image`,
  );

const pageSchema = z.object({
  items: z.array(recordSchema),
  page: z.number().int().positive(),
  page_size: z.number().int().positive(),
  total: z.number().int().nonnegative(),
});
const speciesSchema = z.object({
  items: z.array(z.object({ id: catchId, name: z.string() })),
});
export type CatchRecord = z.infer<typeof recordSchema>;
export type CatchPage = z.infer<typeof pageSchema>;
export type CatchPayload = ReturnType<typeof catchPayload>;
export type CatchPatch = Partial<CatchPayload> & { remove_image?: boolean };

function parse<T>(schema: z.ZodType<T>, response: unknown): T {
  const result = schema.safeParse(response);
  if (!result.success)
    throw new ApiError(
      "Server nije vratio ispravne podatke o ulovu.",
      502,
      "invalid_response",
    );
  return result.data;
}
function confirm(condition: boolean) {
  if (!condition)
    throw new ApiError(
      "Odgovor o ulovu nije potvrđen.",
      502,
      "invalid_response",
    );
}

function locationPath(locationId: string) {
  return `${base}/locations/${parse(catchId, locationId)}/catches`;
}
function catchPath(id: string) {
  return `${base}/catches/${parse(catchId, id)}`;
}
function pagePath(path: string, page: number) {
  return `${path}?page=${page}&page_size=${catchConfig.pageSize}`;
}
function readPage(
  response: unknown,
  page: number,
  predicate: (item: CatchRecord) => boolean,
) {
  const result = parse(pageSchema, response);
  confirm(
    result.page === page &&
      result.page_size === catchConfig.pageSize &&
      result.items.length <= result.page_size &&
      result.items.length <= result.total &&
      result.items.every(predicate),
  );
  return result;
}
export async function fetchMine(
  client: ApiClient,
  userId: string,
  page: number,
  signal?: AbortSignal,
) {
  return readPage(
    await client.request(pagePath(`${base}/me/catches`, page), { signal }),
    page,
    (item) => item.user_id === userId,
  );
}
export async function fetchLocationCatches(
  client: ApiClient,
  locationId: string,
  page: number,
  signal?: AbortSignal,
) {
  return readPage(
    await client.request(pagePath(locationPath(locationId), page), { signal }),
    page,
    (item) => item.location_id === locationId,
  );
}
export async function fetchRecord(
  client: ApiClient,
  locationId: string,
  signal?: AbortSignal,
) {
  const { record } = parse(
    z.object({ record: recordSchema.nullable() }),
    await client.request(locationPath(locationId) + "/record", { signal }),
  );
  confirm(record === null || record.location_id === locationId);
  return record;
}
export async function fetchCatchSpecies(
  client: ApiClient,
  signal?: AbortSignal,
) {
  return parse(
    speciesSchema,
    await client.request(base + "/fish-species", { signal }),
  ).items;
}
function body(values: CatchPayload | CatchPatch, image: File | null) {
  if (!image)
    return {
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(values),
    };
  const form = new FormData();
  form.set("data", JSON.stringify(values));
  form.set("image", image);
  return { body: form };
}
export async function createCatch(
  client: ApiClient,
  locationId: string,
  values: CatchPayload,
  image: File | null,
  signal?: AbortSignal,
) {
  const response = await client.request(locationPath(locationId), {
    method: "POST",
    ...body(values, image),
    signal,
  });
  const item = parse(z.object({ catch: recordSchema }), response).catch;
  confirm(item.location_id === locationId);
  return item;
}
export async function updateCatch(
  client: ApiClient,
  item: CatchRecord,
  values: CatchPatch,
  image: File | null,
  signal?: AbortSignal,
) {
  const response = await client.request(catchPath(item.id), {
    method: "PATCH",
    ...body(values, image),
    signal,
  });
  const updated = parse(z.object({ catch: recordSchema }), response).catch;
  confirm(updated.id === item.id && updated.location_id === item.location_id);
  return updated;
}
export async function deleteCatch(
  client: ApiClient,
  id: string,
  signal?: AbortSignal,
) {
  confirm(
    (await client.request(catchPath(id), { method: "DELETE", signal })) ===
      null,
  );
}

export function catchFailure(error: unknown) {
  const uncertain =
    !(error instanceof ApiError) || error.status >= 500 || error.status === 0;
  return {
    uncertain,
    message: uncertain
      ? "Ishod promene nije potvrđen. Zatvorite prozor i osvežite listu pre ponavljanja."
      : error.message,
  };
}
