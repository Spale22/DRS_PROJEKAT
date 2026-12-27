import type { FieldErrors, Resolver } from "react-hook-form";
import { z } from "zod";
import { resourceId } from "../../shared/api/resourceId";
import { registrationSchema } from "./registrationSchema";

const shape = registrationSchema.shape;
export const profileSchema = z
  .object({
    first_name: shape.first_name,
    last_name: shape.last_name,
    email: shape.email,
    birth_date: shape.birth_date,
    gender: shape.gender,
    country: shape.country,
    street: shape.street,
    street_number: shape.street_number,
  })
  .strict();
export type ProfileValues = z.infer<typeof profileSchema>;
export type PrivateProfile = ProfileValues & {
  id: string;
  role: "fisher" | "author" | "admin";
  created_at: string;
};
export const profileResolver: Resolver<ProfileValues> = (values) => {
  const result = profileSchema.safeParse(values);
  if (result.success) return { values: result.data, errors: {} };
  const errors: FieldErrors<ProfileValues> = {};
  for (const issue of result.error.issues) {
    const field = issue.path[0] as keyof ProfileValues;
    if (field in profileSchema.shape && !errors[field])
      errors[field] = { type: "validate", message: issue.message };
  }
  return { values: {}, errors };
};
export function parseProfile(body: unknown): PrivateProfile {
  const schema = profileSchema.extend({
    id: resourceId,
    role: z.enum(["fisher", "author", "admin"]),
    created_at: z.string().datetime(),
  });
  const result = z.object({ user: schema }).safeParse(body);
  if (!result.success) throw new Error("Podaci profila nisu ispravni.");
  return result.data.user;
}
