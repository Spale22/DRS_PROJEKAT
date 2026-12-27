import {
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import type { ApiClient } from "../../shared/api/client";
import { authorKeys, locationsRoot } from "../../shared/queryKeys";
import { defaultLocationPageSize } from "./locationOptions";
import {
  createComment,
  createLocation,
  deleteLocation,
  fetchComments,
  fetchLocations,
  fetchSpecies,
  rateLocation,
  setFavorite,
  setFollow,
  updateLocation,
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
  species: [...locationsRoot, "species"] as const,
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

export function useSpecies(client: ApiClient, enabled: boolean) {
  return useQuery({
    queryKey: locationKeys.species,
    queryFn: ({ signal }) => fetchSpecies(client, signal),
    enabled,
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
    onSuccess: (location) =>
      refreshLocationAndRankings(queryClient, location.author_id),
  });
}

export function useSetFavorite(client: ApiClient) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      locationId,
      favorite,
    }: {
      locationId: string;
      favorite: boolean;
    }) => setFavorite(client, locationId, favorite),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: locationKeys.all }),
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
