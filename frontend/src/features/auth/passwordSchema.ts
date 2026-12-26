import type { FieldErrors, Resolver } from "react-hook-form";
import { z } from "zod";
import { registrationSchema } from "./registrationSchema";

export const passwordSchema = z
  .object({
    current_password: z
      .string()
      .min(1, "Unesite trenutnu lozinku.")
      .max(128, "Dozvoljeno je najviše 128 znakova."),
    new_password: registrationSchema.shape.password,
    confirm_password: z.string().min(1, "Potvrdite novu lozinku."),
  })
  .strict()
  .refine((value) => value.new_password === value.confirm_password, {
    message: "Lozinke se ne podudaraju.",
    path: ["confirm_password"],
  });
export type PasswordValues = z.infer<typeof passwordSchema>;
export const passwordDefaults: PasswordValues = {
  current_password: "",
  new_password: "",
  confirm_password: "",
};
export const passwordResolver: Resolver<PasswordValues> = (values) => {
  const result = passwordSchema.safeParse(values);
  if (result.success) return { values: result.data, errors: {} };
  const errors: FieldErrors<PasswordValues> = {};
  for (const issue of result.error.issues) {
    const name = issue.path[0] as keyof PasswordValues;
    if (Object.hasOwn(passwordDefaults, name) && !errors[name])
      errors[name] = { type: "validate", message: issue.message };
  }
  return { values: {}, errors };
};
