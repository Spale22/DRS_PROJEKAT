import { ThemeProvider } from '@mui/material/styles'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App from '../../src/App'
import { theme } from '../../src/shared/theme/theme'
import { author, expired, fisher, other, reply } from './authFixtures'

vi.mock('../../src/features/home/HomeContent', async () => {
  const { SiteHeader } = await import('../../src/shared/layout/SiteChrome')
  return { HomeContent: ({ favorites, onToggleFavorite }: { favorites: string[]; onToggleFavorite: (id: string) => void }) => <>
    <SiteHeader current="home" />
    <h1>Javna početna</h1><output data-testid="favorites">{favorites.length}</output>
    <button onClick={() => onToggleFavorite('demo')}>Demo omiljena</button>
  </> }
})
vi.mock('../../src/features/locations/LocationsAppContent', () => ({
  default: ({ active, page }: { active: boolean; page: string }) => active
    ? <h1>{page === 'create' ? 'Forma lokacije' : 'Lista lokacija'}</h1> : null,
}))

afterEach(() => { window.history.replaceState(null, '', '/') })
beforeEach(() => { vi.stubGlobal('scrollTo', vi.fn()) })
function show(path: string) {
  window.history.replaceState(null, '', path)
  return render(<ThemeProvider theme={theme}><App /></ThemeProvider>)
}

it('guards the actual /dodaj route before rendering its form', async () => {
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => expired()))
  show('/dodaj')
  expect(await screen.findByRole('heading', { name: 'Dobro došli nazad' })).toBeVisible()
  expect(window.location.pathname).toBe('/prijava')
  expect(screen.queryByRole('heading', { name: 'Forma lokacije' })).not.toBeInTheDocument()
})

it('renders the actual protected route for the SQL-confirmed author', async () => {
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => reply(200, { user: author })))
  show('/dodaj')
  expect(await screen.findByRole('heading', { name: 'Forma lokacije' })).toBeVisible()
})

it('keeps the real login form mounted when the session boundary changes on failure', async () => {
  vi.stubGlobal('fetch', vi.fn<typeof globalThis.fetch>().mockImplementation(async (path) => String(path).endsWith('/login')
    ? reply(401, { error: { message: 'Imejl adresa ili lozinka nisu ispravni.', code: 'invalid_credentials' } }) : expired()))
  show('/prijava')
  await waitFor(() => expect(screen.getByRole('button', { name: 'Prijavi se' })).toBeEnabled())
  fireEvent.change(screen.getByLabelText(/^Imejl/), { target: { value: 'u@example.test' } })
  fireEvent.change(screen.getByLabelText(/^Lozinka/), { target: { value: 'wrong' } })
  await userEvent.click(screen.getByRole('button', { name: 'Prijavi se' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Imejl adresa ili lozinka nisu ispravni.')
  expect(screen.getByLabelText(/^Lozinka/)).toHaveValue('wrong')
})

it('resets demo user state between logout and a different login in the real app tree', async () => {
  vi.stubGlobal('fetch', vi.fn<typeof globalThis.fetch>().mockImplementation(async (path) => {
    if (String(path).endsWith('/logout')) return reply(204)
    return reply(200, { user: String(path).endsWith('/login') ? other : fisher })
  }))
  show('/')
  await screen.findByRole('button', { name: 'Odjavi se' })
  await userEvent.click(screen.getByRole('button', { name: 'Demo omiljena' }))
  expect(screen.getByTestId('favorites')).toHaveTextContent('1')
  await userEvent.click(screen.getByRole('button', { name: 'Odjavi se' }))
  await screen.findByRole('link', { name: 'Prijava' })
  expect(screen.getByTestId('favorites')).toHaveTextContent('0')
  await userEvent.click(screen.getByRole('link', { name: 'Prijava' }))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Prijavi se' })).toBeEnabled())
  fireEvent.change(screen.getByLabelText(/^Imejl/), { target: { value: other.email } })
  fireEvent.change(screen.getByLabelText(/^Lozinka/), { target: { value: 'password' } })
  await userEvent.click(screen.getByRole('button', { name: 'Prijavi se' }))
  expect(await screen.findByRole('heading', { name: 'Javna početna' })).toBeVisible()
  expect(screen.getByTestId('favorites')).toHaveTextContent('0')
})
