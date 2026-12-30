import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { LocationDetailsDialog } from "../../src/features/locations/LocationDetailsDialog";
import type { FishingLocation } from "../../src/features/locations/locationTypes";

const location: FishingLocation = {
  id: "1",
  name: "Jezero",
  latitude: 44,
  longitude: 20,
  waterType: "Jezero",
  targetSpecies: ["Šaran"],
  recommendedSeason: "leto",
  recommendedTimeOfDay: "jutro",
  durationMinutes: 60,
  difficulty: "beginner",
  recommendedFisherCount: 1,
  equipmentBait: "Mamci",
  techniqueSteps: "Zabacivanje",
  tags: [],
  author: "Autor",
  rating: 0,
  ratingCount: 0,
  favoriteCount: 0,
  commentCount: 0,
  myRating: null,
  canRate: true,
};

function show(
  addComment: (
    title: string,
    body: string,
    image: File | null,
  ) => Promise<boolean>,
  selectedLocation = location,
) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <LocationDetailsDialog
      selectedLocation={selectedLocation}
      setSelectedLocation={vi.fn()}
      updateRating={vi.fn()}
      favorites={[]}
      toggleFavorite={vi.fn()}
      toggleFollow={vi.fn()}
      followSubmitting={false}
      comments={[]}
      commentsLoading={false}
      commentError={null}
      addComment={addComment}
      commentPage={1}
      commentTotal={0}
      commentPageSize={20}
      setCommentPage={vi.fn()}
      commentSubmitting={false}
      ratingSubmitting={false}
      onDelete={vi.fn()}
      onEdit={vi.fn()}
      deleteSubmitting={false}
      canInteract
      />
    </QueryClientProvider>,
  );
}

it("displays decimal coordinates without losing stored precision", () => {
  show(vi.fn(), { ...location, latitude: 34.123456, longitude: -20.5 });
  expect(screen.getByText("Koordinate: 34,123456 / -20,5")).toBeVisible();
});

it("shows the selected location data in the redesigned details", () => {
  show(vi.fn(), {
    ...location,
    difficulty: "intermediate",
    durationMinutes: 125,
    recommendedFisherCount: 3,
    rating: 4.5,
    ratingCount: 2,
    tags: ["free"],
  });
  expect(screen.getByRole("dialog", { name: "Jezero" })).toBeVisible();
  expect(screen.getByText("Srednji nivo")).toBeVisible();
  expect(screen.getByText("4.5 (2 ocena)")).toBeVisible();
  expect(screen.getByText("2 h 5 min")).toBeVisible();
  expect(screen.getByText("do 3")).toBeVisible();
  expect(screen.getByText("Besplatno")).toBeVisible();
  expect(screen.getByText("Autor")).toBeVisible();
});

it("submits the entered title, body and optional image and clears the form on success", async () => {
  const submit = vi.fn().mockResolvedValue(true);
  show(submit);
  expect(screen.getByText("Koordinate: 44 / 20")).toBeVisible();
  const user = userEvent.setup();
  await user.type(screen.getByLabelText(/Naslov komentara/), "Moj ulov");
  await user.type(
    screen.getByLabelText(/Tekst komentara/),
    "Upecao sam šarana.",
  );
  const file = new File(["image"], "ulov.png", { type: "image/png" });
  await user.upload(screen.getByLabelText("Izaberi sliku (opciono)"), file);
  await user.click(screen.getByRole("button", { name: "Dodaj komentar" }));
  expect(submit).toHaveBeenCalledWith("Moj ulov", "Upecao sam šarana.", file);
  await waitFor(() =>
    expect(screen.getByLabelText(/Naslov komentara/)).toHaveValue(""),
  );
});

it("preserves comment input when submission fails", async () => {
  show(vi.fn().mockResolvedValue(false));
  const user = userEvent.setup();
  await user.type(screen.getByLabelText(/Naslov komentara/), "Naslov");
  await user.type(screen.getByLabelText(/Tekst komentara/), "Tekst");
  await user.click(screen.getByRole("button", { name: "Dodaj komentar" }));
  expect(screen.getByLabelText(/Naslov komentara/)).toHaveValue("Naslov");
  expect(screen.getByLabelText(/Tekst komentara/)).toHaveValue("Tekst");
});

it.each([true, false])("locks every draft control until the save resolves (%s)", async (success) => {
  let finish!: (value: boolean) => void;
  const submit = vi.fn(() => new Promise<boolean>((resolve) => { finish = resolve; }));
  show(submit);
  const user = userEvent.setup();
  const title = screen.getByLabelText(/Naslov komentara/);
  const body = screen.getByLabelText(/Tekst komentara/);
  const input = screen.getByLabelText("Izaberi sliku (opciono)");
  const file = new File(["image"], "ulov.png", { type: "image/png" });
  await user.type(title, "Naslov");
  await user.type(body, "Tekst");
  await user.upload(input, file);
  const button = screen.getByRole("button", { name: "Dodaj komentar" });
  await user.click(button);
  expect(title).toBeDisabled();
  expect(body).toBeDisabled();
  expect(input).toBeDisabled();
  expect(screen.getByRole("button", { name: "Ukloni" })).toBeDisabled();
  expect(button).toBeDisabled();
  fireEvent.click(button);
  expect(submit).toHaveBeenCalledTimes(1);
  expect(submit).toHaveBeenCalledWith("Naslov", "Tekst", file);
  finish(success);
  await waitFor(() => expect(title).toBeEnabled());
  expect(title).toHaveValue(success ? "" : "Naslov");
  expect(body).toHaveValue(success ? "" : "Tekst");
  if (success) expect(screen.queryByText("ulov.png")).not.toBeInTheDocument();
  else expect(screen.getByText("ulov.png")).toBeVisible();
});
