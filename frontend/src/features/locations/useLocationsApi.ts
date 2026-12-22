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
  setFollow,
  updateLocation,
} from './locationsApi'

export const locationKeys = {
  all: ['locations'] as const,
  list: (search: string, waterType: string, page: number, list: 'all' | 'favorites' | 'following' | 'popular') =>
    ['locations', 'list', search, waterType, page, list] as const,
  comments: (locationId: string | null) => ['locations', 'comments', locationId] as const,
  species: ['locations', 'species'] as const,
}

export function useLocations(search: string, waterType: string, page: number, enabled: boolean, list: 'all' | 'favorites' | 'following' | 'popular' = 'all') {
  return useQuery({
    queryKey: locationKeys.list(search, waterType, page, list),
    queryFn: ({ signal }) => fetchLocations(search, waterType, page, signal, list),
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
    onSuccess: () => Promise.all([
      queryClient.invalidateQueries({ queryKey: locationKeys.all }),
      queryClient.invalidateQueries({ queryKey: ['authors-top'] }),
    ]),
  })
}

export function useUpdateLocation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      locationId,
      values,
      initialValues,
    }: {
      locationId: string
      values: Parameters<typeof updateLocation>[1]
      initialValues: Parameters<typeof updateLocation>[2]
    }) => updateLocation(locationId, values, initialValues),
    onSuccess: () => Promise.all([
      queryClient.invalidateQueries({ queryKey: locationKeys.all }),
      queryClient.invalidateQueries({ queryKey: ['authors-top'] }),
    ]),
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

export function useSetFollow() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ locationId, following }: { locationId: string; following: boolean }) =>
      setFollow(locationId, following),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: locationKeys.all }),
  })
}

export function useRateLocation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ locationId, score }: { locationId: string; score: number }) =>
      rateLocation(locationId, score),
    onSuccess: () => Promise.all([
      queryClient.invalidateQueries({ queryKey: locationKeys.all }),
      queryClient.invalidateQueries({ queryKey: ['authors-top'] }),
    ]),
  })
}

export function useDeleteLocation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: deleteLocation,
    onSuccess: () => Promise.all([
      queryClient.invalidateQueries({ queryKey: locationKeys.all }),
      queryClient.invalidateQueries({ queryKey: ['authors-top'] }),
    ]),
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
