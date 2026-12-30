import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { HomeContent } from "../../src/features/home/HomeContent";
import { LoginPage } from "../../src/features/auth/LoginPage";

vi.mock("../../src/features/auth/authContext", () => ({
  useAuth: () => ({ status: "anonymous", client: { request: vi.fn() } }),
}));
vi.mock("../../src/shared/layout/SiteChrome", () => ({
  SiteHeader: () => null,
  SiteFooter: () => null,
}));
vi.mock("../../src/shared/map/LocationsMap", () => ({ LocationsMap: () => null }));

it("identifies and activates both real inline account links", async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Routes>
          <Route path="/" element={<HomeContent onOpenDetails={vi.fn()} />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<h1>Registracija</h1>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const login = screen.getByRole("link", { name: "prijavi se" });
  expect(login).toHaveClass("inline-account-link");
  expect(login).toHaveAttribute("href", "/login");
  login.focus();
  expect(login).toHaveFocus();
  const user = userEvent.setup();
  await user.keyboard("{Enter}");
  const register = await screen.findByRole("link", { name: "Kreirajte nalog" });
  expect(register).toHaveClass("inline-account-link");
  expect(register).toHaveAttribute("href", "/register");
  await user.click(register);
  expect(screen.getByRole("heading", { name: "Registracija" })).toBeVisible();
});
