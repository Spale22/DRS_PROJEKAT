import { useEffect, useState } from 'react'
import {
  BrowserRouter,
  Navigate,
  useLocation,
} from 'react-router-dom'
import { appConfig } from './app/config'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider } from './features/auth/AuthProvider'
import { useAuth } from './features/auth/authContext'
import { AuthNotice } from './features/auth/AuthNavigation'
import { LoginPage } from './features/auth/LoginPage'
import { ProtectedRoute } from './features/auth/ProtectedRoute'
import { HomeContent } from './features/home/HomeContent'
import { RegisterPage } from './features/auth/RegisterPage'
import { ProfilePage } from './features/auth/ProfilePage'
import { demoLocations } from './features/locations/demoLocations'
import type { FishingLocation } from './features/locations/locationTypes'
import LocationsAppContent from './features/locations/LocationsAppContent'
import { RealtimeNotifications } from './features/notifications/RealtimeNotifications'
import { AdminAuthorRequestsPage } from './features/admin/AdminAuthorRequestsPage'

type Page = 'home' | 'browse' | 'create' | 'register' | 'login' | 'profile' | 'admin'

const knownPaths = ['/', '/lokacije', '/dodaj', '/dnevnik', '/prognoza', '/registracija', '/prijava', '/profil', '/admin/zahtevi']
const queryClient = new QueryClient()

function pageFromPath(pathname: string): Page {
  if (pathname === '/admin/zahtevi') return 'admin'
  if (pathname === '/profil') return 'profile'
  if (pathname === '/registracija') return 'register'
  if (pathname === '/prijava') return 'login'
  if (pathname === '/lokacije') return 'browse'
  if (pathname === '/dodaj') return 'create'
  return 'home'
}

function DemoPages({ page }: { page: Page }) {
  const [locations, setLocations] = useState(demoLocations)
  const [selectedLocation, setSelectedLocation] = useState<FishingLocation | null>(null)
  const [favorites, setFavorites] = useState<string[]>([])

  const toggleFavorite = (id: string) =>
    setFavorites((current) =>
      current.includes(id)
        ? current.filter((favoriteId) => favoriteId !== id)
        : [...current, id],
    )

  return (
    <>
      {page === 'home' && (
        <HomeContent
          locations={locations}
          favorites={favorites}
          onToggleFavorite={toggleFavorite}
          onOpenDetails={setSelectedLocation}
        />
      )}
      {/* Ostaje montiran da se demo podaci ne izgube pri promeni stranice. */}
      <ProtectedRoute enabled={page === 'create'} roles={['author']}>
        <LocationsAppContent
          active={page === 'browse' || page === 'create'}
          page={page === 'create' ? 'create' : 'browse'}
          locations={locations}
          setLocations={setLocations}
          selectedLocation={page === 'register' || page === 'login' || page === 'profile' || page === 'admin' ? null : selectedLocation}
          setSelectedLocation={setSelectedLocation}
          favorites={favorites}
          toggleFavorite={toggleFavorite}
        />
      </ProtectedRoute>
    </>
  )
}

function AppRoutes() {
  const { pathname } = useLocation()
  const { sessionKey } = useAuth()
  const page = pageFromPath(pathname)
  useEffect(() => {
    document.title = appConfig.name
    const section = pathname === '/dnevnik' ? 'dnevnik' : pathname === '/prognoza' ? 'prognoza' : null
    const frame = requestAnimationFrame(() => {
      if (section) document.getElementById(section)?.scrollIntoView()
      else window.scrollTo(0, 0)
    })
    return () => cancelAnimationFrame(frame)
  }, [pathname])
  if (!knownPaths.includes(pathname)) return <Navigate replace to="/" />
  return <>
    {page === 'login' && <LoginPage />}
    {page === 'register' && <RegisterPage />}
    {page === 'profile' && <ProtectedRoute><ProfilePage key={sessionKey} /></ProtectedRoute>}
    {page === 'admin' && <ProtectedRoute roles={['admin']}><AdminAuthorRequestsPage key={sessionKey} /></ProtectedRoute>}
    <DemoPages key={sessionKey} page={page} />
    <AuthNotice />
  </>
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter><AppRoutes /></BrowserRouter>
        <RealtimeNotifications />
      </AuthProvider>
    </QueryClientProvider>
  )
}

export default App
