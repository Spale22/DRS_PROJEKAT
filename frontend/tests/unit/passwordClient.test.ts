import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiClient } from "../../src/shared/api/client";
import { deferred, expired, fisher, other, reply } from "./authFixtures";

beforeEach(() => {
  document.cookie = "csrf_access_token=access; Path=/";
  document.cookie = "csrf_refresh_token=refresh; Path=/";
});
afterEach(() => {
  for (const cookie of document.cookie.split(";"))
    document.cookie = `${cookie.split("=")[0].trim()}=; Max-Age=0; Path=/`;
});
const PATH = "/api/v1/me/password";

it("sends only the two exact passwords with current CSRF and expires state only on 204", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async () => reply(204));
  vi.stubGlobal("fetch", fetch);
  const client = new ApiClient(),
    event = vi.fn();
  client.subscribe(event);
  await client.changePassword(" Old password ", " New password ");
  const [path, options] = fetch.mock.calls[0];
  expect(path).toBe(PATH);
  expect(JSON.parse(options?.body as string)).toEqual({
    current_password: " Old password ",
    new_password: " New password ",
  });
  expect(new Headers(options?.headers).get("X-CSRF-TOKEN")).toBe("access");
  expect(options?.credentials).toBe("same-origin");
  expect(event).toHaveBeenCalledExactlyOnceWith({ type: "password_changed" });
});

it("refreshes outside its mutation queue and retries once after a pre-execution expiry", async () => {
  let changes = 0;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (path) => {
      if (String(path).endsWith("/refresh")) {
        document.cookie = "csrf_access_token=renewed; Path=/";
        return reply(200, { user: fisher });
      }
      return ++changes === 1 ? expired() : reply(204);
    });
  vi.stubGlobal("fetch", fetch);
  await new ApiClient().changePassword("Old password", "New password");
  expect(fetch.mock.calls.map(([path]) => path)).toEqual([
    PATH,
    "/api/v1/auth/refresh",
    PATH,
  ]);
  expect(new Headers(fetch.mock.calls[2][1]?.headers).get("X-CSRF-TOKEN")).toBe(
    "renewed",
  );
});

it("does not loop after a second authentication failure", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (path) =>
      String(path).endsWith("/refresh")
        ? reply(200, { user: fisher })
        : expired(),
    );
  vi.stubGlobal("fetch", fetch);
  const client = new ApiClient(),
    event = vi.fn();
  client.subscribe(event);
  await expect(
    client.changePassword("Old password", "New password"),
  ).rejects.toMatchObject({ status: 401 });
  expect(fetch).toHaveBeenCalledTimes(3);
  expect(event).toHaveBeenLastCalledWith({ type: "expired" });
});

it.each([422, 403, 503, 0, 200])(
  "does not repeat an incorrect or uncertain write (%s)",
  async (status) => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async () => {
        if (!status) throw new Error("Network failure");
        return reply(status, {
          error: { code: "failure", message: "Promena nije potvrđena." },
        });
      });
    vi.stubGlobal("fetch", fetch);
    const client = new ApiClient(),
      event = vi.fn();
    client.subscribe(event);
    await expect(
      client.changePassword("Old password", "New password"),
    ).rejects.toBeDefined();
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(event).not.toHaveBeenCalled();
  },
);

it("blocks other cookie mutations during password change", async () => {
  const pending = deferred<Response>();
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(() => pending.promise);
  vi.stubGlobal("fetch", fetch);
  const client = new ApiClient();
  const change = client.changePassword("Old password", "New password");
  await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
  await expect(client.logout()).rejects.toMatchObject({
    code: "session_changed",
  });
  await expect(client.login(other.email, "password")).rejects.toMatchObject({
    code: "session_changed",
  });
  await expect(
    client.changePassword("Old password", "Other password"),
  ).rejects.toMatchObject({ code: "session_changed" });
  pending.resolve(reply(204));
  await change;
});

it("discards responses from the old session after confirmed password change", async () => {
  const pending = deferred<Response>();
  vi.stubGlobal(
    "fetch",
    vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path) =>
        path === PATH ? reply(204) : pending.promise,
      ),
  );
  const client = new ApiClient();
  const old = client.request("/api/v1/private");
  const assertion = expect(old).rejects.toMatchObject({
    code: "session_changed",
  });
  await client.changePassword("Old password", "New password");
  pending.resolve(reply(200, { secret: "old data" }));
  await assertion;
});

it("never retries the earlier account password change as another account after refresh", async () => {
  const client = new ApiClient();
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (path) => {
      if (path === "/api/v1/me") return reply(200, { user: fisher });
      if (String(path).endsWith("/refresh")) return reply(200, { user: other });
      return expired();
    });
  vi.stubGlobal("fetch", fetch);
  await client.identity();
  await expect(
    client.changePassword("Old password", "New password"),
  ).rejects.toMatchObject({ code: "session_changed" });
  expect(fetch.mock.calls.filter(([path]) => path === PATH)).toHaveLength(1);
});
