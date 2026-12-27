import { describe, expect, it } from "vitest";
import { registrationSchema } from "../../src/features/auth/registrationSchema";

const valid = {
  first_name: " Nikola ",
  last_name: "Krsmanović",
  email: " Nikola@Example.test ",
  birth_date: "2000-05-20",
  gender: "muski",
  country: "Srbija",
  street: "Primer ulice",
  street_number: "12A",
  password: " Original password ",
  confirm_password: " Original password ",
};

describe("registration validation", () => {
  it("normalizes identity and preserves the password and textual house number", () => {
    const data = registrationSchema.parse(valid);
    expect(data.email).toBe("nikola@example.test");
    expect(data.first_name).toBe("Nikola");
    expect(data.password).toBe(" Original password ");
    expect(data.street_number).toBe("12A");
  });

  it("accepts the earliest stored birth date", () => {
    const boundary = { ...valid, birth_date: "1000-01-01" };
    expect(registrationSchema.parse(boundary).birth_date).toBe("1000-01-01");
  });

  it.each([
    { birth_date: "0999-12-31" },
    { first_name: " " },
    { email: "invalid" },
    { birth_date: "2000-02-30" },
    { birth_date: "2999-01-01" },
    { birth_date: "0000-01-01" },
    { birth_date: "2000-5-20" },
    { street_number: "x".repeat(21) },
    { password: "short", confirm_password: "short" },
    { password: "x".repeat(129), confirm_password: "x".repeat(129) },
    { password: " ".repeat(8), confirm_password: " ".repeat(8) },
    { confirm_password: "different-password" },
    { role: "admin" },
  ])("rejects invalid or privileged input: %j", (change) => {
    expect(registrationSchema.safeParse({ ...valid, ...change }).success).toBe(
      false,
    );
  });
});
