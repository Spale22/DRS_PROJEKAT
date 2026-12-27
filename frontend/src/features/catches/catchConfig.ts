import type { Role } from "../auth/types";

export const catchConfig = {
  pageSize: 20,
  firstPage: 1,
  minDate: "1000-01-01",
  maxDate: "9999-12-31",
  measurementTextLimit: 32,
  weight: { max: 99999.999, digits: 3 },
  length: { max: 99999.99, digits: 2 },
} as const;

export function mayWriteCatches(role: Role | undefined): boolean {
  return role === "fisher" || role === "author";
}
