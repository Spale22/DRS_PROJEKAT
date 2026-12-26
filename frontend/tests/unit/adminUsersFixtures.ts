import { fisher } from "./authFixtures";
import type { AdminUser } from "../../src/features/admin/usersApi";

export const admin = {
  ...fisher,
  id: "2",
  email: "admin@example.test",
  role: "admin",
} as const;
export const account = (changes: Partial<AdminUser> = {}): AdminUser => ({
  ...fisher,
  created_at: "2026-12-22T10:00:00Z",
  ...changes,
});
export const usersPage = (items = [account()], changes = {}) => ({
  items,
  page: 1,
  page_size: 10,
  total: items.length,
  ...changes,
});
