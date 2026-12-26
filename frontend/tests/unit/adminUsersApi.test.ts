import { expect, it, vi } from "vitest";
import { ApiClient, ApiError } from "../../src/shared/api/client";
import {
  deleteAdminUser,
  loadAdminUsers,
  type DeletionMode,
  type UserRoleFilter,
} from "../../src/features/admin/usersApi";
import { account, usersPage } from "./adminUsersFixtures";
import { reply } from "./authFixtures";

it("preserves uint64 string IDs and accepts an empty page beyond the last page", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(
        reply(200, usersPage([account({ id: "18446744073709551615" })])),
      )
      .mockResolvedValueOnce(reply(200, usersPage([], { page: 2 }))),
  );
  expect((await loadAdminUsers(new ApiClient(), "all", 1)).items[0].id).toBe(
    "18446744073709551615",
  );
  expect((await loadAdminUsers(new ApiClient(), "all", 2)).items).toEqual([]);
});

it.each([
  usersPage([account()], { page: 2 }),
  usersPage([account()], { page_size: 20 }),
  usersPage([account()], { total: -1 }),
  usersPage([account()], { total: 0 }),
  usersPage([account()], { total: Number.MAX_SAFE_INTEGER + 1 }),
  usersPage([account(), account()]),
  usersPage([account({ id: "01" })]),
  usersPage([account({ id: "18446744073709551616" })]),
  usersPage([account({ created_at: "not a date" })]),
  usersPage([account()], { private: "data" }),
  {
    ...usersPage(),
    items: [{ ...account(), password_hash: "never show this" }],
  },
])("rejects malformed list metadata or unsafe DTOs %#", async (response) => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(200, response)));
  await expect(loadAdminUsers(new ApiClient(), "all", 1)).rejects.toMatchObject(
    { code: "invalid_response" },
  );
});

it("rejects a role-filter response containing a different role", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(200, usersPage())));
  await expect(
    loadAdminUsers(new ApiClient(), "admin", 1),
  ).rejects.toBeInstanceOf(ApiError);
});

it.each(["account_only", "with_resources"] as const)(
  "sends an empty DELETE body for mode %s",
  async (mode) => {
    const fetch = vi.fn().mockResolvedValue(reply(200, { id: "42", mode }));
    vi.stubGlobal("fetch", fetch);
    const signal = new AbortController().signal;
    await expect(
      deleteAdminUser(new ApiClient(), "42", mode, signal),
    ).resolves.toEqual({ id: "42", mode });
    expect(fetch.mock.calls[0][0]).toBe(`/api/v1/admin/users/42?mode=${mode}`);
    expect(fetch.mock.calls[0][1]).toMatchObject({
      method: "DELETE",
      signal,
      credentials: "same-origin",
    });
    expect(fetch.mock.calls[0][1].body).toBeUndefined();
  },
);

it.each([
  null,
  {},
  { id: "43", mode: "account_only" },
  { id: "42", mode: "with_resources" },
  { id: "42", mode: "account_only", extra: true },
])("rejects an uncorrelated deletion response %#", async (response) => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(200, response)));
  await expect(
    deleteAdminUser(
      new ApiClient(),
      "42",
      "account_only",
      new AbortController().signal,
    ),
  ).rejects.toMatchObject({ status: 502, code: "invalid_response" });
});

it.each(["../me", "01", "0", "18446744073709551616"])(
  "rejects invalid IDs before sending %s",
  async (id) => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    await expect(
      deleteAdminUser(
        new ApiClient(),
        id,
        "account_only",
        new AbortController().signal,
      ),
    ).rejects.toMatchObject({ status: 422 });
    expect(fetch).not.toHaveBeenCalled();
  },
);

it("rejects invalid outgoing filter, page and mode without a network call", async () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  const client = new ApiClient();
  await expect(
    loadAdminUsers(client, "invalid" as UserRoleFilter, 1),
  ).rejects.toMatchObject({ status: 422 });
  await expect(loadAdminUsers(client, "all", 0)).rejects.toMatchObject({
    status: 422,
  });
  await expect(
    deleteAdminUser(
      client,
      "42",
      "" as DeletionMode,
      new AbortController().signal,
    ),
  ).rejects.toMatchObject({ status: 422 });
  expect(fetch).not.toHaveBeenCalled();
});
