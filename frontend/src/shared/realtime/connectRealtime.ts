import { appConfig } from "../../app/config";
import { ApiError } from "../api/client";

type Options = {
  refreshSession: () => Promise<boolean>;
  onReconnect: () => void;
  onMessage: (data: unknown) => void;
};

export function connectRealtime({
  refreshSession,
  onReconnect,
  onMessage,
}: Options) {
  const settings = appConfig.realtime;
  const url = new URL(settings.path, window.location.origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";

  let socket: WebSocket | undefined;
  let timer: number | undefined;
  let stopped = false;
  let attemptedConnection = false;
  let refreshAttempts = 0;
  let delay: number = settings.reconnectMinMs;

  function detach(connection: WebSocket) {
    connection.onopen = null;
    connection.onmessage = null;
    connection.onclose = null;
  }

  function schedule(action: () => void, wait: number) {
    timer = window.setTimeout(() => {
      timer = undefined;
      if (!stopped) action();
    }, wait);
  }

  function retry(action: () => void) {
    schedule(action, delay);
    delay = Math.min(delay * 2, settings.reconnectMaxMs);
  }

  async function refreshAndConnect() {
    refreshAttempts++;
    try {
      const sameSession = await refreshSession();
      if (sameSession && !stopped) connect();
    } catch (error) {
      if (
        !stopped &&
        refreshAttempts < settings.maxRefreshAttempts &&
        error instanceof ApiError &&
        (error.status === 503 ||
          (error.status === 0 &&
            ["network_error", "session_changed"].includes(error.code)))
      ) {
        retry(() => void refreshAndConnect());
      }
    }
  }

  function connect() {
    const reconnecting = attemptedConnection;
    attemptedConnection = true;
    const connection = new WebSocket(url.href);
    socket = connection;
    let openedAt: number | undefined;

    connection.onopen = () => {
      openedAt = performance.now();
      if (reconnecting) onReconnect();
    };
    connection.onmessage = ({ data }: MessageEvent<unknown>) => onMessage(data);
    connection.onclose = ({ code }) => {
      detach(connection);
      socket = undefined;

      // The upgrade can succeed before the server checks the session.
      if (
        openedAt !== undefined &&
        performance.now() - openedAt >= settings.stableConnectionMs
      ) {
        delay = settings.reconnectMinMs;
        refreshAttempts = 0;
      }
      if (code === settings.authRequiredCode) {
        if (refreshAttempts < settings.maxRefreshAttempts)
          retry(() => void refreshAndConnect());
      } else {
        retry(connect);
      }
    };
  }

  // An effect disposed during React's development setup cycle never opens a socket.
  schedule(connect, 0);
  return () => {
    stopped = true;
    window.clearTimeout(timer);
    if (socket) {
      detach(socket);
      socket.close();
    }
  };
}
