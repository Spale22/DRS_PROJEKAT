import { StrictMode } from "react";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
} from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { appConfig } from "../../src/app/config";
import {
  AuthContext,
  type AuthValue,
} from "../../src/features/auth/authContext";
import type { SessionUser } from "../../src/features/auth/types";
import { RealtimeNotifications } from "../../src/features/notifications/RealtimeNotifications";
import { ApiClient, ApiError } from "../../src/shared/api/client";
import { deferred, fisher, reply } from "./authFixtures";

const admin = { ...fisher, role: "admin" } as const;
const { authRequiredCode, reconnectMinMs } = appConfig.realtime;

class TestSocket {
  static sockets: TestSocket[] = [];
  readonly url: string;
  onopen: (() => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  close = vi.fn();

  constructor(url: string) {
    this.url = url;
    TestSocket.sockets.push(this);
  }
}

beforeEach(() => {
  TestSocket.sockets = [];
  vi.stubGlobal("WebSocket", TestSocket);
  vi.useFakeTimers();
});

afterEach(() => {
  document.cookie = "csrf_refresh_token=; Max-Age=0; Path=/";
  vi.useRealTimers();
});

async function tick(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

function show(user: SessionUser | null = admin, client = new ApiClient()) {
  const cache = new QueryClient();
  const loadRequests = vi.fn(async () => ["new request"]);
  const loadCatches = vi.fn(async () => ["new catch"]);
  const loadRecord = vi.fn(async () => "new record");

  function RequestList() {
    useQuery({
      queryKey: ["admin", "requests", { page: 1 }],
      queryFn: loadRequests,
      initialData: ["initial request"],
      staleTime: Infinity,
    });
    return null;
  }

  function CatchViews() {
    useQuery({
      queryKey: ["catches", "7"],
      queryFn: loadCatches,
      initialData: [],
      staleTime: Infinity,
    });
    useQuery({
      queryKey: ["record", "7"],
      queryFn: loadRecord,
      initialData: "old record",
      staleTime: Infinity,
    });
    return null;
  }

  function view(current: SessionUser | null, sessionKey: number) {
    const auth: AuthValue = {
      user: current,
      status: current ? "authenticated" : "anonymous",
      sessionKey,
      client,
      busy: false,
      passwordChanged: false,
      logoutError: null,
      login: vi.fn(),
      logout: vi.fn(),
      changePassword: vi.fn(),
      reload: vi.fn(),
      dismissLogoutError: vi.fn(),
    };
    return (
      <StrictMode>
        <QueryClientProvider client={cache}>
          <AuthContext.Provider value={auth}>
            {current?.role === "admin" && <RequestList />}
            {current?.role === "fisher" && <CatchViews />}
            <RealtimeNotifications />
          </AuthContext.Provider>
        </QueryClientProvider>
      </StrictMode>
    );
  }

  const result = render(view(user, 0));
  return {
    ...result,
    cache,
    loadRequests,
    loadCatches,
    loadRecord,
    changeSession: (next: SessionUser | null) => result.rerender(view(next, 1)),
  };
}

it("uses one same-origin socket and refetches the active admin list on valid role requests", async () => {
  const { loadRequests } = show();
  await tick(0);
  expect(TestSocket.sockets).toHaveLength(1);
  const [socket] = TestSocket.sockets;
  expect(new URL(socket.url).host).toBe(window.location.host);
  expect(new URL(socket.url).pathname).toBe("/ws");
  expect(new URL(socket.url).search).toBe("");
  act(() => {
    socket.onopen?.();
    socket.onmessage?.({ data: "{" });
    socket.onmessage?.({
      data: JSON.stringify({
        type: "role_request.created",
        data: { request_id: 42 },
      }),
    });
    socket.onmessage?.({ data: JSON.stringify({ type: "session.revoked" }) });
  });
  expect(loadRequests).not.toHaveBeenCalled();
  expect(
    screen.queryByText("Novi zahtev za ulogu autora."),
  ).not.toBeInTheDocument();

  await act(async () => {
    socket.onmessage?.({
      data: JSON.stringify({
        type: "role_request.created",
        data: { request_id: "42" },
      }),
    });
  });
  expect(loadRequests).toHaveBeenCalledTimes(1);
  expect(screen.getByText("Novi zahtev za ulogu autora.")).toBeVisible();
});

it("backs off on repeated connection losses and refetches requests after reconnecting", async () => {
  const { loadRequests } = show();
  await tick(0);
  TestSocket.sockets[0].onclose?.({ code: 1013 });
  await tick(reconnectMinMs - 1);
  expect(TestSocket.sockets).toHaveLength(1);
  await tick(1);
  expect(TestSocket.sockets).toHaveLength(2);
  await act(async () => {
    TestSocket.sockets[1].onopen?.();
  });
  expect(loadRequests).toHaveBeenCalledTimes(1);
  TestSocket.sockets[1].onclose?.({ code: 1013 });
  await tick(2 * reconnectMinMs - 1);
  expect(TestSocket.sockets).toHaveLength(2);
  await tick(1);
  expect(TestSocket.sockets).toHaveLength(3);
});

it("reuses an in-flight API refresh before reconnecting after an auth close", async () => {
  document.cookie = "csrf_refresh_token=refresh; Path=/";
  const response = deferred<Response>();
  const fetch = vi.fn<typeof globalThis.fetch>(() => response.promise);
  vi.stubGlobal("fetch", fetch);
  const client = new ApiClient();
  show(admin, client);
  await tick(0);
  const restRefresh = client.refresh();
  TestSocket.sockets[0].onclose?.({ code: authRequiredCode });
  await tick(reconnectMinMs);
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/auth/refresh");
  expect(TestSocket.sockets).toHaveLength(1);
  await act(async () => {
    response.resolve(reply(200, { user: admin }));
    await restRefresh;
  });
  expect(TestSocket.sockets).toHaveLength(2);
});

it("stops after a rejected refresh instead of retrying the socket", async () => {
  const client = new ApiClient();
  const refresh = vi
    .spyOn(client, "refresh")
    .mockRejectedValue(new ApiError("Session expired", 401));
  show(admin, client);
  await tick(0);
  TestSocket.sockets[0].onclose?.({ code: authRequiredCode });
  await tick(60000);
  expect(refresh).toHaveBeenCalledTimes(1);
  expect(TestSocket.sockets).toHaveLength(1);
});

it("uses the same socket for catch notifications and cleans up on logout", async () => {
  const { changeSession, cache, loadCatches, loadRecord } = show(fisher);
  cache.setQueryData(["author", "19"], { largest_catch: null });
  await tick(0);
  expect(TestSocket.sockets).toHaveLength(1);
  const [socket] = TestSocket.sockets;
  await act(async () => {
    socket.onmessage?.({
      data: JSON.stringify({
        type: "role_request.created",
        data: { request_id: "42" },
      }),
    });
    socket.onmessage?.({
      data: JSON.stringify({
        type: "catch.created",
        data: { location_id: "8", catch_id: "15" },
      }),
    });
  });
  expect(loadCatches).not.toHaveBeenCalled();
  expect(loadRecord).not.toHaveBeenCalled();
  expect(cache.getQueryState(["author", "19"])?.isInvalidated).toBe(true);
  expect(
    screen.queryByText("Novi zahtev za ulogu autora."),
  ).not.toBeInTheDocument();
  await act(async () => {
    socket.onmessage?.({
      data: JSON.stringify({
        type: "catch.created",
        data: { location_id: "7", catch_id: "16" },
      }),
    });
  });
  expect(loadCatches).toHaveBeenCalledTimes(1);
  expect(loadRecord).toHaveBeenCalledTimes(1);
  changeSession(null);
  expect(socket.close).toHaveBeenCalledTimes(1);
  expect(socket.onclose).toBeNull();
  expect(socket.onmessage).toBeNull();
  await tick(60000);
  expect(TestSocket.sockets).toHaveLength(1);
});

it("never opens another socket after unmount, including during refresh", async () => {
  const client = new ApiClient();
  const response = deferred<SessionUser>();
  const refresh = vi.spyOn(client, "refresh").mockReturnValue(response.promise);
  const { unmount } = show(admin, client);
  await tick(0);
  TestSocket.sockets[0].onclose?.({ code: authRequiredCode });
  await tick(reconnectMinMs);
  expect(refresh).toHaveBeenCalledTimes(1);
  unmount();
  response.resolve(admin);
  await tick(60000);
  expect(TestSocket.sockets).toHaveLength(1);
});
