import type {
  LocationFormErrors,
  LocationFormValues,
} from './locationTypes'

const requiredTextFields = [
  'name',
  'waterType',
  'recommendedSeason',
  'recommendedTimeOfDay',
  'equipmentBait',
  'techniqueSteps',
] as const

export const validationMessages = {
  required: 'Ovo polje je obavezno.',
  nameTooLong: 'Naziv može imati najviše 150 karaktera.',
  waterTypeTooLong: 'Tip vode može imati najviše 50 karaktera.',
  latitude: 'Unesi geografsku širinu od −90 do 90.',
  longitude: 'Unesi geografsku dužinu od −180 do 180.',
  targetSpecies: 'Unesi bar jednu ciljnu vrstu ribe.',
  durationMinutes: 'Trajanje mora biti pozitivan broj minuta.',
  recommendedFisherCount: 'Broj ribolovaca mora biti pozitivan ceo broj.',
  imageRequired: 'Slika lokacije je obavezna.',
  imageFormat: 'Dozvoljene su slike JPEG, PNG ili WebP formata.',
  imageSize: 'Slika može imati najviše 5 MiB.',
} as const

export function validateLocationForm(
  values: LocationFormValues,
): LocationFormErrors {
  const errors: LocationFormErrors = {}

  for (const field of requiredTextFields) {
    if (!values[field].trim()) {
      errors[field] = validationMessages.required
    }
  }

  if (values.name.trim().length > 150) {
    errors.name = validationMessages.nameTooLong
  }

  if (values.waterType.trim().length > 50) {
    errors.waterType = validationMessages.waterTypeTooLong
  }

  const latitude = Number(values.latitude)
  if (
    !values.latitude.trim() ||
    !Number.isFinite(latitude) ||
    latitude < -90 ||
    latitude > 90
  ) {
    errors.latitude = validationMessages.latitude
  }

  const longitude = Number(values.longitude)
  if (
    !values.longitude.trim() ||
    !Number.isFinite(longitude) ||
    longitude < -180 ||
    longitude > 180
  ) {
    errors.longitude = validationMessages.longitude
  }

  if (
    !values.targetSpecies
      .split(',')
      .some((species) => species.trim().length > 0)
  ) {
    errors.targetSpecies = validationMessages.targetSpecies
  }

  const durationMinutes = Number(values.durationMinutes)
  if (
    !Number.isInteger(durationMinutes) ||
    durationMinutes <= 0
  ) {
    errors.durationMinutes = validationMessages.durationMinutes
  }

  const fisherCount = Number(values.recommendedFisherCount)
  if (!Number.isInteger(fisherCount) || fisherCount <= 0) {
    errors.recommendedFisherCount = validationMessages.recommendedFisherCount
  }

  if (!values.image) {
    errors.image = validationMessages.imageRequired
  } else if (!['image/jpeg', 'image/png', 'image/webp'].includes(values.image.type)) {
    errors.image = validationMessages.imageFormat
  } else if (values.image.size > 5 * 1024 * 1024) {
    errors.image = validationMessages.imageSize
  }

  return errors
}
