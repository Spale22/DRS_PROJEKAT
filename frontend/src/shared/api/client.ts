import { parseSessionUser, type SessionUser } from "../../features/auth/types";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: Record<string, string>;
  readonly retryAfterSeconds: number;

  constructor(
    message: string,
    status = 0,
    code = "network_error",
    fields: Record<string, string> = {},
    retryAfterSeconds = 0,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fields = fields;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

type Options = Omit<RequestInit, "credentials" | "redirect" | "body"> & {
  body?: string | FormData | URLSearchParams | Blob;
  authentication?: "access" | "none";
};
type SessionEvent =
  | { type: "user"; user: SessionUser }
  | { type: "expired" }
  | { type: "password_changed" };
const AUTH = "/api/v1/auth/";
const changed = () =>
  new ApiError("Sesija je promenjena. Ponovite radnju.", 0, "session_changed");
const cancelled = () => new ApiError("Zahtev je otkazan.", 0, "aborted");

export function csrfCookie(
  name: "csrf_access_token" | "csrf_refresh_token",
): string | null {
  const value = document.cookie
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(`${name}=`));
  if (!value) return null;
  try {
    return decodeURIComponent(value.slice(name.length + 1));
  } catch {
    return null;
  }
}

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

async function decode(response: Response): Promise<unknown> {
  const body: unknown =
    response.status === 204 ? null : await response.json().catch(() => null);
  if (response.ok) return body;
  const error = record(record(body).error);
  const fields: Record<string, string> = {};
  for (const [name, value] of Object.entries(record(error.fields))) {
    if (typeof value === "string") fields[name] = value;
    else if (Array.isArray(value) && typeof value[0] === "string")
      fields[name] = value[0];
  }
  const retry = Number(
    error.retry_after_seconds ?? response.headers.get("Retry-After"),
  );
  throw new ApiError(
    typeof error.message === "string"
      ? error.message
      : "Server trenutno nije dostupan. Pokušajte ponovo.",
    response.status,
    typeof error.code === "string" ? error.code : "http_error",
    fields,
    Number.isFinite(retry) && retry > 0 ? Math.ceil(retry) : 0,
  );
}

function userFrom(body: unknown): SessionUser {
  const user = parseSessionUser(body);
  if (!user)
    throw new ApiError(
      "Potvrda prijave nije ispravna. Pokušajte ponovo.",
      502,
      "invalid_response",
    );
  return user;
}

/** One instance per application: shared refresh and serialized cookie-changing operations. */
export class ApiClient {
  private epoch = 0;
  private revision = 0;
  private changing = false;
  private userId: string | null = null;
  private refreshFlight: Promise<SessionUser> | null = null;
  private authQueue: Promise<unknown> = Promise.resolve();
  private listeners = new Set<(event: SessionEvent) => void>();

  subscribe(listener: (event: SessionEvent) => void) {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private publish(event: SessionEvent) {
    this.listeners.forEach((listener) => listener(event));
  }
  private check(epoch: number, signal?: AbortSignal | null) {
    if (signal?.aborted) throw cancelled();
    if (epoch !== this.epoch) throw changed();
  }
  private queue<T>(action: () => Promise<T>): Promise<T> {
    const result = this.authQueue.then(action, action);
    this.authQueue = result.catch(() => undefined);
    return result;
  }
  private expire(
    epoch: number,
    type: "expired" | "password_changed" = "expired",
  ) {
    if (epoch !== this.epoch) return;
    this.epoch++;
    this.userId = null;
    this.publish({ type });
  }

  private async send(
    path: string,
    options: Options = {},
    csrf: "access" | "refresh" | "none" = "access",
  ) {
    const url = new URL(path, window.location.origin);
    if (
      !path.startsWith("/api/v1/") ||
      path.includes("\\") ||
      url.origin !== window.location.origin ||
      !url.pathname.startsWith("/api/v1/")
    ) {
      throw new ApiError("API putanja nije dozvoljena.", 0, "invalid_path");
    }
    const { authentication, ...init } = options;
    if (authentication === "none") csrf = "none";
    const headers = new Headers(init.headers);
    headers.delete("X-CSRF-TOKEN");
    if (
      !["GET", "HEAD", "OPTIONS"].includes(
        (init.method ?? "GET").toUpperCase(),
      ) &&
      csrf !== "none"
    ) {
      const token = csrfCookie(
        csrf === "refresh" ? "csrf_refresh_token" : "csrf_access_token",
      );
      if (token) headers.set("X-CSRF-TOKEN", token);
    }
    try {
      return await fetch(path, {
        ...init,
        headers,
        credentials: "same-origin",
        redirect: "error",
      });
    } catch {
      if (init.signal?.aborted) throw cancelled();
      throw new ApiError(
        "Veza sa serverom nije uspostavljena. Pokušajte ponovo.",
      );
    }
  }

  async request(path: string, options: Options = {}): Promise<unknown> {
    return this.requestWith(path, options, decode);
  }

  async downloadPdf(path: string, signal?: AbortSignal): Promise<Blob> {
    return this.requestWith(path, { signal }, async (response) => {
      if (!response.ok) await decode(response);
      if (
        response.headers.get("Content-Type")?.split(";")[0] !==
        "application/pdf"
      ) {
        throw new ApiError(
          "Server nije vratio PDF izveštaj.",
          502,
          "invalid_response",
        );
      }
      return response.blob();
    });
  }

  requestBlob(path: string, options: Options = {}): Promise<Blob> {
    return this.requestWith(path, options, async (response) => {
      if (!response.ok) await decode(response);
      return response.blob();
    });
  }

  private async requestWith<T>(
    path: string,
    options: Options,
    readBody: (response: Response) => Promise<T>,
  ): Promise<T> {
    const epoch = this.epoch;
    if (this.changing && options.authentication !== "none") throw changed();
    const revision = this.revision;
    const response = await this.send(
      path,
      options,
      options.authentication === "none" ? "none" : "access",
    );
    this.check(epoch, options.signal);
    try {
      const body = await readBody(response);
      this.check(epoch, options.signal);
      return body;
    } catch (error) {
      const safe = ["GET", "HEAD"].includes(
        (options.method ?? "GET").toUpperCase(),
      );
      if (
        !(error instanceof ApiError) ||
        error.status !== 401 ||
        options.authentication === "none" ||
        path.startsWith(AUTH) ||
        (!safe && !["token_expired", "unauthenticated"].includes(error.code))
      )
        throw error;
      this.check(epoch, options.signal);
      // A late 401 from an earlier request can reuse the completed refresh.
      if (revision === this.revision) await this.refresh();
      this.check(epoch, options.signal);
      const retry = await this.send(path, options);
      this.check(epoch, options.signal);
      try {
        const body = await readBody(retry);
        this.check(epoch, options.signal);
        return body;
      } catch (failure) {
        if (failure instanceof ApiError && failure.status === 401)
          this.expire(epoch);
        throw failure;
      }
    }
  }

  refresh(): Promise<SessionUser> {
    if (this.changing) return Promise.reject(changed());
    if (this.refreshFlight) return this.refreshFlight;
    const epoch = this.epoch;
    this.refreshFlight = this.queue(async () => {
      this.check(epoch);
      try {
        if (!csrfCookie("csrf_refresh_token"))
          throw new ApiError("Prijavite se ponovo.", 401, "unauthenticated");
        const response = await this.send(
          AUTH + "refresh",
          { method: "POST" },
          "refresh",
        );
        this.check(epoch);
        if (response.ok && response.status !== 200)
          throw new ApiError(
            "Obnova prijave nije potvrđena.",
            502,
            "invalid_response",
          );
        const user = userFrom(await decode(response));
        this.check(epoch);
        // Cookies may have changed in another tab. Never replay A's work as B.
        if (this.userId !== null && this.userId !== user.id) this.epoch++;
        this.userId = user.id;
        this.revision++;
        this.publish({ type: "user", user });
        return user;
      } catch (error) {
        if (error instanceof ApiError && error.status === 401)
          this.expire(epoch);
        throw error;
      }
    }).finally(() => {
      this.refreshFlight = null;
    });
    return this.refreshFlight;
  }

  async login(email: string, password: string): Promise<SessionUser> {
    if (this.changing) throw changed();
    this.changing = true;
    const epoch = ++this.epoch;
    this.userId = null;
    try {
      return await this.queue(async () => {
        const response = await this.send(
          AUTH + "login",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email, password }),
          },
          "none",
        );
        if (response.ok && response.status !== 200)
          throw new ApiError(
            "Prijava nije potvrđena.",
            502,
            "invalid_response",
          );
        const user = userFrom(await decode(response));
        this.check(epoch);
        this.userId = user.id;
        this.publish({ type: "user", user });
        return user;
      });
    } finally {
      this.changing = false;
    }
  }

  async identity(signal?: AbortSignal): Promise<SessionUser> {
    const epoch = this.epoch;
    const user = userFrom(await this.request("/api/v1/me", { signal }));
    this.check(epoch, signal);
    if (this.userId !== null && this.userId !== user.id) this.epoch++;
    this.userId = user.id;
    return user;
  }

  async updateProfile(changes: Record<string, unknown>): Promise<unknown> {
    const epoch = this.epoch;
    const body = await this.request("/api/v1/me", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(changes),
    });
    this.check(epoch);
    this.publish({ type: "user", user: userFrom(body) });
    return body;
  }

  async logout(): Promise<void> {
    if (this.changing) throw changed();
    this.changing = true;
    const epoch = ++this.epoch;
    try {
      await this.queue(async () => {
        const response = await this.send(
          AUTH + "logout",
          { method: "POST" },
          "refresh",
        );
        await decode(response);
        if (response.status !== 204)
          throw new ApiError(
            "Odjava nije potvrđena. Pokušajte ponovo.",
            502,
            "invalid_response",
          );
        this.expire(epoch);
      });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) this.expire(epoch);
      throw error;
    } finally {
      this.changing = false;
    }
  }

  async changePassword(
    current_password: string,
    new_password: string,
  ): Promise<void> {
    const epoch = this.epoch;
    const revision = this.revision;
    for (let attempt = 0; attempt < 2; attempt++) {
      if (this.changing) throw changed();
      this.changing = true;
      try {
        await this.queue(async () => {
          this.check(epoch);
          const response = await this.send("/api/v1/me/password", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ current_password, new_password }),
          });
          this.check(epoch);
          await decode(response);
          this.check(epoch);
          if (response.status !== 204)
            throw new ApiError(
              "Promena lozinke nije potvrđena. Proverite prijavu.",
              502,
              "invalid_response",
            );
          this.expire(epoch, "password_changed");
        });
        return;
      } catch (error) {
        if (!(
          error instanceof ApiError &&
          error.status === 401 &&
          attempt === 0 &&
          ["token_expired", "unauthenticated"].includes(error.code)
        )) {
          if (error instanceof ApiError && error.status === 401)
            this.expire(epoch);
          throw error;
        }
      } finally {
        this.changing = false;
      }
      // Refresh outside the cookie-operation queue to avoid waiting on ourselves.
      if (revision === this.revision) await this.refresh();
      this.check(epoch);
    }
  }
}

export const apiClient = new ApiClient();
