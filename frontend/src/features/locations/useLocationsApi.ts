import {
  useMutation,
  useMutationState,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import type { ApiClient } from "../../shared/api/client";
import { authorKeys, locationsRoot } from "../../shared/queryKeys";
import { announceLocationImage } from "./announceLocationImage";
import { defaultLocationPageSize } from "./locationOptions";
import {
  createComment,
  createLocation,
  deleteLocation,
  fetchComments,
  fetchLocations,
  rateLocation,
  setFavorite,
  setFollow,
  updateLocation,
  type LocationRecord,
  type Page,
} from "./locationsApi";

export const locationKeys = {
  all: locationsRoot,
  list: (
    search: string,
    waterType: string,
    page: number,
    list: "all" | "favorites" | "following" | "popular",
    pageSize = defaultLocationPageSize,
  ) =>
    [
      ...locationsRoot,
      "list",
      search,
      waterType,
      page,
      list,
      ...(pageSize === defaultLocationPageSize || list === "popular"
        ? []
        : [pageSize]),
    ] as const,
  comments: (locationId: string | null) =>
    [...locationsRoot, "comments", locationId] as const,
};

export function useLocations(
  client: ApiClient,
  search: string,
  waterType: string,
  page: number,
  enabled: boolean,
  list: "all" | "favorites" | "following" | "popular" = "all",
  retainSearchResults = false,
  pageSize = defaultLocationPageSize,
) {
  const queryKey = locationKeys.list(search, waterType, page, list, pageSize);
  return useQuery({
    queryKey,
    queryFn: ({ signal }) =>
      fetchLocations(client, search, waterType, page, signal, list, pageSize),
    enabled,
    placeholderData: retainSearchResults
      ? (previousData, previousQuery) => {
          const key = previousQuery?.queryKey;
          return key?.[3] === waterType &&
            key[4] === page &&
            key[5] === list &&
            key[6] === queryKey[6]
            ? previousData
            : undefined;
        }
      : undefined,
  });
}

export function useLocationComments(
  client: ApiClient,
  locationId: string | null,
  page: number,
  enabled: boolean,
) {
  return useQuery({
    queryKey: [...locationKeys.comments(locationId), page],
    queryFn: ({ signal }) =>
      fetchComments(client, locationId ?? "", page, signal),
    enabled: enabled && locationId !== null,
  });
}

function refreshLocationAndRankings(
  cache: QueryClient,
  authorId: string | null,
) {
  return Promise.all([
    cache.invalidateQueries({ queryKey: locationKeys.all }),
    cache.invalidateQueries({ queryKey: authorKeys.top }),
    authorId &&
      cache.invalidateQueries({ queryKey: authorKeys.profile(authorId) }),
  ]);
}

export function useCreateLocation(client: ApiClient) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (values: Parameters<typeof createLocation>[1]) =>
      createLocation(client, values),
    onSuccess: (location) =>
      refreshLocationAndRankings(queryClient, location.author_id),
  });
}

export function useUpdateLocation(client: ApiClient) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      locationId,
      values,
      initialValues,
    }: {
      locationId: string;
      values: Parameters<typeof updateLocation>[2];
      initialValues: Parameters<typeof updateLocation>[3];
    }) => updateLocation(client, locationId, values, initialValues),
    onSuccess: (location, { locationId, values }) => {
      if (values.image) announceLocationImage(queryClient, locationId);
      return refreshLocationAndRankings(queryClient, location.author_id);
    },
  });
}

const favoriteMutationKey = [...locationsRoot, "favorite-write"] as const;
type FavoriteWrite = { locationId: string; favorite: boolean };

export function favoriteIsPending(cache: QueryClient, locationId: string) {
  return (
    cache.isMutating({
      mutationKey: favoriteMutationKey,
      exact: true,
      predicate: (mutation) =>
        (mutation.state.variables as FavoriteWrite | undefined)?.locationId ===
        locationId,
    }) > 0
  );
}

export function usePendingFavoriteIds() {
  const ids = useMutationState({
    filters: {
      mutationKey: favoriteMutationKey,
      exact: true,
      status: "pending",
    },
    select: (mutation) =>
      (mutation.state.variables as FavoriteWrite | undefined)?.locationId,
  });
  return new Set(ids.filter((id): id is string => id !== undefined));
}

export function useSetFavorite(client: ApiClient) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: favoriteMutationKey,
    mutationFn: ({ locationId, favorite }: FavoriteWrite) =>
      setFavorite(client, locationId, favorite),
    onSuccess: async (location, { locationId }) => {
      // Cancel reads started before the write and keep the confirmed pressed
      // state, even if the follow-up fetch fails.
      const cache = queryClient.getQueryCache();
      const queries = cache
        .findAll({ queryKey: locationKeys.all })
        .filter(
          ({ queryKey }) =>
            queryKey[1] === "list" ||
            (queryKey[1] === "detail" && queryKey[2] === locationId),
        );
      await queryClient.cancelQueries({
        predicate: (query) => queries.includes(query),
      });
      const confirmed = (previous: LocationRecord): LocationRecord => ({
        ...previous,
        is_favorite: location.is_favorite,
        favorite_count: location.favorite_count,
      });
      for (const query of queries) {
        // A session reset may have removed the old query while canceling reads.
        if (cache.find({ queryKey: query.queryKey, exact: true }) !== query)
          continue;
        if (query.queryKey[1] === "list") {
          queryClient.setQueryData<Page<LocationRecord>>(
            query.queryKey,
            (previous) =>
              previous && {
                ...previous,
                items: previous.items.map((item) =>
                  item.id === locationId ? confirmed(item) : item,
                ),
              },
          );
        } else {
          queryClient.setQueryData<LocationRecord>(
            query.queryKey,
            (previous) => (previous ? confirmed(previous) : undefined),
          );
        }
      }
      await queryClient.invalidateQueries({ queryKey: locationKeys.all });
    },
  });
}

export function useSetFollow(client: ApiClient) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      locationId,
      following,
    }: {
      locationId: string;
      following: boolean;
    }) => setFollow(client, locationId, following),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: locationKeys.all }),
  });
}

export function useRateLocation(client: ApiClient) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      locationId,
      score,
    }: {
      locationId: string;
      score: number;
    }) => rateLocation(client, locationId, score),
    onSuccess: (location) =>
      refreshLocationAndRankings(queryClient, location.author_id),
  });
}

export function useDeleteLocation(client: ApiClient) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      locationId,
    }: {
      locationId: string;
      authorId: string | null;
    }) => deleteLocation(client, locationId),
    onSuccess: (_, { authorId }) =>
      refreshLocationAndRankings(queryClient, authorId),
  });
}

export function useCreateComment(client: ApiClient) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      locationId,
      title,
      body,
      image,
    }: {
      locationId: string;
      title: string;
      body: string;
      image: File | null;
    }) => createComment(client, locationId, title, body, image),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: locationKeys.all }),
  });
}
