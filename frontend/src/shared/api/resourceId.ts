import { z } from "zod";

const maxResourceId = 18446744073709551615n;

export function isResourceId(value: unknown): value is string {
  return (
    typeof value === "string" &&
    /^[1-9][0-9]{0,19}$/.test(value) &&
    BigInt(value) <= maxResourceId
  );
}

export const resourceId = z.string().refine(isResourceId);
