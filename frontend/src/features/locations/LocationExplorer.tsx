import { useMemo, useState } from 'react'
import Alert from '@mui/material/Alert'
import Box from '@mui/material/Box'
import Grid from '@mui/material/Grid'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { ArrowRight, Compass, Search, Waves } from 'lucide-react'
import { LocationsMap } from '../../shared/map/LocationsMap'
import { LocationCard } from './LocationCard'
import { useFlipAnimation } from './useFlipAnimation'
import type { FishingLocation } from './locationTypes'

// Zadrži zapamćeni poredak, a nove lokacije (npr. tek dodate) stavi na početak.
function mergeOrder(order: string[], locations: FishingLocation[]) {
  const known = new Set(order)
  const fresh = locations.filter((l) => !known.has(l.id)).map((l) => l.id)
  return [...fresh, ...order]
}

export function LocationExplorer({
  filteredLocations,
  favorites,
  onToggleFavorite,
  onOpenDetails,
  selectedId,
  onSelectMapLocation,
  search,
  setSearch,
  waterFilter,
  setWaterFilter,
}: {
  filteredLocations: FishingLocation[]
  favorites: string[]
  onToggleFavorite: (id: string) => void
  onOpenDetails: (location: FishingLocation) => void
  selectedId?: string
  onSelectMapLocation: (id: string) => void
  search: string
  setSearch: (value: string) => void
  waterFilter: string
  setWaterFilter: (value: string) => void
}) {
  const activeLocation =
    filteredLocations.find((location) => location.id === selectedId) ??
    filteredLocations[0]

  const [order, setOrder] = useState<string[]>([])

  const orderedLocations = useMemo(() => {
    const byId = new Map(filteredLocations.map((l) => [l.id, l]))
    return mergeOrder(order, filteredLocations).flatMap((id) => {
      const location = byId.get(id)
      return location ? [location] : []
    })
  }, [order, filteredLocations])

  const cardElements = useFlipAnimation(orderedLocations)

  function handleSelect(id: string) {
    // Izabrana kartica ide na prvo mjesto, ostale zadržavaju trenutni međusobni poredak.
    setOrder((current) => {
      const merged = mergeOrder(current, filteredLocations)
      return [id, ...merged.filter((x) => x !== id)]
    })
    onSelectMapLocation(id)
  }

  function selectCard(location: FishingLocation) {
    handleSelect(location.id)
    onOpenDetails(location)
  }

  return (
    <>
      <div className="locations-tools">
        <label className="search-box">
          <Search size={18} />
          <input
            aria-label="Pretraži lokacije"
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Pretraži mesto, vodu ili vrstu ribe"
            value={search}
          />
        </label>
        <div className="filter-row" aria-label="Filtriraj lokacije">
          {['Sve vode', 'Reka', 'Jezero'].map((type) => (
            <button
              className={`filter-pill ${waterFilter === type ? 'active' : ''}`}
              key={type}
              onClick={() => setWaterFilter(type)}
            >
              {type}
            </button>
          ))}
        </div>
      </div>

      <Stack
        sx={{
          alignItems: 'baseline',
          flexDirection: 'row',
          justifyContent: 'space-between',
          mb: 2,
        }}
      >
        <Typography component="h2" sx={{ fontWeight: 750 }} variant="h5">
          Lokacije za istraživanje
        </Typography>
        <Typography color="text.secondary" variant="body2">
          {filteredLocations.length} lokacija
        </Typography>
      </Stack>

      {filteredLocations.length === 0 ? (
        <Alert severity="info">
          Nema lokacija koje odgovaraju pretrazi. Pokušaj sa drugim pojmom ili
          ukloni filter.
        </Alert>
      ) : (
        <Grid container spacing={2.5}>
          <Grid size={{ xs: 12, md: 6 }}>
            <Grid container spacing={2}>
              {orderedLocations.slice(0, 4).map((location) => (
                <Grid
                  key={location.id}
                  ref={(element: HTMLDivElement | null) => {
                    if (element) cardElements.current.set(location.id, element)
                    else cardElements.current.delete(location.id)
                  }}
                  size={{ xs: 6 }}
                  sx={{ willChange: 'transform' }}
                >
                  <LocationCard
                    favorite={favorites.includes(location.id)}
                    location={location}
                    onSelect={() => selectCard(location)}
                    onToggleFavorite={() => onToggleFavorite(location.id)}
                    selected={activeLocation?.id === location.id}
                  />
                </Grid>
              ))}
            </Grid>
          </Grid>

          <Grid size={{ xs: 12, md: 6 }}>
            <Box
              className="map-panel"
              sx={{
                position: { xs: 'relative', md: 'sticky' },
                top: { md: 88 },
                aspectRatio: '1 / 1',
                overflow: 'hidden',
                '& .real-map': {
                  position: 'absolute',
                  inset: 0,
                  height: '100% !important',
                  minHeight: '0 !important',
                  width: '100%',
                },
                '& .map-topline': {
                  position: 'absolute',
                  inset: '0 0 auto',
                  zIndex: 1000,
                  backgroundColor: 'rgba(251,250,245,.94)',
                },
                '& .map-selected': {
                  position: 'absolute',
                  inset: 'auto 0 0',
                  zIndex: 1000,
                  backgroundColor: 'rgba(251,250,245,.94)',
                },
              }}
            >
              <div className="map-topline">
                <span>
                  <Compass size={15} /> MAPA RIBOLOVNIH MEST
                </span>
                <span>{filteredLocations.length} LOKACIJA</span>
              </div>
              <LocationsMap
                locations={filteredLocations}
                onSelect={handleSelect}
                selectedId={activeLocation?.id}
              />
              {activeLocation && (
                <div className="map-selected">
                  <Waves size={18} />
                  <div>
                    <small>IZABRANO MESTO</small>
                    <strong>{activeLocation.name}</strong>
                    <span>
                      {activeLocation.latitude.toFixed(3)},{' '}
                      {activeLocation.longitude.toFixed(3)}
                    </span>
                  </div>
                  <button
                    aria-label="Detalji lokacije"
                    onClick={() => onOpenDetails(activeLocation)}
                  >
                    <ArrowRight size={19} />
                  </button>
                </div>
              )}
            </Box>
          </Grid>

          {orderedLocations.length > 4 && (
            <Grid size={12}>
              <Grid container spacing={2}>
                {orderedLocations.slice(4).map((location) => (
                  <Grid
                    key={location.id}
                    ref={(element: HTMLDivElement | null) => {
                      if (element) cardElements.current.set(location.id, element)
                      else cardElements.current.delete(location.id)
                    }}
                    size={{ xs: 6, sm: 4, lg: 3 }}
                    sx={{ willChange: 'transform' }}
                  >
                    <LocationCard
                      favorite={favorites.includes(location.id)}
                      location={location}
                      onSelect={() => selectCard(location)}
                      onToggleFavorite={() => onToggleFavorite(location.id)}
                      selected={activeLocation?.id === location.id}
                    />
                  </Grid>
                ))}
              </Grid>
            </Grid>
          )}
        </Grid>
      )}
    </>
  )
}