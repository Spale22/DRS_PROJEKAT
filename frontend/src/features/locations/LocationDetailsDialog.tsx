import { useState, type FormEvent, type ReactNode } from 'react'
import { X } from 'lucide-react'
import { Link as RouterLink } from 'react-router-dom'
import Link from '@mui/material/Link'
import { authorPath } from '../../app/pageRoutes'
import Alert from '@mui/material/Alert'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Chip from '@mui/material/Chip'
import Dialog from '@mui/material/Dialog'
import DialogContent from '@mui/material/DialogContent'
import DialogTitle from '@mui/material/DialogTitle'
import Divider from '@mui/material/Divider'
import Grid from '@mui/material/Grid'
import IconButton from '@mui/material/IconButton'
import Rating from '@mui/material/Rating'
import Stack from '@mui/material/Stack'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import { appConfig } from '../../app/config'
import { validationMessages } from './locationValidation'
import type { LocationCommentRecord } from './locationsApi'
import { LocationArtwork } from './LocationArtwork'
import { formatCoordinates } from './locationCoordinates'
import { difficultyLabels, tagOptions } from './locationOptions'
import type { FishingLocation } from './locationTypes'

export function LocationDetailsDialog({
  selectedLocation,
  setSelectedLocation,
  updateRating,
  favorites,
  toggleFavorite,
  comments,
  commentsLoading,
  commentError,
  addComment,
  commentPage,
  commentTotal,
  commentPageSize,
  setCommentPage,
  commentSubmitting,
  ratingSubmitting,
  onDelete,
  onEdit,
  deleteSubmitting,
  canInteract,
  toggleFollow,
  followSubmitting,
  catchesContent,
}: {
  selectedLocation: FishingLocation | null
  setSelectedLocation: (location: FishingLocation | null) => void
  updateRating: (locationId: string, value: number | null) => void
  favorites: string[]
  toggleFavorite: (locationId: string) => void
  comments: LocationCommentRecord[]
  commentsLoading: boolean
  commentError: string | null
  addComment: (title: string, body: string, image: File | null) => Promise<boolean>
  commentPage: number
  commentTotal: number
  commentPageSize: number
  setCommentPage: (page: number) => void
  commentSubmitting: boolean
  ratingSubmitting: boolean
  onDelete: () => void
  onEdit: () => void
  deleteSubmitting: boolean
  canInteract: boolean
  toggleFollow: (locationId: string) => void
  followSubmitting: boolean
  catchesContent?: ReactNode
}) {
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [title, setTitle] = useState('')
  const [body, setBody] = useState('')
  const [image, setImage] = useState<File | null>(null)
  const [imageInputKey, setImageInputKey] = useState(0)
  const [imageError, setImageError] = useState('')

  async function submitComment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!title.trim() || !body.trim() || imageError || commentSubmitting) return
    if (await addComment(title.trim(), body.trim(), image)) {
      setTitle('')
      setBody('')
      setImage(null)
      setImageInputKey((key) => key + 1)
    }
  }
  return (
    <Dialog
      fullWidth
      maxWidth="md"
      onClose={() => setSelectedLocation(null)}
      open={Boolean(selectedLocation)}
      scroll="paper"
      slotProps={{
        paper: {
          sx: {
            '& .MuiButtonBase-root:focus-visible': {
              outline: '2px solid', outlineColor: 'primary.dark', outlineOffset: 2,
            },
          },
        },
      }}
    >
      {selectedLocation && (
        <>
          <Stack direction="row" sx={{ alignItems: 'flex-start', flexShrink: 0, pr: 1 }}>
            <DialogTitle
              variant="h5"
              sx={{ flex: 1, fontWeight: 800, minWidth: 0, overflowWrap: 'anywhere', px: { xs: 2, sm: 3 } }}
            >
              {selectedLocation.name}
            </DialogTitle>
            <IconButton
              aria-label="Zatvori detalje lokacije"
              onClick={() => setSelectedLocation(null)}
              sx={{ mt: 1, width: 44, height: 44 }}
            >
              <X size={20} aria-hidden="true" />
            </IconButton>
          </Stack>
          <DialogContent dividers sx={{ overflowWrap: 'anywhere', px: { xs: 2, sm: 3 } }}>
            <Stack
              direction="row"
              sx={{ alignItems: 'center', flexWrap: 'wrap', gap: 1, mb: 2 }}
            >
              <Typography color="text.secondary" variant="body2">
                Objavio/la {selectedLocation.authorId
                  ? <Link component={RouterLink} to={authorPath(selectedLocation.authorId)} color="primary.dark">
                    {selectedLocation.author}
                  </Link>
                  : selectedLocation.author}
              </Typography>
              <Chip label={selectedLocation.waterType} />
              {canInteract && (
                <Button
                  aria-pressed={Boolean(selectedLocation.isFollowing)}
                  disabled={followSubmitting}
                  onClick={() => toggleFollow(selectedLocation.id)}
                >
                  {selectedLocation.isFollowing ? 'Prestani pratiti' : 'Prati lokaciju'}
                </Button>
              )}
            </Stack>
            <LocationArtwork
              large
              imageUrl={selectedLocation.imagePreviewUrl}
              name={selectedLocation.name}
              waterType={selectedLocation.waterType}
            />
            <Grid container spacing={3} sx={{ py: 3 }}>
              <Grid size={{ xs: 12, md: 7 }}>
                <Typography
                  gutterBottom
                  sx={{ fontWeight: 750 }}
                  variant="h6"
                >
                  O lokaciji
                </Typography>
                <Stack
                  sx={{
                    flexDirection: 'row',
                    flexWrap: 'wrap',
                    gap: 0.75,
                    mb: 2,
                  }}
                >
                  {selectedLocation.tags.map((tag) => (
                    <Chip
                      key={tag}
                      label={
                        tagOptions.find((option) => option.code === tag)?.label
                      }
                      size="small"
                      variant="outlined"
                    />
                  ))}
                </Stack>
                <Typography color="text.secondary" variant="body2">
                  Ciljne vrste: {selectedLocation.targetSpecies.join(', ')}
                </Typography>
                <Typography
                  color="text.secondary"
                  sx={{ mt: 1 }}
                  variant="body2"
                >
                  Sezona i doba dana: {selectedLocation.recommendedSeason} ·{' '}
                  {selectedLocation.recommendedTimeOfDay}
                </Typography>
                <Typography
                  color="text.secondary"
                  sx={{ mt: 1 }}
                  variant="body2"
                >
                  Preporučeno trajanje:{' '}
                  {Math.floor(selectedLocation.durationMinutes / 60)} h
                  {selectedLocation.durationMinutes % 60
                    ? ` ${selectedLocation.durationMinutes % 60} min`
                    : ''}{' '}
                  · {difficultyLabels[selectedLocation.difficulty]} · do{' '}
                  {selectedLocation.recommendedFisherCount} ribolovaca
                </Typography>
                <Typography sx={{ fontWeight: 700, mt: 2 }} variant="body2">
                  Oprema i mamci
                </Typography>
                <Typography color="text.secondary" variant="body2">
                  {selectedLocation.equipmentBait}
                </Typography>
                <Typography sx={{ fontWeight: 700, mt: 2 }} variant="body2">
                  Tehnika
                </Typography>
                <Typography color="text.secondary" variant="body2">
                  {selectedLocation.techniqueSteps}
                </Typography>
                <Typography
                  color="text.secondary"
                  sx={{ mt: 2 }}
                  variant="caption"
                >
                  Koordinate: {formatCoordinates(selectedLocation.latitude, selectedLocation.longitude)}
                </Typography>
              </Grid>
              <Grid size={{ xs: 12, md: 5 }}>
                <Box
                  sx={{
                    bgcolor: 'rgba(12,124,89,.07)',
                    borderRadius: 2,
                    p: 2,
                  }}
                >
                  <Typography sx={{ fontWeight: 750, mb: 1 }}>
                    Ocena lokacije
                  </Typography>
                  <Stack
                    sx={{ alignItems: 'center', flexDirection: 'row', gap: 1 }}
                  >
                    <Rating
                      aria-label="Oceni lokaciju od jedan do pet"
                      onChange={(_, value) =>
                        updateRating(selectedLocation.id, value)
                      }
                      disabled={!selectedLocation.canRate || ratingSubmitting}
                      value={selectedLocation.myRating ?? 0}
                    />
                    <Typography variant="caption">
                      {selectedLocation.ratingCount} ocena
                    </Typography>
                  </Stack>
                  <Button
                    disabled={!canInteract || deleteSubmitting}
                    onClick={() => toggleFavorite(selectedLocation.id)}
                    sx={{ mt: 1 }}
                  >
                    {favorites.includes(selectedLocation.id)
                      ? '♥ U omiljenim'
                      : '♡ Dodaj u omiljene'}
                  </Button>
                  {selectedLocation.canEdit && (
                    <Button onClick={onEdit} sx={{ mt: 1 }}>
                      Izmeni lokaciju
                    </Button>
                  )}
                  {selectedLocation.canDelete && (
                    <Button
                      color="error"
                      disabled={deleteSubmitting}
                      onClick={() => {
                        if (confirmDelete) {
                          onDelete()
                          setConfirmDelete(false)
                        } else {
                          setConfirmDelete(true)
                        }
                      }}
                      sx={{ mt: 1 }}
                    >
                      {deleteSubmitting
                        ? 'Brisanje…'
                        : confirmDelete
                          ? 'Potvrdi brisanje'
                          : 'Obriši lokaciju'}
                    </Button>
                  )}
                </Box>
                <Divider sx={{ my: 2 }} />
                <Typography sx={{ fontWeight: 750, mb: 1 }}>
                  Komentari
                </Typography>
                {commentError && <Alert severity="error">{commentError}</Alert>}
                {commentsLoading && <Typography role="status">Učitavanje komentara…</Typography>}
                {comments.map((comment) => (
                  <Box key={comment.id} sx={{ bgcolor: 'background.paper', borderRadius: 1.5, mb: 1, p: 1.25 }}>
                    <Typography variant="body2">
                      <strong>{comment.author_name}: {comment.title}</strong>
                      <br />
                      {comment.body}
                    </Typography>
                    {comment.has_image && comment.image_url && (
                      <Box
                        alt={`Slika komentara korisnika ${comment.author_name}`}
                        component="img"
                        src={comment.image_url}
                        sx={{ borderRadius: 1, display: 'block', mt: 1, maxHeight: 180, maxWidth: '100%' }}
                      />
                    )}
                  </Box>
                ))}
                {commentTotal > commentPageSize && (
                  <Stack sx={{ alignItems: 'center', flexDirection: 'row', flexWrap: 'wrap', gap: 1 }}>
                    <Button disabled={commentPage <= 1 || commentsLoading} onClick={() => setCommentPage(commentPage - 1)}>Prethodni</Button>
                    <Typography variant="caption">Stranica {commentPage}</Typography>
                    <Button disabled={commentPage * commentPageSize >= commentTotal || commentsLoading} onClick={() => setCommentPage(commentPage + 1)}>Sledeći</Button>
                  </Stack>
                )}
                {canInteract && (
                  <Box component="form" onSubmit={(event: FormEvent<HTMLFormElement>) => void submitComment(event)}>
                    <TextField
                      fullWidth required label="Naslov komentara" value={title}
                      onChange={(event) => setTitle(event.target.value)}
                      size="small" slotProps={{ htmlInput: { maxLength: 150 } }} sx={{ mt: 1 }}
                    />
                    <TextField
                      fullWidth required multiline minRows={2} label="Tekst komentara" value={body}
                      onChange={(event) => setBody(event.target.value)}
                      size="small" slotProps={{ htmlInput: { maxLength: 5000 } }} sx={{ mt: 1 }}
                    />
                    <Button
                      component="label"
                      role={undefined}
                      tabIndex={-1}
                      disabled={commentSubmitting}
                      sx={{
                        mt: 1,
                        '&:focus-within': { outline: '2px solid', outlineColor: 'primary.dark', outlineOffset: 2 },
                      }}
                    >
                      Izaberi sliku (opciono)
                      <Box
                        component="input"
                        key={imageInputKey}
                        type="file"
                        accept="image/jpeg,image/png,image/webp"
                        disabled={commentSubmitting}
                        sx={{ position: 'absolute', width: '1px', height: '1px', clipPath: 'inset(50%)', overflow: 'hidden' }}
                        onChange={(event) => {
                          const file = event.target.files?.[0] ?? null
                          setImage(file)
                          setImageError(file && !['image/jpeg', 'image/png', 'image/webp'].includes(file.type)
                            ? 'Dozvoljene su JPEG, PNG i WebP slike.'
                            : file && file.size > appConfig.images.maxMiB * 1024 * 1024 ? validationMessages.imageSize : '')
                        }}
                      />
                    </Button>
                    {(image || imageError) && (
                      <Typography role={imageError ? 'alert' : undefined} color={imageError ? 'error' : 'text.secondary'} variant="caption" sx={{ display: 'block' }}>
                        {imageError || image?.name}
                        {image && <Button size="small" onClick={() => { setImage(null); setImageError(''); setImageInputKey((key) => key + 1) }}>Ukloni</Button>}
                      </Typography>
                    )}
                    <Button
                      disabled={!title.trim() || !body.trim() || Boolean(imageError) || commentSubmitting}
                      sx={{ mt: 1 }} type="submit" variant="outlined"
                    >
                      {commentSubmitting ? 'Slanje…' : 'Dodaj komentar'}
                    </Button>
                  </Box>
                )}
              </Grid>
            </Grid>
            {catchesContent}
          </DialogContent>
        </>
      )}
    </Dialog>
  )
}
