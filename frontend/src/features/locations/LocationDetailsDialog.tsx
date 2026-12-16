import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Chip from '@mui/material/Chip'
import Dialog from '@mui/material/Dialog'
import DialogContent from '@mui/material/DialogContent'
import DialogTitle from '@mui/material/DialogTitle'
import Divider from '@mui/material/Divider'
import Grid from '@mui/material/Grid'
import Rating from '@mui/material/Rating'
import Stack from '@mui/material/Stack'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import { LocationArtwork } from './LocationArtwork'
import { difficultyLabels, tagOptions } from './locationOptions'
import type { FishingLocation } from './locationTypes'

export function LocationDetailsDialog({
  selectedLocation,
  setSelectedLocation,
  userRatings,
  updateRating,
  favorites,
  toggleFavorite,
  comments,
  commentText,
  setCommentText,
  addComment,
}: {
  selectedLocation: FishingLocation | null
  setSelectedLocation: (location: FishingLocation | null) => void
  userRatings: Record<string, number>
  updateRating: (locationId: string, value: number | null) => void
  favorites: string[]
  toggleFavorite: (locationId: string) => void
  comments: Record<string, string[]>
  commentText: string
  setCommentText: (comment: string) => void
  addComment: () => void
}) {
  return (
    <Dialog
      fullWidth
      maxWidth="md"
      onClose={() => setSelectedLocation(null)}
      open={Boolean(selectedLocation)}
      scroll="paper"
    >
      {selectedLocation && (
        <>
          <DialogTitle sx={{ pb: 1 }}>
            <Stack
              sx={{
                alignItems: 'flex-start',
                flexDirection: 'row',
                justifyContent: 'space-between',
              }}
            >
              <Box>
                <Typography component="h2" sx={{ fontWeight: 800 }} variant="h5">
                  {selectedLocation.name}
                </Typography>
                <Typography color="text.secondary" variant="body2">
                  Objavio/la {selectedLocation.author}
                </Typography>
              </Box>
              <Chip label={selectedLocation.waterType} />
            </Stack>
          </DialogTitle>
          <DialogContent dividers>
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
                  Koordinate: {selectedLocation.latitude.toFixed(3)},{' '}
                  {selectedLocation.longitude.toFixed(3)}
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
                      value={userRatings[selectedLocation.id] ?? 0}
                    />
                    <Typography variant="caption">
                      {selectedLocation.ratingCount} ocena
                    </Typography>
                  </Stack>
                  <Button
                    onClick={() => toggleFavorite(selectedLocation.id)}
                    sx={{ mt: 1 }}
                  >
                    {favorites.includes(selectedLocation.id)
                      ? '♥ U omiljenim'
                      : '♡ Dodaj u omiljene'}
                  </Button>
                </Box>
                <Divider sx={{ my: 2 }} />
                <Typography sx={{ fontWeight: 750, mb: 1 }}>
                  Komentari
                </Typography>
                {(comments[selectedLocation.id] ?? []).map(
                  (comment, index) => (
                    <Typography
                      key={`${selectedLocation.id}-${index}`}
                      sx={{
                        bgcolor: 'background.paper',
                        borderRadius: 1.5,
                        mb: 1,
                        p: 1.25,
                      }}
                      variant="body2"
                    >
                      {comment}
                    </Typography>
                  ),
                )}
                <TextField
                  fullWidth
                  label="Napiši komentar"
                  onChange={(event) => setCommentText(event.target.value)}
                  size="small"
                  value={commentText}
                />
                <Button
                  disabled={!commentText.trim()}
                  onClick={addComment}
                  sx={{ mt: 1 }}
                  variant="outlined"
                >
                  Dodaj komentar
                </Button>
              </Grid>
            </Grid>
          </DialogContent>
        </>
      )}
    </Dialog>
  )
}
