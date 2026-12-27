import { expect, it, vi } from "vitest";
import { authorIdFromPath, locationIdFromPath } from "../../src/app/pageRoutes";
import {
  fetchStatistics,
  fetchTopAuthors,
  requestReport,
} from "../../src/features/reports/reportsApi";
import { ApiClient } from "../../src/shared/api/client";
import { isResourceId, resourceId } from "../../src/shared/api/resourceId";

const maximum = "18446744073709551615";
const overflow = "18446744073709551616";

it.each(["0", "01", "-1", "+1", " 1", "1.0", "１２", "1e2", overflow])(
  "rejects %s as a database ID in responses and routes",
  (value) => {
    expect(isResourceId(value)).toBe(false);
    expect(resourceId.safeParse(value).success).toBe(false);
    expect(authorIdFromPath(`/authors/${value}`)).toBeUndefined();
    expect(locationIdFromPath(`/locations/${value}`)).toBeUndefined();
  },
);

it("keeps the unsigned maximum exact and rejects numeric wire IDs", () => {
  expect(resourceId.parse(maximum)).toBe(maximum);
  expect(authorIdFromPath(`/authors/${maximum}`)).toBe(maximum);
  expect(locationIdFromPath(`/locations/${maximum}`)).toBe(maximum);
  expect(resourceId.safeParse(1).success).toBe(false);
});

it("checks both report IDs independently of hexadecimal job IDs", async () => {
  const client = new ApiClient();
  const signal = new AbortController().signal;
  const request = vi.spyOn(client, "request");
  const job = { id: "f".repeat(32), status: "queued" };
  const authors = (id: string) => ({
    items: [
      {
        id,
        first_name: "Ana",
        last_name: "Test",
        average_rating: 5,
        rated_location_count: 1,
      },
    ],
  });
  const stats = (id: string) => ({
    authors: 1,
    fishers: 1,
    total_users: 2,
    locations: 1,
    total_catches: 1,
    most_common_species: {
      species_id: id,
      species_name: "Som",
      catch_count: 1,
    },
  });
  request
    .mockResolvedValueOnce(authors(maximum))
    .mockResolvedValueOnce(stats(maximum))
    .mockResolvedValueOnce(authors(overflow))
    .mockResolvedValueOnce(stats(overflow))
    .mockResolvedValueOnce(job);
  expect((await fetchTopAuthors(client, signal))[0].id).toBe(maximum);
  const result = await fetchStatistics(client, signal);
  expect(result.most_common_species?.species_id).toBe(maximum);
  const invalid = { status: 502, code: "invalid_response" };
  await expect(fetchTopAuthors(client, signal)).rejects.toMatchObject(invalid);
  await expect(fetchStatistics(client, signal)).rejects.toMatchObject(invalid);
  await expect(requestReport(client)).resolves.toEqual(job);
});
