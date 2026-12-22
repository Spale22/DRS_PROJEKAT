import { useEffect } from 'react'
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
import { UpcomingFeaturePage } from './features/home/UpcomingFeaturePage'
import { RegisterPage } from './features/auth/RegisterPage'
import { ProfilePage } from './features/auth/ProfilePage'
import LocationsAppContent from './features/locations/LocationsAppContent'
import { RealtimeNotifications } from './features/notifications/RealtimeNotifications'
import { AdminAuthorRequestsPage } from './features/admin/AdminAuthorRequestsPage'
import { AdminUsersPage } from './features/admin/AdminUsersPage'
import { AdminStatisticsPage } from './features/reports/AdminStatisticsPage'
import { TopAuthorsPage } from './features/reports/TopAuthorsPage'

type Page = 'home' | 'browse' | 'create' | 'register' | 'login' | 'profile' | 'admin' | 'admin-users' | 'top-authors' | 'admin-statistics'

const knownPaths = [
  '/', '/lokacije', '/dodaj', '/dnevnik', '/prognoza', '/registracija', '/prijava', '/profil',
  '/top-autori', '/admin/statistika', '/admin/zahtevi', '/admin/korisnici',
]
const queryClient = new QueryClient()

function pageFromPath(pathname: string): Page {
  if (pathname === '/admin/korisnici') return 'admin-users'
  if (pathname === '/admin/zahtevi') return 'admin'
  if (pathname === '/profil') return 'profile'
  if (pathname === '/registracija') return 'register'
  if (pathname === '/prijava') return 'login'
  if (pathname === '/lokacije') return 'browse'
  if (pathname === '/dodaj') return 'create'
  if (pathname === '/top-autori') return 'top-authors'
  if (pathname === '/admin/statistika') return 'admin-statistics'
  return 'home'
}

function LocationPages({ page }: { page: Page }) {
  return (
    <>
      {page === 'home' && <HomeContent />}
      <ProtectedRoute
        enabled={page === 'browse' || page === 'create'}
        roles={page === 'create' ? ['author'] : ['fisher', 'author', 'admin']}
      >
        <LocationsAppContent
          active={page === 'browse' || page === 'create'}
          page={page === 'create' ? 'create' : 'browse'}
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
    const frame = requestAnimationFrame(() => window.scrollTo(0, 0))
    return () => cancelAnimationFrame(frame)
  }, [pathname])
  if (!knownPaths.includes(pathname)) return <Navigate replace to="/" />
  if (pathname === '/dnevnik' || pathname === '/prognoza') return <>
    <UpcomingFeaturePage feature={pathname === '/dnevnik' ? 'catches' : 'forecast'} />
    <AuthNotice />
  </>
  return <>
    {page === 'login' && <LoginPage />}
    {page === 'register' && <RegisterPage />}
    {page === 'profile' && <ProtectedRoute><ProfilePage key={sessionKey} /></ProtectedRoute>}
    {page === 'admin' && <ProtectedRoute roles={['admin']}><AdminAuthorRequestsPage key={sessionKey} /></ProtectedRoute>}
    {page === 'admin-users' && <ProtectedRoute roles={['admin']}><AdminUsersPage key={sessionKey} /></ProtectedRoute>}
    {page === 'top-authors' && <ProtectedRoute><TopAuthorsPage key={sessionKey} /></ProtectedRoute>}
    {page === 'admin-statistics' && <ProtectedRoute roles={['admin']}>
      <AdminStatisticsPage key={sessionKey} />
    </ProtectedRoute>}
    <LocationPages key={sessionKey} page={page} />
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
