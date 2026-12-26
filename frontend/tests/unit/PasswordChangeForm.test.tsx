import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "@mui/material/styles";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AuthProvider } from "../../src/features/auth/AuthProvider";
import { ProfilePage } from "../../src/features/auth/ProfilePage";
import { LoginPage } from "../../src/features/auth/LoginPage";
import { ProtectedRoute } from "../../src/features/auth/ProtectedRoute";
import { passwordSchema } from "../../src/features/auth/passwordSchema";
import { ApiClient } from "../../src/shared/api/client";
import { theme } from "../../src/shared/theme/theme";
import { deferred, fisher, reply } from "./authFixtures";

const profile = {
  ...fisher,
  birth_date: "2000-05-20",
  gender: "muski",
  country: "Srbija",
  street: "Primer",
  street_number: "12A",
  created_at: "2026-12-18T10:00:00Z",
};
const PATH = "/api/v1/me/password";
function stubFetch(handler: typeof globalThis.fetch) {
  vi.stubGlobal(
    "fetch",
    vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation((path, options) =>
        String(path).endsWith("/image")
          ? Promise.resolve(reply(404))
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
              ? Promise.resolve(
                  reply(200, { items: [], page: 1, page_size: 20, total: 0 }),
                )
              : handler(path, options),
      ),
  );
}
beforeEach(() => {
  document.cookie = "csrf_access_token=access; Path=/";
});
afterEach(() => {
  for (const cookie of document.cookie.split(";"))
    document.cookie = `${cookie.split("=")[0].trim()}=; Max-Age=0; Path=/`;
});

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
              <Route path="/login" element={<LoginPage />} />
            </Routes>
          </ThemeProvider>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
  return cache;
}
async function fill(confirm = " New password ") {
  await screen.findByLabelText(/^Trenutna lozinka/, {}, { timeout: 5000 });
  fireEvent.change(screen.getByLabelText(/^Trenutna lozinka/), {
    target: { value: " Old password " },
  });
  fireEvent.change(screen.getByLabelText(/^Nova lozinka/), {
    target: { value: " New password " },
  });
  fireEvent.change(screen.getByLabelText(/^Potvrda nove/), {
    target: { value: confirm },
  });
}

it("clears auth and private cache, shows a re-login confirmation and does not persist passwords", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (path) =>
      path === PATH ? reply(204) : reply(200, { user: profile }),
    );
  stubFetch(fetch);
  const storage = vi.spyOn(Storage.prototype, "setItem");
  const cache = show();
  await fill();
  cache.setQueryData(["private-data"], { secret: "must be cleared" });
  await userEvent.click(
    screen.getByRole("button", { name: "Promeni lozinku" }),
  );
  expect(
    await screen.findByText(
      "Lozinka je promenjena. Prijavite se ponovo novom lozinkom.",
    ),
  ).toBeVisible();
  expect(
    screen.getByRole("heading", { name: "Dobro došli nazad" }),
  ).toBeVisible();
  expect(cache.getQueryData(["private-data"])).toBeUndefined();
  expect(screen.queryByRole("form", { name: "Promena lozinke" })).toBeNull();
  expect(
    JSON.parse(
      fetch.mock.calls.find(([path]) => path === PATH)?.[1]?.body as string,
    ),
  ).toEqual({
    current_password: " Old password ",
    new_password: " New password ",
  });
  expect(storage).not.toHaveBeenCalled();
  storage.mockRestore();
});

it("rejects a confirmation mismatch before calling the password API", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async () => reply(200, { user: profile }));
  stubFetch(fetch);
  show();
  await fill("Different password");
  await userEvent.click(
    screen.getByRole("button", { name: "Promeni lozinku" }),
  );
  expect(await screen.findByText("Lozinke se ne podudaraju.")).toBeVisible();
  expect(fetch.mock.calls.some(([path]) => path === PATH)).toBe(false);
});

it("shows an incorrect current password on the same page without refreshing or clearing private cache", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (path) =>
      path === PATH
        ? reply(422, {
            error: {
              code: "validation_error",
              message: "Trenutna lozinka nije ispravna.",
              fields: { current_password: "Trenutna lozinka nije ispravna." },
            },
          })
        : reply(200, { user: profile }),
    );
  stubFetch(fetch);
  const cache = show();
  await fill();
  cache.setQueryData(["private-data"], "retained");
  await userEvent.click(
    screen.getByRole("button", { name: "Promeni lozinku" }),
  );
  expect(
    (await screen.findAllByText("Trenutna lozinka nije ispravna.")).length,
  ).toBeGreaterThan(0);
  expect(
    screen.getByRole("heading", { name: "Nikola Primer", level: 1 }),
  ).toBeVisible();
  expect(screen.getByLabelText(/^Trenutna lozinka/)).toHaveValue("");
  expect(cache.getQueryData(["private-data"])).toBe("retained");
  expect(fetch.mock.calls.filter(([path]) => path === PATH)).toHaveLength(1);
  expect(
    fetch.mock.calls.some(([path]) => String(path).endsWith("/refresh")),
  ).toBe(false);
});

it.each([503, 0, 200])(
  "reports an unconfirmed change without replaying it (%s)",
  async (status) => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path) => {
        if (path !== PATH) return reply(200, { user: profile });
        if (!status) throw new Error("lost response");
        return reply(status, {
          error: { code: "unavailable", message: "Promena nije potvrđena." },
        });
      });
    stubFetch(fetch);
    show();
    await fill();
    await userEvent.click(
      screen.getByRole("button", { name: "Promeni lozinku" }),
    );
    await waitFor(() => expect(screen.getByRole("alert")).toBeVisible());
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Promena lozinke nije potvrđena. Proverite prijavu novom lozinkom pre ponovnog pokušaja.",
    );
    expect(
      screen.getByRole("heading", { name: "Nikola Primer", level: 1 }),
    ).toBeVisible();
    expect(
      screen.queryByText(
        "Lozinka je promenjena. Prijavite se ponovo novom lozinkom.",
      ),
    ).toBeNull();
    expect(fetch.mock.calls.filter(([path]) => path === PATH)).toHaveLength(1);
    expect(
      screen.getByRole("button", { name: "Promeni lozinku" }),
    ).toBeEnabled();
  },
);

it("blocks duplicate submissions, logout and profile editing during the pending change", async () => {
  const pending = deferred<Response>();
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (path) =>
      path === PATH ? pending.promise : reply(200, { user: profile }),
    );
  stubFetch(fetch);
  show();
  await fill();
  await userEvent.click(screen.getByRole("button", { name: "Izmeni" }));
  await userEvent.click(
    screen.getByRole("button", { name: "Promeni lozinku" }),
  );
  expect(screen.getByRole("button", { name: "Promena…" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Odjavi se" })).toBeDisabled();
  expect(screen.getByRole("textbox", { name: /^Ulica/ })).toBeDisabled();
  await act(async () => pending.resolve(reply(204)));
  expect(fetch.mock.calls.filter(([path]) => path === PATH)).toHaveLength(1);
});

it.each([
  {
    current_password: "",
    new_password: "abcdefgh",
    confirm_password: "abcdefgh",
  },
  { current_password: "old", new_password: "short", confirm_password: "short" },
  {
    current_password: "old",
    new_password: " ".repeat(8),
    confirm_password: " ".repeat(8),
  },
  {
    current_password: "old",
    new_password: "a".repeat(129),
    confirm_password: "a".repeat(129),
  },
])("validates required password bounds on the client", (values) => {
  expect(passwordSchema.safeParse(values).success).toBe(false);
});
