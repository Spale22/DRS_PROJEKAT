import { z } from "zod";
import { ApiError, type ApiClient } from "../../shared/api/client";
import { catchConfig } from "../catches/catchConfig";
import { catchId as id, validCatchDate } from "../catches/catchValidation";

const location = z
  .strictObject({
    id,
    name: z.string().min(1),
    water_type: z.string().min(1),
    image_url: z.string().nullable(),
  })
  .refine(
    (item) =>
      item.image_url === null ||
      item.image_url === `/api/v1/locations/${item.id}/image`,
  );

const profile = z
  .strictObject({
    id,
    first_name: z.string().min(1),
    last_name: z.string().min(1),
    created_at: z.iso.datetime(),
    image_url: z.string().nullable(),
    average_rating: z.number().min(1).max(5).nullable(),
    largest_catch: z
      .strictObject({
        location_id: id,
        location_name: z.string().min(1),
        species_name: z.string().min(1),
        weight_kg: z.number().positive().max(catchConfig.weight.max),
        caught_on: z.string().refine(validCatchDate),
      })
      .nullable(),
    locations: z
      .strictObject({
        items: z.array(location),
        page: z.number().int().positive(),
        page_size: z.number().int().positive().max(100),
        total: z.number().int().nonnegative(),
      })
      .refine(
        ({ items, page, page_size, total }) =>
          items.length ===
          Math.min(page_size, Math.max(0, total - (page - 1) * page_size)),
      ),
  })
  .refine(
    (item) =>
      item.image_url === null ||
      item.image_url === `/api/v1/users/${item.id}/image`,
  );

export type AuthorProfile = z.infer<typeof profile>;

export const authorKey = (authorId: string, page = 1) =>
  page === 1
    ? (["author", authorId] as const)
    : (["author", authorId, page] as const);

export async function fetchAuthorProfile(
  client: ApiClient,
  authorId: string,
  page: number,
  signal: AbortSignal,
) {
  const path = `/api/v1/authors/${encodeURIComponent(authorId)}`;
  const result = profile.safeParse(
    await client.request(page === 1 ? path : `${path}?page=${page}`, {
      signal,
    }),
  );
  if (
    !result.success ||
    result.data.id !== authorId ||
    result.data.locations.page !== page
  ) {
    throw new ApiError(
      "Podaci o autoru nisu ispravni.",
      502,
      "invalid_response",
    );
  }
  return result.data;
}
