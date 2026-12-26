import { ThemeProvider } from "@mui/material/styles";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "../../src/App";
import { loginDestination } from "../../src/features/auth/loginSchema";
import { theme } from "../../src/shared/theme/theme";
import { deferred, expired, fisher, reply } from "./authFixtures";

vi.mock("../../src/shared/realtime/connectRealtime", () => ({
  connectRealtime: () => () => undefined,
}));
vi.mock("../../src/shared/map/LocationsMap", () => ({
  LocationsMap: () => null,
}));
vi.mock("../../src/features/locations/LocationPickerMap", () => ({
  LocationPickerMap: () => null,
}));

const profile = {
  id: "7",
  first_name: "Ana",
  last_name: "Primer",
  created_at: "2025-04-05T12:00:00Z",
  image_url: null,
  average_rating: null,
  largest_catch: null,
  locations: { page: 1, page_size: 20, items: [], total: 0 },
};
const location = {
  id: "9",
  name: "Dunav",
  water_type: "Reka",
  image_url: "/api/v1/locations/9/image",
};

function show(read: (path: string) => Promise<Response>, signedIn = true) {
  const fetch = vi.fn(async (path: string) =>
    path === "/api/v1/me"
      ? signedIn
        ? reply(200, { user: fisher })
        : expired()
      : read(path),
  );
  vi.stubGlobal("fetch", fetch);
  window.history.replaceState(null, "", "/authors/7");
  render(
    <ThemeProvider theme={theme}>
      <App />
    </ThemeProvider>,
  );
  return fetch;
}

beforeEach(() => vi.stubGlobal("scrollTo", vi.fn()));
afterEach(() => window.history.replaceState(null, "", "/"));

it("guards direct access and allows only local profile and location return routes", async () => {
  const read = vi.fn(async () => expired());
  show(read, false);
  expect(
    await screen.findByRole("heading", { name: "Dobro došli nazad" }),
  ).toBeVisible();
  expect(read.mock.calls).toHaveLength(0);
  expect(loginDestination({ from: "/authors/7" })).toBe("/authors/7");
  expect(loginDestination({ from: "/locations/9" })).toBe("/locations/9");
  expect(loginDestination({ from: "//external.test/authors/7" })).toBe("/");
});

it("loads a direct profile with initials and distinct empty states", async () => {
  const pending = deferred<Response>();
  const fetch = show(() => pending.promise);
  expect(await screen.findByText("Učitavanje profila autora…")).toBeVisible();
  expect(document.title).toContain("Profil autora");
  await act(async () => pending.resolve(reply(200, profile)));
  expect(
    await screen.findByRole("heading", { name: "Ana Primer" }),
  ).toBeVisible();
  expect(fetch).toHaveBeenCalledWith("/api/v1/authors/7", expect.anything());
  expect(screen.getByText("AP")).toBeVisible();
  expect(screen.getByText("Još nema ocena.")).toBeVisible();
  expect(screen.getByText("Još nema zabeleženih ulova.")).toBeVisible();
  expect(screen.queryByText("Ulovi na lokacijama")).not.toBeInTheDocument();
  expect(
    screen.getByText("Autor još nema objavljenih lokacija."),
  ).toBeVisible();
  expect(
    screen.getByText(
      new Date(profile.created_at).toLocaleDateString("sr-Latn-RS"),
    ),
  ).toBeVisible();
});

it("retries a failed read and displays the record and paginated cards", async () => {
  let failed = false;
  show(async (path) => {
    if (!failed) {
      failed = true;
      return reply(503);
    }
    const next = path.endsWith("?page=2");
    return reply(200, {
      ...profile,
      image_url: "/api/v1/users/7/image",
      average_rating: 4.5,
      largest_catch: {
        species_name: "Šaran",
        weight_kg: 9.125,
        caught_on: "2025-06-03",
        location_id: "8",
        location_name: "Sava",
      },
      locations: {
        page: next ? 2 : 1,
        page_size: 1,
        total: 2,
        items: [
          next
            ? { id: "8", name: "Sava", water_type: "Reka", image_url: null }
            : location,
        ],
      },
    });
  });
  await userEvent.click(
    await screen.findByRole("button", { name: "Pokušaj ponovo" }),
  );
  expect(await screen.findByText("4,50 / 5")).toBeVisible();
  expect(screen.getByRole("img", { name: "Ana Primer" })).toHaveAttribute(
    "src",
    "/api/v1/users/7/image",
  );
  expect(screen.getByText("9,125 kg")).toBeVisible();
  expect(screen.getByText("03.06.2025.")).toBeVisible();
  expect(screen.getByRole("link", { name: "Sava" })).toHaveAttribute(
    "href",
    "/locations/8",
  );
  expect(screen.getByRole("button", { name: /Dunav/ })).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Sledeća" }));
  expect(await screen.findByRole("heading", { name: "Sava" })).toBeVisible();
  await waitFor(() =>
    expect(document.activeElement).toBe(screen.getByRole("main")),
  );
});

it("hides a deleted profile without retrying a missing author", async () => {
  show(async () => reply(404));
  expect(await screen.findByText("Profil autora nije dostupan.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Pokušaj ponovo" })).toBeNull();
  expect(screen.queryByText("Ana Primer")).toBeNull();
});

it.each([
  { email: "private@example.test" },
  { id: "8" },
  { image_url: "https://external.test/image" },
  {
    locations: {
      ...profile.locations,
      total: 1,
      items: [{ ...location, image_url: "/api/v1/users/7/image" }],
    },
  },
])("rejects invalid or unexpected profile fields %o", async (fields) => {
  show(async () => reply(200, { ...profile, ...fields }));
  expect(
    await screen.findByText("Profil autora trenutno nije moguće učitati."),
  ).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Ana Primer" })).toBeNull();
});

it("opens location details over the author profile and retries a failed detail read", async () => {
  let detailReads = 0;
  const fetch = show(async (path) => {
    if (path === "/api/v1/authors/7")
      return reply(200, {
        ...profile,
        locations: { ...profile.locations, total: 1, items: [location] },
      });
    if (path === "/api/v1/locations/9" && ++detailReads === 1)
      return reply(503);
    if (path === "/api/v1/locations/9")
      return reply(200, {
        location: {
          ...location,
          author_id: "7",
          author_name: "Ana Primer",
          latitude: 44,
          longitude: 20,
          target_species: [],
          tags: [],
          recommended_season: "leto",
          recommended_time_of_day: "jutro",
          duration_minutes: 60,
          difficulty: "beginner",
          recommended_fisher_count: 1,
          equipment_bait: "Mamci",
          technique_steps: "Zabacivanje",
          average_rating: null,
          rating_count: 0,
          favorite_count: 0,
          comment_count: 0,
          my_rating: null,
          can_edit: true,
        },
      });
    if (path.endsWith("/record")) return reply(200, { record: null });
    return reply(200, { items: [], page: 1, page_size: 20, total: 0 });
  });
  await userEvent.click(await screen.findByRole("button", { name: /Dunav/ }));
  expect(
    await screen.findByRole("dialog", { name: "Detalji lokacije" }),
  ).toBeVisible();
  await userEvent.click(
    await screen.findByRole("button", { name: "Pokušaj ponovo" }),
  );
  expect(await screen.findByRole("dialog", { name: "Dunav" })).toBeVisible();
  expect(window.location.pathname).toBe("/authors/7");
  expect(
    fetch.mock.calls.some(([path]) => path.startsWith("/api/v1/locations?")),
  ).toBe(false);
  await userEvent.click(
    screen.getByRole("button", { name: "Nazad na profil autora" }),
  );
  expect(
    await screen.findByRole("heading", { name: "Ana Primer" }),
  ).toBeVisible();
  expect(window.location.pathname).toBe("/authors/7");
  await userEvent.click(screen.getByRole("button", { name: /Dunav/ }));
  await userEvent.click(
    await screen.findByRole("button", { name: "Izmeni lokaciju" }),
  );
  expect(
    await screen.findByRole("dialog", { name: "Izmena lokacije" }),
  ).toBeVisible();
  expect(window.location.pathname).toBe("/authors/7");
  await userEvent.click(await screen.findByRole("button", { name: "Otkaži" }));
  expect(
    await screen.findByRole("heading", { name: "Ana Primer" }),
  ).toBeVisible();
});
