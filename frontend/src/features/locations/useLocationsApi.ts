import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createComment,
  createLocation,
  deleteLocation,
  fetchComments,
  fetchLocations,
  fetchSpecies,
  rateLocation,
  setFavorite,
  updateLocation,
} from './locationsApi'

const locationKeys = {
  all: ['locations'] as const,
  list: (search: string, waterType: string, page: number, favoritesOnly: boolean) =>
    ['locations', 'list', search, waterType, page, favoritesOnly] as const,
  comments: (locationId: string | null) => ['locations', 'comments', locationId] as const,
  species: ['locations', 'species'] as const,
}

export function useLocations(search: string, waterType: string, page: number, enabled: boolean, favoritesOnly = false) {
  return useQuery({
    queryKey: locationKeys.list(search, waterType, page, favoritesOnly),
    queryFn: ({ signal }) => fetchLocations(search, waterType, page, signal, favoritesOnly),
    enabled,
  })
}

export function useSpecies(enabled: boolean) {
  return useQuery({
    queryKey: locationKeys.species,
    queryFn: ({ signal }) => fetchSpecies(signal),
    enabled,
  })
}

export function useLocationComments(locationId: string | null, page: number, enabled: boolean) {
  return useQuery({
    queryKey: [...locationKeys.comments(locationId), page],
    queryFn: ({ signal }) => fetchComments(locationId ?? '', page, signal),
    enabled: enabled && locationId !== null,
  })
}

export function useCreateLocation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: createLocation,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: locationKeys.all }),
  })
}

export function useUpdateLocation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      locationId,
      values,
    }: {
      locationId: string
      values: Parameters<typeof updateLocation>[1]
    }) => updateLocation(locationId, values),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: locationKeys.all }),
  })
}

export function useSetFavorite() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ locationId, favorite }: { locationId: string; favorite: boolean }) =>
      setFavorite(locationId, favorite),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: locationKeys.all }),
  })
}

export function useRateLocation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ locationId, score }: { locationId: string; score: number }) =>
      rateLocation(locationId, score),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: locationKeys.all }),
  })
}

export function useDeleteLocation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: deleteLocation,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: locationKeys.all }),
  })
}

export function useCreateComment() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ locationId, title, body, image }: {
      locationId: string; title: string; body: string; image: File | null
    }) => createComment(locationId, title, body, image),
    onSuccess: async (_comment, variables) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: locationKeys.comments(variables.locationId) }),
        queryClient.invalidateQueries({ queryKey: locationKeys.all }),
      ])
    },
  })
}
