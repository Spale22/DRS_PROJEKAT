import { useState, type Dispatch, type SetStateAction } from 'react'
import { createTheme, ThemeProvider } from '@mui/material/styles'
import Snackbar from '@mui/material/Snackbar'
import { Link, useNavigate } from 'react-router-dom'
import { SiteFooter, SiteHeader } from '../../shared/layout/SiteChrome'
import { theme } from '../../shared/theme/theme'
import { LocationDetailsDialog } from './LocationDetailsDialog'
import { LocationExplorer } from './LocationExplorer'
import { LocationForm } from './LocationForm'
import { useLocationFilters } from './useLocationFilters'
import type { FishingLocation, LocationFormValues } from './locationTypes'

const serif = "Georgia, 'Times New Roman', serif"
const locationsTheme = createTheme(theme, {
  shape: { borderRadius: 12 },
  typography: {
    fontFamily: 'system-ui, sans-serif',
    h4: { fontFamily: serif },
    h5: { fontFamily: serif },
    h6: { fontFamily: serif },
    button: { textTransform: 'none' },
  },
  components: {
    MuiPaper: { styleOverrides: { root: { backgroundColor: '#fbfaf5' } } },
  },
})

type Props = {
  page: 'browse' | 'create'
  active: boolean
  locations: FishingLocation[]
  setLocations: Dispatch<SetStateAction<FishingLocation[]>>
  selectedLocation: FishingLocation | null
  setSelectedLocation: (location: FishingLocation | null) => void
  favorites: string[]
  toggleFavorite: (id: string) => void
}

export default function LocationsAppContent({
  page,
  active,
  locations,
  setLocations,
  selectedLocation,
  setSelectedLocation,
  favorites,
  toggleFavorite: toggle,
}: Props) {
  const navigate = useNavigate()
  const [userRatings, setUserRatings] = useState<Record<string, number>>({})
  const [commentText, setCommentText] = useState('')
  const [comments, setComments] = useState<Record<string, string[]>>({})
  const [notice, setNotice] = useState('')
  const [mapSelectedId, setMapSelectedId] = useState<string | undefined>(
    selectedLocation?.id ?? locations[0]?.id,
  )
  const {
    search,
    setSearch,
    waterFilter,
    setWaterFilter,
    filteredLocations,
  } = useLocationFilters(locations)

  function toggleFavorite(locationId: string) {
    toggle(locationId)
    setNotice('Omiljene lokacije rade samo lokalno u ovom demo prikazu.')
  }

  function addLocation(values: LocationFormValues) {
    const location: FishingLocation = {
      id: `local-${Date.now()}`,
      name: values.name.trim(),
      latitude: Number(values.latitude),
      longitude: Number(values.longitude),
      waterType: values.waterType.trim(),
      targetSpecies: values.targetSpecies
        .split(',')
        .map((species) => species.trim())
        .filter(Boolean),
      recommendedSeason: values.recommendedSeason.trim(),
      recommendedTimeOfDay: values.recommendedTimeOfDay.trim(),
      durationMinutes: Number(values.durationMinutes),
      difficulty: values.difficulty,
      recommendedFisherCount: Number(values.recommendedFisherCount),
      equipmentBait: values.equipmentBait.trim(),
      techniqueSteps: values.techniqueSteps.trim(),
      tags: values.tags,
      author: 'Ti (lokalni demo)',
      imagePreviewUrl: values.image ? URL.createObjectURL(values.image) : undefined,
      rating: 0,
      ratingCount: 0,
      favoriteCount: 0,
      commentCount: 0,
    }
    setLocations((current) => [location, ...current])
    setSearch('')
    setWaterFilter('Sve vode')
    navigate('/lokacije')
    setNotice('Lokacija je dodata samo u trenutno otvorenoj sesiji.')
  }

  function addComment() {
    if (!selectedLocation || !commentText.trim()) return
    setComments((current) => ({
      ...current,
      [selectedLocation.id]: [
        ...(current[selectedLocation.id] ?? []),
        commentText.trim(),
      ],
    }))
    setCommentText('')
    setNotice('Komentar je dodat samo u trenutno otvorenoj sesiji.')
  }

  function updateRating(locationId: string, value: number | null) {
    if (value === null) return
    setUserRatings((current) => ({ ...current, [locationId]: value }))
    setNotice('Ocena je sačuvana samo lokalno u ovom demo prikazu.')
  }

  return (
    <ThemeProvider theme={locationsTheme}>
      <div className="angler-page" hidden={!active}>
        <SiteHeader
          current={page === 'browse' ? 'locations' : 'create'}
          action={
            <Link className="join-button" to="/dodaj">
              + Dodaj lokaciju
            </Link>
          }
        />
        <div className="notice-strip">
          <span className="notice-dot" /> Demo prikaz: izmene su privremene. API
          i prijava još nisu povezani.
        </div>

        <main className="locations-main" id={active ? 'main' : undefined}>
          {page === 'browse' ? (
            <>
              <div className="section-heading">
                <div>
                  <div className="eyebrow">
                    <span className="eyebrow-line" /> MESTA VREDNA ZABACIVANJA
                  </div>
                  <h1>
                    Pronađi svoj <em>mir uz vodu.</em>
                  </h1>
                  <p>
                    Istraži proverena mesta, savete ribolovaca i uslove za
                    sledeći izlazak.
                  </p>
                </div>
              </div>
              <LocationExplorer
                favorites={favorites}
                filteredLocations={filteredLocations}
                onOpenDetails={setSelectedLocation}
                onSelectMapLocation={setMapSelectedId}
                onToggleFavorite={toggleFavorite}
                search={search}
                setSearch={setSearch}
                selectedId={mapSelectedId}
                setWaterFilter={setWaterFilter}
                waterFilter={waterFilter}
              />
            </>
          ) : (
            <LocationForm onSubmit={addLocation} />
          )}
        </main>
        <SiteFooter />
      </div>

      <LocationDetailsDialog
        addComment={addComment}
        commentText={commentText}
        comments={comments}
        favorites={favorites}
        selectedLocation={selectedLocation}
        setCommentText={setCommentText}
        setSelectedLocation={setSelectedLocation}
        toggleFavorite={toggleFavorite}
        updateRating={updateRating}
        userRatings={userRatings}
      />
      <Snackbar
        autoHideDuration={3500}
        message={notice}
        onClose={() => setNotice('')}
        open={Boolean(notice)}
      />
    </ThemeProvider>
  )
}
