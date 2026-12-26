import { ApiError, type ApiClient } from "./client";

export interface SpeciesOption {
  id: number;
  name: string;
}

export interface LocationChoice {
  id: string;
  name: string;
}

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

function list<T>(value: unknown, parse: (item: unknown) => T): T[] {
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

export async function fetchFishSpecies(
  client: ApiClient,
  signal?: AbortSignal,
): Promise<SpeciesOption[]> {
  const response = object(
    await client.request("/api/v1/fish-species", { signal }),
  );
  return list(response.items, (entry) => {
    const item = object(entry);
    const rawId = item.id;
    const id =
      typeof rawId === "string" && /^\d+$/.test(rawId) ? Number(rawId) : rawId;
    if (typeof id !== "number" || !Number.isSafeInteger(id) || id <= 0) {
      throw new ApiError(
        "Odgovor servera nije ispravan.",
        502,
        "invalid_response",
      );
    }
    return { id, name: text(item.name) };
  });
}

export async function fetchLocationChoices(
  client: ApiClient,
  signal?: AbortSignal,
): Promise<LocationChoice[]> {
  const response = object(
    await client.request("/api/v1/locations?page=1&page_size=100", { signal }),
  );
  return list(response.items, (entry) => {
    const item = object(entry);
    return { id: text(item.id), name: text(item.name) };
  });
}
