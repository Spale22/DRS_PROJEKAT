import { useState, type ChangeEvent, type FormEvent } from 'react'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Checkbox from '@mui/material/Checkbox'
import FormControlLabel from '@mui/material/FormControlLabel'
import Grid from '@mui/material/Grid'
import MenuItem from '@mui/material/MenuItem'
import Stack from '@mui/material/Stack'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import { difficultyLabels, tagOptions } from './locationOptions'
import { validateLocationForm } from './locationValidation'
import type {
  LocationDifficulty,
  LocationFormErrors,
  LocationFormValues,
} from './locationTypes'

const initialForm: LocationFormValues = {
  name: '',
  latitude: '',
  longitude: '',
  waterType: '',
  targetSpecies: '',
  recommendedSeason: '',
  recommendedTimeOfDay: '',
  durationMinutes: '',
  difficulty: 'beginner',
  recommendedFisherCount: '1',
  equipmentBait: '',
  techniqueSteps: '',
  tags: [],
  image: null,
}

export function LocationForm({
  onSubmit,
}: {
  onSubmit: (values: LocationFormValues) => void
}) {
  const [values, setValues] = useState(initialForm)
  const [errors, setErrors] = useState<LocationFormErrors>({})

  function update<K extends keyof LocationFormValues>(
    field: K,
    value: LocationFormValues[K],
  ) {
    setValues((current) => ({ ...current, [field]: value }))
    setErrors((current) => ({ ...current, [field]: undefined }))
  }

  function handleImageChange(event: ChangeEvent<HTMLInputElement>) {
    update('image', event.target.files?.[0] ?? null)
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const nextErrors = validateLocationForm(values)
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return

    onSubmit(values)
    setValues(initialForm)
  }

  return (
    <Box
      component="form"
      onSubmit={handleSubmit}
      sx={{ bgcolor: '#fbfaf5', border: '1px solid', borderColor: 'divider', borderRadius: 1.5, p: { xs: 2, md: 4 } }}
    >
      <Typography component="h2" gutterBottom variant="h4">
        Predstavi svoju lokaciju
      </Typography>
      <Typography color="text.secondary" sx={{ mb: 3 }}>
        Podeli detalje koji će drugima pomoći da isplaniraju ribolov.
      </Typography>

      <Grid container columnSpacing={2} rowSpacing={2}>
        <Grid size={{ xs: 12, md: 8 }}>
          <TextField
            fullWidth
            error={Boolean(errors.name)}
            helperText={errors.name}
            label="Naziv lokacije"
            onChange={(event) => update('name', event.target.value)}
            value={values.name}
          />
        </Grid>
        <Grid size={{ xs: 12, md: 4 }}>
          <TextField
            fullWidth
            error={Boolean(errors.waterType)}
            helperText={errors.waterType}
            label="Tip vode"
            onChange={(event) => update('waterType', event.target.value)}
            placeholder="Reka, jezero..."
            value={values.waterType}
          />
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <TextField
            fullWidth
            error={Boolean(errors.latitude)}
            helperText={errors.latitude ?? 'Od −90 do 90'}
            label="Geografska širina"
            onChange={(event) => update('latitude', event.target.value)}
            type="number"
            value={values.latitude}
            slotProps={{ htmlInput: { max: 90, min: -90, step: 'any' } }}
          />
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <TextField
            fullWidth
            error={Boolean(errors.longitude)}
            helperText={errors.longitude ?? 'Od −180 do 180'}
            label="Geografska dužina"
            onChange={(event) => update('longitude', event.target.value)}
            type="number"
            value={values.longitude}
            slotProps={{ htmlInput: { max: 180, min: -180, step: 'any' } }}
          />
        </Grid>
        <Grid size={{ xs: 12 }}>
          <TextField
            fullWidth
            error={Boolean(errors.targetSpecies)}
            helperText={errors.targetSpecies ?? 'Odvoji vrste zarezom.'}
            label="Ciljne vrste riba"
            onChange={(event) => update('targetSpecies', event.target.value)}
            value={values.targetSpecies}
          />
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <TextField
            fullWidth
            error={Boolean(errors.recommendedSeason)}
            helperText={errors.recommendedSeason}
            label="Preporučena sezona"
            onChange={(event) => update('recommendedSeason', event.target.value)}
            value={values.recommendedSeason}
          />
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <TextField
            fullWidth
            error={Boolean(errors.recommendedTimeOfDay)}
            helperText={errors.recommendedTimeOfDay}
            label="Preporučeno doba dana"
            onChange={(event) =>
              update('recommendedTimeOfDay', event.target.value)
            }
            value={values.recommendedTimeOfDay}
          />
        </Grid>
        <Grid size={{ xs: 12, md: 4 }}>
          <TextField
            fullWidth
            error={Boolean(errors.durationMinutes)}
            helperText={errors.durationMinutes}
            label="Trajanje (minuti)"
            onChange={(event) => update('durationMinutes', event.target.value)}
            type="number"
            value={values.durationMinutes}
          />
        </Grid>
        <Grid size={{ xs: 12, md: 4 }}>
          <TextField
            fullWidth
            label="Težina ribolova"
            onChange={(event) =>
              update('difficulty', event.target.value as LocationDifficulty)
            }
            select
            value={values.difficulty}
          >
            {Object.entries(difficultyLabels).map(([value, label]) => (
              <MenuItem key={value} value={value}>
                {label}
              </MenuItem>
            ))}
          </TextField>
        </Grid>
        <Grid size={{ xs: 12, md: 4 }}>
          <TextField
            fullWidth
            error={Boolean(errors.recommendedFisherCount)}
            helperText={errors.recommendedFisherCount}
            label="Preporučen broj ribolovaca"
            onChange={(event) =>
              update('recommendedFisherCount', event.target.value)
            }
            type="number"
            value={values.recommendedFisherCount}
          />
        </Grid>
        <Grid size={{ xs: 12 }}>
          <TextField
            fullWidth
            error={Boolean(errors.equipmentBait)}
            helperText={errors.equipmentBait}
            label="Oprema i mamci"
            onChange={(event) => update('equipmentBait', event.target.value)}
            multiline
            minRows={2}
            value={values.equipmentBait}
          />
        </Grid>
        <Grid size={{ xs: 12 }}>
          <TextField
            fullWidth
            error={Boolean(errors.techniqueSteps)}
            helperText={errors.techniqueSteps}
            label="Koraci i tehnika ribolova"
            onChange={(event) => update('techniqueSteps', event.target.value)}
            multiline
            minRows={3}
            value={values.techniqueSteps}
          />
        </Grid>
        <Grid size={{ xs: 12 }}>
          <Typography sx={{ fontWeight: 600, mb: 0.5 }}>
            Dodatne oznake
          </Typography>
          <Stack sx={{ flexDirection: 'row', flexWrap: 'wrap', gap: 0.5 }}>
            {tagOptions.map(({ code, label }) => (
              <FormControlLabel
                control={
                  <Checkbox
                    checked={values.tags.includes(code)}
                    onChange={(event) =>
                      update(
                        'tags',
                        event.target.checked
                          ? [...values.tags, code]
                          : values.tags.filter((tag) => tag !== code),
                      )
                    }
                  />
                }
                key={code}
                label={label}
              />
            ))}
          </Stack>
        </Grid>
        <Grid size={{ xs: 12 }}>
          <Button component="label" variant="outlined">
            Izaberi sliku lokacije
            <input
              accept="image/jpeg,image/png,image/webp"
              hidden
              onChange={handleImageChange}
              type="file"
            />
          </Button>
          <Typography
            color={errors.image ? 'error' : 'text.secondary'}
            sx={{ ml: 1 }}
          >
            {errors.image ??
              (values.image
                ? `${values.image.name} · ${(values.image.size / 1024).toFixed(0)} KB`
                : 'JPEG, PNG ili WebP; najviše 5 MiB')}
          </Typography>
        </Grid>
      </Grid>
      <Stack
        sx={{
          alignItems: 'center',
          flexDirection: 'row',
          justifyContent: 'flex-end',
          mt: 3,
        }}
      >
        <Button size="large" type="submit" variant="contained">
          Dodaj lokaciju u demo
        </Button>
      </Stack>
    </Box>
  )
}
