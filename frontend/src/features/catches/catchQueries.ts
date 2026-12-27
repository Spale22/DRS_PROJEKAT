import { useQuery, useQueryClient } from "@tanstack/react-query";
import { fishSpeciesQuery } from "../../shared/api/catalogs";
import { adminKeys, authorKeys, catchKeys } from "../../shared/queryKeys";
import { useAuth } from "../auth/authContext";
import { fetchLocationCatches, fetchMine, fetchRecord } from "./catchesApi";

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
    ...fishSpeciesQuery(client, sessionKey),
    retry: false,
  });
}

export function useRefreshCatches() {
  const cache = useQueryClient();
  const { sessionKey } = useAuth();
  return (locationId: string, replacedImageId?: string) => {
    if (replacedImageId) {
      void cache.resetQueries({
        queryKey: catchKeys.image(replacedImageId, sessionKey),
        exact: true,
      });
    }
    const keys = [
      catchKeys.location(locationId),
      catchKeys.record(locationId),
      catchKeys.mine,
      adminKeys.statistics,
      authorKeys.all,
    ] as const;
    for (const queryKey of keys) {
      const filters = { queryKey };
      void cache
        .cancelQueries(filters)
        .then(() => cache.invalidateQueries(filters));
    }
  };
}
