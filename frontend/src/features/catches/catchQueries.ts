import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../auth/authContext";
import {
  fetchCatchSpecies,
  fetchLocationCatches,
  fetchMine,
  fetchRecord,
} from "./catchesApi";

export const catchKeys = {
  location: (locationId: string) => ["catches", locationId] as const,
  record: (locationId: string) => ["record", locationId] as const,
  mine: ["catches", "mine"] as const,
  species: ["catch-species"] as const,
};

export function useMine(page: number) {
  const { client, user, sessionKey } = useAuth();
  return useQuery({
    queryKey: [...catchKeys.mine, user?.id, sessionKey, page],
    queryFn: ({ signal }) => fetchMine(client, user!.id, page, signal),
    enabled: !!user,
    retry: false,
  });
}
export function useLocationCatchPage(locationId: string, page: number) {
  const { client, sessionKey } = useAuth();
  return useQuery({
    queryKey: [...catchKeys.location(locationId), sessionKey, "page", page],
    queryFn: ({ signal }) =>
      fetchLocationCatches(client, locationId, page, signal),
    retry: false,
  });
}
export function useLocationRecord(locationId: string) {
  const { client, sessionKey } = useAuth();
  return useQuery({
    queryKey: [...catchKeys.record(locationId), sessionKey],
    queryFn: ({ signal }) => fetchRecord(client, locationId, signal),
    retry: false,
  });
}
export function useCatchSpecies() {
  const { client, sessionKey } = useAuth();
  return useQuery({
    queryKey: [...catchKeys.species, sessionKey],
    queryFn: ({ signal }) => fetchCatchSpecies(client, signal),
    retry: false,
  });
}

export function useRefreshCatches() {
  const cache = useQueryClient();
  return (locationId: string) => {
    const keys = [
      catchKeys.location(locationId),
      catchKeys.record(locationId),
      catchKeys.mine,
      ["admin", "statistics"],
      ["author"],
    ] as const;
    for (const queryKey of keys) {
      const filters = { queryKey };
      void cache
        .cancelQueries(filters)
        .then(() => cache.invalidateQueries(filters));
    }
  };
}
