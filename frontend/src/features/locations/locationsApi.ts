import { ApiError, type ApiClient } from "../../shared/api/client";
import { isResourceId } from "../../shared/api/resourceId";
import { fetchFishSpecies } from "../../shared/api/catalogs";
import { defaultLocationPageSize } from "./locationOptions";
import { parseCoordinate, validationMessages } from "./locationValidation";
import type {
  LocationDifficulty,
  LocationFormValues,
  LocationTag,
} from "./locationTypes";

export interface LocationRecord {
  id: string;
  author_id: string | null;
  author_name: string | null;
  name: string;
  latitude: number;
  longitude: number;
  water_type: string;
  target_species: { id: number; name: string }[];
  recommended_season: string;
  recommended_time_of_day: string;
  duration_minutes: number;
  difficulty: LocationDifficulty;
  recommended_fisher_count: number;
  equipment_bait: string;
  technique_steps: string;
  tags: { id: number; code: LocationTag; name: string }[];
  average_rating: number | null;
  rating_count: number;
  favorite_count: number;
  comment_count: number;
  my_rating: number | null;
  is_favorite: boolean;
  is_following: boolean;
  has_image: boolean;
  image_url: string | null;
  can_edit: boolean;
  can_delete: boolean;
  can_rate: boolean;
}

export interface LocationCommentRecord {
  id: string;
  user_id: string | null;
  author_name: string;
  title: string;
  body: string;
  created_at: string;
  has_image: boolean;
  image_url: string | null;
}

export interface Page<T> {
  items: T[];
  page: number;
  page_size: number;
  total: number;
}

export type { SpeciesOption } from "../../shared/api/catalogs";

function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new ApiError(
      "Odgovor servera nije ispravan.",
      502,
      "invalid_response",
    );
  }
  return value as Record<string, unknown>;
}

function array<T>(value: unknown, parse: (item: unknown) => T): T[] {
  if (!Array.isArray(value)) {
    throw new ApiError(
      "Odgovor servera nije ispravan.",
      502,
      "invalid_response",
    );
  }
  return value.map(parse);
}

function text(value: unknown): string {
  if (typeof value !== "string") {
    throw new ApiError(
      "Odgovor servera nije ispravan.",
      502,
      "invalid_response",
    );
  }
  return value;
}

function number(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new ApiError(
      "Odgovor servera nije ispravan.",
      502,
      "invalid_response",
    );
  }
  return value;
}

function readId(value: unknown): string {
  if (!isResourceId(value))
    throw new ApiError(
      "Odgovor servera nije ispravan.",
      502,
      "invalid_response",
    );
  return value;
}

function catalogId(value: unknown): number {
  const parsed =
    typeof value === "string" && /^\d+$/.test(value) ? Number(value) : value;
  return number(parsed);
}

function nullableText(value: unknown): string | null {
  return value === null ? null : text(value);
}

function coordinate(value: string, field: "latitude" | "longitude"): number {
  const parsed = parseCoordinate(value);
  const limit = field === "latitude" ? 90 : 180;
  if (parsed === null || parsed < -limit || parsed > limit) {
    throw new ApiError("Koordinate nisu ispravne.", 422, "validation_error", {
      [field]: validationMessages[field],
    });
  }
  return parsed;
}

function locationRecord(value: unknown): LocationRecord {
  const item = object(value);
  const difficulty = text(item.difficulty);
  if (!["beginner", "intermediate", "advanced"].includes(difficulty)) {
    throw new ApiError(
      "Odgovor servera nije ispravan.",
      502,
      "invalid_response",
    );
  }
  return {
    id: readId(item.id),
    author_id: item.author_id === null ? null : readId(item.author_id),
    author_name: nullableText(item.author_name),
    name: text(item.name),
    latitude: number(item.latitude),
    longitude: number(item.longitude),
    water_type: text(item.water_type),
    target_species: array(item.target_species, (entry) => {
      const species = object(entry);
      return { id: catalogId(species.id), name: text(species.name) };
    }),
    recommended_season: text(item.recommended_season),
    recommended_time_of_day: text(item.recommended_time_of_day),
    duration_minutes: number(item.duration_minutes),
    difficulty: difficulty as LocationDifficulty,
    recommended_fisher_count: number(item.recommended_fisher_count),
    equipment_bait: text(item.equipment_bait),
    technique_steps: text(item.technique_steps),
    tags: array(item.tags, (entry) => {
      const tag = object(entry);
      const code = text(tag.code);
      if (
        ![
          "night_fishing",
          "free",
          "child_friendly",
          "permit_required",
        ].includes(code)
      ) {
        throw new ApiError(
          "Odgovor servera nije ispravan.",
          502,
          "invalid_response",
        );
      }
      return {
        id: catalogId(tag.id),
        code: code as LocationTag,
        name: text(tag.name),
      };
    }),
    average_rating:
      item.average_rating === null ? null : number(item.average_rating),
    rating_count: number(item.rating_count),
    favorite_count: number(item.favorite_count),
    comment_count: number(item.comment_count),
    my_rating: item.my_rating === null ? null : number(item.my_rating),
    is_favorite: item.is_favorite === true,
    is_following: item.is_following === true,
    has_image: item.has_image === true,
    image_url: nullableText(item.image_url),
    can_edit: item.can_edit === true,
    can_delete: item.can_delete === true,
    can_rate: item.can_rate === true,
  };
}

function commentRecord(value: unknown): LocationCommentRecord {
  const item = object(value);
  return {
    id: readId(item.id),
    user_id: item.user_id === null ? null : readId(item.user_id),
    author_name: text(item.author_name),
    title: text(item.title),
    body: text(item.body),
    created_at: text(item.created_at),
    has_image: item.has_image === true,
    image_url: nullableText(item.image_url),
  };
}

function page<T>(value: unknown, parse: (item: unknown) => T): Page<T> {
  const result = object(value);
  return {
    items: array(result.items, parse),
    page: number(result.page),
    page_size: number(result.page_size),
    total: number(result.total),
  };
}

export function toFishingLocation(item: LocationRecord) {
  return {
    id: item.id,
    name: item.name,
    latitude: item.latitude,
    longitude: item.longitude,
    waterType: item.water_type,
    targetSpecies: item.target_species.map(({ name }) => name),
    targetSpeciesIds: item.target_species.map(({ id }) => id),
    recommendedSeason: item.recommended_season,
    recommendedTimeOfDay: item.recommended_time_of_day,
    durationMinutes: item.duration_minutes,
    difficulty: item.difficulty,
    recommendedFisherCount: item.recommended_fisher_count,
    equipmentBait: item.equipment_bait,
    techniqueSteps: item.technique_steps,
    tags: item.tags.map(({ code }) => code),
    author: item.author_id
      ? (item.author_name ?? "Autor nije dostupan")
      : "Obrisani korisnik",
    authorId: item.author_name ? item.author_id : null,
    imagePreviewUrl: item.image_url ?? undefined,
    rating: item.average_rating ?? 0,
    ratingCount: item.rating_count,
    favoriteCount: item.favorite_count,
    commentCount: item.comment_count,
    isFavorite: item.is_favorite,
    isFollowing: item.is_following,
    myRating: item.my_rating,
    canEdit: item.can_edit,
    canDelete: item.can_delete,
    canRate: item.can_rate,
  };
}

export const fetchSpecies = fetchFishSpecies;

export async function fetchLocation(
  client: ApiClient,
  id: string,
  signal: AbortSignal,
) {
  const item = locationMutation(
    await client.request(`/api/v1/locations/${encodeURIComponent(id)}`, {
      signal,
    }),
  );
  if (item.id !== id)
    throw new ApiError(
      "Podaci lokacije nisu ispravni.",
      502,
      "invalid_response",
    );
  return item;
}

export async function fetchLocations(
  client: ApiClient,
  search: string,
  waterType: string,
  pageNumber: number,
  signal?: AbortSignal,
  list: "all" | "favorites" | "following" | "popular" = "all",
  pageSize = defaultLocationPageSize,
): Promise<Page<LocationRecord>> {
  if (list === "popular") {
    const response = object(
      await client.request("/api/v1/locations/popular", { signal }),
    );
    return page(response, locationRecord);
  }
  const params = new URLSearchParams({
    page: String(pageNumber),
    page_size: String(pageSize),
  });
  if (search.trim()) params.set("search", search.trim());
  if (waterType) params.set("water_type", waterType);
  const endpoint =
    list === "favorites"
      ? "/api/v1/me/favorites"
      : list === "following"
        ? "/api/v1/me/following"
        : "/api/v1/locations";
  const response = object(
    await client.request(`${endpoint}?${params}`, { signal }),
  );
  return page(response, locationRecord);
}

export async function fetchComments(
  client: ApiClient,
  locationId: string,
  pageNumber: number,
  signal?: AbortSignal,
): Promise<Page<LocationCommentRecord>> {
  const response = object(
    await client.request(
      `/api/v1/locations/${encodeURIComponent(locationId)}/comments?page=${pageNumber}&page_size=20`,
      { signal },
    ),
  );
  return page(response, commentRecord);
}

function locationData(values: LocationFormValues) {
  return {
    name: values.name.trim(),
    latitude: coordinate(values.latitude, "latitude"),
    longitude: coordinate(values.longitude, "longitude"),
    water_type: values.waterType.trim(),
    target_species_ids: values.targetSpeciesIds,
    recommended_season: values.recommendedSeason.trim(),
    recommended_time_of_day: values.recommendedTimeOfDay.trim(),
    duration_minutes: Number(values.durationMinutes),
    difficulty: values.difficulty,
    recommended_fisher_count: Number(values.recommendedFisherCount),
    equipment_bait: values.equipmentBait.trim(),
    technique_steps: values.techniqueSteps.trim(),
    tag_codes: values.tags,
  };
}

export async function createLocation(
  client: ApiClient,
  values: LocationFormValues & { image: File },
): Promise<LocationRecord> {
  const data = locationData(values);
  const form = new FormData();
  form.set("data", JSON.stringify(data));
  form.set("image", values.image);
  const response = object(
    await client.request("/api/v1/locations", {
      method: "POST",
      body: form,
    }),
  );
  return locationRecord(response.location);
}

export async function updateLocation(
  client: ApiClient,
  locationId: string,
  values: LocationFormValues,
  initialValues: LocationFormValues,
): Promise<LocationRecord> {
  const current = locationData(values);
  const initial = locationData(initialValues);
  const data = Object.fromEntries(
    Object.entries(current).filter(([key, value]) => {
      const previous = initial[key as keyof typeof initial];
      if (Array.isArray(value) && Array.isArray(previous)) {
        return (
          value.length !== previous.length ||
          value.some((item) => !previous.some((other) => other === item))
        );
      }
      return value !== previous;
    }),
  );
  const options = values.image
    ? (() => {
        const form = new FormData();
        form.set("data", JSON.stringify(data));
        form.set("image", values.image);
        return { method: "PATCH", body: form };
      })()
    : {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      };
  const response = object(
    await client.request(
      `/api/v1/locations/${encodeURIComponent(locationId)}`,
      options,
    ),
  );
  return locationRecord(response.location);
}

function locationMutation(response: unknown): LocationRecord {
  return locationRecord(object(response).location);
}

export async function setFavorite(
  client: ApiClient,
  locationId: string,
  favorite: boolean,
): Promise<LocationRecord> {
  return locationMutation(
    await client.request(
      `/api/v1/locations/${encodeURIComponent(locationId)}/favorite`,
      { method: favorite ? "PUT" : "DELETE" },
    ),
  );
}

export async function setFollow(
  client: ApiClient,
  locationId: string,
  following: boolean,
): Promise<LocationRecord> {
  return locationMutation(
    await client.request(
      `/api/v1/locations/${encodeURIComponent(locationId)}/follow`,
      { method: following ? "PUT" : "DELETE" },
    ),
  );
}

export async function rateLocation(
  client: ApiClient,
  locationId: string,
  score: number,
): Promise<LocationRecord> {
  return locationMutation(
    await client.request(
      `/api/v1/locations/${encodeURIComponent(locationId)}/rating`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ score }),
      },
    ),
  );
}

export async function deleteLocation(
  client: ApiClient,
  locationId: string,
): Promise<void> {
  await client.request(`/api/v1/locations/${encodeURIComponent(locationId)}`, {
    method: "DELETE",
  });
}

export async function createComment(
  client: ApiClient,
  locationId: string,
  title: string,
  body: string,
  image: File | null,
) {
  const data = { title, body };
  const form = image ? new FormData() : null;
  if (form && image) {
    form.set("data", JSON.stringify(data));
    form.set("image", image);
  }
  const response = object(
    await client.request(
      `/api/v1/locations/${encodeURIComponent(locationId)}/comments`,
      form
        ? { method: "POST", body: form }
        : {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(data),
          },
    ),
  );
  if (
    typeof response.email_queued !== "boolean" ||
    typeof response.email_expected !== "boolean"
  ) {
    throw new ApiError(
      "Odgovor servera nije ispravan.",
      502,
      "invalid_response",
    );
  }
  return {
    comment: commentRecord(response.comment),
    emailQueued: response.email_queued,
    emailExpected: response.email_expected,
  };
}
