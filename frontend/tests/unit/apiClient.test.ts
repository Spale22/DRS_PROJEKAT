import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiError } from "../../src/shared/api/client";
import { deferred, expired, fisher, other, reply } from "./authFixtures";

beforeEach(() => {
  document.cookie = "csrf_access_token=old-access; Path=/";
  document.cookie = "csrf_refresh_token=refresh-csrf; Path=/";
});
afterEach(() => {
  for (const cookie of document.cookie.split(";"))
    document.cookie = `${cookie.split("=")[0].trim()}=; Max-Age=0; Path=/`;
});

describe("shared cookie API client", () => {
  it("sends credentials and fresh access CSRF without changing JSON or multipart headers", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async () => reply(200, { ok: true }));
    vi.stubGlobal("fetch", fetch);
    const client = new ApiClient();
    await client.request("/api/v1/item", {
      method: "PATCH",
      body: "{}",
      headers: { "Content-Type": "application/json", "X-CSRF-TOKEN": "stale" },
    });
    const options = fetch.mock.calls[0][1]!;
    expect(options.credentials).toBe("same-origin");
    expect(options.redirect).toBe("error");
    expect(new Headers(options.headers).get("X-CSRF-TOKEN")).toBe("old-access");
    expect(new Headers(options.headers).get("Content-Type")).toBe(
      "application/json",
    );
    await client.request("/api/v1/image", {
      method: "POST",
      body: new FormData(),
    });
    expect(
      new Headers(fetch.mock.calls[1][1]?.headers).has("Content-Type"),
    ).toBe(false);
    await client.request("/api/v1/me");
    expect(
      new Headers(fetch.mock.calls[2][1]?.headers).has("X-CSRF-TOKEN"),
    ).toBe(false);
  });

  it("shares one refresh across simultaneous requests and uses renewed CSRF when retrying", async () => {
    const flight = deferred<Response>();
    const counts = new Map<string, number>();
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (url) => {
        const path = String(url);
        if (path.endsWith("/refresh")) return flight.promise;
        const count = (counts.get(path) ?? 0) + 1;
        counts.set(path, count);
        return count === 1 ? expired() : reply(200, { ok: true });
      });
    vi.stubGlobal("fetch", fetch);
    const client = new ApiClient();
    const first = client.request("/api/v1/one", { method: "POST", body: "{}" });
    const second = client.request("/api/v1/two");
    await vi.waitFor(() =>
      expect(
        fetch.mock.calls.filter(([path]) => String(path).endsWith("/refresh")),
      ).toHaveLength(1),
    );
    document.cookie = "csrf_access_token=new-access; Path=/";
    flight.resolve(reply(200, { user: fisher }));
    await expect(Promise.all([first, second])).resolves.toEqual([
      { ok: true },
      { ok: true },
    ]);
    const retries = fetch.mock.calls.filter(([path]) => path === "/api/v1/one");
    expect(retries).toHaveLength(2);
    expect(new Headers(retries[1][1]?.headers).get("X-CSRF-TOKEN")).toBe(
      "new-access",
    );
    const refresh = fetch.mock.calls.find(([path]) =>
      String(path).endsWith("/refresh"),
    )!;
    expect(new Headers(refresh[1]?.headers).get("X-CSRF-TOKEN")).toBe(
      "refresh-csrf",
    );
  });

  it("reuses a completed refresh for a late 401 from an older request", async () => {
    const late = deferred<Response>();
    let first = true;
    let second = true;
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path) => {
        if (String(path).endsWith("/refresh"))
          return reply(200, { user: fisher });
        if (path === "/api/v1/one" && first) {
          first = false;
          return expired();
        }
        if (path === "/api/v1/two" && second) {
          second = false;
          return late.promise;
        }
        return reply(200, {});
      });
    vi.stubGlobal("fetch", fetch);
    const client = new ApiClient();
    const one = client.request("/api/v1/one");
    const two = client.request("/api/v1/two");
    await one;
    late.resolve(expired());
    await two;
    expect(
      fetch.mock.calls.filter(([path]) => String(path).endsWith("/refresh")),
    ).toHaveLength(1);
  });

  it("retries at most once then expires local identity on another 401", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path) =>
        String(path).endsWith("/refresh")
          ? reply(200, { user: fisher })
          : expired(),
      );
    vi.stubGlobal("fetch", fetch);
    const client = new ApiClient();
    const listener = vi.fn();
    client.subscribe(listener);
    await expect(client.request("/api/v1/me")).rejects.toMatchObject({
      status: 401,
    });
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(listener).toHaveBeenLastCalledWith({ type: "expired" });
  });

  it.each([403, 429, 503])(
    "does not refresh or replay HTTP %s",
    async (status) => {
      const fetch = vi
        .fn<typeof globalThis.fetch>()
        .mockImplementation(async () =>
          reply(status, { error: { message: "error" } }),
        );
      vi.stubGlobal("fetch", fetch);
      await expect(
        new ApiClient().request("/api/v1/item", { method: "POST", body: "{}" }),
      ).rejects.toMatchObject({ status });
      expect(fetch).toHaveBeenCalledTimes(1);
    },
  );

  it("never retries a write after network failure or an unknown 401 result", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockRejectedValueOnce(new TypeError("connection failed"))
      .mockResolvedValueOnce(
        reply(401, { error: { code: "unknown", message: "Uncertain" } }),
      );
    vi.stubGlobal("fetch", fetch);
    const client = new ApiClient();
    await expect(
      client.request("/api/v1/write", { method: "POST", body: "{}" }),
    ).rejects.toMatchObject({ status: 0 });
    await expect(
      client.request("/api/v1/write", { method: "POST", body: "{}" }),
    ).rejects.toMatchObject({ status: 401 });
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("reports standard field errors and Retry-After", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          reply(
            429,
            {
              error: {
                code: "too_many_requests",
                message: "Blokirano",
                fields: { email: ["Problem"] },
              },
            },
            { "Retry-After": "123" },
          ),
        ),
    );
    await expect(
      new ApiClient().login("u@example.test", "pass"),
    ).rejects.toMatchObject({
      status: 429,
      code: "too_many_requests",
      message: "Blokirano",
      fields: { email: "Problem" },
      retryAfterSeconds: 123,
    });
  });

  it.each([401, 503])(
    "handles refresh failure %s without loops or false logout on dependency errors",
    async (status) => {
      const fetch = vi
        .fn<typeof globalThis.fetch>()
        .mockImplementation(async (path) =>
          String(path).endsWith("/refresh") ? reply(status, {}) : expired(),
        );
      vi.stubGlobal("fetch", fetch);
      const client = new ApiClient();
      const listener = vi.fn();
      client.subscribe(listener);
      await expect(client.request("/api/v1/me")).rejects.toMatchObject({
        status,
      });
      expect(fetch).toHaveBeenCalledTimes(2);
      expect(listener.mock.calls).toEqual(
        status === 401 ? [[{ type: "expired" }]] : [],
      );
    },
  );

  it("logs out directly with refresh CSRF and no preceding access refresh", async () => {
    const fetch = vi.fn().mockResolvedValue(reply(204));
    vi.stubGlobal("fetch", fetch);
    await new ApiClient().logout();
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][0]).toBe("/api/v1/auth/logout");
    expect(
      new Headers(fetch.mock.calls[0][1].headers).get("X-CSRF-TOKEN"),
    ).toBe("refresh-csrf");
  });

  it("does not publish successful logout when revocation fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(503, {})));
    const client = new ApiClient();
    const listener = vi.fn();
    client.subscribe(listener);
    await expect(client.logout()).rejects.toMatchObject({ status: 503 });
    expect(listener).not.toHaveBeenCalled();
  });

  it("serializes logout after a pending refresh, preventing cookie/session revival", async () => {
    const flight = deferred<Response>();
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path) =>
        String(path).endsWith("/refresh") ? flight.promise : reply(204),
      );
    vi.stubGlobal("fetch", fetch);
    const client = new ApiClient();
    const refresh = client.refresh().catch((error: unknown) => error);
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
    const logout = client.logout();
    expect(fetch).toHaveBeenCalledTimes(1);
    flight.resolve(reply(200, { user: fisher }));
    expect(await refresh).toMatchObject({ code: "session_changed" });
    await logout;
    expect(fetch.mock.calls.map(([path]) => path)).toEqual([
      "/api/v1/auth/refresh",
      "/api/v1/auth/logout",
    ]);
  });

  it("never retries or returns an old-account response after a new login", async () => {
    const old = deferred<Response>();
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path) =>
        String(path).endsWith("/login")
          ? reply(200, { user: other })
          : old.promise,
      );
    vi.stubGlobal("fetch", fetch);
    const client = new ApiClient();
    const request = client
      .request("/api/v1/me")
      .catch((error: unknown) => error);
    await client.login("other@example.test", "password");
    old.resolve(reply(200, { user: fisher }));
    expect(await request).toMatchObject({ code: "session_changed" });
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("does not replay an earlier account write when cookies now refresh another user", async () => {
    let initial = true;
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (path) => {
        if (path === "/api/v1/me" && initial) {
          initial = false;
          return reply(200, { user: fisher });
        }
        if (String(path).endsWith("/refresh"))
          return reply(200, { user: other });
        return expired();
      });
    vi.stubGlobal("fetch", fetch);
    const client = new ApiClient();
    await client.identity();
    const event = vi.fn();
    client.subscribe(event);
    await expect(
      client.request("/api/v1/write", { method: "POST", body: "{}" }),
    ).rejects.toMatchObject({ code: "session_changed" });
    expect(
      fetch.mock.calls.filter(([path]) => path === "/api/v1/write"),
    ).toHaveLength(1);
    expect(event).toHaveBeenLastCalledWith({ type: "user", user: other });
  });

  it("one aborted caller does not cancel another caller shared refresh", async () => {
    const flight = deferred<Response>();
    const controller = new AbortController();
    let responses = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof globalThis.fetch>().mockImplementation(async (path) => {
        if (String(path).endsWith("/refresh")) return flight.promise;
        return ++responses <= 2 ? expired() : reply(200, {});
      }),
    );
    const client = new ApiClient();
    const first = client
      .request("/api/v1/one", { signal: controller.signal })
      .catch((error: unknown) => error);
    const second = client.request("/api/v1/two");
    await vi.waitFor(() => expect(responses).toBe(2));
    controller.abort();
    flight.resolve(reply(200, { user: fisher }));
    expect(await first).toMatchObject({ code: "aborted" });
    await expect(second).resolves.toEqual({});
  });

  it.each([
    "https://other.test/api/v1/me",
    "//other.test/api/v1/me",
    "/api/v1/../../outside",
  ])("rejects API path %s before sending credentials", async (path) => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    await expect(new ApiClient().request(path)).rejects.toMatchObject({
      code: "invalid_path",
    });
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each([
    null,
    { user: { ...fisher, role: "owner" } },
    { user: { ...fisher, id: "0" } },
  ])("rejects malformed identity confirmations", async (body) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(200, body)));
    await expect(
      new ApiClient().login("u@example.test", "pass"),
    ).rejects.toBeInstanceOf(ApiError);
  });
});
