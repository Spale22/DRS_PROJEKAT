import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import { LocationForm } from '../../src/features/locations/LocationForm'
import { parseCoordinate } from '../../src/features/locations/locationValidation'
import type { LocationFormValues } from '../../src/features/locations/locationTypes'

vi.mock('../../src/features/locations/LocationPickerMap', () => ({
  LocationPickerMap: ({ latitude, longitude, onSelect }: {
    latitude: number | null; longitude: number | null; onSelect: (latitude: number, longitude: number) => void
  }) => <button type="button" onClick={() => onSelect(44.812, 20.456)}>Mapa: {latitude}, {longitude}</button>,
}))

const initialValues: LocationFormValues = {
  name: 'Jezero',
  latitude: '44',
  longitude: '20',
  waterType: 'Jezero',
  targetSpeciesIds: [1],
  recommendedSeason: 'leto',
  recommendedTimeOfDay: 'jutro',
  durationMinutes: '60',
  difficulty: 'beginner',
  recommendedFisherCount: '1',
  equipmentBait: 'Mamci',
  techniqueSteps: 'Zabacivanje',
  tags: [],
  image: null,
}

it('preserves both decimal separators and rejects an ambiguous coordinate', async () => {
  const submit = vi.fn().mockResolvedValue(false)
  render(
    <LocationForm
      initialValues={initialValues}
      onSubmit={submit}
      requireImage={false}
      speciesOptions={[{ id: 1, name: 'Šaran' }]}
    />,
  )
  const user = userEvent.setup()
  const latitude = screen.getByLabelText('Geografska širina')
  const longitude = screen.getByLabelText('Geografska dužina')
  await user.clear(latitude)
  await user.type(latitude, '44,812')
  await user.clear(longitude)
  await user.type(longitude, '-20.456789')
  expect(latitude).toHaveValue('44,812')
  await user.click(screen.getByRole('button', { name: 'Sačuvaj izmene' }))
  expect(submit).toHaveBeenCalledWith(expect.objectContaining({
    latitude: '44,812', longitude: '-20.456789',
  }))

  submit.mockClear()
  await user.clear(latitude)
  await user.type(latitude, '44,8,1')
  await user.click(screen.getByRole('button', { name: 'Sačuvaj izmene' }))
  expect(submit).not.toHaveBeenCalled()
  expect(screen.getByText(/Unesi geografsku širinu/)).toBeVisible()
})

it('keeps map selection and manual coordinates in sync', async () => {
  render(<LocationForm initialValues={initialValues} onSubmit={vi.fn()} requireImage={false} speciesOptions={[{ id: 1, name: 'Šaran' }]} />)
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: 'Mapa: 44, 20' }))
  expect(screen.getByLabelText('Geografska širina')).toHaveValue('44.812')
  expect(screen.getByLabelText('Geografska dužina')).toHaveValue('20.456')
  await user.clear(screen.getByLabelText('Geografska širina'))
  await user.type(screen.getByLabelText('Geografska širina'), '45,5')
  expect(screen.getByRole('button', { name: 'Mapa: 45.5, 20.456' })).toBeVisible()
})

it('previews the replacement image and releases its URL', async () => {
  const create = vi.fn().mockReturnValue('blob:preview')
  const revoke = vi.fn()
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke }))
  const { unmount } = render(<LocationForm initialValues={initialValues} onSubmit={vi.fn()} requireImage={false} speciesOptions={[{ id: 1, name: 'Šaran' }]} />)
  const user = userEvent.setup()
  const first = new File(['image'], 'first.png', { type: 'image/png' })
  await user.upload(screen.getByLabelText('Izaberi sliku lokacije'), first)
  expect(screen.getByAltText('Pregled izabrane slike lokacije')).toHaveAttribute('src', 'blob:preview')
  expect(screen.getByText('Zameni izabranu sliku')).toBeVisible()
  unmount()
  expect(revoke).toHaveBeenCalledWith('blob:preview')
  vi.unstubAllGlobals()
})

it('preserves entered values and shows field errors returned by the server', async () => {
  const submit = vi.fn().mockResolvedValue({ name: 'Naziv već postoji.' })
  render(<LocationForm initialValues={initialValues} onSubmit={submit} requireImage={false} speciesOptions={[{ id: 1, name: 'Šaran' }]} />)
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: 'Sačuvaj izmene' }))
  expect(await screen.findByText('Naziv već postoji.')).toBeVisible()
  expect(screen.getByLabelText('Naziv lokacije')).toHaveValue('Jezero')
})

it.each([
  ['0', 0],
  [' -0,125 ', -0.125],
  ['+90.000000', 90],
  ['44,812', 44.812],
  ['', null],
  ['44,8,1', null],
  ['44.812,345', null],
  ['1e3', null],
])('parses coordinate %s without dropping or grouping digits', (input, expected) => {
  expect(parseCoordinate(input)).toBe(expected)
})
