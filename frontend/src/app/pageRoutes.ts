export const knownPagePaths = [
  '/', '/locations', '/locations/new', '/catches', '/forecast', '/register', '/login', '/profile',
  '/authors/top', '/admin/statistics', '/admin/author-requests', '/admin/users',
]

export const legacyPagePaths = new Map([
  ['/lokacije', '/locations'],
  ['/dodaj', '/locations/new'],
  ['/dnevnik', '/catches'],
  ['/prognoza', '/forecast'],
  ['/registracija', '/register'],
  ['/prijava', '/login'],
  ['/profil', '/profile'],
  ['/top-autori', '/authors/top'],
  ['/admin/statistika', '/admin/statistics'],
  ['/admin/zahtevi', '/admin/author-requests'],
  ['/admin/korisnici', '/admin/users'],
])
