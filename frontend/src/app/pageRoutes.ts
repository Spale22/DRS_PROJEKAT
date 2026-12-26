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
export const authorIdFromPath = (path: string) =>
  /^\/authors\/(\d{1,20})$/.exec(path)?.[1];
export const locationIdFromPath = (path: string) =>
  /^\/locations\/([1-9]\d{0,19})$/.exec(path)?.[1];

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
