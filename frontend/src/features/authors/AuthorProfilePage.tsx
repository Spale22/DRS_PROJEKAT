import { useQuery } from '@tanstack/react-query'
import {
  Alert, Avatar, Box, Button, Card, CardActionArea, CardContent, Container, Grid, Link,
  Paper, Stack, Typography,
} from '@mui/material'
import { Link as RouterLink, useSearchParams } from 'react-router-dom'
import { locationPath } from '../../app/pageRoutes'
import { ApiError } from '../../shared/api/client'
import { SiteFooter, SiteHeader } from '../../shared/layout/SiteChrome'
import { useAuth } from '../auth/authContext'
import { catchConfig } from '../catches/catchConfig'
import { LocationArtwork } from '../locations/LocationArtwork'
import { authorKey, fetchAuthorProfile, type AuthorProfile } from './authorProfilesApi'
import { ratingFormat } from './authorRating'

function AuthorSummary({ author }: { author: AuthorProfile }) {
  const record = author.largest_catch
  const name = `${author.first_name} ${author.last_name}`
  return <Paper component="section" variant="outlined" sx={{ p: { xs: 2, md: 4 }, borderRadius: 3 }}>
    <Stack spacing={3}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2} sx={{ alignItems: { sm: 'center' } }}>
        <Avatar alt={name} src={author.image_url ?? undefined}
          sx={{ width: 88, height: 88, bgcolor: 'primary.dark', color: 'primary.contrastText', fontSize: 30 }}>
          {author.first_name[0]}{author.last_name[0]}
        </Avatar>
        <Box>
          <Typography component="h1" variant="h4">{name}</Typography>
          <Typography color="text.secondary">Član od{' '}
            <time dateTime={author.created_at}>{new Date(author.created_at).toLocaleDateString('sr-Latn-RS')}</time>
          </Typography>
        </Box>
      </Stack>
      <Grid container spacing={2}>
        <Grid size={{ xs: 6, md: 3 }}>
          <Typography component="h2" variant="subtitle2">Broj lokacija</Typography>
          <Typography variant="h5" component="p">{author.locations.total}</Typography>
        </Grid>
        <Grid size={{ xs: 6, md: 3 }}>
          <Typography component="h2" variant="subtitle2">Prosečna ocena</Typography>
          {author.average_rating === null ? <Typography>Još nema ocena.</Typography>
            : <Typography variant="h5" component="p">{ratingFormat.format(author.average_rating)} / 5</Typography>}
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <Typography component="h2" variant="subtitle2">Najveći ulov na lokacijama autora</Typography>
          {record ? <>
            <Typography variant="h6" component="p">
              {record.species_name} · {record.weight_kg.toLocaleString('sr-Latn-RS', {
                maximumFractionDigits: catchConfig.weight.digits,
              })} kg
            </Typography>
            <Link component={RouterLink} to={locationPath(record.location_id)} color="primary.dark">
              {record.location_name}
            </Link>{' · '}
            <time dateTime={record.caught_on}>{record.caught_on.split('-').reverse().join('.')}.</time>
          </> : <Typography>Još nema zabeleženih ulova.</Typography>}
        </Grid>
      </Grid>
    </Stack>
  </Paper>
}

function PublishedLocations({ locations, onPage }: {
  locations: AuthorProfile['locations']
  onPage: (page: number) => void
}) {
  const { items, page, total, page_size } = locations
  const pages = Math.ceil(total / page_size)
  return <Stack component="section" spacing={2} aria-labelledby="published-heading">
    <Typography component="h2" variant="h5" id="published-heading">Objavljene lokacije</Typography>
    {!total ? <Alert severity="info">Autor još nema objavljenih lokacija.</Alert>
      : !items.length ? <Alert severity="info">Nema lokacija na ovoj stranici.</Alert>
      : <Grid container spacing={2}>
        {items.map((item) => <Grid key={item.id} size={{ xs: 12, sm: 6, md: 4 }}>
          <Card className="spot-card" elevation={0} sx={{ height: '100%' }}>
            <CardActionArea component={RouterLink} to={locationPath(item.id)}
              sx={{ height: '100%', display: 'block', '&:focus-visible': { outline: '3px solid', outlineOffset: -4 } }}>
              <LocationArtwork name={item.name} waterType={item.water_type} imageUrl={item.image_url ?? undefined} />
              <CardContent>
                <Typography color="text.secondary" variant="body2">{item.water_type}</Typography>
                <Typography component="h3" variant="h6">{item.name}</Typography>
              </CardContent>
            </CardActionArea>
          </Card>
        </Grid>)}
      </Grid>}
    {page > pages && page > 1 ? <Button onClick={() => onPage(1)}>Prva stranica</Button>
      : pages > 1 && <Stack direction="row" spacing={1} sx={{ alignItems: 'center', justifyContent: 'center' }}>
        <Button disabled={page === 1} onClick={() => onPage(page - 1)}>Prethodna</Button>
        <Typography>{page} / {pages}</Typography>
        <Button disabled={page === pages} onClick={() => onPage(page + 1)}>Sledeća</Button>
      </Stack>}
  </Stack>
}

export function AuthorProfilePage({ authorId }: { authorId: string }) {
  const { client } = useAuth()
  const [params, setParams] = useSearchParams()
  const requested = Number(params.get('page'))
  const page = Number.isSafeInteger(requested) && requested > 0 ? requested : 1
  const profile = useQuery({
    queryKey: authorKey(authorId, page),
    queryFn: ({ signal }) => fetchAuthorProfile(client, authorId, page, signal),
    retry: false,
  })
  const unavailable = profile.error instanceof ApiError && [404, 422].includes(profile.error.status)
  // Recheck visibility before showing a cached profile after navigation or deletion.
  const loading = profile.isPending || (profile.isFetching && !profile.isFetchedAfterMount)
  return <div className="angler-page">
    <SiteHeader />
    <Container component="main" id="main" maxWidth="lg" tabIndex={-1}
      sx={{ py: { xs: 4, md: 8 }, overflowWrap: 'anywhere' }}>
      <Stack spacing={3}>
        <Link component={RouterLink} to="/authors/top" color="primary.dark">Najbolje ocenjeni autori</Link>
        {loading && <Typography role="status">Učitavanje profila autora…</Typography>}
        {profile.isError && (unavailable
          ? <Alert severity="info">Profil autora nije dostupan.</Alert>
          : <Alert severity="error" action={
            <Button color="inherit" onClick={() => void profile.refetch()}>Pokušaj ponovo</Button>
          }>Profil autora trenutno nije moguće učitati.</Alert>)}
        {profile.isSuccess && !loading && <>
          <AuthorSummary author={profile.data} />
          <PublishedLocations locations={profile.data.locations} onPage={(next) => {
            setParams(next === 1 ? {} : { page: String(next) })
            document.getElementById('main')?.focus()
          }} />
        </>}
      </Stack>
    </Container>
    <SiteFooter />
  </div>
}
