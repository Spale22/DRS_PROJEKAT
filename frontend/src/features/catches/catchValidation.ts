import { z } from "zod";
import type { FieldErrors, Resolver } from "react-hook-form";
import { catchConfig } from "./catchConfig";

export const catchId = z
  .string()
  .regex(/^[1-9][0-9]{0,19}$/)
  .refine(
    (value) =>
      /^[1-9][0-9]{0,19}$/.test(value) && BigInt(value) <= catchConfig.maxId,
  );

export function validCatchDate(value: string) {
  if (
    !/^\d{4}-\d{2}-\d{2}$/.test(value) ||
    value < catchConfig.minDate ||
    value > catchConfig.maxDate
  )
    return false;
  const parsed = new Date(value + "T00:00:00Z");
  return (
    Number.isFinite(parsed.getTime()) &&
    parsed.toISOString().slice(0, 10) === value
  );
}

function measurement(max: number, digits: number, message: string) {
  return z
    .string()
    .trim()
    .max(catchConfig.measurementTextLimit)
    .refine((value) => {
      if (!new RegExp(`^\\d+(?:[.,]\\d{1,${digits}})?$`).test(value))
        return false;
      const number = Number(value.replace(",", "."));
      return Number.isFinite(number) && number > 0 && number <= max;
    }, message);
}

export const catchFormSchema = z.object({
  species_id: z
    .string()
    .refine(
      (value) => catchId.safeParse(value).success,
      "Izaberite vrstu ribe.",
    ),
  weight_kg: measurement(
    catchConfig.weight.max,
    catchConfig.weight.digits,
    "Unesite pozitivnu težinu do 99999,999 kg (najviše 3 decimale).",
  ),
  length_cm: measurement(
    catchConfig.length.max,
    catchConfig.length.digits,
    "Unesite pozitivnu dužinu do 99999,99 cm (najviše 2 decimale).",
  ),
  caught_on: z.string().refine(validCatchDate, "Unesite ispravan datum ulova."),
});
export type CatchFormValues = z.infer<typeof catchFormSchema>;

export const catchResolver: Resolver<CatchFormValues> = (values) => {
  const result = catchFormSchema.safeParse(values);
  if (result.success) return { values: result.data, errors: {} };
  const errors: FieldErrors<CatchFormValues> = {};
  for (const issue of result.error.issues) {
    const field = issue.path[0] as keyof CatchFormValues;
    if (Object.hasOwn(values, field) && !errors[field])
      errors[field] = { type: "validate", message: issue.message };
  }
  return { values: {}, errors };
};

export function catchPayload(values: CatchFormValues) {
  return {
    species_id: values.species_id,
    weight_kg: Number(values.weight_kg.replace(",", ".")),
    length_cm: Number(values.length_cm.replace(",", ".")),
    caught_on: values.caught_on,
  };
}

export function imageError(file: File | Blob) {
  return !file.size ||
    file.size > catchConfig.maxImageBytes ||
    !catchConfig.imageTypes.includes(file.type)
    ? "Izaberite JPEG, PNG ili WebP sliku do 5 MiB."
    : "";
}
