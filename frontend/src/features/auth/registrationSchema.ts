import type { FieldErrors, Resolver } from "react-hook-form";
import { z } from "zod";

const requiredText = (limit: number) =>
  z
    .string()
    .trim()
    .min(1, "Ovo polje je obavezno.")
    .max(limit, `Dozvoljeno je najviše ${limit} znakova.`);

function validBirthDate(value: string) {
  if (
    !/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value) ||
    Number(value.slice(0, 4)) < 1
  )
    return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  if (
    !Number.isFinite(parsed.getTime()) ||
    parsed.toISOString().slice(0, 10) !== value
  )
    return false;
  const now = new Date();
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  return value <= today;
}

export const registrationSchema = z
  .object({
    first_name: requiredText(100),
    last_name: requiredText(100),
    email: z
      .string()
      .trim()
      .toLowerCase()
      .max(254, "Imejl adresa je predugačka.")
      .email("Unesite ispravnu imejl adresu."),
    birth_date: z
      .string()
      .refine(
        validBirthDate,
        "Unesite ispravan datum rođenja koji nije u budućnosti.",
      ),
    gender: requiredText(32),
    country: requiredText(100),
    street: requiredText(150),
    street_number: requiredText(20),
    password: z
      .string()
      .min(8, "Lozinka mora imati od 8 do 128 znakova.")
      .max(128, "Lozinka mora imati od 8 do 128 znakova.")
      .refine(
        (value) => value.trim().length > 0,
        "Lozinka ne može sadržati samo razmake.",
      ),
    confirm_password: z.string().min(1, "Potvrdite lozinku."),
  })
  .strict()
  .refine((data) => data.password === data.confirm_password, {
    message: "Lozinke se ne podudaraju.",
    path: ["confirm_password"],
  });

export type RegistrationFormValues = z.infer<typeof registrationSchema>;

export const registrationDefaults: RegistrationFormValues = {
  first_name: "",
  last_name: "",
  email: "",
  birth_date: "",
  gender: "",
  country: "",
  street: "",
  street_number: "",
  password: "",
  confirm_password: "",
};

export const registrationResolver: Resolver<RegistrationFormValues> = (
  values,
) => {
  const result = registrationSchema.safeParse(values);
  if (result.success) return { values: result.data, errors: {} };
  const errors: FieldErrors<RegistrationFormValues> = {};
  for (const issue of result.error.issues) {
    const name = issue.path[0];
    if (typeof name === "string" && Object.hasOwn(registrationDefaults, name)) {
      const field = name as keyof RegistrationFormValues;
      if (!errors[field])
        errors[field] = { type: "validate", message: issue.message };
    }
  }
  return { values: {}, errors };
};
