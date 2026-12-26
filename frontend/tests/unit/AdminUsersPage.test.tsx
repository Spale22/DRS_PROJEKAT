import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AdminUsersPage } from "../../src/features/admin/AdminUsersPage";
import {
  AuthContext,
  type AuthValue,
} from "../../src/features/auth/authContext";
import { ApiClient } from "../../src/shared/api/client";
import { account, admin, usersPage } from "./adminUsersFixtures";
import { deferred, expired, fisher, reply } from "./authFixtures";

const PATH = "/api/v1/admin/users";
const uncertain = "Brisanje nije potvrđeno. Proverite listu pre nove radnje.";
beforeEach(() => {
  document.cookie = "csrf_access_token=access; Path=/";
  document.cookie = "csrf_refresh_token=refresh; Path=/";
});
afterEach(() => {
  for (const cookie of document.cookie.split(";"))
    document.cookie = `${cookie.split("=")[0].trim()}=; Max-Age=0; Path=/`;
});

function show(overrides: Partial<AuthValue> = {}) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  const value: AuthValue = {
    client: new ApiClient(),
    user: admin,
    status: "authenticated",
    sessionKey: 1,
    busy: false,
    passwordChanged: false,
    login: vi.fn(),
    logout: vi.fn(),
    changePassword: vi.fn(),
    reload: vi.fn(),
    logoutError: null,
    dismissLogoutError: vi.fn(),
    ...overrides,
  };
  const tree = (state: AuthValue) => (
    <MemoryRouter>
      <QueryClientProvider client={cache}>
        <AuthContext.Provider value={state}>
          <AdminUsersPage />
        </AuthContext.Provider>
      </QueryClientProvider>
    </MemoryRouter>
  );
  const view = render(tree(value));
  return {
    ...view,
    cache,
    changeIdentity: (user: AuthValue["user"], sessionKey = 2) => {
      cache.clear();
      view.rerender(tree({ ...value, user, sessionKey }));
    },
  };
}

async function open(email = fisher.email) {
  await userEvent.click(
    await screen.findByRole("button", { name: `Obriši korisnika ${email}` }),
  );
  return screen.getByRole("dialog");
}
const confirm = (dialog: HTMLElement) =>
  within(dialog).getByRole("button", { name: "Potvrdi brisanje" });
const check = (dialog: HTMLElement) =>
  within(dialog).getByRole("checkbox", { name: /Razumem posledice/ });
const choose = async (dialog: HTMLElement, mode = "account_only") => {
  await userEvent.click(
    within(dialog).getByRole("radio", {
      name:
        mode === "account_only"
          ? "Samo nalog — sačuvaj objavljeni sadržaj"
          : "Nalog i povezani resursi",
    }),
  );
  await userEvent.click(check(dialog));
  await waitFor(() => expect(confirm(dialog)).toBeEnabled());
};
const refresh = () =>
  screen.getByRole("button", { name: "Proveri listu korisnika" });

it("shows loading then minimal user fields, the role and registration date", async () => {
  const response = deferred<Response>();
  const fetch = vi.fn().mockReturnValue(response.promise);
  vi.stubGlobal("fetch", fetch);
  show();
  expect(screen.getByRole("status")).toHaveTextContent("Učitavanje korisnika…");
  await act(async () => response.resolve(reply(200, usersPage())));
  const table = await screen.findByRole("table", { name: "Korisnici" });
  expect(table).toHaveTextContent("Nikola Primer");
  expect(table).toHaveTextContent(fisher.email);
  expect(table).toHaveTextContent("Ribolovac");
  expect(table.querySelector("time")).toHaveAttribute(
    "datetime",
    account().created_at,
  );
  expect(fetch.mock.calls[0][0]).toBe(PATH + "?role=all&page=1&page_size=10");
});

it.each(["account_only", "with_resources"])(
  "confirms %s with CSRF and invalidates related caches only after success",
  async (mode) => {
    let deleted = false;
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) => {
        if (options?.method === "DELETE") {
          deleted = true;
          return reply(200, { id: "42", mode });
        }
        return reply(200, usersPage(deleted ? [] : [account()]));
      });
    vi.stubGlobal("fetch", fetch);
    const view = show();
    const related = [
      ["admin", "requests", "2", 1, "pending", 1],
      ["admin", "statistics"],
      ["authors-top"],
      ["locations", "list"],
      ["author", "42"],
      ["author", "43", 2],
    ];
    for (const key of related) view.cache.setQueryData(key, { old: true });
    view.cache.setQueryData(["unrelated"], { keep: true });
    const dialog = await open();
    await choose(dialog, mode);
    if (mode === "with_resources")
      expect(within(dialog).getByText(/uklanja i tuđe ulove/)).toBeVisible();
    else
      expect(
        within(dialog).getByText(/Njihove slike ostaju sačuvane/),
      ).toBeVisible();
    for (const key of related)
      expect(view.cache.getQueryState(key)?.isInvalidated).toBe(false);
    await userEvent.click(confirm(dialog));
    expect(
      await screen.findByText(
        new RegExp(`Korisnik ${fisher.email} je obrisan`),
      ),
    ).toBeVisible();
    expect(
      await screen.findByText("Nema korisnika na ovoj strani."),
    ).toBeVisible();
    const [path, options] = fetch.mock.calls.find(
      ([, options]) => options?.method === "DELETE",
    )!;
    expect(path).toBe(`${PATH}/42?mode=${mode}`);
    expect(options?.body).toBeUndefined();
    expect(new Headers(options?.headers).get("X-CSRF-TOKEN")).toBe("access");
    expect(options?.credentials).toBe("same-origin");
    for (const key of related)
      expect(view.cache.getQueryState(key)?.isInvalidated).toBe(true);
    expect(view.cache.getQueryState(["unrelated"])?.isInvalidated).toBe(false);
  },
);

it("requires an explicit mode and confirmation, and cancel never deletes", async () => {
  const fetch = vi.fn().mockResolvedValue(reply(200, usersPage()));
  vi.stubGlobal("fetch", fetch);
  show();
  const dialog = await open();
  for (const radio of within(dialog).getAllByRole("radio"))
    expect(radio).not.toBeChecked();
  expect(check(dialog)).toBeDisabled();
  expect(confirm(dialog)).toBeDisabled();
  await userEvent.click(
    within(dialog).getByRole("radio", { name: "Nalog i povezani resursi" }),
  );
  expect(confirm(dialog)).toBeDisabled();
  await userEvent.click(
    within(dialog).getByRole("button", { name: "Odustani" }),
  );
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(
    fetch.mock.calls.filter(([, options]) => options?.method === "DELETE"),
  ).toHaveLength(0);
});

it("resets confirmation when changing the deletion mode", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(200, usersPage())));
  show();
  const dialog = await open();
  await choose(dialog);
  await userEvent.click(
    within(dialog).getByRole("radio", { name: "Nalog i povezani resursi" }),
  );
  expect(check(dialog)).not.toBeChecked();
  expect(confirm(dialog)).toBeDisabled();
  await userEvent.click(check(dialog));
  await waitFor(() => expect(confirm(dialog)).toBeEnabled());
});

it("disables self deletion but allows selecting a different administrator", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        reply(
          200,
          usersPage([
            account({ ...admin }),
            account({
              id: "3",
              role: "admin",
              email: "other-admin@example.test",
            }),
          ]),
        ),
      ),
  );
  show();
  expect(await screen.findByText("Vaš nalog")).toBeVisible();
  expect(
    screen.getByRole("button", { name: `Obriši korisnika ${admin.email}` }),
  ).toBeDisabled();
  expect(
    screen.getByRole("button", {
      name: "Obriši korisnika other-admin@example.test",
    }),
  ).toBeEnabled();
});

it.each([fisher, { ...fisher, role: "author" as const }, null])(
  "does not query admin data for unauthorized identity %#",
  (user) => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    show({ user });
    expect(
      screen.queryByRole("heading", { name: "Upravljanje korisnicima" }),
    ).toBeNull();
    expect(fetch).not.toHaveBeenCalled();
  },
);

it("filters roles, resets pagination and renders untrusted names as text", async () => {
  const fetch = vi.fn(async (path) => {
    const query = new URL(String(path), window.location.origin).searchParams;
    const author = query.get("role") === "author";
    return reply(
      200,
      usersPage(
        [
          account(
            author
              ? { role: "author", first_name: "<script>tekst</script>" }
              : {},
          ),
        ],
        {
          page: Number(query.get("page")),
          total: 11,
        },
      ),
    );
  });
  vi.stubGlobal("fetch", fetch);
  const view = show();
  await screen.findByText("Strana 1 od 2");
  await userEvent.click(
    screen.getByRole("button", { name: "Sledeća strana korisnika" }),
  );
  await screen.findByText("Strana 2 od 2");
  await userEvent.click(
    screen.getByRole("combobox", { name: "Uloga korisnika" }),
  );
  await userEvent.click(screen.getByRole("option", { name: "Autor" }));
  expect(
    await screen.findByText("<script>tekst</script> Primer"),
  ).toBeVisible();
  expect(screen.getByText("Strana 1 od 2")).toBeVisible();
  expect(fetch.mock.calls.at(-1)?.[0]).toBe(
    PATH + "?role=author&page=1&page_size=10",
  );
  expect(view.container.querySelector("script")).toBeNull();
});

it("shows an empty list without pagination", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(200, usersPage([]))));
  show();
  expect(
    await screen.findByText("Nema korisnika na ovoj strani."),
  ).toBeVisible();
  expect(screen.queryByRole("table")).toBeNull();
  expect(
    screen.queryByRole("button", { name: "Sledeća strana korisnika" }),
  ).toBeNull();
});

it("recovers a failed list through explicit refresh", async () => {
  let available = false;
  const fetch = vi.fn(async () =>
    available ? reply(200, usersPage()) : reply(503),
  );
  vi.stubGlobal("fetch", fetch);
  show();
  await screen.findByText(
    "Lista korisnika trenutno nije dostupna. Proverite listu ponovo.",
  );
  expect(fetch).toHaveBeenCalledTimes(1);
  available = true;
  await userEvent.click(refresh());
  expect(
    await screen.findByRole("button", {
      name: `Obriši korisnika ${fisher.email}`,
    }),
  ).toBeEnabled();
});

it("prevents duplicate deletion and closing the dialog while the write is pending", async () => {
  const response = deferred<Response>();
  let deleted = false;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) =>
      options?.method === "DELETE"
        ? response.promise
        : reply(200, usersPage(deleted ? [] : [account()])),
    );
  vi.stubGlobal("fetch", fetch);
  show();
  const dialog = await open();
  await choose(dialog);
  const button = confirm(dialog);
  fireEvent.click(button);
  fireEvent.click(button);
  await waitFor(() =>
    expect(
      fetch.mock.calls.filter(([, options]) => options?.method === "DELETE"),
    ).toHaveLength(1),
  );
  expect(
    within(dialog).getByRole("button", { name: "Brisanje…" }),
  ).toBeDisabled();
  expect(
    within(dialog).getByRole("button", { name: "Odustani" }),
  ).toBeDisabled();
  fireEvent.keyDown(dialog, { key: "Escape" });
  expect(screen.getByRole("dialog")).toBeVisible();
  deleted = true;
  await act(async () =>
    response.resolve(reply(200, { id: "42", mode: "account_only" })),
  );
  await screen.findByText(/Korisnik user@example.test je obrisan/);
});

it("does not retry a lost response and requires a fresh check and new selection", async () => {
  let committed = false;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) => {
      if (options?.method === "DELETE") {
        committed = true;
        throw new TypeError("lost response");
      }
      return reply(200, usersPage(committed ? [] : [account()]));
    });
  vi.stubGlobal("fetch", fetch);
  show();
  const dialog = await open();
  await choose(dialog);
  await userEvent.click(confirm(dialog));
  expect(await within(dialog).findByText(uncertain)).toBeVisible();
  expect(confirm(dialog)).toBeDisabled();
  await userEvent.click(
    within(dialog).getByRole("button", { name: "Odustani" }),
  );
  expect(
    screen.getByRole("button", { name: `Obriši korisnika ${fisher.email}` }),
  ).toBeDisabled();
  await userEvent.click(refresh());
  expect(
    await screen.findByText("Nema korisnika na ovoj strani."),
  ).toBeVisible();
  expect(
    screen.queryByText(/Korisnik user@example.test je obrisan/),
  ).toBeNull();
  expect(
    fetch.mock.calls.filter(([, options]) => options?.method === "DELETE"),
  ).toHaveLength(1);
});

it.each([500, 502, 503])(
  "blocks further deletion after an uncertain HTTP %s result",
  async (status) => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) =>
        options?.method === "DELETE" ? reply(status) : reply(200, usersPage()),
      );
    vi.stubGlobal("fetch", fetch);
    show();
    const dialog = await open();
    await choose(dialog);
    await userEvent.click(confirm(dialog));
    expect(await within(dialog).findByText(uncertain)).toBeVisible();
    expect(confirm(dialog)).toBeDisabled();
    expect(
      fetch.mock.calls.filter(([, options]) => options?.method === "DELETE"),
    ).toHaveLength(1);
  },
);

it.each([404, 409])(
  "handles HTTP %s without assuming success or replaying the DELETE",
  async (status) => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) =>
        options?.method === "DELETE"
          ? reply(status, {
              error: { message: "Korisnik više ne može biti obrisan." },
            })
          : reply(200, usersPage()),
      );
    vi.stubGlobal("fetch", fetch);
    show();
    const dialog = await open();
    await choose(dialog);
    await userEvent.click(confirm(dialog));
    await within(dialog).findByText("Korisnik više ne može biti obrisan.");
    expect(confirm(dialog)).toBeDisabled();
    await userEvent.click(
      within(dialog).getByRole("button", { name: "Proveri listu korisnika" }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const fresh = await open();
    expect(confirm(fresh)).toBeDisabled();
    expect(check(fresh)).not.toBeChecked();
  },
);

it("keeps the uncertain outcome blocked when explicit refresh fails or focus refresh succeeds", async () => {
  let available = true;
  vi.stubGlobal(
    "fetch",
    vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) => {
        if (options?.method === "DELETE") {
          available = false;
          return reply(503);
        }
        return available ? reply(200, usersPage()) : reply(503);
      }),
  );
  const view = show();
  const dialog = await open();
  await choose(dialog);
  await userEvent.click(confirm(dialog));
  await within(dialog).findByText(uncertain);
  await userEvent.click(
    within(dialog).getByRole("button", { name: "Proveri listu korisnika" }),
  );
  expect(confirm(dialog)).toBeDisabled();
  available = true;
  await act(async () => {
    await view.cache.invalidateQueries({ queryKey: ["admin", "users"] });
  });
  expect(confirm(dialog)).toBeDisabled();
  await userEvent.click(
    within(dialog).getByRole("button", { name: "Proveri listu korisnika" }),
  );
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("preserves a confirmed deletion if the following list reload fails", async () => {
  let committed = false;
  vi.stubGlobal(
    "fetch",
    vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) => {
        if (options?.method === "DELETE") {
          committed = true;
          return reply(200, { id: "42", mode: "account_only" });
        }
        return committed ? reply(503) : reply(200, usersPage());
      }),
  );
  show();
  const dialog = await open();
  await choose(dialog);
  await userEvent.click(confirm(dialog));
  expect(
    await screen.findByText(/Korisnik user@example.test je obrisan/),
  ).toBeVisible();
  expect(
    await screen.findByText(
      "Lista korisnika trenutno nije dostupna. Proverite listu ponovo.",
    ),
  ).toBeVisible();
  expect(screen.queryByText(uncertain)).toBeNull();
});

it("does not show success for a response confirming another user or deletion mode", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) =>
        options?.method === "DELETE"
          ? reply(200, { id: "99", mode: "with_resources" })
          : reply(200, usersPage()),
      ),
  );
  show();
  const dialog = await open();
  await choose(dialog);
  await userEvent.click(confirm(dialog));
  expect(await within(dialog).findByText(uncertain)).toBeVisible();
  expect(confirm(dialog)).toBeDisabled();
});

it("returns to the previous page after deleting the only remaining row on page two", async () => {
  let deleted = false;
  vi.stubGlobal(
    "fetch",
    vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path, options) => {
        if (options?.method === "DELETE") {
          deleted = true;
          return reply(200, { id: "42", mode: "account_only" });
        }
        const page =
          new URL(String(path), window.location.origin).searchParams.get(
            "page",
          ) === "2"
            ? 2
            : 1;
        return reply(
          200,
          usersPage(
            page === 2
              ? deleted
                ? []
                : [account()]
              : [account({ id: "43", email: "page-one@example.test" })],
            {
              page,
              total: deleted ? 10 : 11,
            },
          ),
        );
      }),
  );
  show();
  await screen.findByText("Strana 1 od 2");
  await userEvent.click(
    screen.getByRole("button", { name: "Sledeća strana korisnika" }),
  );
  await screen.findByText("Strana 2 od 2");
  const dialog = await open();
  await choose(dialog);
  await userEvent.click(confirm(dialog));
  expect(await screen.findByText("page-one@example.test")).toBeVisible();
  await waitFor(() =>
    expect(
      screen.queryByRole("button", { name: "Prethodna strana korisnika" }),
    ).toBeNull(),
  );
});

it("keeps a way back when another administrator empties the current page", async () => {
  let removed = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path) => {
      const page =
        new URL(String(path), window.location.origin).searchParams.get(
          "page",
        ) === "2"
          ? 2
          : 1;
      return reply(
        200,
        usersPage(removed && page === 2 ? [] : [account()], {
          page,
          total: removed ? 10 : 11,
        }),
      );
    }),
  );
  show();
  await screen.findByText("Strana 1 od 2");
  await userEvent.click(
    screen.getByRole("button", { name: "Sledeća strana korisnika" }),
  );
  await screen.findByText("Strana 2 od 2");
  removed = true;
  await userEvent.click(refresh());
  expect(
    await screen.findByText("Izabrana strana više nema korisnika."),
  ).toBeVisible();
  await userEvent.click(
    screen.getByRole("button", { name: "Prethodna strana korisnika" }),
  );
  expect(
    await screen.findByRole("button", {
      name: `Obriši korisnika ${fisher.email}`,
    }),
  ).toBeEnabled();
  await waitFor(() =>
    expect(
      screen.queryByRole("button", { name: "Prethodna strana korisnika" }),
    ).toBeNull(),
  );
});

it("aborts a late delete on identity change and cannot populate the next session", async () => {
  const response = deferred<Response>();
  let signal: AbortSignal | null | undefined;
  vi.stubGlobal(
    "fetch",
    vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) => {
        if (options?.method === "DELETE") {
          signal = options.signal;
          return response.promise;
        }
        return reply(200, usersPage());
      }),
  );
  const view = show();
  const dialog = await open();
  await choose(dialog);
  await userEvent.click(confirm(dialog));
  view.changeIdentity(fisher);
  expect(signal?.aborted).toBe(true);
  await act(async () =>
    response.resolve(reply(200, { id: "42", mode: "account_only" })),
  );
  expect(screen.queryByText(/je obrisan/)).toBeNull();
  expect(view.cache.getQueryCache().getAll()).toHaveLength(0);
});

it("aborts a write when leaving the page", async () => {
  const response = deferred<Response>();
  let signal: AbortSignal | null | undefined;
  vi.stubGlobal(
    "fetch",
    vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) => {
        if (options?.method === "DELETE") {
          signal = options.signal;
          return response.promise;
        }
        return reply(200, usersPage());
      }),
  );
  const view = show();
  const dialog = await open();
  await choose(dialog);
  await userEvent.click(confirm(dialog));
  view.unmount();
  expect(signal?.aborted).toBe(true);
  await act(async () =>
    response.resolve(reply(200, { id: "42", mode: "account_only" })),
  );
});

it("uses the shared refresh only after a pre-execution token expiry", async () => {
  let attempts = 0;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (path, options) => {
      if (String(path).endsWith("/refresh")) return reply(200, { user: admin });
      if (options?.method === "DELETE")
        return ++attempts === 1
          ? expired()
          : reply(200, { id: "42", mode: "account_only" });
      return reply(200, usersPage());
    });
  vi.stubGlobal("fetch", fetch);
  show();
  const dialog = await open();
  await choose(dialog);
  await userEvent.click(confirm(dialog));
  expect(
    await screen.findByText(/Korisnik user@example.test je obrisan/),
  ).toBeVisible();
  expect(attempts).toBe(2);
  expect(
    fetch.mock.calls.filter(([path]) => String(path).endsWith("/refresh")),
  ).toHaveLength(1);
});

it("rejects a malformed list rather than exposing deletion controls", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(reply(200, usersPage([account()], { page: 2 }))),
  );
  show();
  expect(
    await screen.findByText(
      "Lista korisnika trenutno nije dostupna. Proverite listu ponovo.",
    ),
  ).toBeVisible();
  expect(
    screen.queryByRole("button", { name: `Obriši korisnika ${fisher.email}` }),
  ).toBeNull();
});
