import '@testing-library/jest-dom/vitest'
import { ThemeProvider } from '@mui/material/styles'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App from '../../src/App'
import { theme } from '../../src/shared/theme/theme'
import { author, fisher, reply } from './authFixtures'

vi.mock('../../src/features/home/HomeContent', async () => {
  const { SiteHeader } = await import('../../src/shared/layout/SiteChrome')
  return { HomeContent: () => <><SiteHeader /><h1>Početna stranica</h1></> }
})
vi.mock('../../src/features/locations/LocationsAppContent', () => ({
  default: ({ active }: { active: boolean }) => active ? <h1>Lista lokacija</h1> : null,
}))
vi.mock('../../src/shared/realtime/connectRealtime', () => ({
  connectRealtime: () => () => undefined,
}))

beforeEach(() => { vi.stubGlobal('scrollTo', vi.fn()) })
afterEach(() => { window.history.replaceState(null, '', '/') })

function show(path: string) {
  window.history.replaceState(null, '', path)
  return render(<ThemeProvider theme={theme}><App /></ThemeProvider>)
}

it.each([fisher, author, { ...fisher, role: 'admin' }])(
  'clearly identifies unavailable features in navigation for $role',
  async (user) => {
    vi.stubGlobal('fetch', vi.fn(async () => reply(200, { user })))
    show('/')
    await screen.findByRole('button', { name: 'Odjavi se' })
    expect(screen.getByRole('link', { name: 'Dnevnik ulova (u pripremi)' })).toHaveAttribute('href', '/catches')
    expect(screen.getByRole('link', { name: 'Prognoza (u pripremi)' })).toHaveAttribute('href', '/forecast')
    expect(screen.getByRole('link', { name: 'Lokacije' })).toHaveAttribute('href', '/locations')
    expect(screen.getByRole('link', { name: 'Moj profil' })).toHaveAttribute('href', '/profile')
  },
)

it.each([
  ['/catches', 'Dnevnik ulova'],
  ['/forecast', 'Prognoza'],
])('explains unavailable direct path %s and allows returning to locations', async (path, title) => {
  const fetch = vi.fn(async () => reply(200, { user: fisher }))
  vi.stubGlobal('fetch', fetch)
  show(path)
  expect(await screen.findByRole('heading', { name: title })).toBeVisible()
  expect(screen.getByRole('link', { name: `${title} (u pripremi)` })).toHaveAttribute('aria-current', 'page')
  expect(screen.getByText('Ova funkcionalnost je u pripremi i trenutno nije dostupna.')).toBeVisible()
  await screen.findByRole('button', { name: 'Odjavi se' })
  expect(fetch.mock.calls).toHaveLength(1)

  await userEvent.click(screen.getByRole('link', { name: 'Pregledaj lokacije' }))
  expect(await screen.findByRole('heading', { name: 'Lista lokacija' })).toBeVisible()
  expect(window.location.pathname).toBe('/locations')
})

it('redirects a legacy bookmark and preserves its query string and fragment', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => reply(200, { user: fisher })))
  show('/prognoza?view=week#details')

  expect(await screen.findByRole('heading', { name: 'Prognoza' })).toBeVisible()
  expect(window.location.pathname).toBe('/forecast')
  expect(window.location.search).toBe('?view=week')
  expect(window.location.hash).toBe('#details')
})
