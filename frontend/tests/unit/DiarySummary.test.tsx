import "@testing-library/jest-dom/vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";
import { DiarySummary } from "../../src/features/catches/DiarySummary";
import type {
  CatchPage,
  CatchRecord,
} from "../../src/features/catches/catchesApi";

const item: CatchRecord = {
  id: "9",
  location_id: "10",
  location_name: "Dunav",
  species_id: "1",
  species_name: "Šaran",
  user_id: "42",
  fisher_first_name: "Nikola",
  fisher_last_name: "Primer",
  weight_kg: 2.125,
  length_cm: 35.5,
  caught_on: "2026-12-20",
  image_url: null,
  can_edit: true,
  can_delete: true,
};
function page(
  items: CatchRecord[],
  total = items.length,
  pageNumber = 1,
): CatchPage {
  return { items, total, page: pageNumber, page_size: 20 };
}
function show(props: Parameters<typeof DiarySummary>[0]) {
  render(
    <MemoryRouter>
      <DiarySummary {...props} />
    </MemoryRouter>,
  );
  return within(
    screen.getByRole("complementary", { name: "Sažetak dnevnika" }),
  );
}

it("summarizes actual returned entries, distinct species IDs and the heaviest catch", () => {
  const summary = show({
    data: page([
      item,
      {
        ...item,
        id: "8",
        weight_kg: 4.25,
        species_id: "2",
        species_name: "Som",
        location_name: "Tisa",
      },
      { ...item, id: "10", weight_kg: 1.5 },
    ]),
  });
  expect(summary.getByText("Ulova u dnevniku")).toBeInTheDocument();
  expect(summary.getByText("3")).toBeVisible();
  expect(summary.getByText("2")).toBeVisible();
  expect(summary.getByText("4,25 kg")).toBeVisible();
  expect(
    summary.getByText("Najveći ulov: Som na lokaciji Tisa."),
  ).toBeVisible();
  expect(
    summary.queryByText(/demonstracione|74%|18°/i),
  ).not.toBeInTheDocument();
  expect(summary.getByRole("link", { name: /Prognoza/ })).toHaveAttribute(
    "href",
    "/forecast",
  );
});

it("uses total from the server and labels page-only statistics honestly", () => {
  const summary = show({ data: page([item], 21, 2) });
  expect(summary.getByText("21")).toBeVisible();
  expect(summary.getByText("Najteži ulov na strani")).toBeVisible();
  expect(summary.getByText("Vrsta ribe na strani")).toBeVisible();
  expect(
    summary.getByText("Najveći ulov na ovoj strani: Šaran na lokaciji Dunav."),
  ).toBeVisible();
});

it("handles an actually empty diary without inventing a record", () => {
  const summary = show({ data: page([]) });
  expect(summary.getAllByText("0")).toHaveLength(2);
  expect(summary.getByText("—")).toBeVisible();
  expect(summary.queryByText(/Najveći ulov:/)).not.toBeInTheDocument();
});

it("does not report an unavailable or loading diary as empty", () => {
  const { rerender } = render(
    <MemoryRouter>
      <DiarySummary pending />
    </MemoryRouter>,
  );
  expect(screen.getByText("Učitavanje sažetka…")).toBeVisible();
  expect(screen.queryByText("0")).not.toBeInTheDocument();
  rerender(
    <MemoryRouter>
      <DiarySummary failed />
    </MemoryRouter>,
  );
  expect(screen.getByText("Sažetak trenutno nije dostupan.")).toBeVisible();
  expect(screen.queryByText("0")).not.toBeInTheDocument();
});
