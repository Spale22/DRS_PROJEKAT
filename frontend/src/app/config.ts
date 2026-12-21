export const appConfig = {
  name: 'Kraj Vode',
  reports: {
    pollIntervalMs: 3000,
    pollDeadlineMs: 390000,
  },
  realtime: {
    path: '/ws',
    authRequiredCode: 4401,
    reconnectMinMs: 1000,
    reconnectMaxMs: 15000,
    stableConnectionMs: 5000,
    maxRefreshAttempts: 3,
    notificationDurationMs: 5000,
  },
} as const
