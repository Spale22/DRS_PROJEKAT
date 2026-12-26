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
import { AdminAuthorRequestsPage } from "../../src/features/admin/AdminAuthorRequestsPage";
import {
  AuthContext,
  type AuthValue,
} from "../../src/features/auth/authContext";
import { RealtimeNotifications } from "../../src/features/notifications/RealtimeNotifications";
import { ApiClient } from "../../src/shared/api/client";
import { deferred, expired, fisher, reply } from "./authFixtures";

const PATH = "/api/v1/admin/author-requests";
const admin = { ...fisher, id: "2", role: "admin" } as const;
const request = (
  status: "pending" | "approved" | "rejected" = "pending",
  id = "91",
) => ({
  id,
  status,
  rejection_reason: status === "rejected" ? "Dopunite podatke." : null,
  created_at: "2026-12-19T10:00:00Z",
  decided_at: status === "pending" ? null : "2026-12-19T11:00:00Z",
  decided_by: status === "pending" ? null : admin.id,
  requester: { ...fisher, role: status === "approved" ? "author" : "fisher" },
});
const page = (items = [request()], changes = {}) => ({
  items,
  page: 1,
  page_size: 10,
  total: items.length,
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

function show(overrides: Partial<AuthValue> = {}, realtime = false) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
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
          <AdminAuthorRequestsPage />
          {realtime && <RealtimeNotifications />}
        </AuthContext.Provider>
      </QueryClientProvider>
    </MemoryRouter>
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

async function open(decision: "approved" | "rejected" = "approved") {
  await userEvent.click(
    await screen.findByRole("button", {
      name: decision === "approved" ? "Odobri zahtev" : "Odbij zahtev",
    }),
  );
  return screen.getByRole("dialog");
}
const confirm = (dialog: HTMLElement, decision = "approved") =>
  within(dialog).getByRole("button", {
    name: decision === "approved" ? "Potvrdi odobravanje" : "Potvrdi odbijanje",
  });
const refresh = () =>
  screen.getByRole("button", { name: "Proveri listu zahteva" });

it("loads pending requests and confirms approval with CSRF and honest email scheduling notice", async () => {
  let approved = false;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) => {
      if (options?.method === "POST") {
        approved = true;
        return reply(200, { request: request("approved"), email_queued: true });
      }
      return reply(200, page(approved ? [] : [request()]));
    });
  vi.stubGlobal("fetch", fetch);
  const { cache } = show();
  const invalidate = vi.spyOn(cache, "invalidateQueries");
  expect(
    await screen.findByRole("heading", { name: "Nikola Primer" }),
  ).toBeVisible();
  expect(fetch.mock.calls[0][0]).toBe(
    PATH + "?status=pending&page=1&page_size=10",
  );
  const dialog = await open();
  await userEvent.click(confirm(dialog));
  expect(
    await screen.findByText(
      "Odluka je sačuvana. Imejl obaveštenje je zakazano.",
    ),
  ).toBeVisible();
  expect(await screen.findByText("Nema zahteva na ovoj strani.")).toBeVisible();
  await waitFor(() =>
    expect(invalidate).toHaveBeenCalledWith({
      queryKey: ["author", fisher.id],
    }),
  );
  const [path, options] = fetch.mock.calls.find(
    ([, options]) => options?.method === "POST",
  )!;
  expect(path).toBe(PATH + "/91/decision");
  expect(JSON.parse(options?.body as string)).toEqual({ decision: "approved" });
  expect(new Headers(options?.headers).get("X-CSRF-TOKEN")).toBe("access");
  expect(options?.credentials).toBe("same-origin");
});

it("requires a nonblank bounded rejection reason and sends its trimmed text", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) =>
      options?.method === "POST"
        ? reply(200, { request: request("rejected"), email_queued: true })
        : reply(200, page()),
    );
  vi.stubGlobal("fetch", fetch);
  show();
  const dialog = await open("rejected");
  await userEvent.click(confirm(dialog, "rejected"));
  expect(
    await within(dialog).findByText("Unesite razlog odbijanja."),
  ).toBeVisible();
  const input = within(dialog).getByLabelText(/^Razlog odbijanja/);
  fireEvent.change(input, { target: { value: "x".repeat(1001) } });
  await userEvent.click(confirm(dialog, "rejected"));
  expect(
    await within(dialog).findByText("Dozvoljeno je najviše 1000 znakova."),
  ).toBeVisible();
  expect(
    fetch.mock.calls.filter(([, options]) => options?.method === "POST"),
  ).toHaveLength(0);
  fireEvent.change(input, { target: { value: "  Dopunite podatke. \n" } });
  await userEvent.click(confirm(dialog, "rejected"));
  await screen.findByText("Odluka je sačuvana. Imejl obaveštenje je zakazano.");
  expect(
    JSON.parse(
      fetch.mock.calls.find(([, options]) => options?.method === "POST")![1]
        ?.body as string,
    ),
  ).toEqual({ decision: "rejected", reason: "Dopunite podatke." });
});

it("reports committed approval even when email scheduling was not confirmed", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_path, options) =>
      options?.method === "POST"
        ? reply(200, { request: request("approved"), email_queued: false })
        : reply(200, page()),
    ),
  );
  show();
  const dialog = await open();
  await userEvent.click(confirm(dialog));
  expect(
    await screen.findByText(
      "Odluka je sačuvana, ali imejl obaveštenje nije potvrđeno zakazano.",
    ),
  ).toBeVisible();
});

it("filters status, resets pagination and displays historical reason as text", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (path) => {
      const rejected = String(path).includes("status=rejected");
      const item = rejected
        ? {
            ...request("rejected"),
            rejection_reason: "<script>ne izvršavati</script>",
          }
        : request();
      return reply(
        200,
        page([item], {
          page: String(path).includes("page=2&") ? 2 : 1,
          total: 11,
        }),
      );
    });
  vi.stubGlobal("fetch", fetch);
  const view = show();
  await screen.findByText("Strana 1 od 2");
  await userEvent.click(
    screen.getByRole("button", { name: "Sledeća strana zahteva" }),
  );
  expect(await screen.findByText("Strana 2 od 2")).toBeVisible();
  await userEvent.click(
    screen.getByRole("combobox", { name: "Status zahteva" }),
  );
  await userEvent.click(screen.getByRole("option", { name: "Odbijen" }));
  expect(
    await screen.findByText("Razlog odbijanja: <script>ne izvršavati</script>"),
  ).toBeVisible();
  expect(screen.getByText("Strana 1 od 2")).toBeVisible();
  expect(fetch.mock.calls.at(-1)?.[0]).toBe(
    PATH + "?status=rejected&page=1&page_size=10",
  );
  expect(screen.queryByRole("button", { name: "Odobri zahtev" })).toBeNull();
  expect(view.container.querySelector("script")).toBeNull();
});

it("recovers a failed list by explicit refresh", async () => {
  let available = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => (available ? reply(200, page([])) : reply(503))),
  );
  show();
  expect(
    await screen.findByText("Lista zahteva trenutno nije dostupna."),
  ).toBeVisible();
  available = true;
  await userEvent.click(refresh());
  expect(await screen.findByText("Nema zahteva na ovoj strani.")).toBeVisible();
});

it("keeps a way back when other decisions remove the last page", async () => {
  let removed = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path) => {
      const number = String(path).includes("page=2&") ? 2 : 1;
      return reply(
        200,
        page(number === 2 && removed ? [] : [request()], {
          page: number,
          total: removed ? 10 : 11,
        }),
      );
    }),
  );
  show();
  await screen.findByText("Strana 1 od 2");
  await userEvent.click(
    screen.getByRole("button", { name: "Sledeća strana zahteva" }),
  );
  await screen.findByText("Strana 2 od 2");
  removed = true;
  await userEvent.click(refresh());
  expect(
    await screen.findByText("Izabrana strana više nema zahteva."),
  ).toBeVisible();
  await userEvent.click(
    screen.getByRole("button", { name: "Prethodna strana zahteva" }),
  );
  expect(
    await screen.findByRole("button", { name: "Odobri zahtev" }),
  ).toBeEnabled();
});

it.each([fisher, { ...fisher, role: "author" as const }])(
  "does not query requests for role $role",
  (user) => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    show({ user });
    expect(
      screen.queryByRole("heading", { name: "Zahtevi za ulogu autora" }),
    ).toBeNull();
    expect(fetch).not.toHaveBeenCalled();
  },
);

it("does not submit twice while a decision is pending", async () => {
  const pending = deferred<Response>();
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) =>
      options?.method === "POST" ? pending.promise : reply(200, page()),
    );
  vi.stubGlobal("fetch", fetch);
  show();
  const dialog = await open();
  const button = confirm(dialog);
  fireEvent.click(button);
  fireEvent.click(button);
  await waitFor(() =>
    expect(
      fetch.mock.calls.filter(([, options]) => options?.method === "POST"),
    ).toHaveLength(1),
  );
  expect(
    within(dialog).getByRole("button", { name: "Čuvanje odluke…" }),
  ).toBeDisabled();
  await act(async () =>
    pending.resolve(
      reply(200, { request: request("approved"), email_queued: true }),
    ),
  );
  expect(
    await screen.findByText(
      "Odluka je sačuvana. Imejl obaveštenje je zakazano.",
    ),
  ).toBeVisible();
});

it("does not replay a lost decision response and requires status checking before another write", async () => {
  let committed = false;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) => {
      if (options?.method === "POST") {
        committed = true;
        throw new TypeError("lost response");
      }
      return reply(200, page(committed ? [] : [request()]));
    });
  vi.stubGlobal("fetch", fetch);
  show();
  const dialog = await open();
  await userEvent.click(confirm(dialog));
  expect(
    await screen.findByText(
      "Odluka nije potvrđena. Proverite listu pre ponavljanja.",
    ),
  ).toBeVisible();
  expect(confirm(dialog)).toBeDisabled();
  await userEvent.click(
    within(dialog).getByRole("button", { name: "Odustani" }),
  );
  expect(screen.getByRole("button", { name: "Odobri zahtev" })).toBeDisabled();
  await userEvent.click(refresh());
  expect(await screen.findByText("Nema zahteva na ovoj strani.")).toBeVisible();
  expect(
    fetch.mock.calls.filter(([, options]) => options?.method === "POST"),
  ).toHaveLength(1);
});

it("handles a competing decision as a conflict and refreshes without replay", async () => {
  let attempted = false;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) => {
      if (options?.method === "POST") {
        attempted = true;
        return reply(409, { error: { message: "Zahtev je već obrađen." } });
      }
      return reply(200, page(attempted ? [] : [request()]));
    });
  vi.stubGlobal("fetch", fetch);
  show();
  const dialog = await open();
  await userEvent.click(confirm(dialog));
  expect(await screen.findByText("Zahtev je već obrađen.")).toBeInTheDocument();
  expect(confirm(dialog)).toBeDisabled();
  await userEvent.click(
    within(dialog).getByRole("button", { name: "Odustani" }),
  );
  expect(await screen.findByText("Nema zahteva na ovoj strani.")).toBeVisible();
  expect(
    fetch.mock.calls.filter(([, options]) => options?.method === "POST"),
  ).toHaveLength(1);
});

it.each([500, 502, 503])(
  "requires checking the list after HTTP %s without replaying a decision",
  async (status) => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) =>
        options?.method === "POST" ? reply(status) : reply(200, page()),
      );
    vi.stubGlobal("fetch", fetch);
    show();
    const dialog = await open();
    await userEvent.click(confirm(dialog));
    expect(
      await screen.findByText(
        "Odluka nije potvrđena. Proverite listu pre ponavljanja.",
      ),
    ).toBeVisible();
    expect(confirm(dialog)).toBeDisabled();
    expect(
      fetch.mock.calls.filter(([, options]) => options?.method === "POST"),
    ).toHaveLength(1);
  },
);

it("preserves a confirmed success if reloading the list fails", async () => {
  let committed = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_path, options) => {
      if (options?.method === "POST") {
        committed = true;
        return reply(200, { request: request("approved"), email_queued: true });
      }
      return committed ? reply(503) : reply(200, page());
    }),
  );
  show();
  const dialog = await open();
  await userEvent.click(confirm(dialog));
  expect(
    await screen.findByText(
      "Odluka je sačuvana. Imejl obaveštenje je zakazano.",
    ),
  ).toBeVisible();
  expect(
    await screen.findByText("Lista zahteva trenutno nije dostupna."),
  ).toBeVisible();
});

it("rejects a malformed success response and never claims a confirmed decision", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_path, options) =>
      options?.method === "POST"
        ? reply(200, { request: request("approved", "92"), email_queued: true })
        : reply(200, page()),
    ),
  );
  show();
  const dialog = await open();
  await userEvent.click(confirm(dialog));
  expect(
    await screen.findByText(
      "Odluka nije potvrđena. Proverite listu pre ponavljanja.",
    ),
  ).toBeVisible();
  expect(confirm(dialog)).toBeDisabled();
});

it("rejects malformed or incorrectly filtered history instead of allowing decisions", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => reply(200, page([request("approved")]))),
  );
  show();
  expect(
    await screen.findByText("Lista zahteva trenutno nije dostupna."),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "Odobri zahtev" })).toBeNull();
});

it("aborts an old decision on identity change and keeps its result out of the new session cache", async () => {
  const response = deferred<Response>();
  let signal: AbortSignal | null | undefined;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_path, options) => {
      if (options?.method === "POST") {
        signal = options.signal;
        return response.promise;
      }
      return reply(200, page());
    }),
  );
  const view = show();
  const dialog = await open();
  await userEvent.click(confirm(dialog));
  view.changeIdentity(fisher);
  expect(signal?.aborted).toBe(true);
  await act(async () =>
    response.resolve(
      reply(200, { request: request("approved"), email_queued: true }),
    ),
  );
  expect(
    screen.queryByText("Odluka je sačuvana. Imejl obaveštenje je zakazano."),
  ).toBeNull();
  expect(view.cache.getQueryCache().getAll()).toHaveLength(0);
});

it("reuses shared refresh only after an explicit pre-execution expiry", async () => {
  let posts = 0;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (path, options) => {
      if (String(path).endsWith("/refresh")) return reply(200, { user: admin });
      if (options?.method === "POST")
        return ++posts === 1
          ? expired()
          : reply(200, { request: request("approved"), email_queued: true });
      return reply(200, page());
    });
  vi.stubGlobal("fetch", fetch);
  show();
  const dialog = await open();
  await userEvent.click(confirm(dialog));
  expect(
    await screen.findByText(
      "Odluka je sačuvana. Imejl obaveštenje je zakazano.",
    ),
  ).toBeVisible();
  expect(posts).toBe(2);
  expect(
    fetch.mock.calls.filter(([path]) => String(path).endsWith("/refresh")),
  ).toHaveLength(1);
});

it("refetches the real admin list on D role_request.created notifications", async () => {
  class TestSocket {
    static sockets: TestSocket[] = [];
    onopen: (() => void) | null = null;
    onclose: ((event: { code: number }) => void) | null = null;
    onmessage: ((event: { data: unknown }) => void) | null = null;
    close = vi.fn();
    constructor() {
      TestSocket.sockets.push(this);
    }
  }
  vi.stubGlobal("WebSocket", TestSocket);
  let created = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => reply(200, page(created ? [request()] : []))),
  );
  show({}, true);
  await screen.findByText("Nema zahteva na ovoj strani.");
  await waitFor(() => expect(TestSocket.sockets).toHaveLength(1));
  created = true;
  await act(async () =>
    TestSocket.sockets[0].onmessage?.({
      data: JSON.stringify({
        type: "role_request.created",
        data: { request_id: "91" },
      }),
    }),
  );
  expect(
    await screen.findByRole("heading", { name: "Nikola Primer" }),
  ).toBeVisible();
  expect(screen.getByText("Novi zahtev za ulogu autora.")).toBeVisible();
});
