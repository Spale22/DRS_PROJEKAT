import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Alert, Box, Button, Container, Divider, Grid, Paper, Stack, TextField, Typography } from '@mui/material'
import { SiteFooter, SiteHeader } from '../../shared/layout/SiteChrome'
import { ApiError } from '../../shared/api/client'
import { useAuth } from './authContext'
import { parseProfile, profileResolver, profileSchema, type PrivateProfile, type ProfileValues } from './profileSchema'
import { PasswordChangeForm } from './PasswordChangeForm'
import { ProfileImageForm } from './ProfileImageForm'
import { AuthorRequestsPanel } from './AuthorRequestsPanel'

const labels: Record<keyof ProfileValues, string> = {
  first_name: 'Ime', last_name: 'Prezime', email: 'Imejl adresa', birth_date: 'Datum rođenja',
  gender: 'Pol', country: 'Država', street: 'Ulica', street_number: 'Kućni broj',
}
const editable = (profile: PrivateProfile) => Object.fromEntries(
  Object.keys(profileSchema.shape).map((name) => [name, profile[name as keyof ProfileValues]]),
) as ProfileValues

function ProfileForm({ initial, saved }: { initial: PrivateProfile; saved: (profile: PrivateProfile) => void }) {
  const { client, busy } = useAuth()
  const [success, setSuccess] = useState(false)
  const { register, handleSubmit, reset, setError, formState: { errors, isSubmitting, dirtyFields } } = useForm<ProfileValues>({
    defaultValues: editable(initial), resolver: profileResolver,
  })
  async function submit(values: ProfileValues) {
    setSuccess(false)
    const changes = Object.fromEntries(Object.keys(dirtyFields).map((name) => [name, values[name as keyof ProfileValues]]))
    if (!Object.keys(changes).length) return
    try {
      const profile = parseProfile(await client.updateProfile(changes))
      reset(editable(profile))
      saved(profile)
      setSuccess(true)
    } catch (error) {
      const failure = error instanceof ApiError ? error : new ApiError('Profil nije potvrđeno sačuvan. Proverite podatke pre ponovnog pokušaja.')
      for (const [name, message] of Object.entries(failure.fields)) {
        if (name in labels) setError(name as keyof ProfileValues, { message })
      }
      if (failure.status === 409 && failure.message.includes('imejl')) setError('email', { message: failure.message })
      setError('root.server', { message: failure.message })
    }
  }
  return <Box component="form" noValidate aria-label="Izmena profila" aria-busy={isSubmitting} onSubmit={handleSubmit(submit)}>
    <Stack spacing={3}>
      {success && <Alert severity="success">Profil je sačuvan.</Alert>}
      {errors.root?.server?.message && <Alert severity="error">{errors.root.server.message}</Alert>}
      <Grid container spacing={2.5}>
        {(Object.keys(labels) as (keyof ProfileValues)[]).map((name) => {
          const { ref, ...binding } = register(name)
          return <Grid key={name} size={{ xs: 12, sm: 6 }}><TextField {...binding} inputRef={ref}
            id={`profile-${name}`} label={labels[name]} fullWidth required disabled={isSubmitting || busy}
            type={name === 'birth_date' ? 'date' : name === 'email' ? 'email' : 'text'}
            slotProps={name === 'birth_date' ? { inputLabel: { shrink: true } } : undefined}
            error={Boolean(errors[name])} helperText={errors[name]?.message} /></Grid>
        })}
      </Grid>
      <Button type="submit" variant="contained" disabled={isSubmitting || busy || !Object.keys(dirtyFields).length}>
        {isSubmitting ? 'Čuvanje…' : 'Sačuvaj profil'}
      </Button>
    </Stack>
  </Box>
}

export function ProfilePage() {
  const auth = useAuth()
  const cache = useQueryClient()
  const key = ['me', auth.user?.id, auth.sessionKey]
  const profile = useQuery({ queryKey: key, retry: false, refetchOnWindowFocus: false,
    queryFn: async ({ signal }) => parseProfile(await auth.client.request('/api/v1/me', { signal })) })
  return <div className="angler-page"><SiteHeader current="profile" />
    <Container component="main" id="main" maxWidth="md" sx={{ py: 5, minHeight: '70vh' }}>
      <Paper variant="outlined" sx={{ p: { xs: 3, sm: 5 }, borderRadius: 4 }}><Stack spacing={3}>
        <Typography component="h1" variant="h4">Moj profil</Typography>
        {profile.isPending ? <Typography role="status">Učitavanje profila…</Typography>
          : profile.isError ? <Alert severity="error" action={<Button onClick={() => void profile.refetch()}>Pokušaj ponovo</Button>}>
            Profil trenutno nije dostupan.</Alert>
            : <><Typography>Uloga: {profile.data.role === 'fisher' ? 'Ribolovac' : profile.data.role === 'author' ? 'Autor' : 'Administrator'}</Typography>
              <ProfileForm initial={profile.data} saved={(data) => cache.setQueryData(key, data)} />
              <Divider /><ProfileImageForm key={`${auth.user?.id}:${auth.sessionKey}`} />
              <Divider /><AuthorRequestsPanel />
              <Divider /><PasswordChangeForm /></>}
      </Stack></Paper>
    </Container><SiteFooter /></div>
}
