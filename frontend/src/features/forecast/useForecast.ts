import { useEffect, useId, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "../../shared/api/client";
import { useAuth } from "../auth/authContext";
import {
  fetchForecast,
  forecastIsRefreshing,
  forecastPollDelay,
} from "./forecastApi";
import { forecastConfig } from "./forecastConfig";

const forecastKey = (session: number, location: string, instance: string) =>
  ["forecast", session, location, instance] as const;

export function useForecast(locationId: string) {
  const { client, sessionKey } = useAuth();
  const instanceId = useId();
  const cache = useQueryClient();
  const [deadline] = useState(() => Date.now() + forecastConfig.deadlineMs);
  const [expired, setExpired] = useState(false);

  const query = useQuery({
    queryKey: forecastKey(sessionKey, locationId, instanceId),
    queryFn: ({ signal }) => {
      if (Date.now() >= deadline)
        throw new ApiError(
          "Automatska provera je istekla.",
          0,
          "forecast_deadline",
        );
      return fetchForecast(client, locationId, signal);
    },
    enabled: !expired,
    retry: false,
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    refetchInterval: (state) =>
      expired || state.state.status === "error"
        ? false
        : forecastPollDelay(state.state.data, deadline - Date.now()),
  });
  const active =
    !expired &&
    !query.isError &&
    (query.isPending || forecastIsRefreshing(query.data));

  useEffect(() => {
    if (!active) return;
    const timer = setTimeout(
      () => {
        setExpired(true);
        void cache.cancelQueries({
          queryKey: forecastKey(sessionKey, locationId, instanceId),
          exact: true,
        });
      },
      Math.max(0, deadline - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [active, cache, deadline, instanceId, locationId, sessionKey]);

  return { query, expired, active };
}
