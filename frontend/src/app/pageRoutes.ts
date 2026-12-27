import { isResourceId } from "../shared/api/resourceId";

const knownPagePaths = [
  "/",
  "/locations",
  "/locations/new",
  "/catches",
  "/forecast",
  "/register",
  "/login",
  "/profile",
  "/authors/top",
  "/admin/statistics",
  "/admin/author-requests",
  "/admin/users",
];

export const authorPath = (id: string) => `/authors/${id}`;
export const locationPath = (id: string) => `/locations/${id}`;
function idFromPath(path: string, prefix: string) {
  if (!path.startsWith(prefix)) return undefined;
  const id = path.slice(prefix.length);
  return isResourceId(id) ? id : undefined;
}

export const authorIdFromPath = (path: string) => idFromPath(path, "/authors/");
export const locationIdFromPath = (path: string) =>
  idFromPath(path, "/locations/");

export function isKnownPagePath(path: string) {
  return (
    knownPagePaths.includes(path) ||
    !!authorIdFromPath(path) ||
    !!locationIdFromPath(path)
  );
}

export const legacyPagePaths = new Map([
  ["/lokacije", "/locations"],
  ["/dodaj", "/locations/new"],
  ["/dnevnik", "/catches"],
  ["/prognoza", "/forecast"],
  ["/registracija", "/register"],
  ["/prijava", "/login"],
  ["/profil", "/profile"],
  ["/top-autori", "/authors/top"],
  ["/admin/statistika", "/admin/statistics"],
  ["/admin/zahtevi", "/admin/author-requests"],
  ["/admin/korisnici", "/admin/users"],
]);
