import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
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
  await user.click(await screen.findByRole('button', { name: 'Reka' }))
  await waitFor(() => expect(request).toHaveBeenCalledWith(
    '/api/v1/locations?page=1&page_size=20&water_type=Reka', expect.anything(),
  ))
  await user.click(screen.getByRole('button', { name: 'Moje omiljene' }))
  await waitFor(() => expect(request).toHaveBeenCalledWith(
    '/api/v1/me/favorites?page=1&page_size=20&water_type=Reka', expect.anything(),
  ))
  request.mockRestore()
})
