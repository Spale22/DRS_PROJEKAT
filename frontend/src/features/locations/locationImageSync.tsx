import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { isResourceId } from "../../shared/api/resourceId";
import {
  authorKeys,
  locationImageVersionKey,
  locationsRoot,
} from "../../shared/queryKeys";
import { locationImageChannel } from "./announceLocationImage";

export function LocationImageSync() {
  const cache = useQueryClient();
  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const channel = new BroadcastChannel(locationImageChannel);
    channel.onmessage = ({ data }: MessageEvent) => {
      const { locationId, version } = data ?? {};
      if (!isResourceId(locationId) || typeof version !== "number") return;
      const key = locationImageVersionKey(locationId);
      // The tab that saved the image also hears its own announcement.
      if (cache.getQueryData(key) === version) return;
      cache.setQueryData(key, version);
      void cache.invalidateQueries({ queryKey: locationsRoot });
      void cache.invalidateQueries({ queryKey: authorKeys.all });
    };
    return () => channel.close();
  }, [cache]);
  return null;
}
