import { useQuery } from '@tanstack/react-query'
import { Alert, Box, Button, Container, Stack, Typography } from '@mui/material'
import { SiteFooter, SiteHeader } from '../../shared/layout/SiteChrome'
import { useAuth } from '../auth/authContext'
import { PdfReportControls } from './PdfReportControls'
import { fetchStatistics } from './reportsApi'

export function AdminStatisticsPage() {
  const { client } = useAuth()
  const statistics = useQuery({
    queryKey: ['admin', 'statistics'],
    queryFn: ({ signal }) => fetchStatistics(client, signal),
  })
  const data = statistics.data
  const metrics = data && [
    ['Autori', data.authors], ['Ribolovci', data.fishers], ['Ukupno korisnika', data.total_users],
    ['Lokacije', data.locations], ['Evidentirani ulovi', data.total_catches],
    ['Najčešća vrsta ribe', data.most_common_species?.species_name ?? 'Nema podataka'],
  ] as const

  return <div className="angler-page">
    <SiteHeader current="admin-statistics" />
    <Container component="main" id="main" maxWidth="md" sx={{ py: 8, minHeight: '65vh' }}>
      <Stack spacing={4}>
        <Typography component="h1" variant="h4">Statistika</Typography>
        {statistics.isPending && <Typography role="status">Učitavanje statistike…</Typography>}
        {statistics.isError && <Alert severity="error" action={
          <Button color="inherit" onClick={() => void statistics.refetch()}>Pokušaj ponovo</Button>
        }>{statistics.error.message}</Alert>}
        {metrics && <Box component="dl" sx={{
          display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr 1fr', sm: 'repeat(3, 1fr)' }, m: 0,
        }}>
          {metrics.map(([label, value]) => <Box key={label} sx={{ p: 2, border: 1, borderColor: 'divider', borderRadius: 2 }}>
            <Typography component="dt" variant="body2">{label}</Typography>
            <Typography component="dd" variant="h6" sx={{ m: 0 }}>{value}</Typography>
          </Box>)}
        </Box>}
        <PdfReportControls />
      </Stack>
    </Container>
    <SiteFooter />
  </div>
}
