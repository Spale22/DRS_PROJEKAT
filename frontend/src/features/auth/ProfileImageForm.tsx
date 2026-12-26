import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Alert, Box, Button, Stack, Typography } from '@mui/material'
import { ApiError } from '../../shared/api/client'
import { useAuth } from './authContext'

const maxBytes = 5 * 1024 * 1024
const imageTypes = ['image/jpeg', 'image/png', 'image/webp']

function ImagePreview({ image, alt }: { image: Blob; alt: string }) {
  const element = useRef<HTMLImageElement>(null)
  useEffect(() => {
    const url = URL.createObjectURL(image)
    if (element.current) element.current.src = url
    return () => URL.revokeObjectURL(url)
  }, [image])
  return <Box component="img" ref={element} alt={alt}
    sx={{ width: 144, height: 144, objectFit: 'cover', borderRadius: 3 }} />
}

export function ProfileImageForm() {
  const { client, user, sessionKey, busy } = useAuth()
  const cache = useQueryClient()
  const key = ['me-image', user?.id, sessionKey]
  const path = `/api/v1/users/${user?.id}/image`
  const [file, setFile] = useState<File | null>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const operation = useRef<AbortController | null>(null)
  const running = useRef(false)
  useEffect(() => () => operation.current?.abort(), [])

  const image = useQuery({ queryKey: key, retry: false, refetchOnWindowFocus: false,
    queryFn: async ({ signal }) => {
      try {
        const blob = await client.requestBlob(path, { signal })
        if (!imageTypes.includes(blob.type) || !blob.size || blob.size > maxBytes) {
          throw new ApiError('Server je vratio neispravnu sliku.', 502, 'invalid_response')
        }
        return blob
      } catch (failure) {
        if (failure instanceof ApiError && failure.status === 404) return null
        throw failure
      }
    } })
  const canEdit = user?.role === 'fisher' || user?.role === 'author'
  const disabled = busy || pending || image.isPending || image.isError || image.isFetching

  function choose(selected: File | null) {
    setSuccess(''); setError(''); setFile(null)
    if (!selected) return
    if (!imageTypes.includes(selected.type) || !selected.size || selected.size > maxBytes) {
      setError('Izaberite JPEG, PNG ili WebP sliku do 5 MiB.')
      if (input.current) input.current.value = ''
      return
    }
    setFile(selected)
  }

  async function save(remove: boolean) {
    if (running.current || disabled || !canEdit || (!remove && !file)) return
    running.current = true
    setPending(true); setError(''); setSuccess('')
    const controller = new AbortController()
    operation.current = controller
    try {
      await cache.cancelQueries({ queryKey: key })
      const form = new FormData()
      if (file && !remove) form.append('image', file)
      const result = await client.request('/api/v1/me/image', {
        method: remove ? 'DELETE' : 'PUT', signal: controller.signal,
        ...(remove ? {} : { body: form }),
      })
      if (controller.signal.aborted) return
      if (!result || typeof result !== 'object' || !('image_url' in result)
          || result.image_url !== (remove ? null : path)) {
        throw new ApiError('Promena slike nije potvrđena. Proverite profil pre ponavljanja.', 502, 'invalid_response')
      }
      setFile(null)
      if (input.current) input.current.value = ''
      setSuccess(remove ? 'Profilna slika je uklonjena.' : 'Profilna slika je sačuvana.')
      if (user?.role === 'author') void cache.invalidateQueries({ queryKey: ['author', user.id] })
      if (remove) cache.setQueryData(key, null)
      else await cache.invalidateQueries({ queryKey: key })
    } catch (failure) {
      if (controller.signal.aborted) return
      const uncertain = !(failure instanceof ApiError) || [0, 502, 503].includes(failure.status)
      setError(uncertain ? 'Promena slike nije potvrđena. Osvežite prikaz pre ponovnog pokušaja.'
        : failure.fields.image ?? failure.message)
    } finally {
      running.current = false
      if (!controller.signal.aborted) setPending(false)
    }
  }

  return <Box component="section" aria-labelledby="profile-image-heading" aria-busy={pending}>
    <Stack spacing={2}>
      <Typography id="profile-image-heading" component="h2" variant="h6">Profilna slika</Typography>
      {image.isPending ? <Typography role="status">Učitavanje slike…</Typography>
        : image.isError ? <Alert severity={image.error instanceof ApiError && image.error.status === 503 ? 'info' : 'error'}
          action={<Button disabled={pending || busy || image.isFetching} onClick={() => {
            setError(''); setSuccess(''); void image.refetch()
          }}>Osveži prikaz slike</Button>}>
          Profilna slika trenutno nije dostupna. Pokušajte kasnije.
        </Alert>
          : image.data ? <ImagePreview image={image.data} alt="Sačuvana profilna slika" />
            : <Typography>Nemate profilnu sliku.</Typography>}
      {error && <Alert severity="error">{error}</Alert>}
      {success && <Alert severity="success">{success}</Alert>}
      {!image.isError && <Button disabled={pending || busy || image.isFetching} onClick={() => {
        setError(''); setSuccess(''); void image.refetch()
      }}>Osveži prikaz slike</Button>}
      {canEdit && <>
        <Typography variant="body2">JPEG, PNG ili WebP, do 5 MiB i 4096 × 4096 piksela.</Typography>
        <label htmlFor="profile-image-file">Izaberite profilnu sliku</label>
        <input ref={input} id="profile-image-file" type="file" accept={imageTypes.join(',')}
          disabled={disabled} onChange={(event) => choose(event.target.files?.[0] ?? null)} />
        {file && <><Typography>{file.name} — pregled pre čuvanja</Typography>
          <ImagePreview image={file} alt="Pregled izabrane slike" />
          <Typography variant="body2">Izabrana slika zamenjuje sačuvanu tek kada kliknete „Sačuvaj sliku“.</Typography>
          <Button disabled={disabled} onClick={() => {
            choose(null)
            if (input.current) input.current.value = ''
          }}>Odustani od izbora</Button></>}
        <Stack direction="row" spacing={2}>
          <Button variant="contained" disabled={disabled || !file} onClick={() => void save(false)}>
            {pending ? 'Obrada slike…' : 'Sačuvaj sliku'}</Button>
          <Button color="error" disabled={disabled || !image.data} onClick={() => void save(true)}>Ukloni sliku</Button>
        </Stack>
      </>}
    </Stack>
  </Box>
}
