import { useMemo, useState } from 'react'
import Alert from '@mui/material/Alert'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Grid from '@mui/material/Grid'
import Stack from '@mui/material/Stack'
import Typography from '@mui/material/Typography'
import { ArrowRight, Compass, Search, Waves } from 'lucide-react'
import { LocationsMap } from '../../shared/map/LocationsMap'
import { LocationCard } from './LocationCard'
import { formatCoordinates } from './locationCoordinates'
import { waterTypes } from './locationOptions'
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
  total,
  page,
  canGoBack,
  canGoForward,
  onChangePage,
  loading,
  canInteract,
  popular = false,
  emptyMessage,
  emptyActionLabel,
  onEmptyAction,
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
  total: number
  page: number
  canGoBack: boolean
  canGoForward: boolean
  onChangePage: (page: number) => void
  loading: boolean
  canInteract: boolean
  popular?: boolean
  emptyMessage: string
  emptyActionLabel?: string
  onEmptyAction: () => void
}) {
  const activeLocation =
    filteredLocations.find((location) => location.id === selectedId) ??
    filteredLocations[0]

  const [order, setOrder] = useState<string[]>([])

  const orderedLocations = useMemo(() => {
    if (popular) return filteredLocations
    const byId = new Map(filteredLocations.map((l) => [l.id, l]))
    return mergeOrder(order, filteredLocations).flatMap((id) => {
      const location = byId.get(id)
      return location ? [location] : []
    })
  }, [order, filteredLocations, popular])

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
      {!popular && <div className="locations-tools">
        <label className="search-box">
          <Search size={18} />
          <input
            aria-label="Pretraži lokacije"
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Pretraži mesto, vodu ili vrstu ribe"
            value={search}
          />
        </label>
        <div className="filter-row" role="group" aria-label="Filtriraj lokacije">
          {['Sve vode', ...waterTypes].map((type) => (
            <button
              className="filter-pill"
              aria-pressed={waterFilter === type}
              key={type}
              onClick={() => setWaterFilter(type)}
            >
              {type}
            </button>
          ))}
        </div>
      </div>}

      <Stack
        sx={{
          alignItems: 'baseline',
          flexDirection: 'row',
          justifyContent: 'space-between',
          mb: 2,
        }}
      >
        <Typography component="h2" sx={{ fontWeight: 750 }} variant="h5">
          {popular ? 'Popularne lokacije' : 'Lokacije za istraživanje'}
        </Typography>
        <Typography color="text.secondary" variant="body2">
          {total} lokacija
        </Typography>
      </Stack>

      {loading ? (
        <Alert severity="info" role="status">Učitavanje lokacija…</Alert>
      ) : filteredLocations.length === 0 ? (
        <Alert
          action={emptyActionLabel && <Button color="inherit" onClick={onEmptyAction}>{emptyActionLabel}</Button>}
          severity="info"
        >
          {emptyMessage}
        </Alert>
      ) : (
        <Grid container spacing={2.5}>
          <Grid size={{ xs: 12, md: 6 }}>
            <Grid container spacing={2}>
              {orderedLocations.map((location) => (
                <Grid
                  key={location.id}
                  ref={(element: HTMLDivElement | null) => {
                    if (element) cardElements.current.set(location.id, element)
                    else cardElements.current.delete(location.id)
                  }}
                  size={{ xs: 12, sm: 6 }}
                  sx={{ willChange: 'transform' }}
                >
                  <LocationCard
                    canInteract={canInteract}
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
                maxHeight: { md: 'calc(100vh - 112px)' },
                overflow: 'hidden',
                '& .real-map': {
                  height: 'auto !important',
                  minHeight: '0 !important',
                  width: '100%',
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
                      {formatCoordinates(activeLocation.latitude, activeLocation.longitude)}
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
        </Grid>
      )}
      {!loading && (total > 0 || canGoBack) && (
        <Stack sx={{ alignItems: 'center', flexDirection: 'row', justifyContent: 'center', gap: 2, mt: 3 }}>
          <Button disabled={!canGoBack} onClick={() => onChangePage(page - 1)}>
            Prethodna
          </Button>
          <Typography aria-live="polite" variant="body2">
            Stranica {page} · {total} lokacija
          </Typography>
          <Button disabled={!canGoForward} onClick={() => onChangePage(page + 1)}>
            Sledeća
          </Button>
        </Stack>
      )}
    </>
  )
}
