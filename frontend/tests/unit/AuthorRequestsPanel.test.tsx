import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AuthorRequestsPanel } from "../../src/features/auth/AuthorRequestsPanel";
import {
  AuthContext,
  type AuthValue,
} from "../../src/features/auth/authContext";
import { ApiClient } from "../../src/shared/api/client";
import { deferred, expired, fisher, other, reply } from "./authFixtures";

const PATH = "/api/v1/me/author-requests";
const request = (
  status: "pending" | "approved" | "rejected" = "pending",
  id = "91",
) => ({
  id,
  status,
  created_at: "2026-12-19T10:00:00Z",
  decided_at: status === "pending" ? null : "2026-12-19T11:00:00Z",
  rejection_reason: status === "rejected" ? "Dopunite podatke o sebi." : null,
});
const history = (items: ReturnType<typeof request>[] = [], changes = {}) => ({
  items,
  page: 1,
  page_size: 10,
  total: items.length,
  has_pending: items.some((item) => item.status === "pending"),
  ...changes,
});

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
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const value: AuthValue = {
    client: new ApiClient(),
    user: fisher,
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
    <QueryClientProvider client={cache}>
      <AuthContext.Provider value={state}>
        <AuthorRequestsPanel />
      </AuthContext.Provider>
    </QueryClientProvider>
  );
  const view = render(tree(value));
  return {
    ...view,
    cache,
    changeIdentity: (user: AuthValue["user"]) => {
      cache.clear();
      view.rerender(tree({ ...value, user, sessionKey: value.sessionKey + 1 }));
    },
  };
}

const send = () =>
  screen.getByRole("button", { name: "Pošalji zahtev za autora" });
const refresh = () =>
  screen.getByRole("button", { name: "Proveri status zahteva" });

it("loads empty private history and sends only an empty JSON object with access CSRF", async () => {
  let created = false;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) => {
      if (options?.method === "POST") {
        created = true;
        return reply(201, { request: request() });
      }
      return reply(200, history(created ? [request()] : []));
    });
  vi.stubGlobal("fetch", fetch);
  show();
  expect(
    await screen.findByText("Još nemate podnetih zahteva na ovoj strani."),
  ).toBeVisible();
  await userEvent.click(send());
  expect(
    await screen.findByText("Zahtev je poslat i čeka odluku administratora."),
  ).toBeVisible();
  expect(await screen.findByText("Na čekanju")).toBeVisible();
  expect(send()).toBeDisabled();
  const [path, options] = fetch.mock.calls.find(
    ([, options]) => options?.method === "POST",
  )!;
  expect(path).toBe(PATH);
  expect(JSON.parse(options?.body as string)).toEqual({});
  expect(new Headers(options?.headers).get("X-CSRF-TOKEN")).toBe("access");
  expect(options?.credentials).toBe("same-origin");
  expect(fetch.mock.calls[0][0]).toBe(PATH + "?page=1&page_size=10");
});

it("does not allow submitting while initial history is loading or already pending", async () => {
  const pending = deferred<Response>();
  const fetch = vi.fn(() => pending.promise);
  vi.stubGlobal("fetch", fetch);
  show();
  expect(send()).toBeDisabled();
  await act(async () => pending.resolve(reply(200, history([request()]))));
  expect(await screen.findByText("Na čekanju")).toBeVisible();
  expect(send()).toBeDisabled();
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("shows rejection reason as text and permits a new request", async () => {
  const rejected = {
    ...request("rejected"),
    rejection_reason: "<script>ne izvršavati</script>",
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => reply(200, history([rejected]))),
  );
  const view = show();
  expect(await screen.findByText("Odbijen")).toBeVisible();
  expect(
    screen.getByText("Razlog odbijanja: <script>ne izvršavati</script>"),
  ).toBeVisible();
  expect(view.container.querySelector("script")).toBeNull();
  expect(send()).toBeEnabled();
});

it("lets authors view approved history without a submit control", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => reply(200, history([request("approved")]))),
  );
  show({ user: { ...fisher, role: "author" } });
  expect(await screen.findByText("Odobren")).toBeVisible();
  expect(screen.getByText("Već imate ulogu autora.")).toBeVisible();
  expect(
    screen.queryByRole("button", { name: "Pošalji zahtev za autora" }),
  ).toBeNull();
});

it("does not show private request controls or issue a read for an admin", () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  show({ user: { ...fisher, role: "admin" } });
  expect(
    screen.queryByRole("heading", { name: "Zahtev za ulogu autora" }),
  ).toBeNull();
  expect(fetch).not.toHaveBeenCalled();
});

it("paginates history and respects a pending request outside the visible page", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (path) => {
      const page = String(path).includes("page=2&") ? 2 : 1;
      return reply(
        200,
        history([request("rejected", String(page))], {
          page,
          total: 11,
          has_pending: true,
        }),
      );
    });
  vi.stubGlobal("fetch", fetch);
  show();
  await screen.findByText("Strana 1 od 2");
  await userEvent.click(
    screen.getByRole("button", { name: "Sledeća strana zahteva" }),
  );
  expect(await screen.findByText("Strana 2 od 2")).toBeVisible();
  expect(send()).toBeDisabled();
  expect(fetch.mock.calls.at(-1)?.[0]).toBe(PATH + "?page=2&page_size=10");
});

it("keeps edits disabled after a load failure and recovers by checking status", async () => {
  let available = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => (available ? reply(200, history()) : reply(503))),
  );
  show();
  expect(
    await screen.findByText("Istorija zahteva trenutno nije dostupna."),
  ).toBeVisible();
  expect(send()).toBeDisabled();
  available = true;
  await userEvent.click(refresh());
  expect(
    await screen.findByText("Još nemate podnetih zahteva na ovoj strani."),
  ).toBeVisible();
  expect(send()).toBeEnabled();
});

it.each([0, 503, 200])(
  "requires a status check after an uncertain submission instead of repeating it (%s)",
  async (status) => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) => {
        if (options?.method !== "POST") return reply(200, history());
        if (!status) throw new Error("lost response");
        return reply(status, {});
      });
    vi.stubGlobal("fetch", fetch);
    show();
    await screen.findByText("Još nemate podnetih zahteva na ovoj strani.");
    await userEvent.click(send());
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Slanje zahteva nije potvrđeno.",
    );
    expect(send()).toBeDisabled();
    expect(
      fetch.mock.calls.filter(([, options]) => options?.method === "POST"),
    ).toHaveLength(1);
    await userEvent.click(refresh());
    await waitFor(() => expect(send()).toBeEnabled());
  },
);

it("shows a conflict and refreshes pending status without posting again", async () => {
  let conflicted = false;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) => {
      if (options?.method === "POST") {
        conflicted = true;
        return reply(409, {
          error: {
            code: "conflict",
            message: "Već imate zahtev za autora na čekanju.",
          },
        });
      }
      return reply(200, history(conflicted ? [request()] : []));
    });
  vi.stubGlobal("fetch", fetch);
  show();
  await screen.findByText("Još nemate podnetih zahteva na ovoj strani.");
  await userEvent.click(send());
  expect(await screen.findByText("Na čekanju")).toBeVisible();
  expect(send()).toBeDisabled();
  expect(
    fetch.mock.calls.filter(([, options]) => options?.method === "POST"),
  ).toHaveLength(1);
});

it("checks the status of a lost response and never creates another request when the first was committed", async () => {
  let committed = false;
  const reload = vi.fn();
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) => {
      if (options?.method === "POST") {
        committed = true;
        throw new Error("response lost after commit");
      }
      return reply(200, history(committed ? [request()] : []));
    });
  vi.stubGlobal("fetch", fetch);
  show({ reload });
  await screen.findByText("Još nemate podnetih zahteva na ovoj strani.");
  await userEvent.click(send());
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Slanje zahteva nije potvrđeno.",
  );
  await userEvent.click(refresh());
  expect(await screen.findByText("Na čekanju")).toBeVisible();
  expect(send()).toBeDisabled();
  expect(reload).toHaveBeenCalledOnce();
  expect(
    fetch.mock.calls.filter(([, options]) => options?.method === "POST"),
  ).toHaveLength(1);
});

it("retains confirmed creation if the following history read fails and blocks another submission", async () => {
  let committed = false;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) => {
      if (options?.method === "POST") {
        committed = true;
        return reply(201, { request: request() });
      }
      return committed ? reply(503) : reply(200, history());
    });
  vi.stubGlobal("fetch", fetch);
  show();
  await screen.findByText("Još nemate podnetih zahteva na ovoj strani.");
  await userEvent.click(send());
  expect(
    await screen.findByText("Istorija zahteva trenutno nije dostupna."),
  ).toBeVisible();
  expect(
    screen.getByText("Zahtev je poslat i čeka odluku administratora."),
  ).toBeVisible();
  expect(send()).toBeDisabled();
  expect(
    fetch.mock.calls.filter(([, options]) => options?.method === "POST"),
  ).toHaveLength(1);
});

it("prevents duplicate submission while waiting for the server", async () => {
  const pending = deferred<Response>();
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) =>
      options?.method === "POST" ? pending.promise : reply(200, history()),
    );
  vi.stubGlobal("fetch", fetch);
  show();
  await screen.findByText("Još nemate podnetih zahteva na ovoj strani.");
  await userEvent.click(send());
  expect(
    screen.getByRole("button", { name: "Slanje zahteva…" }),
  ).toBeDisabled();
  expect(refresh()).toBeDisabled();
  expect(
    fetch.mock.calls.filter(([, options]) => options?.method === "POST"),
  ).toHaveLength(1);
  await act(async () => pending.resolve(reply(503)));
});

it("cancels a pending submission at unmount and cannot restore old private cache", async () => {
  const pending = deferred<Response>();
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) =>
      options?.method === "POST" ? pending.promise : reply(200, history()),
    );
  vi.stubGlobal("fetch", fetch);
  const { unmount, cache } = show();
  await screen.findByText("Još nemate podnetih zahteva na ovoj strani.");
  await userEvent.click(send());
  const options = fetch.mock.calls.find(
    ([, options]) => options?.method === "POST",
  )![1]!;
  unmount();
  cache.clear();
  expect(options.signal?.aborted).toBe(true);
  await act(async () => pending.resolve(reply(201, { request: request() })));
  expect(cache.getQueryCache().getAll()).toHaveLength(0);
});

it("clears the old history when another identity takes over", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => reply(200, history([request("rejected")]))),
  );
  const { changeIdentity } = show();
  await screen.findByText("Razlog odbijanja: Dopunite podatke o sebi.");
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => reply(200, history())),
  );
  changeIdentity(other);
  expect(
    await screen.findByText("Još nemate podnetih zahteva na ovoj strani."),
  ).toBeVisible();
  expect(
    screen.queryByText("Razlog odbijanja: Dopunite podatke o sebi."),
  ).toBeNull();
});

it("handles access expiry with one shared refresh before the rejected POST is retried", async () => {
  let changes = 0;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (path, options) => {
      if (String(path).endsWith("/refresh"))
        return reply(200, { user: fisher });
      if (options?.method === "POST")
        return ++changes === 1 ? expired() : reply(201, { request: request() });
      return reply(200, history(changes === 2 ? [request()] : []));
    });
  vi.stubGlobal("fetch", fetch);
  show();
  await screen.findByText("Još nemate podnetih zahteva na ovoj strani.");
  await userEvent.click(send());
  expect(
    await screen.findByText("Zahtev je poslat i čeka odluku administratora."),
  ).toBeVisible();
  expect(fetch.mock.calls.filter(([path]) => path === PATH)).toHaveLength(2);
  expect(
    fetch.mock.calls.filter(([path]) => String(path).endsWith("/refresh")),
  ).toHaveLength(1);
});

it("rejects an invalid history response instead of enabling the submit button", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      reply(
        200,
        history([], { items: [{ ...request(), status: "admin" }], total: 1 }),
      ),
    ),
  );
  show();
  expect(
    await screen.findByText("Istorija zahteva trenutno nije dostupna."),
  ).toBeVisible();
  expect(send()).toBeDisabled();
  expect(
    within(
      screen.getByRole("region", { name: "Zahtev za ulogu autora" }),
    ).queryByRole("list"),
  ).toBeNull();
});
