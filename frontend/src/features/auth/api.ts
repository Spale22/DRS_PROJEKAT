import { isResourceId } from "../../shared/api/resourceId";
import type { RegisteredUser, RegistrationRequest } from "./types";

export class RegistrationError extends Error {
  status: number;
  fields: Record<string, string>;

  constructor(
    message: string,
    status: number,
    fields: Record<string, string> = {},
  ) {
    super(message);
    this.name = "RegistrationError";
    this.status = status;
    this.fields = fields;
  }
}

export async function registerUser(
  data: RegistrationRequest,
): Promise<RegisteredUser> {
  let response: Response;
  try {
    response = await fetch("/api/v1/auth/register", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
  } catch {
    throw new RegistrationError(
      "Veza sa serverom nije uspostavljena. Pokušajte ponovo.",
      0,
    );
  }

  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const fields: Record<string, string> = {};
    if (body?.error?.fields && typeof body.error.fields === "object") {
      for (const [key, value] of Object.entries(body.error.fields)) {
        if (typeof value === "string") fields[key] = value;
        else if (Array.isArray(value) && typeof value[0] === "string")
          fields[key] = value[0];
      }
    }
    const message =
      typeof body?.error?.message === "string"
        ? body.error.message
        : "Registracija trenutno nije dostupna. Pokušajte ponovo kasnije.";
    throw new RegistrationError(message, response.status, fields);
  }
  if (
    response.status !== 201 ||
    !isResourceId(body?.id) ||
    typeof body?.email !== "string" ||
    body?.role !== "fisher"
  ) {
    throw new RegistrationError(
      "Potvrda registracije nije primljena. Proverite vezu pre ponovnog pokušaja.",
      response.status,
    );
  }
  return { id: body.id, email: body.email, role: body.role };
}
