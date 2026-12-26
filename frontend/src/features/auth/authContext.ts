import { createContext, useContext } from "react";
import type { ApiClient } from "../../shared/api/client";
import type { SessionUser } from "./types";

export type AuthState = {
  status: "checking" | "authenticated" | "anonymous" | "unavailable";
  user: SessionUser | null;
  sessionKey: number;
  busy: boolean;
  passwordChanged: boolean;
};
export type AuthValue = AuthState & {
  client: ApiClient;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  changePassword: (
    currentPassword: string,
    newPassword: string,
  ) => Promise<void>;
  reload: () => Promise<void>;
  logoutError: string | null;
  dismissLogoutError: () => void;
};
export const AuthContext = createContext<AuthValue | null>(null);
export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("AuthProvider is required.");
  return value;
}
