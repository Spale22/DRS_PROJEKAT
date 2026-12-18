import { useEffect, useState } from 'react'
import {
  BrowserRouter,
  Navigate,
  useLocation,
} from 'react-router-dom'
import { appConfig } from './app/config'
import { HomeContent } from './features/home/HomeContent'
import { RegisterPage } from './features/auth/RegisterPage'
import { demoLocations } from './features/locations/demoLocations'
import type { FishingLocation } from './features/locations/locationTypes'
import LocationsAppContent from './features/locations/LocationsAppContent'

type Page = 'home' | 'browse' | 'create' | 'register'

const knownPaths = ['/', '/lokacije', '/dodaj', '/dnevnik', '/prognoza', '/registracija']

function pageFromPath(pathname: string): Page {
  if (pathname === '/registracija') return 'register'
  if (pathname === '/lokacije') return 'browse'
  if (pathname === '/dodaj') return 'create'
  return 'home'
}

function AppRoutes() {
  const { pathname } = useLocation()
  const page = pageFromPath(pathname)
  const [locations, setLocations] = useState(demoLocations)
  const [selectedLocation, setSelectedLocation] = useState<FishingLocation | null>(null)
  const [favorites, setFavorites] = useState<string[]>([])

  const toggleFavorite = (id: string) =>
    setFavorites((current) =>
      current.includes(id)
        ? current.filter((favoriteId) => favoriteId !== id)
        : [...current, id],
    )

  useEffect(() => {
    document.title = appConfig.name

    const sectionId =
      pathname === '/dnevnik'
        ? 'dnevnik'
        : pathname === '/prognoza'
          ? 'prognoza'
          : null

    const frame = requestAnimationFrame(() => {
      if (sectionId) document.getElementById(sectionId)?.scrollIntoView()
      else window.scrollTo(0, 0)
    })

    return () => cancelAnimationFrame(frame)
  }, [pathname])

  if (!knownPaths.includes(pathname)) {
    return <Navigate replace to="/" />
  }

  return (
    <>
      {page === 'register' && <RegisterPage />}
      {page === 'home' && (
        <HomeContent
          locations={locations}
          favorites={favorites}
          onToggleFavorite={toggleFavorite}
          onOpenDetails={setSelectedLocation}
        />
      )}
      {/* Ostaje montiran da se demo podaci ne izgube pri promeni stranice. */}
      <LocationsAppContent
        active={page === 'browse' || page === 'create'}
        page={page === 'create' ? 'create' : 'browse'}
        locations={locations}
        setLocations={setLocations}
        selectedLocation={page === 'register' ? null : selectedLocation}
        setSelectedLocation={setSelectedLocation}
        favorites={favorites}
        toggleFavorite={toggleFavorite}
      />
    </>
  )
}

function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  )
}

export default App
