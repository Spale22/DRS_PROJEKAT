import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import {
  AuthContext,
  type AuthValue,
} from "../../src/features/auth/authContext";
import { ProfileImageForm } from "../../src/features/auth/ProfileImageForm";
import { ApiClient } from "../../src/shared/api/client";
import { author, deferred, fisher, reply } from "./authFixtures";

const IMAGE_PATH = "/api/v1/users/42/image";
const WRITE_PATH = "/api/v1/me/image";
const NativeURL = URL;
const bytes = new Uint8Array([137, 80, 78, 71]);
const binary = () =>
  new Response(bytes, { headers: { "Content-Type": "image/png" } });
beforeEach(() => {
  document.cookie = "csrf_access_token=access; Path=/";
  vi.stubGlobal(
    "URL",
    class extends NativeURL {
      static createObjectURL = vi.fn(() => "blob:test-preview");
      static revokeObjectURL = vi.fn();
    },
  );
});

function show(overrides: Partial<AuthValue> = {}, compact = false) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  const value: AuthValue = {
    client: new ApiClient(),
    user: fisher,
    sessionKey: 1,
    status: "authenticated",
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
  const view = render(
    <QueryClientProvider client={cache}>
      <AuthContext.Provider value={value}>
        <ProfileImageForm
          identity={compact ? <span>Nikola Primer</span> : undefined}
        />
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
  return { ...view, cache };
}
const select = (
  file = new File([bytes], "photo.png", { type: "image/png" }),
) => {
  fireEvent.change(screen.getByLabelText("Izaberite profilnu sliku"), {
    target: { files: [file] },
  });
};

it("keeps explicit image confirmation in the compact profile card", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) =>
      options?.method === "PUT"
        ? reply(200, { image_url: IMAGE_PATH })
        : reply(404),
    );
  vi.stubGlobal("fetch", fetch);
  show({}, true);
  const input = await screen.findByLabelText("Izaberite profilnu sliku");
  await waitFor(() => expect(input).toBeEnabled());
  expect(screen.queryByRole("button", { name: "Sačuvaj sliku" })).toBeNull();
  select();
  expect(
    screen.getByRole("img", { name: "Pregled izabrane slike" }),
  ).toBeVisible();
  expect(
    fetch.mock.calls.some(([, options]) => options?.method === "PUT"),
  ).toBe(false);
  await userEvent.click(screen.getByRole("button", { name: "Sačuvaj sliku" }));
  expect(await screen.findByText("Profilna slika je sačuvana.")).toBeVisible();
});

it.each([fisher, author])(
  "sends image multipart with CSRF and refreshes public images for $role",
  async (user) => {
    let stored = false;
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path, options) => {
        if (options?.method === "PUT") {
          stored = true;
          return reply(200, { image_url: IMAGE_PATH });
        }
        expect(path).toBe(IMAGE_PATH);
        return stored ? binary() : reply(404);
      });
    vi.stubGlobal("fetch", fetch);
    const { cache } = show({ user });
    const invalidate = vi.spyOn(cache, "invalidateQueries");
    expect(await screen.findByText("Nemate profilnu sliku.")).toBeVisible();
    select();
    expect(
      screen.getByRole("img", { name: "Pregled izabrane slike" }),
    ).toBeVisible();
    expect(screen.queryByText("Profilna slika je sačuvana.")).toBeNull();
    await userEvent.click(
      screen.getByRole("button", { name: "Sačuvaj sliku" }),
    );
    expect(
      await screen.findByText("Profilna slika je sačuvana."),
    ).toBeVisible();
    expect(
      await screen.findByRole("img", { name: "Sačuvana profilna slika" }),
    ).toBeVisible();
    expect(
      invalidate.mock.calls.some(
        ([filters]) => filters?.queryKey?.[0] === "author",
      ),
    ).toBe(user.role === "author");
    const [path, options] = fetch.mock.calls.find(
      ([, options]) => options?.method === "PUT",
    )!;
    expect(path).toBe(WRITE_PATH);
    expect(options?.body).toBeInstanceOf(FormData);
    const form = options?.body as FormData;
    expect([...form.keys()]).toEqual(["image"]);
    expect((form.get("image") as File).name).toBe("photo.png");
    expect(new Headers(options?.headers).get("Content-Type")).toBeNull();
    expect(new Headers(options?.headers).get("X-CSRF-TOKEN")).toBe("access");
    expect(options?.credentials).toBe("same-origin");
  },
);

it("shows dependency unavailability, disables edits and can retry when the service becomes available", async () => {
  let available = false;
  const fetch = vi.fn(async () =>
    available ? reply(404) : reply(503, { error: { code: "unavailable" } }),
  );
  vi.stubGlobal("fetch", fetch);
  show();
  expect(
    await screen.findByText(
      "Profilna slika trenutno nije dostupna. Pokušajte kasnije.",
    ),
  ).toBeVisible();
  expect(screen.getByLabelText("Izaberite profilnu sliku")).toBeDisabled();
  expect(screen.getByRole("button", { name: "Sačuvaj sliku" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Ukloni sliku" })).toBeDisabled();
  expect(screen.queryByText("Nemate profilnu sliku.")).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(1);
  available = true;
  await userEvent.click(
    screen.getByRole("button", { name: "Osveži prikaz slike" }),
  );
  expect(await screen.findByText("Nemate profilnu sliku.")).toBeVisible();
  expect(screen.getByLabelText("Izaberite profilnu sliku")).toBeEnabled();
});

it("deletes the image only after a confirmed null response", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) =>
      options?.method === "DELETE" ? reply(200, { image_url: null }) : binary(),
    );
  vi.stubGlobal("fetch", fetch);
  show();
  await screen.findByRole("img", { name: "Sačuvana profilna slika" });
  await userEvent.click(screen.getByRole("button", { name: "Ukloni sliku" }));
  expect(await screen.findByText("Profilna slika je uklonjena.")).toBeVisible();
  expect(screen.getByText("Nemate profilnu sliku.")).toBeVisible();
  const [path, options] = fetch.mock.calls.find(
    ([, options]) => options?.method === "DELETE",
  )!;
  expect(path).toBe(WRITE_PATH);
  expect(options?.body).toBeUndefined();
});

it("can replace or discard an unsaved selection while retaining the stored image", async () => {
  const fetch = vi.fn(async () => binary());
  vi.stubGlobal("fetch", fetch);
  const view = show();
  await screen.findByRole("img", { name: "Sačuvana profilna slika" });
  select(new File([bytes], "first.png", { type: "image/png" }));
  expect(screen.getByText("first.png — pregled pre čuvanja")).toBeVisible();
  select(new File([bytes], "replacement.png", { type: "image/png" }));
  expect(screen.queryByText("first.png — pregled pre čuvanja")).toBeNull();
  expect(
    screen.getByText("replacement.png — pregled pre čuvanja"),
  ).toBeVisible();
  expect(
    screen.getByRole("img", { name: "Sačuvana profilna slika" }),
  ).toBeVisible();
  expect(URL.revokeObjectURL).toHaveBeenCalled();
  await userEvent.click(
    screen.getByRole("button", { name: "Odustani od izbora" }),
  );
  expect(
    screen.queryByRole("img", { name: "Pregled izabrane slike" }),
  ).toBeNull();
  expect(
    screen.getByRole("img", { name: "Sačuvana profilna slika" }),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "Sačuvaj sliku" })).toBeDisabled();
  expect(fetch).toHaveBeenCalledTimes(1);
  view.unmount();
});

it("loads the persisted server image after remounting with an empty query cache", async () => {
  let stored = false;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) => {
      if (options?.method === "PUT") {
        stored = true;
        return reply(200, { image_url: IMAGE_PATH });
      }
      return stored ? binary() : reply(404);
    });
  vi.stubGlobal("fetch", fetch);
  const first = show();
  await screen.findByText("Nemate profilnu sliku.");
  select();
  await userEvent.click(screen.getByRole("button", { name: "Sačuvaj sliku" }));
  await screen.findByRole("img", { name: "Sačuvana profilna slika" });
  first.unmount();
  first.cache.clear();
  show();
  expect(
    await screen.findByRole("img", { name: "Sačuvana profilna slika" }),
  ).toBeVisible();
  expect(
    screen.queryByRole("img", { name: "Pregled izabrane slike" }),
  ).toBeNull();
  expect(
    fetch.mock.calls.filter(([, options]) => options?.method === "PUT"),
  ).toHaveLength(1);
});

it.each([
  new File([bytes], "x.svg", { type: "image/svg+xml" }),
  new File([], "empty.png", { type: "image/png" }),
  new File([new Uint8Array(5 * 1024 * 1024 + 1)], "large.png", {
    type: "image/png",
  }),
])("rejects an invalid file before any mutation", async (file) => {
  const fetch = vi.fn(async () => reply(404));
  vi.stubGlobal("fetch", fetch);
  show();
  await screen.findByText("Nemate profilnu sliku.");
  select(file);
  expect(
    screen.getByText("Izaberite JPEG, PNG ili WebP sliku do 5 MiB."),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "Sačuvaj sliku" })).toBeDisabled();
  expect(fetch).toHaveBeenCalledTimes(1);
});

it.each([422, 503, 0, 200])(
  "does not replay a rejected or uncertain upload (%s)",
  async (status) => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) => {
        if (options?.method !== "PUT") return reply(404);
        if (!status) throw new Error("lost response");
        return reply(status, {
          error: { code: "failure", fields: { image: "Neispravna slika." } },
        });
      });
    vi.stubGlobal("fetch", fetch);
    show();
    await screen.findByText("Nemate profilnu sliku.");
    select();
    await userEvent.click(
      screen.getByRole("button", { name: "Sačuvaj sliku" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      status === 422 ? "Neispravna slika." : "Promena slike nije potvrđena.",
    );
    expect(screen.queryByText("Profilna slika je sačuvana.")).toBeNull();
    expect(
      fetch.mock.calls.filter(([, options]) => options?.method === "PUT"),
    ).toHaveLength(1);
    expect(
      screen.getByRole("img", { name: "Pregled izabrane slike" }),
    ).toBeVisible();
  },
);

it("prevents duplicate submissions while pending", async () => {
  const pending = deferred<Response>();
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) =>
      options?.method === "PUT" ? pending.promise : reply(404),
    );
  vi.stubGlobal("fetch", fetch);
  show();
  await screen.findByText("Nemate profilnu sliku.");
  select();
  await userEvent.click(screen.getByRole("button", { name: "Sačuvaj sliku" }));
  expect(screen.getByRole("button", { name: "Obrada slike…" })).toBeDisabled();
  expect(screen.getByLabelText("Izaberite profilnu sliku")).toBeDisabled();
  expect(
    fetch.mock.calls.filter(([, options]) => options?.method === "PUT"),
  ).toHaveLength(1);
  await act(async () => pending.resolve(reply(503)));
});

it("aborts an outstanding upload on unmount and never repopulates cleared private cache", async () => {
  const pending = deferred<Response>();
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) =>
      options?.method === "PUT" ? pending.promise : reply(404),
    );
  vi.stubGlobal("fetch", fetch);
  const { unmount, cache } = show();
  await screen.findByText("Nemate profilnu sliku.");
  select();
  await userEvent.click(screen.getByRole("button", { name: "Sačuvaj sliku" }));
  const options = fetch.mock.calls.find(
    ([, options]) => options?.method === "PUT",
  )![1]!;
  unmount();
  cache.clear();
  expect(options.signal?.aborted).toBe(true);
  await act(async () => pending.resolve(reply(200, { image_url: IMAGE_PATH })));
  expect(cache.getQueryCache().getAll()).toHaveLength(0);
  expect(URL.revokeObjectURL).toHaveBeenCalled();
});

it("does not give administrators controls to change their profile image", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => reply(404)),
  );
  show({ user: { ...fisher, role: "admin" } });
  await screen.findByText("Nemate profilnu sliku.");
  expect(screen.queryByLabelText("Izaberite profilnu sliku")).toBeNull();
  expect(screen.queryByRole("button", { name: "Ukloni sliku" })).toBeNull();
});

it("rejects a JSON error disguised as a successful binary response", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => reply(200, { image_url: "untrusted" })),
  );
  show();
  expect(
    await screen.findByText(
      "Profilna slika trenutno nije dostupna. Pokušajte kasnije.",
    ),
  ).toBeVisible();
  expect(screen.queryByRole("img")).toBeNull();
});
