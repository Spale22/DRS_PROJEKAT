import type { QueryClient } from "@tanstack/react-query";
import { locationImageVersionKey } from "../../shared/queryKeys";

export const locationImageChannel = "kraj-vode-location-image";

export function announceLocationImage(cache: QueryClient, locationId: string) {
  const key = locationImageVersionKey(locationId);
  // A timestamp stays unique across tabs; each save still moves it forward.
  const version = Math.max(
    Date.now(),
    (cache.getQueryData<number>(key) ?? 0) + 1,
  );
  cache.setQueryData(key, version);
  if (typeof BroadcastChannel === "undefined") return;
  const channel = new BroadcastChannel(locationImageChannel);
  channel.postMessage({ locationId, version });
  channel.close();
}
