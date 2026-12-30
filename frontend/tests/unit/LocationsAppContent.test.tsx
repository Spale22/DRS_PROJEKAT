import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import {
  act,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { HomeContent } from "../../src/features/home/HomeContent";
import LocationsAppContent from "../../src/features/locations/LocationsAppContent";
import { LocationArtwork } from "../../src/features/locations/LocationArtwork";
import {
  locationKeys,
  useCreateLocation,
  useDeleteLocation,
  useRateLocation,
  useUpdateLocation,
} from "../../src/features/locations/useLocationsApi";
import { speciesKey } from "../../src/shared/api/catalogs";
import { ApiClient } from "../../src/shared/api/client";

const { client, user } = vi.hoisted(() => ({
  client: { request: vi.fn() },
  user: { role: "fisher" },
}));
beforeEach(() => {
  client.request.mockReset();
  user.role = "fisher";
});

vi.mock("../../src/features/auth/authContext", () => ({
  useAuth: () => ({ status: "authenticated", user, client }),
}));
vi.mock("../../src/shared/layout/SiteChrome", () => ({
  SiteHeader: () => null,
  SiteFooter: () => null,
}));
vi.mock("../../src/shared/map/LocationsMap", () => ({
  LocationsMap: ({
    locations,
    onSelect,
  }: {
    locations: { id: string; name: string }[];
    onSelect: (id: string) => void;
  }) => (
    <div>
      {locations.map((item) => (
        <button key={item.id} onClick={() => onSelect(item.id)}>
          Marker {item.name}
        </button>
      ))}
    </div>
  ),
}));

const location = {
  id: "1",
  author_id: "2",
  author_name: "Autor",
  name: "Jezero",
  latitude: 34,
  longitude: -20.456789,
  water_type: "Jezero",
  target_species: [{ id: "1", name: "Šaran" }],
  recommended_season: "leto",
  recommended_time_of_day: "jutro",
  duration_minutes: 60,
  difficulty: "beginner",
  recommended_fisher_count: 1,
  equipment_bait: "Mamci",
  technique_steps: "Zabacivanje",
  tags: [],
  average_rating: null,
  rating_count: 0,
  favorite_count: 0,
  comment_count: 0,
  my_rating: null,
  is_favorite: false,
  has_image: false,
  image_url: null,
  can_edit: false,
  can_delete: false,
  can_rate: true,
};

it.each(["home", "browse"] as const)(
  "shows exact coordinates without misleading trailing zeros on the %s map",
  async (page) => {
    const request = vi.mocked(client.request);
    request.mockResolvedValue({
      items: [location],
      page: 1,
      page_size: 20,
      total: 1,
    });
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          {page === "home" ? (
            <HomeContent onOpenDetails={() => undefined} />
          ) : (
            <LocationsAppContent active page="browse" />
          )}
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("34 / -20,456789")).toBeVisible();
    request.mockReset();
  },
);

it("keeps locations beyond the first four in the same list", async () => {
  const request = vi.mocked(client.request);
  request.mockResolvedValue({
    items: Array.from({ length: 6 }, (_, index) => ({
      ...location,
      id: String(index + 1),
      name: `Lokacija ${index + 1}`,
    })),
    page: 1,
    page_size: 20,
    total: 6,
  });

  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <LocationsAppContent active page="browse" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const first = (
    await screen.findByRole("heading", { name: "Lokacija 1" })
  ).closest(".MuiCard-root")?.parentElement?.parentElement;
  const sixth = screen
    .getByRole("heading", { name: "Lokacija 6" })
    .closest(".MuiCard-root")?.parentElement?.parentElement;
  expect(first).toBeTruthy();
  expect(sixth).toBe(first);
  request.mockReset();
});

it("scrolls to the selected map location and preserves card order", async () => {
  vi.mocked(client.request).mockResolvedValue({
    items: [
      { ...location, id: "1", name: "Prva" },
      { ...location, id: "2", name: "Druga" },
    ],
    page: 1,
    page_size: 20,
    total: 2,
  });

  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });

  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <LocationsAppContent active page="browse" />
      </MemoryRouter>
    </QueryClientProvider>,
  );

  const marker = await screen.findByRole("button", {
    name: "Marker Druga",
  });

  const card = screen
    .getByRole("heading", { name: "Druga" })
    .closest(".MuiCard-root");

  const gridItem = card?.parentElement;

  if (!gridItem) {
    throw new Error("Location card wrapper was not found.");
  }

  const scroll = vi.fn();

  Object.defineProperty(gridItem, "scrollIntoView", {
    value: scroll,
    configurable: true,
  });

  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({ matches: true })),
  );

  try {
    await userEvent.click(marker);

    expect(scroll).toHaveBeenCalledOnce();

    expect(scroll).toHaveBeenCalledWith({
      behavior: "auto",
      block: "center",
    });

    const headings = screen
      .getAllByRole("heading", { level: 2 })
      .filter((item) => ["Prva", "Druga"].includes(item.textContent ?? ""));

    expect(headings.map((item) => item.textContent)).toEqual(["Prva", "Druga"]);

    expect(card).toHaveClass("selected");
  } finally {
    vi.unstubAllGlobals();
  }
});

it("shows the add-location action on the locations page for authors only", async () => {
  user.role = "author";
  vi.mocked(client.request).mockResolvedValue({
    items: [],
    page: 1,
    page_size: 20,
    total: 0,
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <LocationsAppContent active page="browse" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(
    screen.getByRole("link", { name: "+ Dodaj lokaciju" }),
  ).toHaveAttribute("href", "/locations/new");
});

it("scrolls to the corresponding home card only when selecting a marker", async () => {
  vi.mocked(client.request).mockResolvedValue({
    items: [
      { ...location, id: "1", name: "Prva" },
      { ...location, id: "2", name: "Druga" },
    ],
    page: 1,
    page_size: 20,
    total: 2,
  });
  const scroll = vi.fn();
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({ matches: true })),
  );
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <HomeContent onOpenDetails={() => undefined} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const card = (
    await screen.findByRole("button", { name: "Prikaži Druga" })
  ).closest("article");
  expect(card).not.toBeNull();
  Object.defineProperty(card, "scrollIntoView", { value: scroll });
  await userEvent.click(screen.getByRole("button", { name: "Marker Druga" }));
  expect(scroll).toHaveBeenCalledWith({ behavior: "auto", block: "center" });
  expect(card).toHaveClass("selected");
  vi.unstubAllGlobals();
});

it("opens details of the selected home map location and closes them", async () => {
  let favorite = false;
  vi.mocked(client.request).mockImplementation(async (path, options) => {
    if (path.endsWith("/favorite") && options?.method === "PUT") {
      favorite = true;
      return {
        location: { ...location, id: "2", name: "Druga", is_favorite: true },
      };
    }
    if (path.includes("/comments") || path.includes("/catches"))
      return { items: [], page: 1, page_size: 20, total: 0 };
    return {
      items: [
        { ...location, id: "1", name: "Prva" },
        { ...location, id: "2", name: "Druga", is_favorite: favorite },
      ],
      page: 1,
      page_size: 20,
      total: 2,
    };
  });
  function HomeWithDetails() {
    const [selectedId, setSelectedId] = useState<string | null>(null);
    return (
      <>
        <HomeContent onOpenDetails={setSelectedId} />
        <LocationsAppContent
          active={false}
          page="browse"
          homeSelectedId={selectedId}
          onCloseHomeDetails={() => setSelectedId(null)}
        />
      </>
    );
  }
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <HomeWithDetails />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await userEvent.click(
    await screen.findByRole("button", { name: "Prikaži Druga" }),
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Detalji lokacije" }),
  );
  const dialog = await screen.findByRole("dialog", { name: "Druga" });
  await userEvent.click(
    within(dialog).getByRole("button", { name: "♡ Dodaj u omiljene" }),
  );
  expect(
    await within(dialog).findByRole("button", { name: "♥ U omiljenim" }),
  ).toBeVisible();
  await userEvent.click(
    within(dialog).getByRole("button", { name: "Zatvori detalje lokacije" }),
  );
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
});

it("keeps the existing cards and map mounted while searching for locations", async () => {
  let resolveSearch!: (result: unknown) => void;
  const pendingSearch = new Promise((resolve) => {
    resolveSearch = resolve;
  });
  vi.mocked(client.request).mockImplementation(async (path) => {
    if (path.includes("search=")) return pendingSearch;
    return { items: [location], page: 1, page_size: 20, total: 1 };
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <LocationsAppContent active page="browse" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const marker = await screen.findByRole("button", { name: "Marker Jezero" });
  await userEvent.type(
    screen.getByRole("textbox", { name: "Pretraži lokacije" }),
    "J",
  );
  expect(await screen.findByRole("status")).toHaveTextContent(
    "Pretraživanje lokacija",
  );
  expect(screen.getByRole("button", { name: "Marker Jezero" })).toBe(marker);
  expect(screen.getByRole("heading", { name: "Jezero" })).toBeVisible();
  resolveSearch({ items: [], page: 1, page_size: 20, total: 0 });
  expect(
    await screen.findByText(/Nema lokacija koje odgovaraju pretrazi/),
  ).toBeVisible();
});

it("keeps the latest search results when an older request completes late", async () => {
  let resolveOld!: (result: unknown) => void;
  const oldSearch = new Promise((resolve) => {
    resolveOld = resolve;
  });
  const request = vi.mocked(client.request);
  request.mockImplementation(async (path) => {
    const search = new URL(path, "http://localhost").searchParams.get("search");
    if (search === "staro") return oldSearch;
    const item = {
      ...location,
      name: search === "novo" ? "Nova lokacija" : "Početna lokacija",
    };
    return { items: [item], page: 1, page_size: 20, total: 1 };
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <LocationsAppContent active page="browse" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  const search = await screen.findByRole("textbox", {
    name: "Pretraži lokacije",
  });
  await user.type(search, "staro");
  await waitFor(() =>
    expect(request).toHaveBeenCalledWith(
      expect.stringContaining("search=staro"),
      expect.anything(),
    ),
  );
  await user.clear(search);
  await user.type(search, "novo");
  expect(
    await screen.findByRole("heading", { name: "Nova lokacija" }),
  ).toBeVisible();
  await act(async () =>
    resolveOld({
      items: [{ ...location, name: "Zastarela lokacija" }],
      page: 1,
      page_size: 20,
      total: 1,
    }),
  );
  expect(screen.getByRole("heading", { name: "Nova lokacija" })).toBeVisible();
  expect(
    screen.queryByRole("heading", { name: "Zastarela lokacija" }),
  ).not.toBeInTheDocument();
});

it("refreshes all visible copies only after a confirmed image replacement", async () => {
  const api = new ApiClient();
  const request = vi.spyOn(api, "request").mockResolvedValue({ location });
  const cache = new QueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={cache}>{children}</QueryClientProvider>
  );
  const { result } = renderHook(() => useUpdateLocation(api), { wrapper });
  render(
    <>
      {["Kartica", "Detalji", "Autor"].map((name) => (
        <LocationArtwork
          key={name}
          locationId="1"
          name={name}
          waterType="Jezero"
          imageUrl="/api/v1/locations/1/image"
        />
      ))}
      <LocationArtwork
        locationId="2"
        name="Druga"
        waterType="Jezero"
        imageUrl="/api/v1/locations/2/image"
      />
    </>,
    { wrapper },
  );
  const values = {
    name: "Jezero",
    latitude: "44",
    longitude: "20",
    waterType: "Jezero",
    targetSpeciesIds: ["1"],
    recommendedSeason: "leto",
    recommendedTimeOfDay: "jutro",
    durationMinutes: "60",
    difficulty: "beginner" as const,
    recommendedFisherCount: "1",
    equipmentBait: "Mamci",
    techniqueSteps: "Zabacivanje",
    tags: [],
    image: null,
  };
  const source = (name: string) =>
    screen.getByRole("img", { name: `Ilustracija lokacije ${name}` }).style
      .backgroundImage;
  const initial = source("Kartica");
  await act(async () => {
    await result.current.mutateAsync({
      locationId: "1",
      values,
      initialValues: { ...values, name: "Staro ime" },
    });
  });
  expect(source("Kartica")).toBe(initial);
  const replacement = {
    ...values,
    image: new File(["photo"], "new.png", { type: "image/png" }),
  };
  request.mockRejectedValueOnce(new Error("Zamena nije uspela"));
  await act(async () => {
    await expect(
      result.current.mutateAsync({
        locationId: "1",
        values: replacement,
        initialValues: values,
      }),
    ).rejects.toThrow();
  });
  expect(source("Kartica")).toBe(initial);
  await act(async () => {
    await result.current.mutateAsync({
      locationId: "1",
      values: replacement,
      initialValues: values,
    });
  });
  await waitFor(() => {
    for (const name of ["Kartica", "Detalji", "Autor"]) {
      expect(source(name)).toContain("/api/v1/locations/1/image?v=");
    }
  });
  const replaced = source("Autor");
  await act(async () => {
    await result.current.mutateAsync({
      locationId: "1",
      values: replacement,
      initialValues: values,
    });
  });
  await waitFor(() => expect(source("Autor")).not.toBe(replaced));
  expect(source("Druga")).not.toContain("?v=");
});

it("requests filtering from the server and resets pagination when the water filter changes", async () => {
  const request = vi.mocked(client.request);
  request.mockImplementation(async (path) => {
    const url = new URL(path, "http://localhost");
    return {
      items: [],
      page: Number(url.searchParams.get("page")),
      page_size: 20,
      total: url.searchParams.has("water_type") ? 0 : 21,
    };
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <LocationsAppContent active page="browse" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Sledeća" }));
  await waitFor(() =>
    expect(request).toHaveBeenCalledWith(
      expect.stringContaining("page=2"),
      expect.anything(),
    ),
  );
  const waterFilters = screen.getByRole("group", {
    name: "Filtriraj lokacije",
  });
  const riverFilter = within(waterFilters).getByRole("button", {
    name: "Reka",
  });
  await user.click(riverFilter);
  expect(riverFilter).toHaveAttribute("aria-pressed", "true");
  await waitFor(() =>
    expect(request).toHaveBeenCalledWith(
      "/api/v1/locations?page=1&page_size=20&water_type=Reka",
      expect.anything(),
    ),
  );
  const lists = screen.getByRole("group", { name: "Izbor liste lokacija" });
  const favoritesList = within(lists).getByRole("button", {
    name: "Moje omiljene",
  });
  await user.click(favoritesList);
  expect(favoritesList).toHaveAttribute("aria-pressed", "true");
  await waitFor(() =>
    expect(request).toHaveBeenCalledWith(
      "/api/v1/me/favorites?page=1&page_size=20&water_type=Reka",
      expect.anything(),
    ),
  );
  request.mockReset();
});

it("returns from page two after removing its last favorite", async () => {
  let total = 21;
  const request = vi.mocked(client.request);
  request.mockImplementation(async (path, options) => {
    if (options?.method === "DELETE") {
      total = 20;
      return { location: { ...location, is_favorite: false } };
    }
    const url = new URL(path, "http://localhost");
    const page = Number(url.searchParams.get("page") ?? 1);
    return {
      items:
        page === 2 && total === 20 ? [] : [{ ...location, is_favorite: true }],
      page,
      page_size: 20,
      total,
    };
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <LocationsAppContent active page="browse" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  await user.click(
    await screen.findByRole("button", { name: "Moje omiljene" }),
  );
  await user.click(await screen.findByRole("button", { name: "Sledeća" }));
  await screen.findByText("Stranica 2 · 21 lokacija");
  await user.click(screen.getByRole("button", { name: "♥ Sačuvano" }));
  await screen.findByText("Stranica 1 · 20 lokacija");
  expect(request).toHaveBeenCalledWith(
    "/api/v1/me/favorites?page=1&page_size=20",
    expect.anything(),
  );
  request.mockReset();
});

it("shows popular locations and supports following independently from favorites", async () => {
  let following = false;
  const request = vi.mocked(client.request);
  request.mockImplementation(async (path, options) => {
    if (path.endsWith("/follow") && options?.method === "PUT") {
      following = true;
      return { location: { ...location, is_following: true } };
    }
    if (path.includes("/comments"))
      return { items: [], page: 1, page_size: 20, total: 0 };
    return {
      items: [{ ...location, is_following: following }],
      page: 1,
      page_size: 20,
      total: 1,
    };
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <LocationsAppContent active page="browse" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Popularne" }));
  await screen.findByRole("heading", { name: "Popularne lokacije" });
  expect(request).toHaveBeenCalledWith(
    "/api/v1/locations/popular",
    expect.anything(),
  );
  await user.click(await screen.findByRole("button", { name: "Detalji" }));
  await user.click(
    await screen.findByRole("button", { name: "Prati lokaciju" }),
  );
  await screen.findByRole("button", { name: "Prestani pratiti" });
  expect(request).toHaveBeenCalledWith(
    "/api/v1/locations/1/follow",
    expect.objectContaining({ method: "PUT" }),
  );
  expect(
    screen.getByRole("button", { name: "♡ Dodaj u omiljene" }),
  ).toBeVisible();
  const dialog = screen.getByRole("dialog", { name: location.name });
  await user.click(
    within(dialog).getByRole("button", { name: "Zatvori detalje lokacije" }),
  );
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
  request.mockReset();
});

it("keeps a location draft and retry control when the species catalog fails", async () => {
  let catalogRequests = 0;
  const request = vi.mocked(client.request);
  request.mockImplementation(async (path) => {
    if (path === "/api/v1/fish-species") {
      catalogRequests++;
      if (catalogRequests === 1) throw new Error("Unavailable");
      return { items: [{ id: "1", name: "Šaran" }] };
    }
    throw new Error(`Unexpected request: ${path}`);
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <LocationsAppContent active page="create" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  const name = screen.getByRole("textbox", { name: /Naziv lokacije/ });
  await user.type(name, "Moj nacrt");
  await screen.findByRole("button", { name: "Pokušaj ponovo" });
  expect(name).toHaveValue("Moj nacrt");

  await user.click(screen.getByRole("button", { name: "Pokušaj ponovo" }));
  await waitFor(() => expect(catalogRequests).toBe(2));
  expect(screen.getByRole("textbox", { name: /Naziv lokacije/ })).toHaveValue(
    "Moj nacrt",
  );
  request.mockReset();
});

it("preserves an edit draft and Cancel through a catalog retry", async () => {
  let catalogRequests = 0;
  const request = vi.mocked(client.request);
  request.mockImplementation(async (path) => {
    if (path === "/api/v1/fish-species") {
      catalogRequests++;
      if (catalogRequests === 2) throw new Error("Unavailable");
      return { items: [{ id: "1", name: "Šaran" }] };
    }
    if (path.includes("/comments"))
      return { items: [], page: 1, page_size: 20, total: 0 };
    if (path.startsWith("/api/v1/locations")) {
      return {
        items: [{ ...location, can_edit: true }],
        page: 1,
        page_size: 20,
        total: 1,
      };
    }
    throw new Error(`Unexpected request: ${path}`);
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <LocationsAppContent active page="browse" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Detalji" }));
  await user.click(screen.getByRole("button", { name: "Izmeni lokaciju" }));
  const name = await screen.findByRole("textbox", { name: /Naziv lokacije/ });
  await user.clear(name);
  await user.type(name, "Izmenjen nacrt");

  await queryClient.invalidateQueries({ queryKey: speciesKey });
  await screen.findByRole("alert");
  expect(screen.getByRole("textbox", { name: /Naziv lokacije/ })).toHaveValue(
    "Izmenjen nacrt",
  );
  expect(screen.getByRole("button", { name: "Otkaži" })).toBeVisible();

  await user.click(screen.getByRole("button", { name: "Pokušaj ponovo" }));
  await waitFor(() => expect(catalogRequests).toBe(3));
  expect(screen.getByRole("textbox", { name: /Naziv lokacije/ })).toHaveValue(
    "Izmenjen nacrt",
  );
  await user.click(screen.getByRole("button", { name: "Otkaži" }));
  expect(await screen.findByRole("button", { name: "Detalji" })).toBeVisible();
  request.mockReset();
});

it.each([
  ["Moje omiljene", "/api/v1/me/favorites", "Još nema lokacija u omiljenim."],
  ["Moje praćene", "/api/v1/me/following", "Još ne pratiš nijednu lokaciju."],
])(
  "gives the %s list a specific empty state and a route back to all locations",
  async (label, endpoint, message) => {
    const request = vi.mocked(client.request);
    request.mockImplementation(async (path) => {
      if (path.startsWith(endpoint))
        return { items: [], page: 1, page_size: 20, total: 0 };
      return { items: [location], page: 1, page_size: 20, total: 1 };
    });
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <LocationsAppContent active page="browse" />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: label }));
    expect(await screen.findByText(message)).toBeVisible();
    await user.click(
      screen.getByRole("button", { name: "Prikaži sve lokacije" }),
    );
    expect(
      await screen.findByRole("heading", { name: "Jezero" }),
    ).toBeVisible();
    request.mockReset();
  },
);

it.each([
  [false, false, "Komentar je objavljen."],
  [true, false, "Komentar je objavljen, ali obaveštenje autoru nije zakazano."],
  [true, true, "Komentar je objavljen."],
])(
  "distinguishes comment email outcome expected=%s queued=%s",
  async (emailExpected, emailQueued, message) => {
    const request = vi.mocked(client.request);
    const comment = {
      id: "5",
      user_id: "43",
      author_name: "Ribolovac",
      title: "Naslov",
      body: "Tekst",
      created_at: "2026-01-01T00:00:00Z",
      has_image: false,
      image_url: null,
    };
    let posted = false;
    let commentRefreshes = 0;
    let listRefreshes = 0;
    request.mockImplementation(async (path, options) => {
      if (options?.method === "POST") {
        posted = true;
        return {
          comment,
          email_expected: emailExpected,
          email_queued: emailQueued,
        };
      }
      if (path.includes("/comments")) {
        if (posted) commentRefreshes++;
        const items = posted ? [comment] : [];
        return { items, page: 1, page_size: 20, total: items.length };
      }
      if (path.endsWith("/record")) return { record: null };
      if (posted && path.startsWith("/api/v1/locations?")) listRefreshes++;
      return {
        items: [{ ...location, comment_count: posted ? 1 : 0 }],
        page: 1,
        page_size: 20,
        total: 1,
      };
    });
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <LocationsAppContent active page="browse" />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Detalji" }));
    await user.type(screen.getByLabelText(/Naslov komentara/), "Naslov");
    await user.type(screen.getByLabelText(/Tekst komentara/), "Tekst");
    const submit = screen.getByRole("button", { name: "Dodaj komentar" });
    await user.upload(
      screen.getByLabelText("Izaberi sliku (opciono)"),
      new File([], "empty.png", { type: "image/png" }),
    );
    expect(submit).toBeDisabled();
    expect(posted).toBe(false);
    await user.click(screen.getByRole("button", { name: "Ukloni" }));
    await user.click(submit);
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(commentRefreshes).toBe(1);
    expect(listRefreshes).toBe(1);
    expect(
      queryClient.getQueryData([...locationKeys.comments("1"), 1]),
    ).toMatchObject({ items: [comment], total: 1 });
    expect(
      queryClient.getQueryData(locationKeys.list("", "", 1, "all")),
    ).toMatchObject({ items: [{ comment_count: 1 }] });
    request.mockReset();
  },
);

it.each([
  { author_id: "2", author_name: "Ana Primer", label: "Ana Primer" },
  { author_id: null, author_name: "Staro ime", label: "Obrisani korisnik" },
  { author_id: "3", author_name: null, label: "Autor nije dostupan" },
])(
  "opens a direct location outside the list and handles $label",
  async ({ author_id, author_name, label }) => {
    client.request.mockImplementation(async (path) => {
      if (path === "/api/v1/locations/1")
        return { location: { ...location, author_id, author_name } };
      if (path.endsWith("/record")) return { record: null };
      return { items: [], page: 1, page_size: 20, total: 0 };
    });
    const cache = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={cache}>
        <MemoryRouter initialEntries={["/locations/1"]}>
          <LocationsAppContent active page="browse" />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const dialog = within(
      await screen.findByRole("dialog", { name: "Jezero" }),
    );
    if (author_id && author_name) {
      expect(dialog.getByRole("link", { name: label })).toHaveAttribute(
        "href",
        "/authors/2",
      );
    } else {
      expect(dialog.getByText(label)).toBeVisible();
      expect(dialog.queryByRole("link", { name: label })).toBeNull();
    }
    await userEvent.click(
      dialog.getByRole("button", { name: "Zatvori detalje lokacije" }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  },
);

it.each(["create", "update", "rate", "delete"])(
  "invalidates only the affected author after location %s",
  async (operation) => {
    const api = new ApiClient();
    vi.spyOn(api, "request").mockResolvedValue(
      operation === "delete" ? null : { location },
    );
    const cache = new QueryClient();
    const affected = [
      ["author", "2"],
      ["author", "2", 3],
      ["authors-top"],
      ["locations", "list"],
    ];
    for (const key of [...affected, ["author", "3"]])
      cache.setQueryData(key, {});
    const { result } = renderHook(
      () => ({
        create: useCreateLocation(api),
        update: useUpdateLocation(api),
        rate: useRateLocation(api),
        remove: useDeleteLocation(api),
      }),
      {
        wrapper: ({ children }) => (
          <QueryClientProvider client={cache}>{children}</QueryClientProvider>
        ),
      },
    );
    const values = {
      name: "Jezero",
      latitude: "44",
      longitude: "20",
      waterType: "Jezero",
      targetSpeciesIds: ["1"],
      recommendedSeason: "leto",
      recommendedTimeOfDay: "jutro",
      durationMinutes: "60",
      difficulty: "beginner" as const,
      recommendedFisherCount: "1",
      equipmentBait: "Mamci",
      techniqueSteps: "Zabacivanje",
      tags: [],
      image: null,
    };
    await act(async () => {
      if (operation === "create")
        await result.current.create.mutateAsync({
          ...values,
          image: new File(["photo"], "lake.png"),
        });
      if (operation === "update")
        await result.current.update.mutateAsync({
          locationId: "1",
          values,
          initialValues: { ...values, name: "Staro ime" },
        });
      if (operation === "rate")
        await result.current.rate.mutateAsync({ locationId: "1", score: 4 });
      if (operation === "delete")
        await result.current.remove.mutateAsync({
          locationId: "1",
          authorId: "2",
        });
    });
    for (const key of affected)
      expect(cache.getQueryState(key)?.isInvalidated).toBe(true);
    expect(cache.getQueryState(["author", "3"])?.isInvalidated).toBe(false);
  },
);

it.each(["browse", "direct", "home", "profile"] as const)(
  "recovers failed comments pagination without losing the draft from %s",
  async (entry) => {
    let failSecond = true;
    const request = vi.mocked(client.request);
    request.mockImplementation(async (path) => {
      if (path.includes("/comments?")) {
        const page = Number(new URL(path, "http://localhost").searchParams.get("page"));
        if (page === 2 && failSecond) throw new Error("Comments unavailable");
        return {
          items: [{
            id: String(page), user_id: "43", author_name: "Ribolovac",
            title: `Komentar ${page}`, body: "Tekst",
            created_at: "2026-01-01T00:00:00Z", has_image: false, image_url: null,
          }],
          page, page_size: 20, total: 21,
        };
      }
      if (path === "/api/v1/locations/1") return { location };
      if (path.endsWith("/record")) return { record: null };
      if (path.includes("/catches?")) return { items: [], page: 1, page_size: 20, total: 0 };
      return { items: [location], page: 1, page_size: 20, total: 1 };
    });
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={[entry === "direct" ? "/locations/1" : "/locations"]}>
          <LocationsAppContent
            active={entry === "browse" || entry === "direct"}
            page="browse"
            homeSelectedId={entry === "home" ? "1" : null}
            externalSelectedId={entry === "profile" ? "1" : null}
          />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const user = userEvent.setup();
    if (entry === "browse") await user.click(await screen.findByRole("button", { name: "Detalji" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Jezero" }));
    const title = dialog.getByLabelText(/Naslov komentara/);
    await user.type(title, "Nacrt");
    await user.type(dialog.getByLabelText(/Tekst komentara/), "Nije još objavljen");
    await waitFor(() => expect(dialog.getByRole("button", { name: "Sledeći" })).toBeEnabled());
    await user.click(dialog.getByRole("button", { name: "Sledeći" }));
    await dialog.findByRole("button", { name: "Pokušaj ponovo" });
    expect(dialog.getByRole("button", { name: "Prethodni" })).toBeEnabled();
    expect(title).toHaveValue("Nacrt");
    await user.click(dialog.getByRole("button", { name: "Prethodni" }));
    await dialog.findByText("Stranica 1");
    await waitFor(() => expect(dialog.getByRole("button", { name: "Sledeći" })).toBeEnabled());
    await user.click(dialog.getByRole("button", { name: "Sledeći" }));
    await dialog.findByRole("button", { name: "Pokušaj ponovo" });
    failSecond = false;
    await user.click(dialog.getByRole("button", { name: "Pokušaj ponovo" }));
    await dialog.findByText("Ribolovac: Komentar 2");
    expect(title).toHaveValue("Nacrt");
    expect(dialog.getByLabelText(/Tekst komentara/)).toHaveValue("Nije još objavljen");
    expect(dialog.queryByRole("button", { name: "Pokušaj ponovo" })).not.toBeInTheDocument();
  },
);

it.each([true, false])("shares a per-location pending favorite action across card and details (%s)", async (success) => {
  let finish!: () => void;
  let saved = false;
  let allowSuccess = success;
  const other = { ...location, id: "2", name: "Drugo jezero" };
  const request = vi.mocked(client.request);
  request.mockImplementation(async (path, options) => {
    if (options?.method === "PUT" && path.endsWith("/favorite")) {
      return new Promise<{ location: typeof location }>((resolve, reject) => {
        finish = () => {
          if (!allowSuccess) reject(new Error("Favorite failed"));
          else {
            saved = true;
            resolve({ location: { ...location, is_favorite: true, favorite_count: 1 } });
          }
        };
      });
    }
    if (path.includes("/comments")) return { items: [], page: 1, page_size: 20, total: 0 };
    if (path.endsWith("/record")) return { record: null };
      if (path.includes("/catches?")) return { items: [], page: 1, page_size: 20, total: 0 };
    return {
      items: [{ ...location, is_favorite: saved, favorite_count: Number(saved) }, other],
      page: 1, page_size: 20, total: 2,
    };
  });
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter><LocationsAppContent active page="browse" /></MemoryRouter>
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  const [first, second] = await screen.findAllByRole("button", { name: "♡ Sačuvaj" });
  await user.click(first);
  await waitFor(() => expect(first).toBeDisabled());
  expect(second).toBeEnabled();
  fireEvent.click(first);
  await user.click(screen.getAllByRole("button", { name: "Detalji" })[0]);
  const dialog = within(await screen.findByRole("dialog", { name: "Jezero" }));
  const favorite = dialog.getByRole("button", { name: "♡ Dodaj u omiljene" });
  expect(favorite).toBeDisabled();
  fireEvent.click(favorite);
  expect(request.mock.calls.filter(([path, options]) =>
    path.endsWith("/favorite") && options?.method === "PUT",
  )).toHaveLength(1);
  finish();
  await waitFor(() => expect(first).toHaveAttribute("aria-pressed", String(success)));
  await waitFor(() => expect(first).toBeEnabled());
  expect(first).toHaveAttribute("aria-pressed", String(success));
  const confirmed = dialog.getByRole("button", { name: success ? "♥ U omiljenim" : "♡ Dodaj u omiljene" });
  expect(confirmed).toHaveAttribute("aria-pressed", String(success));
  expect(confirmed).toBeEnabled();
  if (!success) {
    allowSuccess = true;
    await user.click(confirmed);
    await waitFor(() => expect(confirmed).toBeDisabled());
    finish();
    expect(await dialog.findByRole("button", { name: "♥ U omiljenim" })).toHaveAttribute("aria-pressed", "true");
  }
});
