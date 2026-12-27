import { beforeEach, describe, expect, it, vi } from "vitest";
import { fetchFishSpecies } from "../../src/shared/api/catalogs";
import { ApiClient } from "../../src/shared/api/client";
import {
  createLocation,
  createComment,
  fetchComments,
  fetchLocations,
  toFishingLocation,
  updateLocation,
} from "../../src/features/locations/locationsApi";

const client = new ApiClient();
const request = vi.spyOn(client, "request");

const location = {
  id: "18",
  author_id: "42",
  author_name: "Autor",
  name: "Jezero",
  latitude: 44.8,
  longitude: 20.4,
  water_type: "Jezero",
  target_species: [{ id: "9007199254740993", name: "Šaran" }],
  recommended_season: "leto",
  recommended_time_of_day: "jutro",
  duration_minutes: 90,
  difficulty: "beginner",
  recommended_fisher_count: 2,
  equipment_bait: "Oprema",
  technique_steps: "Tehnika",
  tags: [{ id: "9007199254740995", code: "free", name: "Besplatno" }],
  average_rating: 4.5,
  rating_count: 2,
  favorite_count: 3,
  comment_count: 1,
  my_rating: 5,
  is_favorite: true,
  has_image: true,
  image_url: "/api/v1/locations/18/image",
  can_edit: true,
  can_delete: true,
  can_rate: false,
};

describe("locations API client", () => {
  beforeEach(() => vi.clearAllMocks());

  it("parses catalog IDs and maps API location fields for the existing UI", async () => {
    request.mockResolvedValueOnce({
      items: [{ id: "9007199254740993", name: "Som" }],
    });
    await expect(fetchFishSpecies(client)).resolves.toEqual([
      { id: "9007199254740993", name: "Som" },
    ]);

    request.mockResolvedValueOnce({
      items: [location],
      page: 2,
      page_size: 20,
      total: 25,
    });
    const result = await fetchLocations(client, "Jezero", "Reka", 2);
    expect(result.items[0].target_species[0].id).toBe("9007199254740993");
    expect(result.items[0].tags[0].id).toBe("9007199254740995");
    expect(toFishingLocation(result.items[0])).toMatchObject({
      id: "18",
      targetSpecies: ["Šaran"],
      tags: ["free"],
      rating: 4.5,
      isFavorite: true,
      myRating: 5,
    });
    expect(request.mock.calls[1][0]).toBe(
      "/api/v1/locations?page=2&page_size=20&search=Jezero&water_type=Reka",
    );
  });

  it.each(["01", "18446744073709551616", 9007199254740992])(
    "rejects unsafe catalog IDs before selection (%s)",
    async (id) => {
      request.mockResolvedValueOnce({ items: [{ id, name: "Som" }] });
      await expect(fetchFishSpecies(client)).rejects.toMatchObject({
        code: "invalid_response",
      });
    },
  );

  it("posts the expected JSON data and required image as multipart form data", async () => {
    request.mockResolvedValueOnce({ location });
    const image = new File(["image"], "spot.png", { type: "image/png" });
    await createLocation(client, {
      name: "Jezero",
      latitude: "44,812",
      longitude: "-20.456789",
      waterType: "Jezero",
      targetSpeciesIds: ["9007199254740993"],
      recommendedSeason: "leto",
      recommendedTimeOfDay: "jutro",
      durationMinutes: "90",
      difficulty: "beginner",
      recommendedFisherCount: "2",
      equipmentBait: "Oprema",
      techniqueSteps: "Tehnika",
      tags: ["free"],
      image,
    });

    const options = request.mock.calls[0][1];
    expect(request.mock.calls[0][0]).toBe("/api/v1/locations");
    expect(options?.method).toBe("POST");
    expect(options?.body).toBeInstanceOf(FormData);
    const form = options?.body as FormData;
    expect(JSON.parse(form.get("data") as string)).toMatchObject({
      target_species_ids: ["9007199254740993"],
      tag_codes: ["free"],
      water_type: "Jezero",
      latitude: 44.812,
      longitude: -20.456789,
    });
    expect(form.get("image")).toBe(image);
  });

  it("patches location fields as JSON when the existing image is retained", async () => {
    request.mockResolvedValueOnce({ location });
    const values = {
      name: "Jezero",
      latitude: "44.812",
      longitude: "20,456789",
      waterType: "Jezero",
      targetSpeciesIds: ["9007199254740993"],
      recommendedSeason: "leto",
      recommendedTimeOfDay: "jutro",
      durationMinutes: "90",
      difficulty: "beginner" as const,
      recommendedFisherCount: "2",
      equipmentBait: "Oprema",
      techniqueSteps: "Tehnika",
      tags: ["free" as const],
      image: null,
    };
    await updateLocation(client, "18", values, {
      ...values,
      name: "Stari naziv",
    });

    expect(request.mock.calls[0][0]).toBe("/api/v1/locations/18");
    expect(request.mock.calls[0][1]).toMatchObject({
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
    });
    expect(JSON.parse(request.mock.calls[0][1]?.body as string)).toEqual({
      name: "Jezero",
    });
    await expect(
      updateLocation(client, "18", { ...values, latitude: "44,8,1" }, values),
    ).rejects.toThrow();
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("sends only changed fields with a replacement image", async () => {
    request.mockResolvedValueOnce({ location });
    const initial = {
      name: "Jezero",
      latitude: "44.8",
      longitude: "20.4",
      waterType: "Jezero",
      targetSpeciesIds: ["1", "2"],
      recommendedSeason: "leto",
      recommendedTimeOfDay: "jutro",
      durationMinutes: "90",
      difficulty: "beginner" as const,
      recommendedFisherCount: "2",
      equipmentBait: "Oprema",
      techniqueSteps: "Tehnika",
      tags: ["free" as const],
      image: null,
    };
    const image = new File(["image"], "new.png", { type: "image/png" });
    await updateLocation(
      client,
      "18",
      {
        ...initial,
        latitude: "44,800",
        targetSpeciesIds: ["2", "1"],
        equipmentBait: "Novi mamac",
        image,
      },
      initial,
    );
    const form = request.mock.calls[0][1]?.body as FormData;
    expect(JSON.parse(form.get("data") as string)).toEqual({
      equipment_bait: "Novi mamac",
    });
    expect(form.get("image")).toBe(image);
  });

  it("submits the actual comment title and optional image and requests comment pages", async () => {
    const comment = {
      id: "5",
      user_id: "43",
      author_name: "Ribolovac",
      title: "Ulovi",
      body: "Dobar ulov",
      created_at: "2026-01-01T00:00:00Z",
      has_image: true,
      image_url: "/api/v1/comments/5/image",
    };
    request.mockResolvedValueOnce({
      comment,
      email_queued: false,
      email_expected: false,
    });
    const image = new File(["image"], "catch.png", { type: "image/png" });
    await expect(
      createComment(client, "18", "Ulovi", "Dobar ulov", image),
    ).resolves.toMatchObject({
      comment: { title: "Ulovi" },
      emailQueued: false,
    });
    const form = request.mock.calls[0][1]?.body as FormData;
    expect(JSON.parse(form.get("data") as string)).toEqual({
      title: "Ulovi",
      body: "Dobar ulov",
    });
    expect(form.get("image")).toBe(image);
    request.mockResolvedValueOnce({
      items: [comment],
      page: 2,
      page_size: 20,
      total: 21,
    });
    await fetchComments(client, "18", 2);
    expect(request.mock.calls[1][0]).toBe(
      "/api/v1/locations/18/comments?page=2&page_size=20",
    );
  });
});
