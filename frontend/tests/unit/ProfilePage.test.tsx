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
import { expect, it, vi } from "vitest";
import { AuthProvider } from "../../src/features/auth/AuthProvider";
import { ProfilePage } from "../../src/features/auth/ProfilePage";
import { ProtectedRoute } from "../../src/features/auth/ProtectedRoute";
import { ApiClient } from "../../src/shared/api/client";
import { theme } from "../../src/shared/theme/theme";
import { fisher, reply, deferred } from "./authFixtures";

const original = {
  ...fisher,
  birth_date: "2000-05-20",
  gender: "muski",
  country: "Srbija",
  street: "Primer",
  street_number: "12A",
  created_at: "2026-12-18T10:00:00Z",
};
const publicAuthor = {
  id: "42",
  first_name: "Nikola",
  last_name: "Primer",
  created_at: original.created_at,
  image_url: null,
  average_rating: 4.5,
  largest_catch: {
    species_name: "Šaran",
    weight_kg: 9.125,
    caught_on: "2025-06-03",
    location_id: "8",
    location_name: "Sava",
  },
  locations: {
    page: 1,
    page_size: 20,
    total: 1,
    items: [{ id: "8", name: "Sava", water_type: "Reka", image_url: null }],
  },
};
function stubFetch(
  handler: typeof globalThis.fetch,
  countsHandler?: typeof globalThis.fetch,
  authorHandler?: typeof globalThis.fetch,
  imageHandler?: typeof globalThis.fetch,
) {
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof globalThis.fetch>().mockImplementation((path, options) =>
      String(path).endsWith("/image")
        ? imageHandler
          ? imageHandler(path, options)
          : Promise.resolve(reply(404))
        : String(path).includes("/author-requests")
          ? Promise.resolve(
              reply(200, {
                items: [],
                page: 1,
                page_size: 10,
                total: 0,
                has_pending: false,
              }),
            )
          : /\/me\/(favorites|catches)\?/.test(String(path))
            ? countsHandler
              ? countsHandler(path, options)
              : Promise.resolve(
                  reply(200, { items: [], page: 1, page_size: 20, total: 0 }),
                )
            : String(path) === "/api/v1/authors/42"
              ? authorHandler
                ? authorHandler(path, options)
                : Promise.resolve(reply(200, publicAuthor))
              : handler(path, options),
    ),
  );
}
function show() {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={cache}>
      <AuthProvider client={new ApiClient()}>
        <MemoryRouter initialEntries={["/profile"]}>
          <ThemeProvider theme={theme}>
            <Routes>
              <Route
                path="/profile"
                element={
                  <ProtectedRoute>
                    <ProfilePage />
                  </ProtectedRoute>
                }
              />
              <Route path="/login" element={<h1>Prijava</h1>} />
            </Routes>
          </ThemeProvider>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
  return cache;
}
const street = () => screen.getByRole("textbox", { name: /^Ulica/ });
const save = () => screen.getByRole("button", { name: "Sačuvaj profil" });
async function loaded() {
  // Bootstrap identity and the private profile are separate asynchronous reads.
  await userEvent.click(
    await screen.findByRole("button", { name: "Izmeni" }, { timeout: 5000 }),
  );
  const input = await screen.findByRole(
    "textbox",
    { name: /^Ulica/ },
    { timeout: 5000 },
  );
  expect(input).toHaveValue("Primer");
}

it("shows profile fields and keeps the password change in a separate form", async () => {
  stubFetch(vi.fn(async () => reply(200, { user: original })));
  show();
  await loaded();
  expect(screen.getByLabelText(/^Datum rođenja/)).toHaveValue("2000-05-20");
  expect(screen.getByLabelText(/^Kućni broj/)).toHaveValue("12A");
  expect(screen.getByText("Ribolovac")).toBeVisible();
  expect(
    screen.getByRole("heading", { name: "Nikola Primer", level: 1 }),
  ).toBeVisible();
  expect(
    within(screen.getByRole("region", { name: "Pregled profila" })).getByRole(
      "heading",
      { name: "Nikola Primer" },
    ),
  ).toBeVisible();
  expect(
    screen.getByText(
      new Date(original.created_at).toLocaleDateString("sr-Latn-RS"),
    ),
  ).toBeVisible();
  expect(
    within(
      screen.getByRole("form", { name: "Izmena profila" }),
    ).queryByLabelText(/lozinka/i),
  ).toBeNull();
  expect(screen.getByRole("form", { name: "Promena lozinke" })).toBeVisible();
  for (const [earlier, later] of [
    ["Izmena profila", "Promena lozinke"],
    ["Promena lozinke", "Uloga"],
  ]) {
    const first = screen.getByRole(earlier === "Uloga" ? "region" : "form", {
      name: earlier,
    });
    const second = screen.getByRole(later === "Uloga" ? "region" : "form", {
      name: later,
    });
    expect(
      first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  }
  expect(screen.queryByText("Objavljene lokacije")).toBeNull();
  expect(save()).toBeDisabled();
});

it("shows image controls only while editing and safely handles selection and upload", async () => {
  const NativeURL = URL;
  vi.stubGlobal(
    "URL",
    class extends NativeURL {
      static createObjectURL = vi.fn(() => "blob:profile-preview");
      static revokeObjectURL = vi.fn();
    },
  );
  const pending = deferred<Response>();
  const image = new Uint8Array([137, 80, 78, 71]);
  const imageFetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) =>
      options?.method === "PUT"
        ? pending.promise
        : new Response(image, { headers: { "Content-Type": "image/png" } }),
    );
  stubFetch(
    async () => reply(200, { user: original }),
    undefined,
    undefined,
    imageFetch,
  );
  show();
  await screen.findByRole("img", { name: "Sačuvana profilna slika" });
  expect(screen.queryByLabelText("Izaberite profilnu sliku")).toBeNull();
  expect(screen.queryByRole("button", { name: "Ukloni sliku" })).toBeNull();
  await loaded();
  const input = screen.getByLabelText("Izaberite profilnu sliku");
  await waitFor(() => expect(input).toBeEnabled());
  expect(screen.getByRole("button", { name: "Ukloni sliku" })).toBeEnabled();
  const file = new File([image], "photo.png", { type: "image/png" });
  fireEvent.change(input, { target: { files: [file] } });
  fireEvent.change(street(), { target: { value: "Nova ulica" } });
  expect(save()).toBeDisabled();
  expect(
    screen.getByText(
      "Sačuvajte sliku ili odustanite od njenog izbora pre čuvanja profila.",
    ),
  ).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Otkaži" }));
  expect(screen.queryByLabelText("Izaberite profilnu sliku")).toBeNull();
  await loaded();
  const nextInput = screen.getByLabelText("Izaberite profilnu sliku");
  await waitFor(() => expect(nextInput).toBeEnabled());
  expect(
    screen.queryByRole("img", { name: "Pregled izabrane slike" }),
  ).toBeNull();
  fireEvent.change(nextInput, { target: { files: [file] } });
  await userEvent.click(screen.getByRole("button", { name: "Sačuvaj sliku" }));
  expect(screen.getByRole("button", { name: "Otkaži" })).toBeDisabled();
  await act(async () =>
    pending.resolve(reply(200, { image_url: "/api/v1/users/42/image" })),
  );
  expect(await screen.findByText("Profilna slika je sačuvana.")).toBeVisible();
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Otkaži" })).toBeEnabled(),
  );
});

it("sends only changed fields and updates the confirmed profile", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) =>
      reply(200, {
        user:
          options?.method === "PATCH"
            ? { ...original, street: "Nova ulica" }
            : original,
      }),
    );
  stubFetch(fetch);
  show();
  await loaded();
  fireEvent.change(street(), { target: { value: " Nova ulica " } });
  await userEvent.click(save());
  expect(await screen.findByText("Profil je sačuvan.")).toBeVisible();
  expect(screen.getByText("Nova ulica")).toBeVisible();
  const patch = fetch.mock.calls.find(
    ([, options]) => options?.method === "PATCH",
  );
  expect(patch?.[0]).toBe("/api/v1/me");
  expect(JSON.parse(patch?.[1]?.body as string)).toEqual({
    street: "Nova ulica",
  });
  expect(screen.queryByRole("button", { name: "Sačuvaj profil" })).toBeNull();
});

it("shows saved values until editing and discards a canceled draft", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async () => reply(200, { user: original }));
  stubFetch(fetch);
  show();
  expect(await screen.findByText("20.05.2000.")).toBeVisible();
  expect(screen.queryByRole("textbox", { name: /^Ulica/ })).toBeNull();
  await loaded();
  fireEvent.change(street(), { target: { value: "Nezavršeno" } });
  await userEvent.click(screen.getByRole("button", { name: "Otkaži" }));
  expect(screen.getByText("Ulica").parentElement).toHaveTextContent("Primer");
  await loaded();
  expect(
    fetch.mock.calls.every(([, options]) => options?.method !== "PATCH"),
  ).toBe(true);
});

it("publishes a confirmed new name to the shared navigation", async () => {
  stubFetch(
    vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) =>
        reply(200, {
          user:
            options?.method === "PATCH"
              ? { ...original, first_name: "Novo" }
              : original,
        }),
      ),
  );
  show();
  await loaded();
  fireEvent.change(screen.getByRole("textbox", { name: /^Ime$/ }), {
    target: { value: "Novo" },
  });
  await userEvent.click(save());
  expect(
    await screen.findByRole("link", { name: "Moj profil: Novo Primer" }),
  ).toBeVisible();
  expect(
    screen.getByRole("heading", { name: "Novo Primer", level: 1 }),
  ).toBeVisible();
});

it("rejects invalid client values before an API mutation", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async () => reply(200, { user: original }));
  stubFetch(fetch);
  show();
  await loaded();
  fireEvent.change(street(), { target: { value: " " } });
  await userEvent.click(save());
  expect(await screen.findByText("Ovo polje je obavezno.")).toBeVisible();
  expect(
    fetch.mock.calls.every(([, options]) => options?.method !== "PATCH"),
  ).toBe(true);
});

it.each([409, 422, 503, 0])(
  "retains edits and shows a failure for status %s",
  async (status) => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) => {
        if (options?.method === "PATCH") {
          if (!status) throw new Error("network failed");
          return reply(status, {
            error: {
              code: "error",
              message: "Izmena nije uspela.",
              fields: { email: "Proverite imejl." },
            },
          });
        }
        return reply(200, { user: original });
      });
    stubFetch(fetch);
    show();
    await loaded();
    fireEvent.change(street(), { target: { value: "Unos ostaje" } });
    await userEvent.click(save());
    await waitFor(() => expect(screen.getByRole("alert")).toBeVisible());
    expect(street()).toHaveValue("Unos ostaje");
    expect(
      fetch.mock.calls.filter(([, options]) => options?.method === "PATCH"),
    ).toHaveLength(1);
  },
);

it("prevents duplicate submissions while save is pending", async () => {
  const pending = deferred<Response>();
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (_path, options) =>
      options?.method === "PATCH"
        ? pending.promise
        : reply(200, { user: original }),
    );
  stubFetch(fetch);
  show();
  await loaded();
  fireEvent.change(street(), { target: { value: "Nova" } });
  await userEvent.click(save());
  expect(screen.getByRole("button", { name: "Čuvanje…" })).toBeDisabled();
  expect(street()).toBeDisabled();
  expect(
    fetch.mock.calls.filter(([, options]) => options?.method === "PATCH"),
  ).toHaveLength(1);
  await act(async () =>
    pending.resolve(reply(200, { user: { ...original, street: "Nova" } })),
  );
});

it("keeps unsaved edits when focus rechecks the same identity", async () => {
  stubFetch(vi.fn(async () => reply(200, { user: original })));
  show();
  await loaded();
  fireEvent.change(street(), { target: { value: "Nezavršeno" } });
  await act(async () => window.dispatchEvent(new Event("focus")));
  expect(street()).toHaveValue("Nezavršeno");
});

it("does not let an older background identity read overwrite a confirmed new name", async () => {
  const oldRead = deferred<Response>();
  let reads = 0;
  stubFetch(
    vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (_path, options) => {
        if (options?.method === "PATCH")
          return reply(200, { user: { ...original, first_name: "Novo" } });
        return ++reads === 3 ? oldRead.promise : reply(200, { user: original });
      }),
  );
  show();
  await loaded();
  await act(async () => window.dispatchEvent(new Event("focus")));
  fireEvent.change(screen.getByRole("textbox", { name: /^Ime$/ }), {
    target: { value: "Novo" },
  });
  await userEvent.click(save());
  expect(
    await screen.findByRole("link", { name: "Moj profil: Novo Primer" }),
  ).toBeVisible();
  await act(async () => oldRead.resolve(reply(200, { user: original })));
  expect(
    screen.getByRole("link", { name: "Moj profil: Novo Primer" }),
  ).toBeVisible();
  expect(
    screen.getByRole("heading", { name: "Novo Primer", level: 1 }),
  ).toBeVisible();
});

it("shows actual totals and allows retrying a failed count", async () => {
  let favoriteReads = 0;
  stubFetch(
    vi.fn(async () => reply(200, { user: original })),
    vi.fn(async (path) => {
      if (String(path).includes("/favorites") && ++favoriteReads === 1)
        return reply(503, {});
      return reply(200, {
        items: [],
        page: 1,
        page_size: 20,
        total: String(path).includes("/favorites") ? 3 : 5,
      });
    }),
  );
  show();
  const retry = await screen.findByRole("button", {
    name: "Ponovo učitaj: Omiljenih lokacija",
  });
  expect(screen.getByText("Ulovi u dnevniku").parentElement).toHaveTextContent(
    "5",
  );
  await userEvent.click(retry);
  await waitFor(() =>
    expect(
      screen.getByText("Omiljenih lokacija").parentElement,
    ).toHaveTextContent("3"),
  );
});

it("shows public author statistics after a failed read is retried", async () => {
  let reads = 0;
  const author = { ...original, role: "author" };
  stubFetch(
    async () => reply(200, { user: author }),
    undefined,
    async () => (++reads === 1 ? reply(503) : reply(200, publicAuthor)),
  );
  show();
  expect(
    await screen.findByText("Statistika autora trenutno nije dostupna."),
  ).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Pokušaj ponovo" }));
  const summary = screen.getByRole("region", { name: "Pregled profila" });
  expect(await within(summary).findByText("4,50 / 5")).toBeVisible();
  expect(
    within(summary).getByText("Broj lokacija").parentElement,
  ).toHaveTextContent("1");
  expect(within(summary).getByText("9,125 kg")).toBeVisible();
  expect(within(summary).getByRole("link", { name: "Sava" })).toHaveAttribute(
    "href",
    "/locations/8",
  );
  const published = await screen.findByRole("region", {
    name: "Objavljene lokacije",
  });
  expect(within(published).getByRole("heading", { name: "Sava" })).toBeVisible();
  expect(reads).toBe(2);
  expect(
    await within(screen.getByRole("region", { name: "Aktivnost" })).findByText(
      "Ulovi u dnevniku",
    ),
  ).toBeVisible();
});

it("does not request author or fishing statistics for an administrator", async () => {
  const admin = { ...original, role: "admin" };
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async () => reply(200, { user: admin }));
  stubFetch(fetch);
  show();
  expect(
    await screen.findByRole("heading", { name: "Nikola Primer", level: 1 }),
  ).toBeVisible();
  expect(screen.queryByText("Broj lokacija")).toBeNull();
  expect(screen.queryByText("Ulovi u dnevniku")).toBeNull();
  expect(
    vi
      .mocked(globalThis.fetch)
      .mock.calls.every(
        ([path]) =>
          !/\/(authors\/|me\/favorites|me\/catches)/.test(String(path)),
      ),
  ).toBe(true);
});

it("redirects an anonymous user away from private profile fields", async () => {
  stubFetch(
    vi.fn(async () => reply(401, { error: { code: "unauthenticated" } })),
  );
  show();
  expect(await screen.findByRole("heading", { name: "Prijava" })).toBeVisible();
  expect(screen.queryByLabelText(/^Ulica/)).toBeNull();
});

it("shows a retry when full profile loading fails", async () => {
  let requests = 0;
  stubFetch(
    vi.fn(async () =>
      ++requests === 2 ? reply(503, {}) : reply(200, { user: original }),
    ),
  );
  show();
  expect(
    await screen.findByText("Profil trenutno nije dostupan."),
  ).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Pokušaj ponovo" }));
  await loaded();
});

it("invalidates all pages of the renamed author and the lists showing that name", async () => {
  const author = { ...original, role: "author" };
  stubFetch(async (_path, options) =>
    reply(200, {
      user:
        options?.method === "PATCH"
          ? { ...author, first_name: "Novo" }
          : author,
    }),
  );
  const cache = show();
  await loaded();
  const related = [
    ["author", author.id],
    ["author", author.id, 2],
    ["authors-top"],
    ["locations", "list"],
  ];
  for (const key of [...related, ["author", "100"]])
    cache.setQueryData(key, {});
  fireEvent.change(screen.getByRole("textbox", { name: /^Ime$/ }), {
    target: { value: "Novo" },
  });
  await userEvent.click(save());
  await screen.findByText("Profil je sačuvan.");
  for (const key of related)
    expect(cache.getQueryState(key)?.isInvalidated).toBe(true);
  expect(cache.getQueryState(["author", "100"])?.isInvalidated).toBe(false);
});
