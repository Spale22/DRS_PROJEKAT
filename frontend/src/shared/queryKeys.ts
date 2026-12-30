const catches = ["catches"] as const;
const records = ["record"] as const;
const authors = ["author"] as const;

export const catchKeys = {
  all: catches,
  records,
  image: (id: string, sessionKey: number) =>
    ["catch-image", id, sessionKey] as const,
  location: (id: string) => [...catches, id] as const,
  record: (id: string) => [...records, id] as const,
  mine: [...catches, "mine"] as const,
};

export const authorKeys = {
  all: authors,
  top: ["authors-top"] as const,
  profile: (id: string, page = 1) =>
    page === 1
      ? ([...authors, id] as const)
      : ([...authors, id, page] as const),
  summary: (id: string, sessionKey: number) =>
    [...authors, id, "profile-summary", sessionKey] as const,
};

export const adminKeys = {
  requests: ["admin", "requests"] as const,
  statistics: ["admin", "statistics"] as const,
  users: ["admin", "users"] as const,
};

export const locationsRoot = ["locations"] as const;
export const locationImageVersionKey = (id: string) =>
  ["location-image-version", id] as const;
