import { appConfig } from "../../app/config";
import type { LocationFormErrors, LocationFormValues } from "./locationTypes";

const requiredTextFields = [
  "name",
  "waterType",
  "recommendedSeason",
  "recommendedTimeOfDay",
  "equipmentBait",
  "techniqueSteps",
] as const;

export const validationMessages = {
  required: "Ovo polje je obavezno.",
  nameTooLong: "Naziv može imati najviše 150 karaktera.",
  waterTypeTooLong: "Tip vode može imati najviše 50 karaktera.",
  recommendationTooLong: "Polje može imati najviše 100 karaktera.",
  latitude: "Unesi geografsku širinu od −90 do 90.",
  longitude: "Unesi geografsku dužinu od −180 do 180.",
  targetSpecies: "Izaberi bar jednu ciljnu vrstu ribe.",
  durationMinutes: "Trajanje mora biti ceo broj od 1 do 2147483647 minuta.",
  recommendedFisherCount:
    "Broj ribolovaca mora biti ceo broj od 1 do 2147483647.",
  imageRequired: "Slika lokacije je obavezna.",
  imageFormat: "Dozvoljene su slike JPEG, PNG ili WebP formata.",
  imageSize: `Slika može imati najviše ${appConfig.images.maxMiB} MiB.`,
} as const;

export function parseCoordinate(value: string): number | null {
  const trimmed = value.trim();
  if (!/^[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)$/.test(trimmed)) return null;
  const parsed = Number(trimmed.replace(",", "."));
  return Number.isFinite(parsed) ? parsed : null;
}

export function validateLocationForm(
  values: LocationFormValues,
  requireImage = true,
): LocationFormErrors {
  const errors: LocationFormErrors = {};

  for (const field of requiredTextFields) {
    if (!values[field].trim()) {
      errors[field] = validationMessages.required;
    }
  }

  if (values.name.trim().length > 150) {
    errors.name = validationMessages.nameTooLong;
  }

  if (values.waterType.trim().length > 50) {
    errors.waterType = validationMessages.waterTypeTooLong;
  }
  for (const field of ["recommendedSeason", "recommendedTimeOfDay"] as const) {
    if (values[field].trim().length > 100)
      errors[field] = validationMessages.recommendationTooLong;
  }

  const latitude = parseCoordinate(values.latitude);
  if (latitude === null || latitude < -90 || latitude > 90) {
    errors.latitude = validationMessages.latitude;
  }

  const longitude = parseCoordinate(values.longitude);
  if (longitude === null || longitude < -180 || longitude > 180) {
    errors.longitude = validationMessages.longitude;
  }

  if (values.targetSpeciesIds.length === 0) {
    errors.targetSpeciesIds = validationMessages.targetSpecies;
  }

  const durationMinutes = Number(values.durationMinutes);
  if (
    !Number.isInteger(durationMinutes) ||
    durationMinutes <= 0 ||
    durationMinutes > 2147483647
  ) {
    errors.durationMinutes = validationMessages.durationMinutes;
  }

  const fisherCount = Number(values.recommendedFisherCount);
  if (
    !Number.isInteger(fisherCount) ||
    fisherCount <= 0 ||
    fisherCount > 2147483647
  ) {
    errors.recommendedFisherCount = validationMessages.recommendedFisherCount;
  }

  if (requireImage && !values.image) {
    errors.image = validationMessages.imageRequired;
  } else if (
    values.image &&
    !["image/jpeg", "image/png", "image/webp"].includes(values.image.type)
  ) {
    errors.image = validationMessages.imageFormat;
  } else if (
    values.image &&
    values.image.size > appConfig.images.maxMiB * 1024 * 1024
  ) {
    errors.image = validationMessages.imageSize;
  }

  return errors;
}
