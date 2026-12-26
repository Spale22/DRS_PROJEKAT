import { ThemeProvider } from "@mui/material/styles";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "../../src/App";
import { theme } from "../../src/shared/theme/theme";
import { author, expired, fisher, other, reply } from "./authFixtures";

vi.mock("../../src/features/home/HomeContent", async () => {
  const { SiteHeader } = await import("../../src/shared/layout/SiteChrome");
  return {
    HomeContent: () => (
      <>
        <SiteHeader />
        <main id="main">
          <h1>Javna početna</h1>
        </main>
      </>
    ),
  };
});
vi.mock("../../src/features/locations/LocationsAppContent", () => ({
  default: ({ active, page }: { active: boolean; page: string }) =>
    active ? (
      <h1>{page === "create" ? "Forma lokacije" : "Lista lokacija"}</h1>
    ) : null,
}));
vi.mock("../../src/shared/realtime/connectRealtime", () => ({
  connectRealtime: () => () => undefined,
}));

afterEach(() => {
  window.history.replaceState(null, "", "/");
});
beforeEach(() => {
  vi.stubGlobal("scrollTo", vi.fn());
});
function show(path: string) {
  window.history.replaceState(null, "", path);
  return render(
    <ThemeProvider theme={theme}>
      <App />
    </ThemeProvider>,
  );
}

it("guards the actual /locations/new route before rendering its form", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async () => expired()),
  );
  show("/locations/new");
  expect(
    await screen.findByRole("heading", { name: "Dobro došli nazad" }),
  ).toBeVisible();
  expect(window.location.pathname).toBe("/login");
  expect(
    screen.queryByRole("heading", { name: "Forma lokacije" }),
  ).not.toBeInTheDocument();
});

it("sets route titles and moves focus on navigation but not initial page load", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async () => expired()),
  );
  show("/login");
  await screen.findByRole("heading", { name: "Dobro došli nazad" });
  expect(document.title).toContain("Prijava");
  expect(document.activeElement).not.toBe(screen.getByRole("main"));

  await userEvent.click(screen.getByRole("link", { name: "Nazad na početnu" }));
  await screen.findByRole("heading", { name: "Javna početna" });
  await waitFor(() =>
    expect(document.activeElement).toBe(screen.getByRole("main")),
  );
  expect(document.title).not.toContain("Prijava");
});

it("renders the actual protected route for the SQL-confirmed author", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async () => reply(200, { user: author })),
  );
  show("/locations/new");
  expect(
    await screen.findByRole("heading", { name: "Forma lokacije" }),
  ).toBeVisible();
});

it("guards the actual admin request route from a fisher", async () => {
  const fetch = vi.fn(async () => reply(200, { user: fisher }));
  vi.stubGlobal("fetch", fetch);
  show("/admin/author-requests");
  expect(
    await screen.findByRole("heading", {
      name: "Nemate pristup ovoj stranici",
    }),
  ).toBeVisible();
  expect(fetch.mock.calls).toHaveLength(1);
  expect(screen.queryByRole("link", { name: "Zahtevi za autora" })).toBeNull();
});

it("opens the actual admin request page and navigation for a SQL-confirmed admin", async () => {
  const admin = { ...fisher, role: "admin" };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path) =>
      String(path).startsWith("/api/v1/admin/author-requests")
        ? reply(200, { items: [], page: 1, page_size: 10, total: 0 })
        : reply(200, { user: admin }),
    ),
  );
  show("/admin/author-requests");
  expect(
    await screen.findByRole("heading", { name: "Zahtevi za ulogu autora" }),
  ).toBeVisible();
  expect(await screen.findByText("Nema zahteva na ovoj strani.")).toBeVisible();
  const account = screen.getByRole("navigation", { name: "Korisnički nalog" });
  const requestsLink = within(account).getByRole("link", {
    name: "Zahtevi za autora",
  });
  expect(requestsLink).toHaveAttribute("href", "/admin/author-requests");
  expect(requestsLink).toHaveAttribute("aria-current", "page");
});

it.each(["/admin/author-requests", "/admin/zahtevi"])(
  "returns an administrator from %s to the requested page after signing in",
  async (path) => {
    const admin = { ...fisher, role: "admin" };
    let signedIn = false;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (path) => {
        if (String(path).endsWith("/login")) {
          signedIn = true;
          return reply(200, { user: admin });
        }
        if (!signedIn)
          return reply(401, {
            error: { code: "unauthenticated", message: "Prijava je potrebna." },
          });
        return String(path).startsWith("/api/v1/admin/author-requests")
          ? reply(200, { items: [], page: 1, page_size: 10, total: 0 })
          : reply(200, { user: admin });
      }),
    );
    show(path);
    await screen.findByRole("heading", { name: "Dobro došli nazad" });
    fireEvent.change(screen.getByLabelText(/^Imejl/), {
      target: { value: "admin@example.test" },
    });
    fireEvent.change(screen.getByLabelText(/^Lozinka/), {
      target: { value: "password" },
    });
    await userEvent.click(screen.getByRole("button", { name: "Prijavi se" }));
    expect(
      await screen.findByRole("heading", { name: "Zahtevi za ulogu autora" }),
    ).toBeVisible();
    expect(window.location.pathname).toBe("/admin/author-requests");
  },
);

it("preserves the API order of authors with tied scores on the top authors route", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof globalThis.fetch>().mockImplementation(async (path) => {
      if (String(path).endsWith("/authors/top"))
        return reply(200, {
          items: [
            {
              id: "8",
              first_name: "Zoran",
              last_name: "Primer",
              average_rating: 4.5,
              rated_location_count: 2,
            },
            {
              id: "3",
              first_name: "Ana",
              last_name: "Primer",
              average_rating: 4.5,
              rated_location_count: 1,
            },
          ],
        });
      return reply(200, { user: fisher });
    }),
  );
  show("/authors/top");
  const list = await screen.findByRole("list", {
    name: "Najbolje ocenjeni autori",
  });
  const [first, second] = within(list).getAllByRole("listitem");
  expect(first).toHaveTextContent("Zoran Primer");
  expect(second).toHaveTextContent("Ana Primer");
  expect(
    within(first).getByRole("link", { name: /Zoran Primer/ }),
  ).toHaveAttribute("href", "/authors/8");
  expect(
    within(second).getByRole("link", { name: /Ana Primer/ }),
  ).toHaveAttribute("href", "/authors/3");
  expect(first).toHaveTextContent("Ocenjene lokacije2");
  expect(first).toHaveTextContent("Prosečna ocena4,50");
});

it("blocks the admin statistics route for fishers without fetching the data", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async () => reply(200, { user: fisher }));
  vi.stubGlobal("fetch", fetch);
  show("/admin/statistics");
  expect(
    await screen.findByRole("heading", {
      name: "Nemate pristup ovoj stranici",
    }),
  ).toBeVisible();
  expect(
    fetch.mock.calls.some(([path]) =>
      String(path).endsWith("/admin/statistics"),
    ),
  ).toBe(false);
});

it("keeps the real login form mounted when the session boundary changes on failure", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path) =>
        String(path).endsWith("/login")
          ? reply(401, {
              error: {
                message: "Imejl adresa ili lozinka nisu ispravni.",
                code: "invalid_credentials",
              },
            })
          : expired(),
      ),
  );
  show("/login");
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Prijavi se" })).toBeEnabled(),
  );
  fireEvent.change(screen.getByLabelText(/^Imejl/), {
    target: { value: "u@example.test" },
  });
  fireEvent.change(screen.getByLabelText(/^Lozinka/), {
    target: { value: "wrong" },
  });
  await userEvent.click(screen.getByRole("button", { name: "Prijavi se" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Imejl adresa ili lozinka nisu ispravni.",
  );
  expect(screen.getByLabelText(/^Lozinka/)).toHaveValue("wrong");
});

it("allows logout and a different login in the real app tree", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof globalThis.fetch>().mockImplementation(async (path) => {
      if (String(path).endsWith("/logout")) return reply(204);
      return reply(200, {
        user: String(path).endsWith("/login") ? other : fisher,
      });
    }),
  );
  show("/");
  await screen.findByRole("button", { name: "Odjavi se" });
  await userEvent.click(screen.getByRole("button", { name: "Odjavi se" }));
  await screen.findByRole("link", { name: "Prijava" });
  await userEvent.click(screen.getByRole("link", { name: "Prijava" }));
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Prijavi se" })).toBeEnabled(),
  );
  fireEvent.change(screen.getByLabelText(/^Imejl/), {
    target: { value: other.email },
  });
  fireEvent.change(screen.getByLabelText(/^Lozinka/), {
    target: { value: "password" },
  });
  await userEvent.click(screen.getByRole("button", { name: "Prijavi se" }));
  expect(
    await screen.findByRole("heading", { name: "Javna početna" }),
  ).toBeVisible();
});

it.each([fisher, { ...fisher, role: "author" }])(
  "blocks /admin/users for role $role without loading users",
  async (user) => {
    const fetch = vi.fn(async () => reply(200, { user }));
    vi.stubGlobal("fetch", fetch);
    show("/admin/users");
    expect(
      await screen.findByRole("heading", {
        name: "Nemate pristup ovoj stranici",
      }),
    ).toBeVisible();
    expect(fetch.mock.calls).toHaveLength(1);
    expect(screen.queryByRole("link", { name: "Korisnici" })).toBeNull();
  },
);

it("opens the actual admin users route and navigation for an administrator", async () => {
  const admin = { ...fisher, role: "admin" };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path) =>
      String(path).startsWith("/api/v1/admin/users")
        ? reply(200, { items: [], page: 1, page_size: 10, total: 0 })
        : reply(200, { user: admin }),
    ),
  );
  show("/admin/users");
  expect(
    await screen.findByRole("heading", { name: "Upravljanje korisnicima" }),
  ).toBeVisible();
  expect(
    await screen.findByText("Nema korisnika na ovoj strani."),
  ).toBeVisible();
  expect(screen.getByRole("link", { name: "Korisnici" })).toHaveAttribute(
    "href",
    "/admin/users",
  );
});

it("returns to the admin users route after a required login", async () => {
  const admin = { ...fisher, role: "admin" };
  let signedIn = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path) => {
      if (String(path).endsWith("/login")) {
        signedIn = true;
        return reply(200, { user: admin });
      }
      if (!signedIn) return expired();
      return String(path).startsWith("/api/v1/admin/users")
        ? reply(200, { items: [], page: 1, page_size: 10, total: 0 })
        : reply(200, { user: admin });
    }),
  );
  show("/admin/users");
  await screen.findByRole("heading", { name: "Dobro došli nazad" });
  fireEvent.change(screen.getByLabelText(/^Imejl/), {
    target: { value: "admin@example.test" },
  });
  fireEvent.change(screen.getByLabelText(/^Lozinka/), {
    target: { value: "password" },
  });
  await userEvent.click(screen.getByRole("button", { name: "Prijavi se" }));
  expect(
    await screen.findByRole("heading", { name: "Upravljanje korisnicima" }),
  ).toBeVisible();
  expect(window.location.pathname).toBe("/admin/users");
});
