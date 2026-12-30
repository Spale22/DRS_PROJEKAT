import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ApiError, apiClient, type ApiClient } from "../../shared/api/client";
import { authorKeys, locationsRoot } from "../../shared/queryKeys";
import { AuthContext, type AuthState } from "./authContext";
import type { SessionUser } from "./types";

export function AuthProvider({
  children,
  client = apiClient,
}: {
  children: ReactNode;
  client?: ApiClient;
}) {
  const cache = useQueryClient();
  const [state, setState] = useState<AuthState>({
    status: "checking",
    user: null,
    sessionKey: 0,
    busy: false,
    passwordChanged: false,
  });
  const current = useRef(state);
  const operation = useRef(0);
  const accountChannel = useRef<BroadcastChannel | null>(null);
  const knownIdentity = useRef<string | null | undefined>(undefined);
  const [logoutError, setLogoutError] = useState<string | null>(null);

  const commit = useCallback(
    (
      status: AuthState["status"],
      user: SessionUser | null,
      busy = false,
      reset = false,
      notice?: boolean,
    ) => {
      const old = current.current;
      const clear =
        reset ||
        old.user?.id !== user?.id ||
        old.user?.role !== user?.role ||
        (old.status !== status &&
          (status === "anonymous" || status === "unavailable"));
      if (clear) cache.clear();
      else if (
        user?.role === "author" &&
        old.user &&
        (user.first_name !== old.user.first_name ||
          user.last_name !== old.user.last_name)
      ) {
        void cache.invalidateQueries({ queryKey: authorKeys.profile(user.id) });
        void cache.invalidateQueries({ queryKey: authorKeys.top });
        void cache.invalidateQueries({ queryKey: locationsRoot });
      }
      const next = {
        status,
        user,
        busy,
        sessionKey: old.sessionKey + (clear ? 1 : 0),
        passwordChanged:
          notice ?? (status === "authenticated" ? false : old.passwordChanged),
      };
      current.current = next;
      setState(next);
      // Announce only confirmed identity changes; a tab reacting to one must
      // not echo it back.
      if (status !== "authenticated" && status !== "anonymous") return;
      const identity = user ? `${user.id}:${user.role}` : null;
      const previous = knownIdentity.current;
      knownIdentity.current = identity;
      if (previous === identity || (previous === undefined && !identity))
        return;
      accountChannel.current?.postMessage({
        type: "identity_changed",
        identity,
      });
    },
    [cache],
  );

  const load = useCallback(
    async (signal?: AbortSignal) => {
      const id = ++operation.current;
      try {
        const user = await client.identity(signal);
        if (id === operation.current && !signal?.aborted) {
          commit("authenticated", user);
        }
      } catch (error) {
        if (
          signal?.aborted ||
          id !== operation.current ||
          (error instanceof ApiError &&
            ["session_changed", "aborted"].includes(error.code))
        )
          return;
        commit(
          error instanceof ApiError && error.status === 401
            ? "anonymous"
            : "unavailable",
          null,
        );
      }
    },
    [client, commit],
  );

  useEffect(() => {
    const controller = new AbortController();
    if (typeof BroadcastChannel !== "undefined") {
      const channel = new BroadcastChannel("kraj-vode-account");
      accountChannel.current = channel;
      channel.onmessage = (event: MessageEvent) => {
        if (
          event.data?.type !== "identity_changed" ||
          event.data.identity === knownIdentity.current
        ) {
          return;
        }
        knownIdentity.current = event.data.identity;
        operation.current++;
        commit("checking", null, true, true);
        void load(controller.signal);
      };
    }
    const unsubscribe = client.subscribe((event) => {
      // A confirmed mutation supersedes any earlier background identity read.
      operation.current++;
      if (event.type === "password_changed") {
        commit("anonymous", null, false, false, true);
      } else if (event.type === "expired") commit("anonymous", null);
      else {
        commit("authenticated", event.user, current.current.busy);
      }
    });
    void load(controller.signal);
    const onFocus = () => {
      if (!current.current.busy) {
        // A file picker can return focus too; retain forms until identity changes.
        void load(controller.signal);
      }
    };
    const onVisible = () => {
      if (document.visibilityState === "visible") onFocus();
    };
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      controller.abort();
      accountChannel.current?.close();
      accountChannel.current = null;
      unsubscribe();
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [client, commit, load]);

  async function login(email: string, password: string) {
    setLogoutError(null);
    operation.current++;
    commit("checking", null, true, true, false);
    try {
      const user = await client.login(email, password);
      commit("authenticated", user);
    } catch (error) {
      commit("anonymous", null);
      throw error;
    }
  }

  async function logout() {
    setLogoutError(null);
    operation.current++;
    const previous = current.current;
    commit("checking", null, true, true);
    try {
      await client.logout();
      commit("anonymous", null);
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401))
        commit(previous.status, previous.user);
      setLogoutError(
        error instanceof ApiError && error.status === 401
          ? "Sesija više nije važeća. Odjava nije potvrđena; prijavite se ponovo."
          : "Odjava nije potvrđena. Pokušajte ponovo.",
      );
      throw error;
    }
  }

  async function changePassword(currentPassword: string, newPassword: string) {
    if (current.current.busy)
      throw new ApiError(
        "Sačekajte završetak trenutne radnje.",
        0,
        "session_changed",
      );
    operation.current++;
    commit(current.current.status, current.current.user, true);
    try {
      await client.changePassword(currentPassword, newPassword);
    } catch (error) {
      commit(current.current.status, current.current.user);
      throw error;
    }
  }

  return (
    <AuthContext.Provider
      value={{
        ...state,
        client,
        login,
        logout,
        changePassword,
        reload: () => load(),
        logoutError,
        dismissLogoutError: () => setLogoutError(null),
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}
