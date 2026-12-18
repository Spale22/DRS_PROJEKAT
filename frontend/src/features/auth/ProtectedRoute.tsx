import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { Alert, Button, Container, Stack, Typography } from '@mui/material'
import { SiteFooter, SiteHeader } from '../../shared/layout/SiteChrome'
import { useAuth } from './authContext'
import type { Role } from './types'

export function ProtectedRoute({ children, roles, enabled = true }: { children: ReactNode; roles?: Role[]; enabled?: boolean }) {
  const auth = useAuth()
  const location = useLocation()
  if (!enabled) return children
  if (auth.status === 'anonymous') return <Navigate replace to="/prijava" state={{ from: location.pathname }} />
  if (auth.status === 'authenticated' && auth.user && (!roles || roles.includes(auth.user.role))) return children
  return <div className="angler-page"><SiteHeader current="create" />
    <Container component="main" id="main" maxWidth="sm" sx={{ py: 8, minHeight: '65vh' }}>
      <Stack spacing={3}>
        {auth.status === 'checking' ? <Typography role="status">Očekujemo potvrdu prijave…</Typography>
          : auth.status === 'unavailable' ? <><Alert severity="warning">Sesija trenutno ne može da se proveri.</Alert>
            <Button variant="contained" onClick={() => void auth.reload()}>Pokušaj ponovo</Button></>
            : <><Typography component="h1" variant="h4">Nemate pristup ovoj stranici</Typography>
              <Alert severity="info">Vaš nalog nema potrebnu ulogu za ovu stranicu.</Alert></>}
      </Stack>
    </Container><SiteFooter /></div>
}
