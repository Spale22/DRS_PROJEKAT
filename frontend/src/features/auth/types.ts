import type { RegistrationFormValues } from "./registrationSchema";

export type RegistrationRequest = Omit<
  RegistrationFormValues,
  "confirm_password"
>;

export type RegisteredUser = {
  id: string;
  email: string;
  role: "fisher";
};

export type Role = "fisher" | "author" | "admin";
export type SessionUser = {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  role: Role;
};

export function parseSessionUser(body: unknown): SessionUser | null {
  if (!body || typeof body !== "object" || !("user" in body)) return null;
  const user = body.user;
  if (!user || typeof user !== "object") return null;
  if (
    !("id" in user) ||
    typeof user.id !== "string" ||
    !/^[1-9][0-9]{0,19}$/.test(user.id) ||
    BigInt(user.id) > 18446744073709551615n ||
    !("email" in user) ||
    typeof user.email !== "string" ||
    !("first_name" in user) ||
    typeof user.first_name !== "string" ||
    !("last_name" in user) ||
    typeof user.last_name !== "string" ||
    !("role" in user) ||
    typeof user.role !== "string" ||
    !["fisher", "author", "admin"].includes(user.role)
  )
    return null;
  return {
    id: user.id,
    email: user.email,
    first_name: user.first_name,
    last_name: user.last_name,
    role: user.role as Role,
  };
}
