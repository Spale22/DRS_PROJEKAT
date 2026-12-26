import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiClient } from "../../src/shared/api/client";
import { deferred, expired, fisher, other, reply } from "./authFixtures";

const path = "/api/v1/users/42/image";
const binary = () =>
  new Response(new Uint8Array([1, 2, 3]), {
    headers: { "Content-Type": "image/png" },
  });
beforeEach(() => {
  document.cookie = "csrf_refresh_token=refresh; Path=/";
});
afterEach(() => {
  document.cookie = "csrf_refresh_token=; Max-Age=0; Path=/";
});

it("reads binary bytes with same-origin credentials", async () => {
  const fetch = vi.fn(async () => binary());
  vi.stubGlobal("fetch", fetch);
  const blob = await new ApiClient().requestBlob(path);
  expect(blob.type).toBe("image/png");
  expect([...new Uint8Array(await blob.arrayBuffer())]).toEqual([1, 2, 3]);
  expect(fetch.mock.calls[0]).toEqual([
    path,
    expect.objectContaining({ credentials: "same-origin", redirect: "error" }),
  ]);
});

it("shares one refresh between simultaneous JSON, profile image and PDF reads", async () => {
  const refresh = deferred<Response>();
  let attempts = 0;
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (url) => {
      if (String(url).endsWith("/refresh")) return refresh.promise;
      if (++attempts <= 3) return expired();
      if (String(url).endsWith("/pdf"))
        return new Response("%PDF-1.7", {
          headers: { "Content-Type": "application/pdf" },
        });
      return url === path ? binary() : reply(200, { value: 1 });
    });
  vi.stubGlobal("fetch", fetch);
  const client = new ApiClient();
  const image = client.requestBlob(path),
    json = client.request("/api/v1/example");
  const pdf = client.downloadPdf("/api/v1/admin/reports/1/pdf");
  await vi.waitFor(() =>
    expect(
      fetch.mock.calls.filter(([url]) => String(url).endsWith("/refresh")),
    ).toHaveLength(1),
  );
  refresh.resolve(reply(200, { user: fisher }));
  expect((await image).size).toBe(3);
  expect(await json).toEqual({ value: 1 });
  expect((await pdf).type).toBe("application/pdf");
});

it("rejects a non-PDF success response through the PDF-specific reader", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => binary()),
  );
  await expect(
    new ApiClient().downloadPdf("/api/v1/admin/reports/1/pdf"),
  ).rejects.toMatchObject({
    status: 502,
    code: "invalid_response",
  });
});

it.each([403, 404, 503])(
  "preserves structured binary HTTP errors without refreshing (%s)",
  async (status) => {
    const fetch = vi.fn(async () =>
      reply(status, {
        error: { code: "failure", message: "Slika nije dostupna." },
      }),
    );
    vi.stubGlobal("fetch", fetch);
    await expect(new ApiClient().requestBlob(path)).rejects.toMatchObject({
      status,
      code: "failure",
      message: "Slika nije dostupna.",
    });
    expect(fetch).toHaveBeenCalledTimes(1);
  },
);

it("rejects a binary response from a previous session", async () => {
  const pending = deferred<Response>();
  vi.stubGlobal(
    "fetch",
    vi
      .fn<typeof globalThis.fetch>()
      .mockImplementation(async (url) =>
        url === path ? pending.promise : reply(204),
      ),
  );
  const client = new ApiClient();
  const old = expect(client.requestBlob(path)).rejects.toMatchObject({
    code: "session_changed",
  });
  await client.logout();
  pending.resolve(binary());
  await old;
});

it("does not replay a previous account image request after refresh switches users", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(async (url) => {
      if (url === "/api/v1/me") return reply(200, { user: fisher });
      if (String(url).endsWith("/refresh")) return reply(200, { user: other });
      return expired();
    });
  vi.stubGlobal("fetch", fetch);
  const client = new ApiClient();
  await client.identity();
  await expect(client.requestBlob(path)).rejects.toMatchObject({
    code: "session_changed",
  });
  expect(fetch.mock.calls.filter(([url]) => url === path)).toHaveLength(1);
});

it("discards a cancelled binary read", async () => {
  const pending = deferred<Response>(),
    controller = new AbortController();
  vi.stubGlobal(
    "fetch",
    vi.fn(() => pending.promise),
  );
  const old = expect(
    new ApiClient().requestBlob(path, { signal: controller.signal }),
  ).rejects.toMatchObject({ code: "aborted" });
  controller.abort();
  pending.resolve(binary());
  await old;
});
