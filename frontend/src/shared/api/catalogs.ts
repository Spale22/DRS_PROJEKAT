import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";
import { ApiError, type ApiClient } from "./client";
import { resourceId } from "./resourceId";

const species = z.object({ id: resourceId, name: z.string() });
const catalog = z.object({ items: z.array(species) });
export type SpeciesOption = z.infer<typeof species>;

export async function fetchFishSpecies(
  client: ApiClient,
  signal?: AbortSignal,
) {
  const result = catalog.safeParse(
    await client.request("/api/v1/fish-species", { signal }),
  );
  if (!result.success)
    throw new ApiError(
      "Odgovor servera nije ispravan.",
      502,
      "invalid_response",
    );
  return result.data.items;
}

export const speciesKey = ["fish-species"] as const;

export function fishSpeciesQuery(client: ApiClient, sessionKey: number) {
  return queryOptions({
    queryKey: [...speciesKey, sessionKey],
    queryFn: ({ signal }) => fetchFishSpecies(client, signal),
  });
}
