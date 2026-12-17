import { useState } from 'react'
import type { FishingLocation } from './locationTypes'
import { useFilteredLocations } from './useFilteredLocations'

export function useLocationFilters(locations: FishingLocation[]) {
  const [search, setSearch] = useState('')
  const [waterFilter, setWaterFilter] = useState('Sve vode')
  const filteredLocations = useFilteredLocations(
    locations,
    search,
    waterFilter,
    'Sve vode',
  )

  return {
    search,
    setSearch,
    waterFilter,
    setWaterFilter,
    filteredLocations,
  }
}
