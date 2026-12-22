import { Alert, Button, Snackbar } from '@mui/material'
import { NavLink } from 'react-router-dom'
import { useAuth } from './authContext'

export function AuthNavigation() {
  const auth = useAuth()
  return (
    <nav className="auth-navigation" aria-label="Korisnički nalog">
      {auth.status === 'checking' ? <span role="status">Provera prijave…</span>
        : auth.status === 'unavailable' ? <Button onClick={() => void auth.reload()}>Proveri prijavu</Button>
          : auth.user ? <>
            <span className="auth-account-name">{auth.user.first_name} {auth.user.last_name}</span>
            <NavLink to="/profile" end>Moj profil</NavLink>
            {auth.user.role === 'admin' && <NavLink to="/admin/author-requests" end>Zahtevi za autora</NavLink>}
            {auth.user.role === 'admin' && <NavLink to="/admin/users" end>Korisnici</NavLink>}
            <Button disabled={auth.busy} onClick={() => { void auth.logout().catch(() => undefined) }}>Odjavi se</Button>
          </> : <>
            <NavLink to="/login" end>Prijava</NavLink><NavLink to="/register" end>Registracija</NavLink>
          </>}
    </nav>
  )
}

export function AuthNotice() {
  const auth = useAuth()
  return <Snackbar open={Boolean(auth.logoutError)} onClose={auth.dismissLogoutError}>
    <Alert severity="error" onClose={auth.dismissLogoutError}>{auth.logoutError}</Alert>
  </Snackbar>
}

export function AuthorAction() {
  const auth = useAuth()
  return auth.status === 'authenticated' && auth.user?.role === 'author'
    ? <NavLink className="join-button" to="/locations/new" end>+ Dodaj lokaciju</NavLink> : null
}
