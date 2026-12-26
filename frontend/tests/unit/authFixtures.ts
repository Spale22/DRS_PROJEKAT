export const fisher = {
  id: "42",
  email: "user@example.test",
  first_name: "Nikola",
  last_name: "Primer",
  role: "fisher" as const,
};
export const author = { ...fisher, role: "author" as const };
export const other = {
  ...fisher,
  id: "43",
  email: "other@example.test",
  first_name: "Drugi",
};
export function reply(
  status: number,
  body: unknown = null,
  headers: HeadersInit = {},
) {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}
export const expired = () =>
  reply(401, {
    error: { code: "token_expired", message: "Token je istekao." },
  });
export function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return { promise, resolve, reject };
}
