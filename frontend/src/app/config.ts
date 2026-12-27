export const appConfig = {
  name: "Kraj Vode",
  images: {
    // Mirror the server's fixed upload limit in backend/services/media.py.
    maxMiB: 5,
    maxDimension: 4096,
    formats: {
      "image/jpeg": "JPEG",
      "image/png": "PNG",
      "image/webp": "WebP",
    },
  },
  map: {
    tiles: {
      url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
      maxZoom: 19,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    },
  },
  reports: {
    pollIntervalMs: 3000,
    pollDeadlineMs: 390000,
  },
  realtime: {
    path: "/ws",
    authRequiredCode: 4401,
    reconnectMinMs: 1000,
    reconnectMaxMs: 15000,
    stableConnectionMs: 5000,
    maxRefreshAttempts: 3,
    notificationDurationMs: 5000,
  },
} as const;
