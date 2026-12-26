import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ThemeProvider } from '@mui/material/styles'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { expect, it, vi } from 'vitest'
import { AuthProvider } from '../../src/features/auth/AuthProvider'
import { ProfilePage } from '../../src/features/auth/ProfilePage'
import { ProtectedRoute } from '../../src/features/auth/ProtectedRoute'
import { ApiClient } from '../../src/shared/api/client'
import { theme } from '../../src/shared/theme/theme'
import { fisher, reply, deferred } from './authFixtures'

const original = { ...fisher, birth_date: '2000-05-20', gender: 'muski', country: 'Srbija',
  street: 'Primer', street_number: '12A', created_at: '2026-12-18T10:00:00Z' }
function stubFetch(handler: typeof globalThis.fetch) {
  vi.stubGlobal('fetch', vi.fn<typeof globalThis.fetch>().mockImplementation((path, options) =>
    String(path).endsWith('/image') ? Promise.resolve(reply(404))
      : String(path).includes('/author-requests') ? Promise.resolve(reply(200, { items: [], page: 1, page_size: 10, total: 0, has_pending: false }))
        : handler(path, options)))
}
function show() {
  const cache = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={cache}><AuthProvider client={new ApiClient()}>
    <MemoryRouter initialEntries={['/profile']}><ThemeProvider theme={theme}><Routes>
      <Route path="/profile" element={<ProtectedRoute><ProfilePage /></ProtectedRoute>} />
      <Route path="/login" element={<h1>Prijava</h1>} />
    </Routes></ThemeProvider></MemoryRouter>
  </AuthProvider></QueryClientProvider>)
  return cache
}
const street = () => screen.getByRole('textbox', { name: /^Ulica/ })
const save = () => screen.getByRole('button', { name: 'Sačuvaj profil' })
async function loaded() {
  // Bootstrap identity and the private profile are separate asynchronous reads.
  const input = await screen.findByRole('textbox', { name: /^Ulica/ }, { timeout: 5000 })
  expect(input).toHaveValue('Primer')
}

it('shows profile fields and keeps the password change in a separate form', async () => {
  stubFetch(vi.fn(async () => reply(200, { user: original })))
  show(); await loaded()
  expect(screen.getByLabelText(/^Datum rođenja/)).toHaveValue('2000-05-20')
  expect(screen.getByLabelText(/^Kućni broj/)).toHaveValue('12A')
  expect(screen.getByText('Uloga: Ribolovac')).toBeVisible()
  expect(within(screen.getByRole('form', { name: 'Izmena profila' })).queryByLabelText(/lozinka/i)).toBeNull()
  expect(screen.getByRole('form', { name: 'Promena lozinke' })).toBeVisible()
  expect(save()).toBeDisabled()
})

it('sends only changed fields and updates the confirmed profile', async () => {
  const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async (_path, options) =>
    reply(200, { user: options?.method === 'PATCH' ? { ...original, street: 'Nova ulica' } : original }))
  stubFetch(fetch)
  show(); await loaded()
  fireEvent.change(street(), { target: { value: ' Nova ulica ' } })
  await userEvent.click(save())
  expect(await screen.findByText('Profil je sačuvan.')).toBeVisible()
  expect(street()).toHaveValue('Nova ulica')
  const patch = fetch.mock.calls.find(([, options]) => options?.method === 'PATCH')
  expect(patch?.[0]).toBe('/api/v1/me')
  expect(JSON.parse(patch?.[1]?.body as string)).toEqual({ street: 'Nova ulica' })
  expect(save()).toBeDisabled()
})

it('publishes a confirmed new name to the shared navigation', async () => {
  stubFetch(vi.fn<typeof globalThis.fetch>().mockImplementation(async (_path, options) =>
    reply(200, { user: options?.method === 'PATCH' ? { ...original, first_name: 'Novo' } : original })))
  show(); await loaded()
  fireEvent.change(screen.getByRole('textbox', { name: /^Ime$/ }), { target: { value: 'Novo' } })
  await userEvent.click(save())
  expect(await screen.findByText('Novo Primer')).toBeVisible()
})

it('rejects invalid client values before an API mutation', async () => {
  const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async () => reply(200, { user: original }))
  stubFetch(fetch)
  show(); await loaded()
  fireEvent.change(street(), { target: { value: ' ' } })
  await userEvent.click(save())
  expect(await screen.findByText('Ovo polje je obavezno.')).toBeVisible()
  expect(fetch.mock.calls.every(([, options]) => options?.method !== 'PATCH')).toBe(true)
})

it.each([409, 422, 503, 0])('retains edits and shows a failure for status %s', async (status) => {
  const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async (_path, options) => {
    if (options?.method === 'PATCH') {
      if (!status) throw new Error('network failed')
      return reply(status, { error: { code: 'error', message: 'Izmena nije uspela.', fields: { email: 'Proverite imejl.' } } })
    }
    return reply(200, { user: original })
  })
  stubFetch(fetch)
  show(); await loaded()
  fireEvent.change(street(), { target: { value: 'Unos ostaje' } })
  await userEvent.click(save())
  await waitFor(() => expect(screen.getByRole('alert')).toBeVisible())
  expect(street()).toHaveValue('Unos ostaje')
  expect(fetch.mock.calls.filter(([, options]) => options?.method === 'PATCH')).toHaveLength(1)
})

it('prevents duplicate submissions while save is pending', async () => {
  const pending = deferred<Response>()
  const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async (_path, options) =>
    options?.method === 'PATCH' ? pending.promise : reply(200, { user: original }))
  stubFetch(fetch)
  show(); await loaded()
  fireEvent.change(street(), { target: { value: 'Nova' } })
  await userEvent.click(save())
  expect(screen.getByRole('button', { name: 'Čuvanje…' })).toBeDisabled()
  expect(street()).toBeDisabled()
  expect(fetch.mock.calls.filter(([, options]) => options?.method === 'PATCH')).toHaveLength(1)
  await act(async () => pending.resolve(reply(200, { user: { ...original, street: 'Nova' } })))
})

it('keeps unsaved edits when focus rechecks the same identity', async () => {
  stubFetch(vi.fn(async () => reply(200, { user: original })))
  show(); await loaded()
  fireEvent.change(street(), { target: { value: 'Nezavršeno' } })
  await act(async () => window.dispatchEvent(new Event('focus')))
  expect(street()).toHaveValue('Nezavršeno')
})

it('does not let an older background identity read overwrite a confirmed new name', async () => {
  const oldRead = deferred<Response>()
  let reads = 0
  stubFetch(vi.fn<typeof globalThis.fetch>().mockImplementation(async (_path, options) => {
    if (options?.method === 'PATCH') return reply(200, { user: { ...original, first_name: 'Novo' } })
    return ++reads === 3 ? oldRead.promise : reply(200, { user: original })
  }))
  show(); await loaded()
  await act(async () => window.dispatchEvent(new Event('focus')))
  fireEvent.change(screen.getByRole('textbox', { name: /^Ime$/ }), { target: { value: 'Novo' } })
  await userEvent.click(save())
  expect(await screen.findByText('Novo Primer')).toBeVisible()
  await act(async () => oldRead.resolve(reply(200, { user: original })))
  expect(screen.getByText('Novo Primer')).toBeVisible()
})

it('redirects an anonymous user away from private profile fields', async () => {
  stubFetch(vi.fn(async () => reply(401, { error: { code: 'unauthenticated' } })))
  show()
  expect(await screen.findByRole('heading', { name: 'Prijava' })).toBeVisible()
  expect(screen.queryByLabelText(/^Ulica/)).toBeNull()
})

it('shows a retry when full profile loading fails', async () => {
  let requests = 0
  stubFetch(vi.fn(async () => ++requests === 2 ? reply(503, {}) : reply(200, { user: original })))
  show()
  expect(await screen.findByText('Profil trenutno nije dostupan.')).toBeVisible()
  await userEvent.click(screen.getByRole('button', { name: 'Pokušaj ponovo' }))
  await loaded()
})

it('invalidates all pages of the renamed author and the lists showing that name', async () => {
  const author = { ...original, role: 'author' }
  stubFetch(async (_path, options) => reply(200, {
    user: options?.method === 'PATCH' ? { ...author, first_name: 'Novo' } : author,
  }))
  const cache = show()
  await loaded()
  const related = [['author', author.id], ['author', author.id, 2], ['authors-top'], ['locations', 'list']]
  for (const key of [...related, ['author', '100']]) cache.setQueryData(key, {})
  fireEvent.change(screen.getByRole('textbox', { name: /^Ime$/ }), { target: { value: 'Novo' } })
  await userEvent.click(save())
  await screen.findByText('Profil je sačuvan.')
  for (const key of related) expect(cache.getQueryState(key)?.isInvalidated).toBe(true)
  expect(cache.getQueryState(['author', '100'])?.isInvalidated).toBe(false)
})
