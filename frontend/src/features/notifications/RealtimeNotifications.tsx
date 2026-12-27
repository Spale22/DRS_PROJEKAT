import { useEffect, useState } from "react";
import { Alert, Snackbar } from "@mui/material";
import { useQueryClient, type QueryKey } from "@tanstack/react-query";
import { z } from "zod";
import { appConfig } from "../../app/config";
import type { ApiClient } from "../../shared/api/client";
import { resourceId as id } from "../../shared/api/resourceId";
import { adminKeys, authorKeys, catchKeys } from "../../shared/queryKeys";
import { connectRealtime } from "../../shared/realtime/connectRealtime";
import { useAuth } from "../auth/authContext";
import type { SessionUser } from "../auth/types";

const notificationEvent = z.discriminatedUnion("type", [
  z.strictObject({
    type: z.literal("role_request.created"),
    data: z.strictObject({ request_id: id }),
  }),
  z.strictObject({
    type: z.literal("catch.created"),
    data: z.strictObject({ location_id: id, catch_id: id }),
  }),
]);

function eventFrom(data: unknown) {
  if (typeof data !== "string") return;
  try {
    const parsed = notificationEvent.safeParse(JSON.parse(data));
    if (parsed.success) return parsed.data;
  } catch {
    // An invalid message should not affect the application or connection.
  }
}

function SessionNotifications({
  client,
  user,
}: {
  client: ApiClient;
  user: SessionUser;
}) {
  const queryClient = useQueryClient();
  const [notice, setNotice] = useState<{ key: string; message: string }>();
  const { id: userId, role } = user;

  useEffect(() => {
    let active = true;
    function refresh(queryKey: QueryKey) {
      const filters = { queryKey };
      // Replace an in-flight read that may have started before the request was committed.
      void queryClient.cancelQueries(filters).then(() => {
        if (active) void queryClient.invalidateQueries(filters);
      });
    }

    const disconnect = connectRealtime({
      refreshSession: async () => {
        const user = await client.refresh();
        return user.id === userId && user.role === role;
      },
      onReconnect: () => {
        if (role === "admin") refresh(adminKeys.requests);
        refresh(catchKeys.all);
        refresh(catchKeys.records);
        refresh(authorKeys.all);
      },
      onMessage: (data) => {
        const event = eventFrom(data);
        if (event?.type === "role_request.created" && role === "admin") {
          setNotice({
            key: `request-${event.data.request_id}`,
            message: "Novi zahtev za ulogu autora.",
          });
          refresh(adminKeys.requests);
        } else if (event?.type === "catch.created") {
          const { location_id, catch_id } = event.data;
          setNotice({
            key: `catch-${catch_id}`,
            message: "Novi ulov na lokaciji koju pratite.",
          });
          refresh(catchKeys.location(location_id));
          refresh(catchKeys.record(location_id));
          refresh(authorKeys.all);
        }
      },
    });
    return () => {
      active = false;
      disconnect();
    };
  }, [client, queryClient, role, userId]);

  return (
    <Snackbar
      key={notice?.key}
      open={notice !== undefined}
      autoHideDuration={appConfig.realtime.notificationDurationMs}
      onClose={(_, reason) => {
        if (reason !== "clickaway") setNotice(undefined);
      }}
    >
      <Alert severity="info" onClose={() => setNotice(undefined)}>
        {notice?.message}
      </Alert>
    </Snackbar>
  );
}

export function RealtimeNotifications() {
  const { client, status, user, sessionKey } = useAuth();
  if (status !== "authenticated" || !user) return null;
  return <SessionNotifications key={sessionKey} client={client} user={user} />;
}
