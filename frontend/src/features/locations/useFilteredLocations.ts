import { useMemo } from 'react'
import type { FishingLocation } from './locationTypes'

export function useFilteredLocations(
  locations: FishingLocation[],
  query: string,
  filter: string,
  allFilter: string,
) {
  return useMemo(
    () =>
      locations.filter(
        (spot) =>
          (filter === allFilter || spot.waterType === filter) &&
          `${spot.name} ${spot.waterType} ${spot.targetSpecies.join(' ')}`
            .toLocaleLowerCase('sr')
            .includes(query.trim().toLocaleLowerCase('sr')),
      ),
    [locations, query, filter, allFilter],
  )
}
