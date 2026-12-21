import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import { LocationForm } from '../../src/features/locations/LocationForm'
import { parseCoordinate } from '../../src/features/locations/locationValidation'
import type { LocationFormValues } from '../../src/features/locations/locationTypes'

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
