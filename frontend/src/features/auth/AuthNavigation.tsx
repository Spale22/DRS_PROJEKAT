import { Alert, Box, Button, Snackbar } from '@mui/material'
import { Link } from 'react-router-dom'
import { useAuth } from './authContext'

export function AuthNavigation() {
  const auth = useAuth()
  return <>
    <Box className="auth-navigation" aria-label="Korisnički nalog">
      {auth.status === 'checking' ? <span role="status">Provera prijave…</span>
        : auth.status === 'unavailable' ? <Button onClick={() => void auth.reload()}>Proveri prijavu</Button>
          : auth.user ? <>
            <span>{auth.user.first_name} {auth.user.last_name}</span>
            <Link to="/profil">Moj profil</Link>
            {auth.user.role === 'admin' && <Link to="/admin/zahtevi">Zahtevi za autora</Link>}
            {auth.user.role === 'admin' && <Link to="/admin/korisnici">Korisnici</Link>}
            <Button disabled={auth.busy} onClick={() => { void auth.logout().catch(() => undefined) }}>Odjavi se</Button>
          </> : <>
            <Link to="/prijava">Prijava</Link><Link to="/registracija">Registracija</Link>
          </>}
    </Box>
  </>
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
    ? <Link className="join-button" to="/dodaj">+ Dodaj lokaciju</Link> : null
}
