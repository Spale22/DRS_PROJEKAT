import { useEffect, useState } from 'react'
import { Alert, Snackbar } from '@mui/material'
import { useQueryClient } from '@tanstack/react-query'
import { z } from 'zod'
import { appConfig } from '../../app/config'
import type { ApiClient } from '../../shared/api/client'
import { connectRealtime } from '../../shared/realtime/connectRealtime'
import { useAuth } from '../auth/authContext'

const adminRequestsKey = ['admin', 'requests'] as const
const roleRequestEvent = z.object({
  type: z.literal('role_request.created'),
  data: z.object({ request_id: z.string().regex(/^[1-9][0-9]{0,19}$/) }),
})

function requestIdFrom(data: unknown) {
  if (typeof data !== 'string') return
  try {
    const parsed = roleRequestEvent.safeParse(JSON.parse(data))
    if (parsed.success) return parsed.data.data.request_id
  } catch {
    // An invalid message should not affect the application or connection.
  }
}

function AdminNotifications({ client, userId }: { client: ApiClient; userId: string }) {
  const queryClient = useQueryClient()
  const [requestId, setRequestId] = useState<string>()

  useEffect(() => {
    let active = true
    function refreshRequests() {
      const filters = { queryKey: adminRequestsKey }
      // Replace an in-flight read that may have started before the request was committed.
      void queryClient.cancelQueries(filters).then(() => {
        if (active) void queryClient.invalidateQueries(filters)
      })
    }

    const disconnect = connectRealtime({
      refreshSession: async () => {
        const user = await client.refresh()
        return user.id === userId && user.role === 'admin'
      },
      onReconnect: refreshRequests,
      onMessage: (data) => {
        const id = requestIdFrom(data)
        if (!id) return
        setRequestId(id)
        refreshRequests()
      },
    })
    return () => {
      active = false
      disconnect()
    }
  }, [client, queryClient, userId])

  return <Snackbar key={requestId} open={requestId !== undefined}
    autoHideDuration={appConfig.realtime.notificationDurationMs}
    onClose={(_, reason) => { if (reason !== 'clickaway') setRequestId(undefined) }}>
    <Alert severity="info" onClose={() => setRequestId(undefined)}>Novi zahtev za ulogu autora.</Alert>
  </Snackbar>
}

export function RealtimeNotifications() {
  const { client, status, user, sessionKey } = useAuth()
  if (status !== 'authenticated' || user?.role !== 'admin') return null
  return <AdminNotifications key={sessionKey} client={client} userId={user.id} />
}
