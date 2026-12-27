import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { ApiClient, ApiError } from "../../src/shared/api/client";
import {
  AuthContext,
  type AuthValue,
} from "../../src/features/auth/authContext";
import { CatchImage } from "../../src/features/catches/CatchImage";
import { CatchDiaryPage } from "../../src/features/catches/CatchDiaryPage";
import { LocationCatches } from "../../src/features/catches/LocationCatches";
import { catchKeys } from "../../src/shared/queryKeys";
import type { CatchRecord } from "../../src/features/catches/catchesApi";
import { author, deferred, fisher } from "./authFixtures";

const location = { id: "10", name: "Dunav" };
const speciesId = "9007199254740993";
const item: CatchRecord = {
  id: "90",
  location_id: location.id,
  location_name: location.name,
  species_id: speciesId,
  species_name: "Šaran",
  user_id: fisher.id,
  fisher_first_name: fisher.first_name,
  fisher_last_name: fisher.last_name,
  weight_kg: 2.125,
  length_cm: 35.5,
  caught_on: "2026-12-20",
  image_url: null,
  can_edit: true,
  can_delete: true,
};
const species = { items: [{ id: speciesId, name: "Šaran" }] };
const page = (items: CatchRecord[]) => ({
  items,
  page: 1,
  page_size: 20,
  total: items.length,
});

vi.mock("../../src/features/locations/useLocationsApi", () => ({
  useLocations: () => ({
    data: { items: [location], page: 1, page_size: 20, total: 1 },
    isSuccess: true,
    isPending: false,
    isError: false,
    isFetching: false,
    refetch: vi.fn(),
  }),
}));

function authValue(client: ApiClient, user: AuthValue["user"]): AuthValue {
  return {
    status: "authenticated",
    user,
    client,
    sessionKey: 1,
    busy: false,
    passwordChanged: false,
    login: vi.fn(),
    logout: vi.fn(),
    changePassword: vi.fn(),
    reload: vi.fn(),
    logoutError: null,
    dismissLogoutError: vi.fn(),
  };
}

function show(
  element: ReactNode,
  client: ApiClient,
  user: AuthValue["user"] = fisher,
) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const auth = authValue(client, user);
  render(
    <QueryClientProvider client={cache}>
      <AuthContext.Provider value={auth}>
        <MemoryRouter>{element}</MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
  return cache;
}

it.each([fisher, author])(
  "creates a catch from the personal diary for $role and refreshes the list",
  async (actor) => {
    const client = new ApiClient();
    let rows: CatchRecord[] = [];
    const request = vi
      .spyOn(client, "request")
      .mockImplementation(async (path, options) => {
        if (path === "/api/v1/fish-species") return species;
        if (path.startsWith("/api/v1/me/catches")) return page(rows);
        if (
          path === "/api/v1/locations/10/catches" &&
          options?.method === "POST"
        ) {
          rows = [{ ...item, ...JSON.parse(String(options.body)) }];
          return { catch: rows[0] };
        }
        throw new Error("Unexpected request: " + path);
      });
    const cache = show(<CatchDiaryPage />, client, actor);
    cache.setQueryData(["author", "42", 2], { largest_catch: null });
    const user = userEvent.setup();
    await screen.findByText("Još nema zabeleženih ulova.");
    await user.click(screen.getByRole("button", { name: "Dodaj ulov" }));
    await user.click(screen.getByRole("button", { name: "Dunav" }));
    const dialog = await screen.findByRole("dialog", { name: "Dodaj ulov" });
    await user.click(
      await within(dialog).findByRole("combobox", { name: /Vrsta ribe/ }),
    );
    await user.click(screen.getByRole("option", { name: "Šaran" }));
    await user.type(within(dialog).getByLabelText(/Težina/), "2,125");
    await user.type(within(dialog).getByLabelText(/Dužina/), "35,5");
    await user.click(
      within(dialog).getByRole("button", { name: "Sačuvaj ulov" }),
    );
    expect(await screen.findByText("Ulov je sačuvan.")).toBeVisible();
    expect(await screen.findByRole("heading", { name: "Šaran" })).toBeVisible();
    expect(cache.getQueryState(["author", "42", 2])?.isInvalidated).toBe(true);
    const create = request.mock.calls.find(
      ([, options]) => options?.method === "POST",
    );
    expect(JSON.parse(String(create?.[1]?.body))).toMatchObject({
      species_id: speciesId,
      weight_kg: 2.125,
      length_cm: 35.5,
    });
  },
);

it("shows the real record and list, refreshes after editing and deleting, and preserves the image unless requested", async () => {
  const client = new ApiClient();
  let rows = [item];
  const request = vi
    .spyOn(client, "request")
    .mockImplementation(async (path, options) => {
      if (path === "/api/v1/fish-species") return species;
      if (path.endsWith("/record")) return { record: rows[0] ?? null };
      if (path.includes("/locations/10/catches?")) return page(rows);
      if (options?.method === "PATCH") {
        rows = [{ ...rows[0], ...JSON.parse(String(options.body)) }];
        return { catch: rows[0] };
      }
      if (options?.method === "DELETE") {
        rows = [];
        return null;
      }
      throw new Error(path);
    });
  const cache = show(<LocationCatches location={location} />, client);
  const profileKey = ["author", "42"];
  cache.setQueryData(profileKey, { largest_catch: item });
  const user = userEvent.setup();
  expect(
    await screen.findByRole("heading", { name: "Rekord lokacije" }),
  ).toBeVisible();
  await user.click(await screen.findByRole("button", { name: "Izmeni" }));
  const edit = await screen.findByRole("dialog", { name: "Izmeni ulov" });
  const weight = within(edit).getByLabelText(/Težina/);
  await user.clear(weight);
  await user.type(weight, "4");
  await user.click(within(edit).getByRole("button", { name: "Sačuvaj ulov" }));
  expect(await screen.findByText("Izmene ulova su sačuvane.")).toBeVisible();
  await waitFor(() =>
    expect(screen.getAllByText("4 kg · 35,5 cm")).toHaveLength(2),
  );
  expect(request).toHaveBeenCalledWith(
    "/api/v1/catches/90",
    expect.objectContaining({
      method: "PATCH",
      body: '{"weight_kg":4}',
    }),
  );
  expect(
    cache.getQueriesData({ queryKey: catchKeys.record("10") }),
  ).toHaveLength(1);
  expect(cache.getQueryState(profileKey)?.isInvalidated).toBe(true);
  cache.setQueryData(profileKey, { largest_catch: rows[0] });
  await user.click(screen.getByRole("button", { name: "Obriši" }));
  await user.click(
    within(screen.getByRole("dialog", { name: "Obriši ulov?" })).getByRole(
      "button",
      { name: "Potvrdi brisanje" },
    ),
  );
  expect(
    await screen.findByText("Još nema rekorda na ovoj lokaciji."),
  ).toBeVisible();
  expect(cache.getQueryState(profileKey)?.isInvalidated).toBe(true);
  expect(await screen.findByText("Još nema zabeleženih ulova.")).toBeVisible();
});

it.each([fisher, { ...fisher, role: "admin" as const }])(
  "shows anonymous and other catches without owner actions for $role",
  async (actor) => {
    const client = new ApiClient();
    const anonymous = {
      ...item,
      user_id: null,
      fisher_first_name: null,
      fisher_last_name: null,
    };
    const foreign = { ...item, id: "91", user_id: "43" };
    vi.spyOn(client, "request").mockImplementation(async (path) =>
      path.endsWith("/record")
        ? { record: anonymous }
        : page([anonymous, foreign]),
    );
    show(<LocationCatches location={location} />, client, actor);
    expect(
      (await screen.findAllByText("Anonimni ribolovac")).length,
    ).toBeGreaterThan(0);
    if (actor.role === "admin")
      expect(
        screen.queryByRole("button", { name: "Dodaj ulov" }),
      ).not.toBeInTheDocument();
    else
      expect(screen.getByRole("button", { name: "Dodaj ulov" })).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Izmeni" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Obriši" }),
    ).not.toBeInTheDocument();
  },
);

it("keeps the form after an uncertain save, requires checking the list and does not repeat the write", async () => {
  const client = new ApiClient();
  const request = vi
    .spyOn(client, "request")
    .mockImplementation(async (path, options) => {
      if (options?.method === "PATCH") throw new ApiError("lost response", 503);
      if (path === "/api/v1/fish-species") return species;
      return page([item]);
    });
  show(<CatchDiaryPage />, client);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Izmeni" }));
  const edit = await screen.findByRole("dialog", { name: "Izmeni ulov" });
  await within(edit).findByRole("combobox", { name: /Vrsta ribe/ });
  await user.clear(within(edit).getByLabelText(/Težina/));
  await user.type(within(edit).getByLabelText(/Težina/), "5");
  await user.click(within(edit).getByRole("button", { name: "Sačuvaj ulov" }));
  expect(await screen.findByText(/Ishod promene nije potvrđen/)).toBeVisible();
  expect(
    within(edit).getByRole("button", { name: "Sačuvaj ulov" }),
  ).toBeDisabled();
  expect(
    request.mock.calls.filter(([, options]) => options?.method === "PATCH"),
  ).toHaveLength(1);
});

function stubPreviewUrls() {
  const NativeURL = URL;
  vi.stubGlobal(
    "URL",
    class extends NativeURL {
      static createObjectURL = vi.fn(() => "blob:catch-preview");
      static revokeObjectURL = vi.fn();
    },
  );
}

it("never displays the previous session's photo during a session change", async () => {
  stubPreviewUrls();
  const cache = new QueryClient();
  const client = new ApiClient();
  const row = { ...item, image_url: "/api/v1/catches/90/image" };
  const next = deferred<Blob>();
  vi.spyOn(client, "requestBlob")
    .mockResolvedValueOnce(new Blob(["old"], { type: "image/png" }))
    .mockReturnValueOnce(next.promise);
  const photo = (sessionKey: number) => (
    <QueryClientProvider client={cache}>
      <AuthContext.Provider
        value={{ ...authValue(client, fisher), sessionKey }}
      >
        <CatchImage item={row} />
      </AuthContext.Provider>
    </QueryClientProvider>
  );
  const view = render(photo(1));
  await screen.findByRole("img");
  view.rerender(photo(2));
  expect(screen.queryByRole("img")).toBeNull();
  expect(URL.revokeObjectURL).toHaveBeenCalled();
  next.resolve(new Blob(["new"], { type: "image/jpeg" }));
  await screen.findByRole("img");
  expect(cache.getQueryData(catchKeys.image(item.id, 2))).toMatchObject({
    type: "image/jpeg",
  });
});

it("aborts the private download when the photo disappears", async () => {
  const client = new ApiClient();
  const row = { ...item, image_url: "/api/v1/catches/90/image" };
  vi.spyOn(client, "request")
    .mockResolvedValueOnce(page([row]))
    .mockResolvedValueOnce(page([]));
  const pending = deferred<Blob>();
  const download = vi
    .spyOn(client, "requestBlob")
    .mockReturnValue(pending.promise);
  show(<CatchDiaryPage />, client);
  await waitFor(() => expect(download).toHaveBeenCalledTimes(1));
  const signal = download.mock.calls[0][1]?.signal;
  expect(signal?.aborted).toBe(false);
  await userEvent
    .setup()
    .click(screen.getByRole("button", { name: "Osveži ulove" }));
  await waitFor(() => expect(signal?.aborted).toBe(true));
});

it("shares one photo between the record and list, including a retry", async () => {
  stubPreviewUrls();
  const client = new ApiClient();
  const row = { ...item, image_url: "/api/v1/catches/90/image" };
  const download = vi
    .spyOn(client, "requestBlob")
    .mockRejectedValueOnce(new Error("Unavailable"))
    .mockResolvedValue(new Blob(["image"], { type: "image/png" }));
  vi.spyOn(client, "request").mockImplementation(async (path) =>
    path.endsWith("/record") ? { record: row } : page([row]),
  );
  show(<LocationCatches location={location} />, client);
  await waitFor(() =>
    expect(screen.getAllByText("Slika nije dostupna.")).toHaveLength(2),
  );
  expect(download).toHaveBeenCalledTimes(1);
  await userEvent
    .setup()
    .click(screen.getAllByRole("button", { name: "Pokušaj ponovo" })[0]);
  await waitFor(() =>
    expect(screen.getAllByAltText("Slika ulova: Šaran")).toHaveLength(2),
  );
  expect(download).toHaveBeenCalledTimes(2);
});

it("allows replacing or removing a stored image only on a confirmed save", async () => {
  stubPreviewUrls();
  const client = new ApiClient();
  let stored = {
    ...item,
    image_url: "/api/v1/catches/90/image" as string | null,
  };
  const download = vi
    .spyOn(client, "requestBlob")
    .mockResolvedValue(new Blob(["image"], { type: "image/png" }));
  const request = vi
    .spyOn(client, "request")
    .mockImplementation(async (path, options) => {
      if (path === "/api/v1/fish-species") return species;
      if (options?.method === "PATCH") {
        const changes =
          options.body instanceof FormData
            ? JSON.parse(String(options.body.get("data")))
            : JSON.parse(String(options.body));
        stored = {
          ...stored,
          image_url: changes.remove_image ? null : stored.image_url,
        };
        return { catch: stored };
      }
      return page([stored]);
    });
  const cache = show(<CatchDiaryPage />, client);
  const user = userEvent.setup();
  await screen.findByRole("img", { name: "Slika ulova: Šaran" });
  await user.click(screen.getByRole("button", { name: "Osveži ulove" }));
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect(download).toHaveBeenCalledTimes(1);
  await user.click(screen.getByRole("button", { name: "Izmeni" }));
  let edit = await screen.findByRole("dialog", { name: "Izmeni ulov" });
  await within(edit).findByRole("combobox", { name: /Vrsta ribe/ });
  const file = new File(["new"], "new.png", { type: "image/png" });
  fireEvent.change(within(edit).getByLabelText("Slika ulova"), {
    target: { files: [file] },
  });
  expect(
    within(edit).getByRole("img", { name: "Pregled izabrane slike ulova" }),
  ).toBeVisible();
  await user.click(
    within(edit).getByRole("button", { name: "Odbaci novu sliku" }),
  );
  expect(within(edit).getByAltText("Slika ulova: Šaran")).toBeVisible();
  expect(download).toHaveBeenCalledTimes(1);
  fireEvent.change(within(edit).getByLabelText("Slika ulova"), {
    target: { files: [file] },
  });
  expect(
    request.mock.calls.some(([, options]) => options?.method === "PATCH"),
  ).toBe(false);
  await user.click(within(edit).getByRole("button", { name: "Sačuvaj ulov" }));
  await screen.findByText("Izmene ulova su sačuvane.");
  const first = request.mock.calls.find(
    ([, options]) => options?.method === "PATCH",
  )?.[1]?.body as FormData;
  expect(first.get("image")).toEqual(file);
  await waitFor(() => expect(download).toHaveBeenCalledTimes(2));
  expect(JSON.parse(String(first.get("data")))).toEqual({});
  await user.click(screen.getByRole("button", { name: "Izmeni" }));
  edit = await screen.findByRole("dialog", { name: "Izmeni ulov" });
  await within(edit).findByRole("combobox", { name: /Vrsta ribe/ });
  await user.click(
    within(edit).getByRole("button", { name: "Ukloni postojeću sliku" }),
  );
  await user.click(within(edit).getByRole("button", { name: "Sačuvaj ulov" }));
  await screen.findByText("Izmene ulova su sačuvane.");
  await waitFor(() =>
    expect(request).toHaveBeenCalledWith(
      "/api/v1/catches/90",
      expect.objectContaining({
        method: "PATCH",
        body: '{"remove_image":true}',
      }),
    ),
  );
  await waitFor(() =>
    expect(
      screen.queryByRole("img", { name: "Slika ulova: Šaran" }),
    ).not.toBeInTheDocument(),
  );
  await waitFor(() =>
    expect(cache.getQueryData(catchKeys.image(item.id, 1))).toBeUndefined(),
  );
  expect(download).toHaveBeenCalledTimes(2);
});
