import "@testing-library/jest-dom/vitest";
import { ThemeProvider } from "@mui/material/styles";
import {
  focusManager,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import {
  AuthContext,
  type AuthValue,
} from "../../src/features/auth/authContext";
import { ForecastBoard } from "../../src/features/forecast/ForecastBoard";
import { ForecastPage } from "../../src/features/forecast/ForecastPage";
import { ForecastPanel } from "../../src/features/forecast/ForecastPanel";
import { LocationForecast } from "../../src/features/forecast/LocationForecast";
import { forecastConfig } from "../../src/features/forecast/forecastConfig";
import { ApiClient, ApiError } from "../../src/shared/api/client";
import { theme } from "../../src/shared/theme/theme";
import { fisher } from "./authFixtures";
import {
  forecastDay,
  freshForecast,
  pendingForecast,
  unavailableForecast,
} from "./forecastFixtures";

const location = {
  id: "10",
  name: "Dunav",
  season: "Proleće",
  timeOfDay: "Jutro",
};

function show(element: ReactNode, client: ApiClient) {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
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
  return render(
    <QueryClientProvider client={cache}>
      <AuthContext.Provider value={auth}>
        <MemoryRouter>
          <ThemeProvider theme={theme}>{element}</ThemeProvider>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  focusManager.setFocused(undefined);
  vi.useRealTimers();
});

it("renders server measurements, recommendation and missing days without inventing values", async () => {
  const client = new ApiClient();
  vi.spyOn(client, "request").mockResolvedValue(freshForecast);
  show(<ForecastPanel location={location} />, client);
  expect(await screen.findByRole("heading", { name: "Dunav" })).toBeVisible();
  expect(
    await screen.findByRole("img", { name: "Ocena povoljnosti 100 od 100" }),
  ).toBeVisible();
  const pressure = (1013).toLocaleString("sr-Latn-RS", {
    maximumFractionDigits: 1,
  });
  expect(screen.getByText(`${pressure} / 3 hPa`)).toBeVisible();
  expect(screen.getByText("Prosečna temperatura vazduha")).toBeVisible();
  expect(screen.getByText("Uslovi su povoljni prema proceni.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: /Nedovoljno podataka/ }));
  expect(
    screen.getByText("Nema dovoljno vremenskih podataka za ovaj dan."),
  ).toBeVisible();
  expect(
    screen.queryByRole("img", { name: /Ocena povoljnosti/ }),
  ).not.toBeInTheDocument();
});

it("shows placeholder cards until the forecast arrives", async () => {
  const client = new ApiClient();
  let deliver!: (value: typeof freshForecast) => void;
  vi.spyOn(client, "request").mockReturnValue(
    new Promise((resolve) => {
      deliver = resolve;
    }),
  );
  show(<ForecastPanel location={location} />, client);
  const placeholder = screen.getByTestId("forecast-placeholder");
  expect(placeholder).toHaveAttribute("aria-hidden", "true");
  expect(placeholder).toHaveAttribute("inert");
  expect(within(placeholder).getByText("Prognoza po danima")).toBeVisible();
  expect(screen.queryByRole("img", { name: /Ocena povoljnosti/ })).toBeNull();
  await act(async () => deliver(freshForecast));
  expect(
    await screen.findByRole("img", { name: "Ocena povoljnosti 100 od 100" }),
  ).toBeVisible();
  expect(screen.queryByTestId("forecast-placeholder")).toBeNull();
});

it("shows stale values honestly and allows a manual refresh after a terminal state", async () => {
  const client = new ApiClient();
  const request = vi
    .spyOn(client, "request")
    .mockResolvedValueOnce({
      ...freshForecast,
      status: "stale",
      refresh_pending: false,
    })
    .mockResolvedValueOnce(freshForecast);
  show(<ForecastPanel location={location} />, client);
  expect(
    await screen.findByText(/poslednji dostupni, zastareli podaci/),
  ).toBeVisible();
  expect(screen.getByRole("img", { name: /Ocena povoljnosti/ })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Proveri ponovo" }));
  expect(
    await screen.findByRole("button", { name: "Osveži prognozu" }),
  ).toBeVisible();
  expect(
    screen.queryByText(/poslednji dostupni, zastareli podaci/),
  ).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledTimes(2);
});

it.each([unavailableForecast, new ApiError("SQL unavailable", 503)])(
  "handles unavailable or failed weather without rendering fictitious metrics",
  async (result) => {
    const client = new ApiClient();
    const request = vi.spyOn(client, "request");
    if (result instanceof ApiError) request.mockRejectedValue(result);
    else request.mockResolvedValue(result);
    show(<ForecastPanel location={location} />, client);
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Proveri ponovo" }),
    ).toBeEnabled();
    expect(
      screen.queryByRole("img", { name: /Ocena povoljnosti/ }),
    ).not.toBeInTheDocument();
  },
);

it("loads weather only on demand in location details and aborts when the section closes", async () => {
  const client = new ApiClient();
  let signal: AbortSignal | null | undefined;
  const request = vi
    .spyOn(client, "request")
    .mockImplementation((_path, options) => {
      signal = options?.signal;
      return new Promise(() => undefined);
    });
  show(<LocationForecast location={location} />, client);
  expect(request).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Prikaži prognozu" }));
  await waitFor(() => expect(request).toHaveBeenCalledTimes(1));
  expect(signal?.aborted).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Sakrij prognozu" }));
  expect(signal?.aborted).toBe(true);
});

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

it.each([
  pendingForecast,
  { ...freshForecast, status: "stale", refresh_pending: true },
])("polls an active job and stops after a fresh response", async (first) => {
  vi.useFakeTimers();
  focusManager.setFocused(true);
  const client = new ApiClient();
  const request = vi
    .spyOn(client, "request")
    .mockResolvedValueOnce(first)
    .mockResolvedValue(freshForecast);
  const view = show(<ForecastPanel location={location} />, client);
  await advance(50);
  expect(request).toHaveBeenCalledTimes(1);
  await advance(forecastConfig.minPollMs + 50);
  expect(request).toHaveBeenCalledTimes(2);
  await advance(forecastConfig.maxPollMs * 2);
  expect(request).toHaveBeenCalledTimes(2);
  view.unmount();
});

it("ends automatic polling at the deadline and supports a manual retry", async () => {
  vi.useFakeTimers();
  focusManager.setFocused(true);
  const client = new ApiClient();
  const request = vi
    .spyOn(client, "request")
    .mockResolvedValue({ ...pendingForecast, retry_after_seconds: 5 });
  show(<ForecastPanel location={location} />, client);
  await advance(50);
  await advance(forecastConfig.deadlineMs);
  expect(screen.getByText(/Automatska provera je istekla/)).toBeVisible();
  const calls = request.mock.calls.length;
  await advance(forecastConfig.maxPollMs * 2);
  expect(request).toHaveBeenCalledTimes(calls);
  request.mockResolvedValue(freshForecast);
  fireEvent.click(screen.getByRole("button", { name: "Proveri ponovo" }));
  await advance(50);
  expect(request.mock.calls.length).toBe(calls + 1);
});

it("selects an actual location and never shows the previous location weather on a new selection", async () => {
  const client = new ApiClient();
  const locationRecord = {
    id: "10",
    author_id: "2",
    author_name: "Autor",
    name: "Dunav",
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
  };
  const request = vi
    .spyOn(client, "request")
    .mockImplementation(async (path) => {
      if (path.startsWith("/api/v1/locations?"))
        return {
          items: [
            locationRecord,
            { ...locationRecord, id: "11", name: "Tisa" },
          ],
          page: 1,
          page_size: 20,
          total: 2,
        };
      if (path === "/api/v1/locations/10/forecast") return freshForecast;
      if (path === "/api/v1/locations/11/forecast") return unavailableForecast;
      throw new Error("Unexpected request: " + path);
    });
  show(<ForecastPage />, client);
  const first = await screen.findByRole("button", { name: "Dunav" });
  await waitFor(() => expect(first).toBeEnabled());
  expect(request.mock.calls.some(([path]) => path.endsWith("/forecast"))).toBe(
    false,
  );
  fireEvent.click(first);
  expect(
    await screen.findByRole("img", { name: /Ocena povoljnosti/ }),
  ).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Tisa" }));
  expect(
    await screen.findByText("Prognoza trenutno nije dostupna."),
  ).toBeVisible();
  expect(
    screen.queryByRole("img", { name: /Ocena povoljnosti/ }),
  ).not.toBeInTheDocument();
  expect(
    request.mock.calls.some(
      ([path]) => path === "/api/v1/locations/11/forecast",
    ),
  ).toBe(true);
});

it("stops scheduled polling when the forecast view is left", async () => {
  vi.useFakeTimers();
  focusManager.setFocused(true);
  const client = new ApiClient();
  const request = vi
    .spyOn(client, "request")
    .mockResolvedValue(pendingForecast);
  const view = show(<ForecastPanel location={location} />, client);
  await advance(50);
  expect(request).toHaveBeenCalledTimes(1);
  view.unmount();
  await advance(forecastConfig.maxPollMs * 2);
  expect(request).toHaveBeenCalledTimes(1);
});

it.each([
  [39.96, "unfavorable", "39,9", "Nepovoljno"],
  [40, "moderate", "40", "Umereno povoljno"],
  [69.96, "moderate", "69,9", "Umereno povoljno"],
  [70, "favorable", "70", "Povoljno"],
] as const)(
  "keeps score %s inside its category in the gauge and daily list",
  (score, category, displayed, label) => {
    const data = {
      ...freshForecast,
      days: [
        {
          ...forecastDay,
          suitability: { ...forecastDay.suitability!, score, category },
        },
      ],
    };
    show(<ForecastBoard data={data} location={location} />, new ApiClient());
    expect(
      screen.getByRole("img", {
        name: `Ocena povoljnosti ${displayed} od 100`,
      }),
    ).toBeVisible();
    expect(screen.getByText(`${displayed} / 100 · ${label}`)).toBeVisible();
    const selectedDay = screen.getByRole("region", {
      name: "Vremenski uslovi izabranog dana",
    });

    expect(within(selectedDay).getByText(label, { exact: true })).toBeVisible();
  },
);
