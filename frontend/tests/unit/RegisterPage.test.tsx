import { ThemeProvider } from "@mui/material/styles";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { RegisterPage } from "../../src/features/auth/RegisterPage";
import { theme } from "../../src/shared/theme/theme";

// Registration is anonymous; session loading/navigation is covered separately.
vi.mock("../../src/features/auth/AuthNavigation", () => ({
  AuthNavigation: () => null,
}));

function showForm() {
  return render(
    <MemoryRouter>
      <ThemeProvider theme={theme}>
        <RegisterPage />
      </ThemeProvider>
    </MemoryRouter>,
  );
}

async function fillForm(confirm = "test-password") {
  const user = userEvent.setup({ delay: null });
  await user.type(screen.getByRole("textbox", { name: /^Ime\b/ }), "Nikola");
  await user.type(
    screen.getByRole("textbox", { name: /^Prezime/ }),
    "Krsmanović",
  );
  await user.type(
    screen.getByRole("textbox", { name: /^Imejl/ }),
    "Nikola@Example.test",
  );
  fireEvent.change(screen.getByLabelText(/^Datum rođenja/), {
    target: { value: "2000-05-20" },
  });
  await user.click(screen.getByRole("combobox", { name: /^Pol/ }));
  await user.click(screen.getByRole("option", { name: "Muški" }));
  await user.type(screen.getByRole("textbox", { name: /^Država/ }), "Srbija");
  await user.type(
    screen.getByRole("textbox", { name: /^Ulica/ }),
    "Primer ulice",
  );
  await user.type(screen.getByRole("textbox", { name: /^Kućni broj/ }), "12A");
  await user.type(screen.getByLabelText(/^Lozinka/), "test-password");
  await user.type(screen.getByLabelText(/^Potvrda lozinke/), confirm);
  return user;
}

function reply(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("registration page", () => {
  it("validates required fields without calling the API", async () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    showForm();
    await userEvent.click(
      screen.getByRole("button", { name: "Kreiraj nalog" }),
    );
    expect(
      await screen.findAllByText("Ovo polje je obavezno."),
    ).not.toHaveLength(0);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("rejects mismatched passwords before submitting", async () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    showForm();
    const user = await fillForm("different-password");
    await user.click(screen.getByRole("button", { name: "Kreiraj nalog" }));
    expect(await screen.findByText("Lozinke se ne podudaraju.")).toBeVisible();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("submits only registration fields and shows a genuine confirmation", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValue(
        reply(201, { id: "42", email: "nikola@example.test", role: "fisher" }),
      );
    vi.stubGlobal("fetch", fetch);
    showForm();
    const user = await fillForm();
    await user.click(screen.getByRole("button", { name: "Kreiraj nalog" }));
    expect(
      await screen.findByRole("heading", { name: "Nalog je kreiran" }),
    ).toBeVisible();
    const [path, options] = fetch.mock.calls[0];
    expect(path).toBe("/api/v1/auth/register");
    expect(options.credentials).toBe("same-origin");
    expect(JSON.parse(options.body)).toEqual({
      first_name: "Nikola",
      last_name: "Krsmanović",
      email: "nikola@example.test",
      birth_date: "2000-05-20",
      gender: "muski",
      country: "Srbija",
      street: "Primer ulice",
      street_number: "12A",
      password: "test-password",
    });
    expect(screen.queryByLabelText(/^Lozinka/)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Odjavi se" }),
    ).not.toBeInTheDocument();
  });

  it("shows the duplicate email error and preserves other entered data", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          reply(409, {
            error: { message: "Nalog sa ovom imejl adresom već postoji." },
          }),
        ),
    );
    showForm();
    const user = await fillForm();
    await user.click(screen.getByRole("button", { name: "Kreiraj nalog" }));
    expect(
      await screen.findAllByText("Nalog sa ovom imejl adresom već postoji."),
    ).not.toHaveLength(0);
    expect(screen.getByRole("textbox", { name: /^Ime\b/ })).toHaveValue(
      "Nikola",
    );
    expect(screen.getByRole("textbox", { name: /^Imejl/ })).toHaveAttribute(
      "aria-invalid",
      "true",
    );
  });

  it("maps server field errors onto the corresponding input", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          reply(422, {
            error: {
              message: "Invalid request data.",
              fields: { birth_date: ["Datum nije dozvoljen."] },
            },
          }),
        ),
    );
    showForm();
    const user = await fillForm();
    await user.click(screen.getByRole("button", { name: "Kreiraj nalog" }));
    expect(await screen.findByText("Datum nije dozvoljen.")).toBeVisible();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Proverite unete podatke.",
    );
  });

  it("reports a network failure and enables a manual retry", async () => {
    const fetch = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    vi.stubGlobal("fetch", fetch);
    showForm();
    const user = await fillForm();
    await user.click(screen.getByRole("button", { name: "Kreiraj nalog" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Veza sa serverom nije uspostavljena.",
    );
    expect(screen.getByRole("button", { name: "Kreiraj nalog" })).toBeEnabled();
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("prevents duplicate submission while the request is pending", async () => {
    let finish!: (response: Response) => void;
    const fetch = vi.fn().mockReturnValue(
      new Promise<Response>((resolve) => {
        finish = resolve;
      }),
    );
    vi.stubGlobal("fetch", fetch);
    showForm();
    const user = await fillForm();
    await user.dblClick(screen.getByRole("button", { name: "Kreiraj nalog" }));
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Kreiranje naloga…" }),
      ).toBeDisabled(),
    );
    expect(fetch).toHaveBeenCalledTimes(1);
    finish(
      reply(201, { id: "42", email: "nikola@example.test", role: "fisher" }),
    );
    expect(
      await screen.findByRole("heading", { name: "Nalog je kreiran" }),
    ).toBeVisible();
  });
});
