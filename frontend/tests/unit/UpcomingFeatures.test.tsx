import "@testing-library/jest-dom/vitest";
import { ThemeProvider } from "@mui/material/styles";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "../../src/App";
import { theme } from "../../src/shared/theme/theme";
import { author, expired, fisher, reply } from "./authFixtures";

vi.mock("../../src/features/home/HomeContent", async () => {
  const { SiteHeader } = await import("../../src/shared/layout/SiteChrome");
  return {
    HomeContent: () => (
      <>
        <SiteHeader />
        <h1>Početna stranica</h1>
      </>
    ),
  };
});
vi.mock("../../src/features/locations/LocationsAppContent", () => ({
  default: ({ active }: { active: boolean }) =>
    active ? <h1>Lista lokacija</h1> : null,
}));
vi.mock("../../src/shared/realtime/connectRealtime", () => ({
  connectRealtime: () => () => undefined,
}));

beforeEach(() => {
  vi.stubGlobal("scrollTo", vi.fn());
});
afterEach(() => {
  window.history.replaceState(null, "", "/");
});

function show(path: string) {
  window.history.replaceState(null, "", path);
  return render(
    <ThemeProvider theme={theme}>
      <App />
    </ThemeProvider>,
  );
}

it.each([fisher, author, { ...fisher, role: "admin" }])(
  "shows the diary only for eligible roles and links to the real forecast for $role",
  async (user) => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => reply(200, { user })),
    );
    show("/");
    await screen.findByRole("button", { name: "Odjavi se" });
    if (user.role === "admin")
      expect(
        screen.queryByRole("link", { name: "Dnevnik ulova" }),
      ).not.toBeInTheDocument();
    else
      expect(
        screen.getByRole("link", { name: "Dnevnik ulova" }),
      ).toHaveAttribute("href", "/catches");
    expect(screen.getByRole("link", { name: "Prognoza" })).toHaveAttribute(
      "href",
      "/forecast",
    );
    expect(screen.getByRole("link", { name: "Lokacije" })).toHaveAttribute(
      "href",
      "/locations",
    );
    const profile = screen.getByRole("link", {
      name: `Moj profil: ${user.first_name} ${user.last_name}`,
    });
    expect(profile).toHaveAttribute("href", "/profile");
    expect(profile).toHaveTextContent(`${user.first_name} ${user.last_name}`);
    expect(
      screen.getAllByText(`${user.first_name} ${user.last_name}`),
    ).toHaveLength(1);
  },
);

it("opens the profile when the user name is clicked", async () => {
  const profile = {
    ...fisher,
    birth_date: "2000-05-20",
    gender: "muski",
    country: "Srbija",
    street: "Primer",
    street_number: "12A",
    created_at: "2026-12-18T10:00:00Z",
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) =>
      path.includes("/author-requests")
        ? reply(200, {
            items: [],
            page: 1,
            page_size: 10,
            total: 0,
            has_pending: false,
          })
        : path.endsWith("/image")
          ? reply(404)
          : reply(200, { user: profile }),
    ),
  );
  show("/");

  await userEvent.click(
    await screen.findByRole("link", {
      name: `Moj profil: ${fisher.first_name} ${fisher.last_name}`,
    }),
  );
  expect(
    await screen.findByRole("heading", {
      name: `${fisher.first_name} ${fisher.last_name}`,
      level: 1,
    }),
  ).toBeVisible();
  expect(window.location.pathname).toBe("/profile");
});

it("opens the real forecast and allows returning to locations without queuing an unselected forecast", async () => {
  const fetch = vi.fn(async (path: string) =>
    path.startsWith("/api/v1/locations?")
      ? reply(200, { items: [], page: 1, page_size: 20, total: 0 })
      : reply(200, { user: fisher }),
  );
  vi.stubGlobal("fetch", fetch);
  show("/forecast");
  expect(
    await screen.findByRole("heading", { name: "Prognoza" }),
  ).toBeVisible();
  expect(screen.getByRole("link", { name: "Prognoza" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  expect(await screen.findByText("Nema lokacija za prikaz.")).toBeVisible();
  expect(fetch.mock.calls.some(([path]) => path.endsWith("/forecast"))).toBe(
    false,
  );
  await userEvent.click(
    screen.getByRole("link", { name: "Pregledaj lokacije" }),
  );
  expect(
    await screen.findByRole("heading", { name: "Lista lokacija" }),
  ).toBeVisible();
  expect(window.location.pathname).toBe("/locations");
});

it("protects the forecast route before loading the location chooser", async () => {
  const fetch = vi.fn(async () => expired());
  vi.stubGlobal("fetch", fetch);
  show("/forecast");
  expect(
    await screen.findByRole("heading", { name: "Dobro došli nazad" }),
  ).toBeVisible();
  expect(window.location.pathname).toBe("/login");
});

it("redirects a legacy bookmark and preserves its query string and fragment", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) =>
      path.startsWith("/api/v1/locations?")
        ? reply(200, { items: [], page: 1, page_size: 20, total: 0 })
        : reply(200, { user: fisher }),
    ),
  );
  show("/prognoza?view=week#details");

  expect(
    await screen.findByRole("heading", { name: "Prognoza" }),
  ).toBeVisible();
  expect(window.location.pathname).toBe("/forecast");
  expect(window.location.search).toBe("?view=week");
  expect(window.location.hash).toBe("#details");
});

it.each([fisher, author])(
  "opens the real diary through a legacy link for $role",
  async (user) => {
    const fetch = vi.fn(async (path: string) => {
      if (path.startsWith("/api/v1/me/catches?"))
        return reply(200, { items: [], page: 1, page_size: 20, total: 0 });
      return reply(200, { user });
    });
    vi.stubGlobal("fetch", fetch);
    show("/dnevnik");
    expect(
      await screen.findByRole("heading", { name: "Dnevnik ulova" }),
    ).toBeVisible();
    expect(
      await screen.findByText("Još nema zabeleženih ulova."),
    ).toBeVisible();
    expect(window.location.pathname).toBe("/catches");
    expect(screen.getByRole("link", { name: "Dnevnik ulova" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  },
);

it("denies the diary to an administrator without loading catch records", async () => {
  const fetch = vi.fn(async () =>
    reply(200, { user: { ...fisher, role: "admin" } }),
  );
  vi.stubGlobal("fetch", fetch);
  show("/catches");
  expect(
    await screen.findByRole("heading", {
      name: "Nemate pristup ovoj stranici",
    }),
  ).toBeVisible();
  expect(fetch.mock.calls).toHaveLength(1);
});
