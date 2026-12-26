import { useDeferredValue, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import Alert from '@mui/material/Alert'
import Button from '@mui/material/Button'
import Snackbar from '@mui/material/Snackbar'
import { createTheme, ThemeProvider } from '@mui/material/styles'
import { useLocation, useNavigate } from 'react-router-dom'
import { locationIdFromPath } from '../../app/pageRoutes'
import { AuthorAction } from '../auth/AuthNavigation'
import { useAuth } from '../auth/authContext'
import { SiteFooter, SiteHeader } from '../../shared/layout/SiteChrome'
import { ApiError } from '../../shared/api/client'
import { theme } from '../../shared/theme/theme'
import { LocationDetailsDialog } from './LocationDetailsDialog'
import { LocationCatches } from '../catches/LocationCatches'
import { LocationExplorer } from './LocationExplorer'
import { LocationForm } from './LocationForm'
import {
  fetchLocation,
  toFishingLocation,
  type LocationRecord,
  type Page,
} from './locationsApi'
import {
  locationKeys,
  useCreateComment,
  useCreateLocation,
  useDeleteLocation,
  useLocationComments,
  useLocations,
  useRateLocation,
  useSetFavorite,
  useSetFollow,
  useSpecies,
  useUpdateLocation,
} from './useLocationsApi'
import type { FishingLocation, LocationFormErrors, LocationFormValues } from './locationTypes'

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
}

function errorMessage(error: unknown) {
  return error instanceof ApiError
    ? error.message
    : 'Radnja nije uspela. Pokušajte ponovo.'
}

function formErrors(error: unknown): LocationFormErrors | false {
  if (!(error instanceof ApiError)) return false
  const names: Record<string, keyof LocationFormValues> = {
    name: 'name', latitude: 'latitude', longitude: 'longitude', water_type: 'waterType',
    target_species_ids: 'targetSpeciesIds', recommended_season: 'recommendedSeason',
    recommended_time_of_day: 'recommendedTimeOfDay', duration_minutes: 'durationMinutes',
    difficulty: 'difficulty', recommended_fisher_count: 'recommendedFisherCount',
    equipment_bait: 'equipmentBait', technique_steps: 'techniqueSteps',
    tag_codes: 'tags', tags: 'tags', image: 'image',
  }
  const errors: LocationFormErrors = {}
  for (const [field, message] of Object.entries(error.fields)) {
    if (names[field]) errors[names[field]] = message
  }
  return Object.keys(errors).length ? errors : false
}

function formValues(location: FishingLocation): LocationFormValues {
  return {
    name: location.name,
    latitude: String(location.latitude),
    longitude: String(location.longitude),
    waterType: location.waterType,
    targetSpeciesIds: location.targetSpeciesIds ?? [],
    recommendedSeason: location.recommendedSeason,
    recommendedTimeOfDay: location.recommendedTimeOfDay,
    durationMinutes: String(location.durationMinutes),
    difficulty: location.difficulty,
    recommendedFisherCount: String(location.recommendedFisherCount),
    equipmentBait: location.equipmentBait,
    techniqueSteps: location.techniqueSteps,
    tags: location.tags,
    image: null,
  }
}

export default function LocationsAppContent({ page, active }: Props) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const auth = useAuth()
  const detailId = locationIdFromPath(useLocation().pathname)
  const [listSelection, setListSelection] = useState<string | null>(null)
  const selectedId = active ? detailId ?? listSelection : null
  const [editingLocation, setEditingLocation] = useState<FishingLocation | null>(null)
  const [mapSelectedId, setMapSelectedId] = useState<string | undefined>()
  const [commentPage, setCommentPage] = useState(1)
  const [notice, setNotice] = useState('')
  const [pageNumber, setPageNumber] = useState(1)
  const [search, setSearch] = useState('')
  const [waterFilter, setWaterFilter] = useState('Sve vode')
  const [list, setList] = useState<'all' | 'favorites' | 'following' | 'popular'>('all')
  const canInteract = auth.user?.role === 'fisher' || auth.user?.role === 'author'
  const enabled = active && auth.status === 'authenticated'
  const speciesQuery = useSpecies(auth.client, enabled && (page === 'create' || editingLocation !== null))
  const deferredSearch = useDeferredValue(search)
  const locationsQuery = useLocations(auth.client, deferredSearch, waterFilter === 'Sve vode' ? '' : waterFilter,
    pageNumber, enabled && page === 'browse' && !detailId, list)
  const detail = useQuery({
    queryKey: [...locationKeys.all, 'detail', detailId],
    queryFn: ({ signal }) => fetchLocation(auth.client, detailId!, signal),
    enabled: enabled && !!detailId,
    retry: false,
  })
  const detailReady = detail.isSuccess && (detail.isFetchedAfterMount || !detail.isFetching)
  const commentsQuery = useLocationComments(auth.client, selectedId, commentPage,
    enabled && page === 'browse' && (!detailId || detailReady))
  const createMutation = useCreateLocation(auth.client)
  const updateMutation = useUpdateLocation(auth.client)
  const favoriteMutation = useSetFavorite(auth.client)
  const followMutation = useSetFollow(auth.client)
  const ratingMutation = useRateLocation(auth.client)
  const commentMutation = useCreateComment(auth.client)
  const deleteMutation = useDeleteLocation(auth.client)

  const locations = (locationsQuery.data?.items ?? []).map(toFishingLocation)
  const selectedLocation: FishingLocation | null = detailId
    ? detailReady ? toFishingLocation(detail.data) : null
    : locations.find((location) => location.id === selectedId) ?? null
  const favoriteIds = locations.filter((location) => location.isFavorite).map((location) => location.id)

  function closeDetails() {
    setListSelection(null)
    setCommentPage(1)
    if (detailId) navigate('/locations', { replace: true })
  }

  function restoreValidPage() {
    const result = queryClient.getQueryData<Page<LocationRecord>>(
      locationKeys.list(deferredSearch, waterFilter === 'Sve vode' ? '' : waterFilter, pageNumber, list),
    )
    if (!result) return
    const lastPage = Math.max(1, Math.ceil(result.total / result.page_size))
    if (pageNumber > lastPage) setPageNumber(lastPage)
  }

  async function addLocation(values: LocationFormValues) {
    if (!values.image) return false
    try {
      await createMutation.mutateAsync({
        ...values,
        image: values.image,
      })
      setSearch('')
      setWaterFilter('Sve vode')
      setList('all')
      setPageNumber(1)
      setNotice('Lokacija je uspešno objavljena.')
      navigate('/locations')
      return true
    } catch (error) {
      setNotice(errorMessage(error))
      return formErrors(error)
    }
  }

  function findLocation(locationId: string) {
    if (selectedLocation?.id === locationId) return selectedLocation
    return locations.find((item) => item.id === locationId)
  }

  async function toggleFavorite(locationId: string) {
    const location = findLocation(locationId)
    if (!location) return
    try {
      await favoriteMutation.mutateAsync({
        locationId,
        favorite: !location.isFavorite,
      })
      restoreValidPage()
    } catch (error) {
      setNotice(errorMessage(error))
    }
  }

  async function toggleFollow(locationId: string) {
    const location = findLocation(locationId)
    if (!location) return
    try {
      await followMutation.mutateAsync({ locationId, following: !location.isFollowing })
      restoreValidPage()
    } catch (error) {
      setNotice(errorMessage(error))
    }
  }

  async function saveLocationChanges(values: LocationFormValues) {
    if (!editingLocation) return false
    try {
      await updateMutation.mutateAsync({
        locationId: editingLocation.id,
        values,
        initialValues: formValues(editingLocation),
      })
      setEditingLocation(null)
      setNotice('Izmene lokacije su sačuvane.')
      return true
    } catch (error) {
      setNotice(errorMessage(error))
      return formErrors(error)
    }
  }

  async function updateRating(locationId: string, value: number | null) {
    if (value === null) return
    try {
      await ratingMutation.mutateAsync({ locationId, score: value })
      setNotice('Ocena je sačuvana.')
    } catch (error) {
      setNotice(errorMessage(error))
    }
  }

  async function addComment(title: string, body: string, image: File | null) {
    if (!selectedId) return false
    try {
      const result = await commentMutation.mutateAsync({
        locationId: selectedId,
        title, body, image,
      })
      setCommentPage(1)
      setNotice(!result.emailExpected || result.emailQueued
        ? 'Komentar je objavljen.'
        : 'Komentar je objavljen, ali obaveštenje autoru nije zakazano.')
      return true
    } catch (error) {
      setNotice(errorMessage(error))
      return false
    }
  }

  async function deleteSelectedLocation() {
    if (!selectedId) return
    try {
      await deleteMutation.mutateAsync({ locationId: selectedId, authorId: selectedLocation?.authorId ?? null })
      restoreValidPage()
      closeDetails()
      setNotice('Lokacija je obrisana.')
    } catch (error) {
      setNotice(errorMessage(error))
    }
  }

  const currentPage = locationsQuery.data?.page ?? pageNumber
  const total = locationsQuery.data?.total ?? 0
  const pageSize = locationsQuery.data?.page_size ?? 20
  const hasLocationFilters = Boolean(search.trim() || waterFilter !== 'Sve vode')
  const emptyMessage = list === 'favorites'
    ? hasLocationFilters
      ? 'Nema omiljenih lokacija koje odgovaraju filterima.'
      : 'Još nema lokacija u omiljenim.'
    : list === 'following'
      ? hasLocationFilters
        ? 'Nema praćenih lokacija koje odgovaraju filterima.'
        : 'Još ne pratiš nijednu lokaciju.'
      : list === 'popular'
        ? 'Trenutno nema popularnih lokacija.'
        : hasLocationFilters
          ? 'Nema lokacija koje odgovaraju pretrazi. Pokušaj sa drugim pojmom ili ukloni filter.'
          : 'Još nema objavljenih lokacija.'
  const emptyActionLabel = list !== 'all'
    ? 'Prikaži sve lokacije'
    : hasLocationFilters
      ? 'Ukloni filtere'
      : undefined

  return (
    <ThemeProvider theme={locationsTheme}>
      <div className="angler-page" hidden={!active}>
        <SiteHeader action={<AuthorAction />} />
        <div className="notice-strip">
          <span className="notice-dot" />
          Istraži mesta za ribolov.
        </div>

        <main className="locations-main" id={active ? 'main' : undefined}>
          {detailId ? (
            <>
              <h1>Detalji lokacije</h1>
              {detail.isError ? <Alert severity="error" action={<>
                <Button onClick={() => void detail.refetch()}>Pokušaj ponovo</Button>
                <Button onClick={closeDetails}>Zatvori</Button>
              </>}>{errorMessage(detail.error)}</Alert>
                : !detailReady && <p role="status">Učitavanje lokacije…</p>}
            </>
          ) : page === 'browse' && editingLocation ? (
            <>
              {speciesQuery.isError && (
                <Alert
                  action={<Button onClick={() => void speciesQuery.refetch()}>Pokušaj ponovo</Button>}
                  severity="error"
                >
                  {errorMessage(speciesQuery.error)}
                </Alert>
              )}
              <LocationForm
                key={editingLocation.id}
                existingImageUrl={editingLocation.imagePreviewUrl}
                initialValues={formValues(editingLocation)}
                onCancel={() => setEditingLocation(null)}
                onSubmit={saveLocationChanges}
                requireImage={false}
                speciesOptions={speciesQuery.data ?? []}
                submitting={updateMutation.isPending || speciesQuery.isPending}
              />
            </>
          ) : page === 'browse' ? (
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
              <div className="filter-row location-list-selector" role="group" aria-label="Izbor liste lokacija">
                <button className="filter-pill" aria-pressed={list === 'all'} onClick={() => { setList('all'); setPageNumber(1) }}>Sve lokacije</button>
                <button className="filter-pill" aria-pressed={list === 'popular'} onClick={() => { setList('popular'); setPageNumber(1) }}>Popularne</button>
                {canInteract && <>
                  <button className="filter-pill" aria-pressed={list === 'favorites'} onClick={() => { setList('favorites'); setPageNumber(1) }}>Moje omiljene</button>
                  <button className="filter-pill" aria-pressed={list === 'following'} onClick={() => { setList('following'); setPageNumber(1) }}>Moje praćene</button>
                </>}
              </div>
              {locationsQuery.isError ? (
                <Alert
                  action={<Button onClick={() => void locationsQuery.refetch()}>Pokušaj ponovo</Button>}
                  severity="error"
                >
                  {errorMessage(locationsQuery.error)}
                </Alert>
              ) : (
                <LocationExplorer
                  canInteract={canInteract}
                  canGoBack={currentPage > 1}
                  canGoForward={currentPage * pageSize < total}
                  filteredLocations={locations}
                  favorites={favoriteIds}
                  loading={locationsQuery.isPending || locationsQuery.isFetching}
                  onChangePage={setPageNumber}
                  onOpenDetails={(location) => {
                    setListSelection(location.id)
                    setCommentPage(1)
                  }}
                  onSelectMapLocation={setMapSelectedId}
                  onToggleFavorite={(id) => void toggleFavorite(id)}
                  page={currentPage}
                  popular={list === 'popular'}
                  emptyMessage={emptyMessage}
                  emptyActionLabel={emptyActionLabel}
                  onEmptyAction={() => {
                    if (list !== 'all') setList('all')
                    setSearch('')
                    setWaterFilter('Sve vode')
                    setPageNumber(1)
                  }}
                  search={search}
                  selectedId={mapSelectedId}
                  setSearch={(value) => {
                    setSearch(value)
                    setPageNumber(1)
                  }}
                  setWaterFilter={(value) => {
                    setWaterFilter(value)
                    setPageNumber(1)
                  }}
                  total={total}
                  waterFilter={waterFilter}
                />
              )}
            </>
          ) : (
            <>
              {speciesQuery.isError && (
                <Alert
                  action={
                    <>
                      <Button onClick={() => void speciesQuery.refetch()}>Pokušaj ponovo</Button>
                      <Button onClick={() => navigate('/locations')}>Nazad na lokacije</Button>
                    </>
                  }
                  severity="error"
                >
                  {errorMessage(speciesQuery.error)}
                </Alert>
              )}
              <LocationForm
                onSubmit={addLocation}
                speciesOptions={speciesQuery.data ?? []}
                submitting={createMutation.isPending || speciesQuery.isPending}
              />
            </>
          )}
        </main>
        <SiteFooter />
      </div>

      <LocationDetailsDialog
        key={selectedLocation?.id ?? 'no-location'}
        addComment={addComment}
        catchesContent={enabled && selectedLocation
          ? <LocationCatches key={selectedLocation.id} location={{ id: selectedLocation.id, name: selectedLocation.name }} />
          : null}
        canInteract={canInteract}
        followSubmitting={followMutation.isPending}
        commentError={commentsQuery.isError ? errorMessage(commentsQuery.error) : null}
        commentSubmitting={commentMutation.isPending}
        commentPage={commentPage}
        commentPageSize={commentsQuery.data?.page_size ?? 20}
        commentTotal={commentsQuery.data?.total ?? 0}
        comments={commentsQuery.data?.items ?? []}
        commentsLoading={commentsQuery.isPending}
        deleteSubmitting={deleteMutation.isPending}
        favorites={selectedLocation?.isFavorite ? [selectedLocation.id] : []}
        onDelete={() => void deleteSelectedLocation()}
        onEdit={() => {
          if (selectedLocation) {
            setEditingLocation(selectedLocation)
            closeDetails()
          }
        }}
        ratingSubmitting={ratingMutation.isPending}
        selectedLocation={selectedLocation}
        setCommentPage={setCommentPage}
        setSelectedLocation={closeDetails}
        toggleFavorite={(id) => void toggleFavorite(id)}
        toggleFollow={(id) => void toggleFollow(id)}
        updateRating={(id, value) => void updateRating(id, value)}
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
