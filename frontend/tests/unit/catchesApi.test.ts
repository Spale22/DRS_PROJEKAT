import { describe, expect, it, vi } from "vitest";
import { fetchFishSpecies } from "../../src/shared/api/catalogs";
import { imageError } from "../../src/shared/imagePolicy";
import { ApiClient } from "../../src/shared/api/client";
import {
  createCatch,
  deleteCatch,
  fetchLocationCatches,
  fetchMine,
  fetchRecord,
  updateCatch,
} from "../../src/features/catches/catchesApi";
import {
  catchFormSchema,
  catchPayload,
} from "../../src/features/catches/catchValidation";

const bigId = "18446744073709551615";
const payload = {
  species_id: bigId,
  weight_kg: 2.125,
  length_cm: 35.5,
  caught_on: "2026-12-20",
};
const item = {
  ...payload,
  id: "90",
  location_id: "10",
  location_name: "Dunav",
  species_name: "Šaran",
  user_id: "42",
  fisher_first_name: "Nikola",
  fisher_last_name: "Primer",
  image_url: null,
  can_edit: true,
  can_delete: true,
};
const page = { items: [item], page: 1, page_size: 20, total: 1 };

describe("catch form validation", () => {
  it("preserves exact unsigned identifiers and accepts decimal commas", () => {
    const input = {
      species_id: bigId,
      weight_kg: "2,125",
      length_cm: "35,50",
      caught_on: payload.caught_on,
    };
    expect(catchPayload(catchFormSchema.parse(input))).toEqual(payload);
  });
  it.each([
    { species_id: "18446744073709551616" },
    { species_id: "not-id" },
    { species_id: "0" },
    { weight_kg: "0" },
    { weight_kg: "-1" },
    { weight_kg: "0.0001" },
    { weight_kg: "100000" },
    { length_cm: "1e2" },
    { length_cm: "3,141" },
    { caught_on: "2026-02-30" },
    { caught_on: "0999-12-31" },
  ])("rejects invalid fields %o", (changes) => {
    expect(
      catchFormSchema.safeParse({
        species_id: bigId,
        weight_kg: "2",
        length_cm: "35",
        caught_on: payload.caught_on,
        ...changes,
      }).success,
    ).toBe(false);
  });
  it("accepts the exact upload limit and rejects one byte more", () => {
    const bytes = new Uint8Array(5 * 1024 * 1024);
    const options = { type: "image/webp" };
    expect(imageError(new Blob([bytes], options))).toBe("");
    expect(imageError(new Blob([bytes, "x"], options))).not.toBe("");
  });
  it("rejects empty and unsupported images", () => {
    expect(
      imageError(new File([], "empty.png", { type: "image/png" })),
    ).not.toBe("");
    expect(
      imageError(new File(["x"], "picture.svg", { type: "image/svg+xml" })),
    ).not.toBe("");
    expect(
      imageError(new File(["x"], "picture.png", { type: "image/png" })),
    ).toBe("");
  });
});

describe("catch API contracts", () => {
  it("reads paginated diary, location catches, record and exact species IDs", async () => {
    const client = new ApiClient();
    const request = vi
      .spyOn(client, "request")
      .mockResolvedValueOnce(page)
      .mockResolvedValueOnce(page)
      .mockResolvedValueOnce({ record: null })
      .mockResolvedValueOnce({ items: [{ id: bigId, name: "Šaran" }] });
    expect(await fetchMine(client, "42", 1)).toEqual(page);
    expect(await fetchLocationCatches(client, "10", 1)).toEqual(page);
    expect(await fetchRecord(client, "10")).toBeNull();
    expect(await fetchFishSpecies(client)).toEqual([
      { id: bigId, name: "Šaran" },
    ]);
    expect(request.mock.calls.map(([path]) => path)).toEqual([
      "/api/v1/me/catches?page=1&page_size=20",
      "/api/v1/locations/10/catches?page=1&page_size=20",
      "/api/v1/locations/10/catches/record",
      "/api/v1/fish-species",
    ]);
  });
  it("rejects foreign diary records and unexpected image URLs", async () => {
    const client = new ApiClient();
    vi.spyOn(client, "request")
      .mockResolvedValueOnce({ ...page, items: [{ ...item, user_id: "43" }] })
      .mockResolvedValueOnce({
        record: { ...item, image_url: "https://example.test/image" },
      });
    await expect(fetchMine(client, "42", 1)).rejects.toMatchObject({
      code: "invalid_response",
    });
    await expect(fetchRecord(client, "10")).rejects.toMatchObject({
      code: "invalid_response",
    });
  });
  it("uses JSON for a catch without an image and multipart for a catch with an image", async () => {
    const client = new ApiClient();
    const request = vi
      .spyOn(client, "request")
      .mockResolvedValue({ catch: item });
    await createCatch(client, "10", payload, null);
    expect(request).toHaveBeenCalledWith(
      "/api/v1/locations/10/catches",
      expect.objectContaining({
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),
    );
    const file = new File(["x"], "catch.png", { type: "image/png" });
    request.mockResolvedValue({
      catch: { ...item, image_url: "/api/v1/catches/90/image" },
    });
    await createCatch(client, "10", payload, file);
    const options = request.mock.calls[1][1];
    const form = options?.body as FormData;
    expect(form).toBeInstanceOf(FormData);
    expect(JSON.parse(String(form.get("data")))).toEqual(payload);
    expect(form.get("image")).toEqual(file);
    expect(options?.headers).toBeUndefined();
  });
  it("patches only changed fields and removes an image explicitly", async () => {
    const client = new ApiClient();
    const request = vi
      .spyOn(client, "request")
      .mockResolvedValue({ catch: item });
    await updateCatch(client, item, { length_cm: 40 }, null);
    await updateCatch(client, item, { remove_image: true }, null);
    request.mockResolvedValue(null);
    await deleteCatch(client, item.id);
    expect(
      request.mock.calls.map(([path, options]) => [
        path,
        options?.method,
        options?.body,
      ]),
    ).toEqual([
      ["/api/v1/catches/90", "PATCH", '{"length_cm":40}'],
      ["/api/v1/catches/90", "PATCH", '{"remove_image":true}'],
      ["/api/v1/catches/90", "DELETE", undefined],
    ]);
  });
});
