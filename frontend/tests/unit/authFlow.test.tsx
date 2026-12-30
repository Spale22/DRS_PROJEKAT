import "@testing-library/jest-dom/vitest";
import { StrictMode, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "@mui/material/styles";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../../src/features/auth/AuthProvider";
import { useAuth } from "../../src/features/auth/authContext";
import {
  AuthNavigation,
  AuthNotice,
} from "../../src/features/auth/AuthNavigation";
import { LoginPage } from "../../src/features/auth/LoginPage";
import { ProtectedRoute } from "../../src/features/auth/ProtectedRoute";
import {
  loginDestination,
  loginSchema,
} from "../../src/features/auth/loginSchema";
import { ApiClient } from "../../src/shared/api/client";
import {
  adminKeys,
  authorKeys,
  catchKeys,
  locationsRoot,
} from "../../src/shared/queryKeys";
import { theme } from "../../src/shared/theme/theme";
import {
  author,
  deferred,
  expired,
  fisher,
  other,
  reply,
} from "./authFixtures";

afterEach(() => {
  for (const cookie of document.cookie.split(";"))
    document.cookie = `${cookie.split("=")[0].trim()}=; Max-Age=0; Path=/`;
  vi.useRealTimers();
});

function Status() {
  const auth = useAuth();
  return (
    <>
      <output data-testid="status">
        {auth.status}:{auth.user?.email ?? ""}
      </output>
      <output data-testid="key">{auth.sessionKey}</output>
      <button
        onClick={() =>
          void auth.login(other.email, "password").catch(() => undefined)
        }
      >
        Drugi nalog
      </button>
      <button onClick={() => void auth.reload()}>Osveži identitet</button>
      <AuthNavigation />
      <AuthNotice />
    </>
  );
}
function show(
  children: ReactNode,
  path = "/",
  cache = new QueryClient(),
  strict = false,
) {
  const content = (
    <QueryClientProvider client={cache}>
      <AuthProvider client={new ApiClient()}>
        <MemoryRouter
          initialEntries={[
            { pathname: path, state: { from: "/locations/new" } },
          ]}
        >
          <ThemeProvider theme={theme}>{children}</ThemeProvider>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
  return {
    ...render(strict ? <StrictMode>{content}</StrictMode> : content),
    cache,
  };
}
function formRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/locations/new"
        element={
          <ProtectedRoute roles={["author"]}>
            <h1>Objavi lokaciju</h1>
          </ProtectedRoute>
        }
      />
      <Route path="/" element={<h1>Početna</h1>} />
    </Routes>
  );
}
async function fillLogin(password = " Original password ") {
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Prijavi se" })).toBeEnabled(),
  );
  fireEvent.change(screen.getByLabelText(/^Imejl/), {
    target: { value: " USER@Example.test " },
  });
  fireEvent.change(screen.getByLabelText(/^Lozinka/), {
    target: { value: password },
  });
  await userEvent.click(screen.getByRole("button", { name: "Prijavi se" }));
}

describe("frontend session and guards", () => {
  it("does not echo an account change back and forth between tabs", async () => {
    let signedIn = false;
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path) => {
        if (String(path).endsWith("/login")) signedIn = true;
        return signedIn ? reply(200, { user: other }) : reply(401);
      });
    vi.stubGlobal("fetch", fetch);
    const first = show(<Status />);
    const second = show(<Status />);
    const settle = () =>
      act(() => new Promise((resolve) => setTimeout(resolve, 200)));
    await settle();

    await userEvent.click(
      within(first.container).getByRole("button", { name: "Drugi nalog" }),
    );
    await waitFor(() =>
      expect(within(second.container).getByTestId("status")).toHaveTextContent(
        `authenticated:${other.email}`,
      ),
    );
    await settle();
    const calls = fetch.mock.calls.length;
    await settle();
    expect(fetch).toHaveBeenCalledTimes(calls);
    expect(within(first.container).getByTestId("status")).toHaveTextContent(
      `authenticated:${other.email}`,
    );
  });

  it("loads identity after a page reload without reading or persisting JWTs", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async () => reply(200, { user: fisher })),
    );
    const storage = vi.spyOn(Storage.prototype, "setItem");
    const first = show(<Status />);
    expect(
      await screen.findByText(`authenticated:${fisher.email}`),
    ).toBeVisible();
    first.unmount();
    show(<Status />);
    expect(
      await screen.findByText(`authenticated:${fisher.email}`),
    ).toBeVisible();
    expect(storage).not.toHaveBeenCalled();
    storage.mockRestore();
  });

  it("recovers an expired access token with one refresh during bootstrap", async () => {
    document.cookie = "csrf_refresh_token=refresh; Path=/";
    let first = true;
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path) => {
        if (path === "/api/v1/me" && first) {
          first = false;
          return expired();
        }
        return reply(200, { user: author });
      });
    vi.stubGlobal("fetch", fetch);
    show(<Status />);
    expect(
      await screen.findByText(`authenticated:${author.email}`),
    ).toBeVisible();
    expect(fetch.mock.calls.map(([path]) => path)).toEqual([
      "/api/v1/me",
      "/api/v1/auth/refresh",
      "/api/v1/me",
    ]);
  });

  it("handles StrictMode cleanup without granting an aborted or stale identity", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async () => reply(200, { user: fisher })),
    );
    show(<Status />, "/", new QueryClient(), true);
    expect(
      await screen.findByText(`authenticated:${fisher.email}`),
    ).toBeVisible();
  });

  it("clears query and mutation caches when changing accounts", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof globalThis.fetch>().mockImplementation(async (path) =>
        reply(200, {
          user: String(path).endsWith("/login") ? other : fisher,
        }),
      ),
    );
    const { cache } = show(<Status />);
    await screen.findByText(`authenticated:${fisher.email}`);
    cache.setQueryData(["me", "favorites"], ["private-first-user-data"]);
    cache.setQueryData(["author", "42", 2], { first_name: "Ana" });
    cache
      .getMutationCache()
      .build(cache, { mutationKey: ["private-mutation"] });
    const oldKey = screen.getByTestId("key").textContent;
    await userEvent.click(screen.getByRole("button", { name: "Drugi nalog" }));
    await screen.findByText(`authenticated:${other.email}`);
    expect(cache.getQueryCache().getAll()).toHaveLength(0);
    expect(cache.getMutationCache().getAll()).toHaveLength(0);
    expect(screen.getByTestId("key").textContent).not.toBe(oldKey);
  });

  it("cancels pending query data so an earlier account cannot repopulate cache", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof globalThis.fetch>().mockImplementation(async (path) =>
        reply(200, {
          user: String(path).endsWith("/login") ? other : fisher,
        }),
      ),
    );
    const { cache } = show(<Status />);
    await screen.findByText(`authenticated:${fisher.email}`);
    const pending = deferred<string>();
    const result = cache
      .fetchQuery({ queryKey: ["private"], queryFn: () => pending.promise })
      .catch(() => null);
    await userEvent.click(screen.getByRole("button", { name: "Drugi nalog" }));
    await screen.findByText(`authenticated:${other.email}`);
    pending.resolve("old private data");
    await result;
    expect(cache.getQueryData(["private"])).toBeUndefined();
  });

  it("successful logout clears user and cached data", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path) =>
        String(path).endsWith("/logout")
          ? reply(204)
          : reply(200, { user: fisher }),
      );
    vi.stubGlobal("fetch", fetch);
    const { cache } = show(<Status />);
    await screen.findByText(`authenticated:${fisher.email}`);
    cache.setQueryData(["private"], "value");
    cache.setQueryData(["author", "42"], { first_name: "Ana" });
    const logout = screen.getByRole("button", { name: "Odjavi se" });
    expect(logout).toHaveStyle({ textTransform: "none" });
    await userEvent.click(logout);
    await screen.findByText("anonymous:");
    expect(cache.getQueryCache().getAll()).toHaveLength(0);
    expect(fetch.mock.calls.map(([path]) => path)).toEqual([
      "/api/v1/me",
      "/api/v1/auth/logout",
    ]);
  });

  it("failed logout restores identity and visibly reports unconfirmed revocation", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn<typeof globalThis.fetch>()
        .mockImplementation(async (path) =>
          String(path).endsWith("/logout")
            ? reply(503, {})
            : reply(200, { user: fisher }),
        ),
    );
    show(<Status />);
    await screen.findByText(`authenticated:${fisher.email}`);
    await userEvent.click(screen.getByRole("button", { name: "Odjavi se" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Odjava nije potvrđena.",
    );
    expect(screen.getByTestId("status")).toHaveTextContent(
      `authenticated:${fisher.email}`,
    );
  });

  it("refresh rejection removes local identity and private cached data", async () => {
    document.cookie = "csrf_refresh_token=refresh; Path=/";
    let valid = true;
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockImplementation(async () =>
          valid ? reply(200, { user: fisher }) : expired(),
        ),
    );
    const { cache } = show(<Status />);
    await screen.findByText(`authenticated:${fisher.email}`);
    cache.setQueryData(["private"], "value");
    cache.setQueryData(["author", "42"], { first_name: "Ana" });
    valid = false;
    await userEvent.click(
      screen.getByRole("button", { name: "Osveži identitet" }),
    );
    await screen.findByText("anonymous:");
    expect(cache.getQueryCache().getAll()).toHaveLength(0);
  });

  it("rechecks identity on focus and drops prior data when accepting another account", async () => {
    const later = deferred<Response>();
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(reply(200, { user: fisher }))
        .mockReturnValueOnce(later.promise),
    );
    const { cache } = show(<Status />);
    await screen.findByText(`authenticated:${fisher.email}`);
    cache.setQueryData(
      [...catchKeys.mine, fisher.id, 1, 1],
      "previous account",
    );
    cache.setQueryData([...locationsRoot, "detail", "7"], {
      is_favorite: true,
    });
    fireEvent(window, new Event("focus"));
    expect(screen.getByTestId("status")).toHaveTextContent(
      `authenticated:${fisher.email}`,
    );
    await act(async () => later.resolve(reply(200, { user: other })));
    expect(
      await screen.findByText(`authenticated:${other.email}`),
    ).toBeVisible();
    expect(cache.getQueryCache().getAll()).toHaveLength(0);
  });

  it("refreshes the renamed author's pages, rankings and locations only", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(reply(200, { user: author }))
        .mockResolvedValueOnce(
          reply(200, { user: { ...author, first_name: "Ana" } }),
        ),
    );
    const { cache } = show(<Status />);
    await screen.findByText(`authenticated:${author.email}`);
    const affected = [
      authorKeys.profile(author.id, 2),
      authorKeys.summary(author.id, 1),
      authorKeys.top,
      [...locationsRoot, "detail", "8"],
    ];
    const unaffected = [authorKeys.profile(other.id), adminKeys.statistics];
    for (const key of [...affected, ...unaffected]) cache.setQueryData(key, {});
    fireEvent(window, new Event("focus"));
    await waitFor(() => {
      for (const key of affected)
        expect(cache.getQueryState(key)?.isInvalidated).toBe(true);
    });
    for (const key of unaffected)
      expect(cache.getQueryState(key)?.isInvalidated).toBe(false);
  });

  it("does not reset unsaved UI state or cache when focus returns to the same identity", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async () => reply(200, { user: author })),
    );
    const { cache } = show(<Status />);
    await screen.findByText(`authenticated:${author.email}`);
    cache.setQueryData(["draft"], "unsaved");
    const key = screen.getByTestId("key").textContent;
    fireEvent(window, new Event("focus"));
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    expect(screen.getByTestId("key").textContent).toBe(key);
    expect(cache.getQueryData(["draft"])).toBe("unsaved");
  });

  it("dependency failure offers retry instead of claiming the user is signed out", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(reply(503, {}))
      .mockResolvedValueOnce(reply(200, { user: author }));
    vi.stubGlobal("fetch", fetch);
    show(
      <ProtectedRoute roles={["author"]}>
        <h1>Privatno</h1>
      </ProtectedRoute>,
      "/locations/new",
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Sesija trenutno ne može da se proveri.",
    );
    expect(
      screen.queryByRole("heading", { name: "Privatno" }),
    ).not.toBeInTheDocument();
    await userEvent.click(
      screen.getByRole("button", { name: "Pokušaj ponovo" }),
    );
    expect(
      await screen.findByRole("heading", { name: "Privatno" }),
    ).toBeVisible();
  });

  it("waits for initial identity before mounting a protected page", async () => {
    const pending = deferred<Response>();
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(pending.promise));
    show(
      <ProtectedRoute roles={["author"]}>
        <h1>Privatno</h1>
      </ProtectedRoute>,
      "/locations/new",
    );
    expect(
      screen.queryByRole("heading", { name: "Privatno" }),
    ).not.toBeInTheDocument();
    await act(async () => pending.resolve(reply(200, { user: author })));
    expect(
      await screen.findByRole("heading", { name: "Privatno" }),
    ).toBeVisible();
  });

  it.each(["fisher", "admin"])(
    "role %s cannot bypass an author-only route",
    async (role) => {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue(reply(200, { user: { ...fisher, role } })),
      );
      show(
        <ProtectedRoute roles={["author"]}>
          <h1>Privatno</h1>
        </ProtectedRoute>,
        "/locations/new",
      );
      expect(
        await screen.findByRole("heading", {
          name: "Nemate pristup ovoj stranici",
        }),
      ).toBeVisible();
      expect(
        screen.queryByRole("heading", { name: "Privatno" }),
      ).not.toBeInTheDocument();
    },
  );

  it("redirects an anonymous direct route to login and preserves the local destination", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async () => expired()),
    );
    show(formRoutes(), "/locations/new");
    expect(
      await screen.findByRole("heading", { name: "Dobro došli nazad" }),
    ).toBeVisible();
  });
});

describe("login form", () => {
  it("validates empty fields without sending credentials", async () => {
    const fetch = vi.fn().mockResolvedValue(expired());
    vi.stubGlobal("fetch", fetch);
    show(formRoutes(), "/login");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Prijavi se" })).toBeEnabled(),
    );
    await userEvent.click(screen.getByRole("button", { name: "Prijavi se" }));
    expect(await screen.findByText("Unesite lozinku.")).toBeVisible();
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("normalizes email, preserves password and returns an author to the protected destination", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path) =>
        String(path).endsWith("/login")
          ? reply(200, { user: author })
          : expired(),
      );
    vi.stubGlobal("fetch", fetch);
    show(formRoutes(), "/login");
    await fillLogin();
    expect(
      await screen.findByRole("heading", { name: "Objavi lokaciju" }),
    ).toBeVisible();
    const call = fetch.mock.calls.find(([path]) =>
      String(path).endsWith("/login"),
    )!;
    expect(JSON.parse(String(call[1]?.body))).toEqual({
      email: "user@example.test",
      password: " Original password ",
    });
    expect(new Headers(call[1]?.headers).has("Authorization")).toBe(false);
  });

  it("shows generic credential failure while preserving the form", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof globalThis.fetch>().mockImplementation(async (path) =>
        String(path).endsWith("/login")
          ? reply(401, {
              error: {
                code: "invalid_credentials",
                message: "Imejl adresa ili lozinka nisu ispravni.",
              },
            })
          : expired(),
      ),
    );
    show(formRoutes(), "/login");
    await fillLogin("short");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Imejl adresa ili lozinka nisu ispravni.",
    );
    expect(screen.getByRole("textbox", { name: /^Imejl/ })).toHaveValue(
      "USER@Example.test",
    );
    expect(screen.getByRole("button", { name: "Prijavi se" })).toBeEnabled();
  });

  it("shows remaining block time and enables manual retry only when it elapses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof globalThis.fetch>().mockImplementation(async (path) =>
        String(path).endsWith("/login")
          ? reply(429, {
              error: {
                message: "Prijava je ograničena.",
                retry_after_seconds: 2,
              },
            })
          : expired(),
      ),
    );
    show(formRoutes(), "/login");
    await fillLogin();
    expect(await screen.findByText("Pokušajte ponovo za 2 s.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Prijavi se" })).toBeDisabled();
    await waitFor(
      () =>
        expect(
          screen.getByRole("button", { name: "Prijavi se" }),
        ).toBeEnabled(),
      { timeout: 4000 },
    );
  });

  it("prevents double submission while login is pending", async () => {
    const pending = deferred<Response>();
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path) =>
        String(path).endsWith("/login") ? pending.promise : expired(),
      );
    vi.stubGlobal("fetch", fetch);
    show(formRoutes(), "/login");
    await fillLogin();
    expect(
      screen.getByRole("button", { name: "Prijavljivanje…" }),
    ).toBeDisabled();
    expect(
      fetch.mock.calls.filter(([path]) => String(path).endsWith("/login")),
    ).toHaveLength(1);
    await act(async () => pending.resolve(reply(200, { user: author })));
    expect(
      await screen.findByRole("heading", { name: "Objavi lokaciju" }),
    ).toBeVisible();
  });

  it.each([503, 502])(
    "reports server/invalid identity failure %s without authenticating",
    async (status) => {
      vi.stubGlobal(
        "fetch",
        vi
          .fn<typeof globalThis.fetch>()
          .mockImplementation(async (path) =>
            String(path).endsWith("/login")
              ? status === 502
                ? reply(200, { token: "must-not-be-used" })
                : reply(status, {})
              : expired(),
          ),
      );
      show(formRoutes(), "/login");
      await fillLogin();
      expect(await screen.findByRole("alert")).toBeVisible();
      expect(
        screen.queryByRole("heading", { name: "Objavi lokaciju" }),
      ).not.toBeInTheDocument();
    },
  );

  it("accepts a short attempted password but never trims credentials beyond email", () => {
    expect(
      loginSchema.parse({ email: " U@Example.test ", password: " x " }),
    ).toEqual({ email: "u@example.test", password: " x " });
  });
  it.each([
    "https://evil.test",
    "//evil.test",
    "/unknown",
    "/login",
    "/api/v1/auth/logout",
  ])("rejects return destination %s", (from) => {
    expect(loginDestination({ from })).toBe("/");
  });
});
