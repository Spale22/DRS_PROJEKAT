import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { announceLocationImage } from "../../src/features/locations/announceLocationImage";
import { LocationImageSync } from "../../src/features/locations/locationImageSync";
import { locationImageVersionKey } from "../../src/shared/queryKeys";

it("applies an image change announced by another tab", async () => {
  const otherTab = new QueryClient();
  const view = render(
    <QueryClientProvider client={otherTab}>
      <LocationImageSync />
    </QueryClientProvider>,
  );
  const savingTab = new QueryClient();
  announceLocationImage(savingTab, "8");
  const version = savingTab.getQueryData(locationImageVersionKey("8"));
  await waitFor(() =>
    expect(otherTab.getQueryData(locationImageVersionKey("8"))).toBe(version),
  );
  view.unmount();
});
