import type { FieldErrors, Resolver } from "react-hook-form";
import { z } from "zod";
import { isKnownPagePath, legacyPagePaths } from "../../app/pageRoutes";

export const loginSchema = z.object({
  email: z
    .string()
    .trim()
    .toLowerCase()
    .max(254, "Imejl adresa je predugačka.")
    .email("Unesite ispravnu imejl adresu."),
  // Existing credentials may be shorter than registration's minimum. Count them on the server.
  password: z
    .string()
    .min(1, "Unesite lozinku.")
    .max(128, "Dozvoljeno je najviše 128 znakova."),
});
export type LoginValues = z.infer<typeof loginSchema>;
export const loginResolver: Resolver<LoginValues> = (values) => {
  const result = loginSchema.safeParse(values);
  if (result.success) return { values: result.data, errors: {} };
  const errors: FieldErrors<LoginValues> = {};
  for (const issue of result.error.issues) {
    const field = issue.path[0];
    if ((field === "email" || field === "password") && !errors[field])
      errors[field] = { type: "validate", message: issue.message };
  }
  return { values: {}, errors };
};

export function loginDestination(state: unknown): string {
  if (
    !state ||
    typeof state !== "object" ||
    !("from" in state) ||
    typeof state.from !== "string"
  )
    return "/";
  // Known local routes only; never trust a URL from router/history state.
  const path = legacyPagePaths.get(state.from) ?? state.from;
  if (path === "/login" || path === "/register") return "/";
  return isKnownPagePath(path) ? path : "/";
}
