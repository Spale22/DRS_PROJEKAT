import "@testing-library/jest-dom/vitest";
import { ThemeProvider } from "@mui/material/styles";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import {
  AuthContext,
  type AuthValue,
} from "../../src/features/auth/authContext";
import { ForecastPage } from "../../src/features/forecast/ForecastPage";
import { forecastConfig } from "../../src/features/forecast/forecastConfig";
import {
  fetchLocations,
  type LocationRecord,
} from "../../src/features/locations/locationsApi";
import { defaultLocationPageSize } from "../../src/features/locations/locationOptions";
import { locationKeys } from "../../src/features/locations/useLocationsApi";
import { ApiClient } from "../../src/shared/api/client";
import { theme } from "../../src/shared/theme/theme";
import { fisher } from "./authFixtures";
import { unavailableForecast } from "./forecastFixtures";

const locations: LocationRecord[] = Array.from({ length: 17 }, (_, index) => ({
  id: String(index + 1),
  author_id: "2",
  author_name: "Autor",
  name: `Lokacija ${index + 1}`,
  latitude: 44.8,
  longitude: 20.4,
  water_type: "Reka",
  target_species: [{ id: "1", name: "Šaran" }],
  recommended_season: "Proleće",
  recommended_time_of_day: "Jutro",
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
  is_following: false,
  has_image: false,
  image_url: null,
  can_edit: false,
  can_delete: false,
  can_rate: true,
}));

it("keeps the default page size and query key while supporting an isolated eight-location page", async () => {
  const client = new ApiClient();
  const request = vi
    .spyOn(client, "request")
    .mockImplementation(async (path) => {
      const params = new URL(path, "http://localhost").searchParams;
      const page = Number(params.get("page"));
      const page_size = Number(params.get("page_size"));
      return {
        items: locations.slice((page - 1) * page_size, page * page_size),
        page,
        page_size,
        total: locations.length,
      };
    });

  const defaultPage = await fetchLocations(client, "", "", 1);
  expect(defaultPage.page_size).toBe(20);
  expect(defaultPage.items).toHaveLength(17);
  expect(request).toHaveBeenCalledWith(
    "/api/v1/locations?page=1&page_size=20",
    expect.anything(),
  );

  const forecastPage = await fetchLocations(
    client,
    "",
    "",
    2,
    undefined,
    "all",
    forecastConfig.locationPageSize,
  );
  expect(forecastPage.page_size).toBe(8);
  expect(forecastPage.items.map((item) => item.id)).toEqual([
    "9",
    "10",
    "11",
    "12",
    "13",
    "14",
    "15",
    "16",
  ]);
  expect(request).toHaveBeenCalledWith(
    "/api/v1/locations?page=2&page_size=8",
    expect.anything(),
  );
  expect(locationKeys.list("", "", 1, "all")).toEqual([
    "locations",
    "list",
    "",
    "",
    1,
    "all",
  ]);
  expect(locationKeys.list("", "", 1, "all", defaultLocationPageSize)).toEqual(
    locationKeys.list("", "", 1, "all"),
  );
  expect(
    locationKeys.list("", "", 1, "all", forecastConfig.locationPageSize),
  ).not.toEqual(locationKeys.list("", "", 1, "all"));
});

it("paginates eight actual locations, preserves selection and resets the page on search", async () => {
  const client = new ApiClient();
  const request = vi
    .spyOn(client, "request")
    .mockImplementation(async (path) => {
      if (path === "/api/v1/locations/8/forecast") return unavailableForecast;
      if (!path.startsWith("/api/v1/locations?"))
        throw new Error(`Unexpected request: ${path}`);
      const params = new URL(path, "http://localhost").searchParams;
      const page = Number(params.get("page"));
      const page_size = Number(params.get("page_size"));
      const search = params.get("search") ?? "";
      const matching = locations.filter((item) => item.name.includes(search));
      return {
        items: matching.slice((page - 1) * page_size, page * page_size),
        page,
        page_size,
        total: matching.length,
      };
    });
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: Infinity } },
  });
  cache.setQueryData(locationKeys.list("", "", 1, "all"), {
    items: locations,
    page: 1,
    page_size: defaultLocationPageSize,
    total: locations.length,
  });
  const auth: AuthValue = {
    status: "authenticated",
    user: fisher,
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
  render(
    <QueryClientProvider client={cache}>
      <AuthContext.Provider value={auth}>
        <MemoryRouter>
          <ThemeProvider theme={theme}>
            <ForecastPage />
          </ThemeProvider>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );

  const group = await screen.findByRole("group", {
    name: "Izbor lokacije za prognozu",
  });
  expect(within(group).getAllByRole("button")).toHaveLength(8);
  expect(screen.getByText("Stranica 1 od 3")).toBeVisible();
  expect(screen.getByRole("button", { name: "Prethodna" })).toBeDisabled();
  expect(request.mock.calls.some(([path]) => path.endsWith("/forecast"))).toBe(
    false,
  );

  const selected = within(group).getByRole("button", { name: "Lokacija 8" });
  await waitFor(() => expect(selected).toBeEnabled());
  fireEvent.click(selected);
  expect(selected).toHaveAttribute("aria-pressed", "true");
  expect(
    await screen.findByText("Prognoza trenutno nije dostupna."),
  ).toBeVisible();

  fireEvent.click(screen.getByRole("button", { name: "Sledeća" }));
  expect(
    await screen.findByRole("button", { name: "Lokacija 9" }),
  ).toBeVisible();
  expect(screen.getByText("Stranica 2 od 3")).toBeVisible();
  expect(
    within(
      screen.getByRole("group", { name: "Izbor lokacije za prognozu" }),
    ).getAllByRole("button"),
  ).toHaveLength(8);
  expect(screen.getByRole("heading", { name: "Lokacija 8" })).toBeVisible();

  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Sledeća" })).toBeEnabled(),
  );
  fireEvent.click(screen.getByRole("button", { name: "Sledeća" }));
  expect(
    await screen.findByRole("button", { name: "Lokacija 17" }),
  ).toBeVisible();
  expect(screen.getByText("Stranica 3 od 3")).toBeVisible();
  expect(screen.getByRole("button", { name: "Sledeća" })).toBeDisabled();

  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Prethodna" })).toBeEnabled(),
  );
  fireEvent.click(screen.getByRole("button", { name: "Prethodna" }));
  expect(
    await screen.findByRole("button", { name: "Lokacija 9" }),
  ).toBeVisible();

  fireEvent.change(screen.getByRole("textbox", { name: "Pretraži lokacije" }), {
    target: { value: "Lokacija 17" },
  });
  expect(
    await screen.findByRole("button", { name: "Lokacija 17" }),
  ).toBeVisible();
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Lokacija 17" })).toBeEnabled(),
  );
  expect(
    within(
      screen.getByRole("group", { name: "Izbor lokacije za prognozu" }),
    ).getAllByRole("button"),
  ).toHaveLength(1);
  expect(
    screen.queryByRole("button", { name: "Sledeća" }),
  ).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledWith(
    "/api/v1/locations?page=1&page_size=8&search=Lokacija+17",
    expect.anything(),
  );
  expect(
    request.mock.calls.filter(([path]) => path.endsWith("/forecast")),
  ).toHaveLength(1);
});
