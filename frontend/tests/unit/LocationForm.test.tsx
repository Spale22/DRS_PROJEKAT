import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { LocationForm } from "../../src/features/locations/LocationForm";
import { parseCoordinate } from "../../src/features/locations/locationValidation";
import type { LocationFormValues } from "../../src/features/locations/locationTypes";

vi.mock("../../src/features/locations/LocationPickerMap", () => ({
  LocationPickerMap: ({
    latitude,
    longitude,
    onSelect,
  }: {
    latitude: number | null;
    longitude: number | null;
    onSelect: (latitude: number, longitude: number) => void;
  }) => (
    <button type="button" onClick={() => onSelect(44.812, 20.456)}>
      Mapa: {latitude}, {longitude}
    </button>
  ),
}));

const initialValues: LocationFormValues = {
  name: "Jezero",
  latitude: "44",
  longitude: "20",
  waterType: "Jezero",
  targetSpeciesIds: ["9007199254740993"],
  recommendedSeason: "leto",
  recommendedTimeOfDay: "jutro",
  durationMinutes: "60",
  difficulty: "beginner",
  recommendedFisherCount: "1",
  equipmentBait: "Mamci",
  techniqueSteps: "Zabacivanje",
  tags: [],
  image: null,
};

it("preserves both decimal separators and rejects an ambiguous coordinate", async () => {
  const submit = vi.fn().mockResolvedValue(false);
  render(
    <LocationForm
      initialValues={initialValues}
      onSubmit={submit}
      requireImage={false}
      speciesOptions={[{ id: "9007199254740993", name: "Šaran" }]}
    />,
  );
  const user = userEvent.setup();
  const latitude = screen.getByRole("textbox", { name: /Geografska širina/ });
  const longitude = screen.getByRole("textbox", { name: /Geografska dužina/ });
  await user.clear(latitude);
  await user.type(latitude, "44,812");
  await user.clear(longitude);
  await user.type(longitude, "-20.456789");
  expect(latitude).toHaveValue("44,812");
  await user.click(screen.getByRole("button", { name: "Sačuvaj izmene" }));
  expect(submit).toHaveBeenCalledWith(
    expect.objectContaining({
      targetSpeciesIds: ["9007199254740993"],
      latitude: "44,812",
      longitude: "-20.456789",
    }),
  );

  submit.mockClear();
  await user.clear(latitude);
  await user.type(latitude, "44,8,1");
  await user.click(screen.getByRole("button", { name: "Sačuvaj izmene" }));
  expect(submit).not.toHaveBeenCalled();
  expect(screen.getByText(/Unesi geografsku širinu/)).toBeVisible();
});

it("keeps map selection and manual coordinates in sync", async () => {
  render(
    <LocationForm
      initialValues={initialValues}
      onSubmit={vi.fn()}
      requireImage={false}
      speciesOptions={[{ id: "9007199254740993", name: "Šaran" }]}
    />,
  );
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Mapa: 44, 20" }));
  expect(
    screen.getByRole("textbox", { name: /Geografska širina/ }),
  ).toHaveValue("44.812");
  expect(
    screen.getByRole("textbox", { name: /Geografska dužina/ }),
  ).toHaveValue("20.456");
  await user.clear(screen.getByRole("textbox", { name: /Geografska širina/ }));
  await user.type(
    screen.getByRole("textbox", { name: /Geografska širina/ }),
    "45,5",
  );
  expect(
    screen.getByRole("button", { name: "Mapa: 45.5, 20.456" }),
  ).toBeVisible();
});

it("previews the replacement image and releases its URL", async () => {
  const create = vi
    .fn()
    .mockReturnValueOnce("blob:preview")
    .mockReturnValueOnce("blob:replacement");
  const revoke = vi.fn();
  vi.stubGlobal(
    "URL",
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke }),
  );
  const { unmount } = render(
    <LocationForm
      initialValues={initialValues}
      onSubmit={vi.fn()}
      requireImage={false}
      speciesOptions={[{ id: "9007199254740993", name: "Šaran" }]}
    />,
  );
  const user = userEvent.setup();
  const empty = new File([], "empty.png", { type: "image/png" });
  await user.upload(screen.getByLabelText("Izaberi sliku lokacije"), empty);
  expect(create).not.toHaveBeenCalled();
  expect(screen.getByText(/Izaberite JPEG/)).toBeVisible();
  const first = new File(["image"], "first.png", { type: "image/png" });
  await user.upload(screen.getByLabelText("Zameni izabranu sliku"), first);
  expect(
    screen.getByAltText("Pregled izabrane slike lokacije"),
  ).toHaveAttribute("src", "blob:preview");
  expect(screen.getByText("Zameni izabranu sliku")).toBeVisible();
  const second = new File(["new"], "second.jpg", { type: "image/jpeg" });
  await user.upload(screen.getByLabelText("Zameni izabranu sliku"), second);
  expect(revoke).toHaveBeenCalledWith("blob:preview");
  expect(
    screen.getByAltText("Pregled izabrane slike lokacije"),
  ).toHaveAttribute("src", "blob:replacement");
  unmount();
  expect(revoke).toHaveBeenCalledWith("blob:replacement");
  expect(revoke).toHaveBeenCalledTimes(2);
  vi.unstubAllGlobals();
});

it("preserves entered values and shows field errors returned by the server", async () => {
  const submit = vi.fn().mockResolvedValue({ name: "Naziv već postoji." });
  render(
    <LocationForm
      initialValues={initialValues}
      onSubmit={submit}
      requireImage={false}
      speciesOptions={[{ id: "9007199254740993", name: "Šaran" }]}
    />,
  );
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Sačuvaj izmene" }));
  expect(await screen.findByText("Naziv već postoji.")).toBeVisible();
  const name = screen.getByRole("textbox", { name: /Naziv lokacije/ });
  expect(name).toHaveValue("Jezero");
  expect(document.activeElement).toBe(name);
});

it("focuses the first invalid field after local validation", async () => {
  const submit = vi.fn();
  render(
    <LocationForm
      onSubmit={submit}
      requireImage={false}
      speciesOptions={[{ id: "9007199254740993", name: "Šaran" }]}
    />,
  );
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Sačuvaj izmene" }));

  expect(document.activeElement).toBe(
    screen.getByRole("textbox", { name: /Naziv lokacije/ }),
  );
  expect(submit).not.toHaveBeenCalled();
});

it.each([
  ["0", 0],
  [" -0,125 ", -0.125],
  ["+90.000000", 90],
  ["44,812", 44.812],
  ["", null],
  ["44,8,1", null],
  ["44.812,345", null],
  ["1e3", null],
])(
  "parses coordinate %s without dropping or grouping digits",
  (input, expected) => {
    expect(parseCoordinate(input)).toBe(expected);
  },
);

it("separates edit catalog states from a real save and preserves the draft", async () => {
  let finish!: (value: boolean) => void;
  const submit = vi.fn(() => new Promise<boolean>((resolve) => { finish = resolve; }));
  const retry = vi.fn();
  const props = {
    initialValues,
    onSubmit: submit,
    onCancel: vi.fn(),
    requireImage: false,
    onRetrySpecies: retry,
  };
  const { rerender } = render(<LocationForm {...props} speciesOptions={[]} speciesLoading />);
  const user = userEvent.setup();
  expect(screen.getByRole("heading", { level: 1, name: "Izmena lokacije" })).toBeVisible();
  expect(screen.getByRole("status")).toHaveTextContent("Učitavanje vrsta riba");
  expect(screen.getByRole("button", { name: "Sačuvaj izmene" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Otkaži" })).toBeEnabled();
  const name = screen.getByRole("textbox", { name: /Naziv lokacije/ });
  await user.clear(name);
  await user.type(name, "Novi naziv");
  rerender(<LocationForm {...props} speciesOptions={[]} speciesError="Katalog nije dostupan." />);
  await user.click(screen.getByRole("button", { name: "Pokušaj ponovo" }));
  expect(retry).toHaveBeenCalledTimes(1);
  expect(name).toHaveValue("Novi naziv");
  rerender(<LocationForm {...props} speciesOptions={[]} />);
  expect(screen.getByText("Katalog vrsta riba je prazan.")).toBeVisible();
  rerender(<LocationForm {...props} speciesOptions={[{ id: "9007199254740993", name: "Šaran" }]} />);
  await user.click(screen.getByRole("button", { name: "Sačuvaj izmene" }));
  expect(submit).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("button", { name: "Čuvanje…" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Otkaži" })).toBeDisabled();
  finish(false);
  expect(await screen.findByRole("button", { name: "Sačuvaj izmene" })).toBeEnabled();
  expect(name).toHaveValue("Novi naziv");
});
