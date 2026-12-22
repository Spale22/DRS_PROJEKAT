import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { expect, it, vi } from 'vitest'
import { HomeContent } from '../../src/features/home/HomeContent'
import LocationsAppContent from '../../src/features/locations/LocationsAppContent'
import { apiClient } from '../../src/shared/api/client'

vi.mock('../../src/features/auth/authContext', () => ({
  useAuth: () => ({ status: 'authenticated', user: { role: 'fisher' } }),
}))
vi.mock('../../src/features/auth/AuthNavigation', () => ({ AuthorAction: () => null }))
vi.mock('../../src/shared/layout/SiteChrome', () => ({
  SiteHeader: () => null,
  SiteFooter: () => null,
}))
vi.mock('../../src/shared/map/LocationsMap', () => ({ LocationsMap: () => null }))
vi.mock('../../src/features/locations/useFlipAnimation', () => ({
  useFlipAnimation: () => ({ current: new Map() }),
}))

const location = {
  id: '1', author_id: '2', author_name: 'Autor', name: 'Jezero',
  latitude: 34, longitude: -20.456789, water_type: 'Jezero',
  target_species: [{ id: 1, name: 'Šaran' }], recommended_season: 'leto',
  recommended_time_of_day: 'jutro', duration_minutes: 60, difficulty: 'beginner',
  recommended_fisher_count: 1, equipment_bait: 'Mamci', technique_steps: 'Zabacivanje',
  tags: [], average_rating: null, rating_count: 0, favorite_count: 0, comment_count: 0,
  my_rating: null, is_favorite: false, has_image: false, image_url: null,
  can_edit: false, can_delete: false, can_rate: true,
}

it.each(['home', 'browse'] as const)('shows exact coordinates without misleading trailing zeros on the %s map', async (page) => {
  const request = vi.spyOn(apiClient, 'request').mockResolvedValue({
    items: [location],
    page: 1, page_size: 20, total: 1,
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        {page === 'home' ? <HomeContent /> : <LocationsAppContent active page="browse" />}
      </MemoryRouter>
    </QueryClientProvider>,
  )
  expect(await screen.findByText('34 / -20,456789')).toBeVisible()
  request.mockRestore()
})

it('keeps locations beyond the first four in the same list', async () => {
  const request = vi.spyOn(apiClient, 'request').mockResolvedValue({
    items: Array.from({ length: 6 }, (_, index) => ({
      ...location, id: String(index + 1), name: `Lokacija ${index + 1}`,
    })),
    page: 1, page_size: 20, total: 6,
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter><LocationsAppContent active page="browse" /></MemoryRouter>
    </QueryClientProvider>,
  )
  const first = (await screen.findByRole('heading', { name: 'Lokacija 1' }))
    .closest('.MuiCard-root')?.parentElement?.parentElement
  const sixth = screen.getByRole('heading', { name: 'Lokacija 6' })
    .closest('.MuiCard-root')?.parentElement?.parentElement
  expect(first).toBeTruthy()
  expect(sixth).toBe(first)
  request.mockRestore()
})

it('requests filtering from the server and resets pagination when the water filter changes', async () => {
  const request = vi.spyOn(apiClient, 'request').mockImplementation(async (path) => {
    const url = new URL(path, 'http://localhost')
    return {
      items: [],
      page: Number(url.searchParams.get('page')),
      page_size: 20,
      total: url.searchParams.has('water_type') ? 0 : 21,
    }
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter><LocationsAppContent active page="browse" /></MemoryRouter>
    </QueryClientProvider>,
  )
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: 'Sledeća' }))
  await waitFor(() => expect(request).toHaveBeenCalledWith(
    expect.stringContaining('page=2'), expect.anything(),
  ))
  const waterFilters = screen.getByRole('group', { name: 'Filtriraj lokacije' })
  const riverFilter = within(waterFilters).getByRole('button', { name: 'Reka' })
  await user.click(riverFilter)
  expect(riverFilter).toHaveAttribute('aria-pressed', 'true')
  await waitFor(() => expect(request).toHaveBeenCalledWith(
    '/api/v1/locations?page=1&page_size=20&water_type=Reka', expect.anything(),
  ))
  const lists = screen.getByRole('group', { name: 'Izbor liste lokacija' })
  const favoritesList = within(lists).getByRole('button', { name: 'Moje omiljene' })
  await user.click(favoritesList)
  expect(favoritesList).toHaveAttribute('aria-pressed', 'true')
  await waitFor(() => expect(request).toHaveBeenCalledWith(
    '/api/v1/me/favorites?page=1&page_size=20&water_type=Reka', expect.anything(),
  ))
  request.mockRestore()
})

it('returns from page two after removing its last favorite', async () => {
  let total = 21
  const request = vi.spyOn(apiClient, 'request').mockImplementation(async (path, options) => {
    if (options?.method === 'DELETE') {
      total = 20
      return { location: { ...location, is_favorite: false } }
    }
    const url = new URL(path, 'http://localhost')
    const page = Number(url.searchParams.get('page') ?? 1)
    return {
      items: page === 2 && total === 20 ? [] : [{ ...location, is_favorite: true }],
      page, page_size: 20, total,
    }
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={queryClient}><MemoryRouter><LocationsAppContent active page="browse" /></MemoryRouter></QueryClientProvider>)
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: 'Moje omiljene' }))
  await user.click(await screen.findByRole('button', { name: 'Sledeća' }))
  await screen.findByText('Stranica 2 · 21 lokacija')
  await user.click(screen.getByRole('button', { name: '♥ Sačuvano' }))
  await screen.findByText('Stranica 1 · 20 lokacija')
  expect(request).toHaveBeenCalledWith('/api/v1/me/favorites?page=1&page_size=20', expect.anything())
  request.mockRestore()
})

it('shows popular locations and supports following independently from favorites', async () => {
  let following = false
  const request = vi.spyOn(apiClient, 'request').mockImplementation(async (path, options) => {
    if (path.endsWith('/follow') && options?.method === 'PUT') {
      following = true
      return { location: { ...location, is_following: true } }
    }
    if (path.includes('/comments')) return { items: [], page: 1, page_size: 20, total: 0 }
    return {
      items: [{ ...location, is_following: following }],
      page: 1, page_size: 20, total: 1,
    }
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={queryClient}><MemoryRouter><LocationsAppContent active page="browse" /></MemoryRouter></QueryClientProvider>)
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: 'Popularne' }))
  await screen.findByRole('heading', { name: 'Popularne lokacije' })
  expect(request).toHaveBeenCalledWith('/api/v1/locations/popular', expect.anything())
  await user.click(await screen.findByRole('button', { name: 'Detalji' }))
  await user.click(await screen.findByRole('button', { name: 'Prati lokaciju' }))
  await screen.findByRole('button', { name: 'Prestani pratiti' })
  expect(request).toHaveBeenCalledWith('/api/v1/locations/1/follow', expect.objectContaining({ method: 'PUT' }))
  expect(screen.getByRole('button', { name: '♡ Dodaj u omiljene' })).toBeVisible()
  const dialog = screen.getByRole('dialog', { name: location.name })
  await user.click(within(dialog).getByRole('button', { name: 'Zatvori detalje lokacije' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  request.mockRestore()
})

it.each([
  [false, false, 'Komentar je objavljen.'],
  [true, false, 'Komentar je objavljen, ali obaveštenje autoru nije zakazano.'],
  [true, true, 'Komentar je objavljen.'],
])('distinguishes comment email outcome expected=%s queued=%s', async (emailExpected, emailQueued, message) => {
  const request = vi.spyOn(apiClient, 'request').mockImplementation(async (path, options) => {
    if (options?.method === 'POST') return {
      comment: {
        id: '5', user_id: '43', author_name: 'Ribolovac', title: 'Naslov',
        body: 'Tekst', created_at: '2026-01-01T00:00:00Z', has_image: false, image_url: null,
      },
      email_expected: emailExpected, email_queued: emailQueued,
    }
    if (path.includes('/comments')) return { items: [], page: 1, page_size: 20, total: 0 }
    return { items: [location], page: 1, page_size: 20, total: 1 }
  })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={queryClient}><MemoryRouter><LocationsAppContent active page="browse" /></MemoryRouter></QueryClientProvider>)
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: 'Detalji' }))
  await user.type(screen.getByLabelText(/Naslov komentara/), 'Naslov')
  await user.type(screen.getByLabelText(/Tekst komentara/), 'Tekst')
  await user.click(screen.getByRole('button', { name: 'Dodaj komentar' }))
  expect(await screen.findByText(message)).toBeInTheDocument()
  request.mockRestore()
})
