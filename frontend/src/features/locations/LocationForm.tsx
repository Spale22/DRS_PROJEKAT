import { useRef, useState, type ChangeEvent, type FormEvent } from "react";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Checkbox from "@mui/material/Checkbox";
import FormControl from "@mui/material/FormControl";
import FormControlLabel from "@mui/material/FormControlLabel";
import FormHelperText from "@mui/material/FormHelperText";
import Grid from "@mui/material/Grid";
import InputLabel from "@mui/material/InputLabel";
import MenuItem from "@mui/material/MenuItem";
import Select from "@mui/material/Select";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import { imageAccept, imageError, imageHint } from "../../shared/imagePolicy";
import { useImagePreview } from "../../shared/useImagePreview";
import { difficultyLabels, tagOptions, waterTypes } from "./locationOptions";
import { parseCoordinate, validateLocationForm } from "./locationValidation";
import { LocationPickerMap } from "./LocationPickerMap";
import type {
  LocationDifficulty,
  LocationFormErrors,
  LocationFormValues,
} from "./locationTypes";
import type { SpeciesOption } from "../../shared/api/catalogs";

const initialForm: LocationFormValues = {
  name: "",
  latitude: "",
  longitude: "",
  waterType: "",
  targetSpeciesIds: [],
  recommendedSeason: "",
  recommendedTimeOfDay: "",
  durationMinutes: "",
  difficulty: "beginner",
  recommendedFisherCount: "1",
  equipmentBait: "",
  techniqueSteps: "",
  tags: [],
  image: null,
};

function ImagePreview({ image }: { image: File }) {
  const element = useImagePreview(image);
  return (
    <Box
      component="img"
      ref={element}
      alt="Pregled izabrane slike lokacije"
      sx={{
        display: "block",
        mt: 2,
        maxWidth: "100%",
        maxHeight: 240,
        objectFit: "contain",
      }}
    />
  );
}

export function LocationForm({
  onSubmit,
  speciesOptions,
  speciesLoading = false,
  speciesError,
  onRetrySpecies,
  inDialog = false,
  submitting = false,
  initialValues,
  existingImageUrl,
  requireImage = true,
  onCancel,
}: {
  onSubmit: (
    values: LocationFormValues,
  ) => Promise<boolean | LocationFormErrors>;
  speciesOptions: SpeciesOption[];
  speciesLoading?: boolean;
  speciesError?: string;
  onRetrySpecies?: () => void;
  inDialog?: boolean;
  submitting?: boolean;
  initialValues?: LocationFormValues;
  existingImageUrl?: string;
  requireImage?: boolean;
  onCancel?: () => void;
}) {
  const formElement = useRef<HTMLFormElement>(null);
  const [values, setValues] = useState(() => initialValues ?? initialForm);
  const [errors, setErrors] = useState<LocationFormErrors>({});
  const catalogUnavailable = speciesLoading || Boolean(speciesError) || speciesOptions.length === 0;
  const saving = useRef(false);
  const [localSaving, setLocalSaving] = useState(false);
  const isSaving = submitting || localSaving;

  function focusFirstError() {
    requestAnimationFrame(() => {
      formElement.current
        ?.querySelector<HTMLElement>('[aria-invalid="true"]')
        ?.focus();
    });
  }

  function update<K extends keyof LocationFormValues>(
    field: K,
    value: LocationFormValues[K],
    error?: string,
  ) {
    setValues((current) => ({ ...current, [field]: value }));
    setErrors((current) => ({ ...current, [field]: error }));
  }

  function handleImageChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null;
    const error = file && imageError(file);
    update("image", file, error || undefined);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (catalogUnavailable || isSaving || saving.current) return;
    const nextErrors = validateLocationForm(values, requireImage);
    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) {
      focusFirstError();
      return;
    }

    saving.current = true;
    setLocalSaving(true);
    try {
      const result = await onSubmit(values);
      if (result === true) setValues(initialValues ?? initialForm);
      else if (typeof result === "object") {
        setErrors(result);
        focusFirstError();
      }
    } finally {
      saving.current = false;
      setLocalSaving(false);
    }
  }

  return (
    <Box
      component="form"
      noValidate
      onSubmit={handleSubmit}
      ref={formElement}
      sx={{
        bgcolor: "background.paper",
        border: "1px solid",
        borderColor: "divider",
        borderRadius: 1.5,
        p: { xs: 2, md: 4 },
      }}
    >
      {!inDialog && (
        <Typography component="h1" gutterBottom variant="h4">
          {requireImage ? "Predstavi svoju lokaciju" : "Izmena lokacije"}
        </Typography>
      )}
      <Typography color="text.secondary" sx={{ mb: 3 }}>
        {requireImage
          ? "Podeli detalje koji će drugima pomoći da isplaniraju ribolov."
          : "Ažuriraj podatke o lokaciji."}
      </Typography>

      {speciesLoading ? (
        <Typography role="status" sx={{ mb: 2 }}>Učitavanje vrsta riba…</Typography>
      ) : speciesError || speciesOptions.length === 0 ? (
        <Alert severity={speciesError ? "error" : "info"} sx={{ mb: 2 }}
          action={onRetrySpecies && (
            <Button color="inherit" onClick={onRetrySpecies}>Pokušaj ponovo</Button>
          )}
        >
          {speciesError || "Katalog vrsta riba je prazan."}
        </Alert>
      ) : null}

      <Grid container columnSpacing={2} rowSpacing={2}>
        <Grid size={{ xs: 12, md: 8 }}>
          <TextField
            fullWidth
            error={Boolean(errors.name)}
            helperText={errors.name}
            label="Naziv lokacije"
            onChange={(event) => update("name", event.target.value)}
            required
            value={values.name}
          />
        </Grid>
        <Grid size={{ xs: 12, md: 4 }}>
          <TextField
            fullWidth
            error={Boolean(errors.waterType)}
            helperText={
              errors.waterType ?? "Izaberi predlog ili unesi drugi tip vode."
            }
            label="Tip vode"
            onChange={(event) => update("waterType", event.target.value)}
            placeholder="Reka, jezero..."
            required
            slotProps={{ htmlInput: { list: "location-water-types" } }}
            value={values.waterType}
          />
          <datalist id="location-water-types">
            {waterTypes.map((value) => (
              <option key={value} value={value} />
            ))}
          </datalist>
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <TextField
            fullWidth
            error={Boolean(errors.latitude)}
            helperText={
              errors.latitude ?? "Od −90 do 90, npr. 44,812 ili 44.812"
            }
            label="Geografska širina"
            onChange={(event) => update("latitude", event.target.value)}
            required
            type="text"
            value={values.latitude}
            slotProps={{ htmlInput: { inputMode: "decimal" } }}
          />
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <TextField
            fullWidth
            error={Boolean(errors.longitude)}
            helperText={
              errors.longitude ?? "Od −180 do 180, npr. 20,456 ili 20.456"
            }
            label="Geografska dužina"
            onChange={(event) => update("longitude", event.target.value)}
            required
            type="text"
            value={values.longitude}
            slotProps={{ htmlInput: { inputMode: "decimal" } }}
          />
        </Grid>
        <Grid size={{ xs: 12 }}>
          <Typography color="text.secondary" sx={{ mb: 1 }} variant="body2">
            Izaberite tačku na mapi ili ručno unesite koordinate. Ručni unos
            radi i bez učitanih pločica mape.
          </Typography>
          <LocationPickerMap
            latitude={parseCoordinate(values.latitude)}
            longitude={parseCoordinate(values.longitude)}
            onSelect={(latitude, longitude) => {
              update("latitude", String(latitude));
              update("longitude", String(longitude));
            }}
          />
        </Grid>
        <Grid size={{ xs: 12 }}>
          <FormControl
            error={Boolean(errors.targetSpeciesIds)}
            fullWidth
            required
          >
            <InputLabel id="target-species-label">Ciljne vrste riba</InputLabel>
            <Select
              label="Ciljne vrste riba"
              labelId="target-species-label"
              multiple
              disabled={catalogUnavailable || isSaving}
              aria-describedby="target-species-helper"
              aria-invalid={Boolean(errors.targetSpeciesIds)}
              onChange={(event) => {
                const selected = event.target.value;
                update(
                  "targetSpeciesIds",
                  typeof selected === "string" ? selected.split(",") : selected,
                );
              }}
              renderValue={(selected) =>
                speciesOptions
                  .filter((species) => selected.includes(species.id))
                  .map((species) => species.name)
                  .join(", ")
              }
              value={values.targetSpeciesIds}
            >
              {speciesOptions.map((species) => (
                <MenuItem key={species.id} value={species.id}>
                  <Checkbox
                    checked={values.targetSpeciesIds.includes(species.id)}
                  />
                  {species.name}
                </MenuItem>
              ))}
            </Select>
            <FormHelperText id="target-species-helper">
              {errors.targetSpeciesIds ?? "Izaberi jednu ili više vrsta."}
            </FormHelperText>
          </FormControl>
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <TextField
            fullWidth
            error={Boolean(errors.recommendedSeason)}
            helperText={errors.recommendedSeason}
            label="Preporučena sezona"
            onChange={(event) =>
              update("recommendedSeason", event.target.value)
            }
            required
            slotProps={{ htmlInput: { list: "location-seasons" } }}
            value={values.recommendedSeason}
          />
          <datalist id="location-seasons">
            {["Proleće", "Leto", "Jesen", "Zima", "Tokom cele godine"].map(
              (value) => (
                <option key={value} value={value} />
              ),
            )}
          </datalist>
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <TextField
            fullWidth
            error={Boolean(errors.recommendedTimeOfDay)}
            helperText={errors.recommendedTimeOfDay}
            label="Preporučeno doba dana"
            onChange={(event) =>
              update("recommendedTimeOfDay", event.target.value)
            }
            required
            slotProps={{ htmlInput: { list: "location-times" } }}
            value={values.recommendedTimeOfDay}
          />
          <datalist id="location-times">
            {["Jutro", "Podne", "Veče", "Noć", "Tokom celog dana"].map(
              (value) => (
                <option key={value} value={value} />
              ),
            )}
          </datalist>
        </Grid>
        <Grid size={{ xs: 12, md: 4 }}>
          <TextField
            fullWidth
            error={Boolean(errors.durationMinutes)}
            helperText={errors.durationMinutes}
            label="Trajanje (minuti)"
            onChange={(event) => update("durationMinutes", event.target.value)}
            required
            type="number"
            value={values.durationMinutes}
          />
        </Grid>
        <Grid size={{ xs: 12, md: 4 }}>
          <TextField
            fullWidth
            label="Težina ribolova"
            onChange={(event) =>
              update("difficulty", event.target.value as LocationDifficulty)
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
              update("recommendedFisherCount", event.target.value)
            }
            required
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
            onChange={(event) => update("equipmentBait", event.target.value)}
            multiline
            minRows={2}
            required
            value={values.equipmentBait}
          />
        </Grid>
        <Grid size={{ xs: 12 }}>
          <TextField
            fullWidth
            error={Boolean(errors.techniqueSteps)}
            helperText={errors.techniqueSteps}
            label="Koraci i tehnika ribolova"
            onChange={(event) => update("techniqueSteps", event.target.value)}
            multiline
            minRows={3}
            required
            value={values.techniqueSteps}
          />
        </Grid>
        <Grid size={{ xs: 12 }}>
          <Typography sx={{ fontWeight: 600, mb: 0.5 }}>
            Dodatne oznake
          </Typography>
          <Stack sx={{ flexDirection: "row", flexWrap: "wrap", gap: 0.5 }}>
            {tagOptions.map(({ code, label }) => (
              <FormControlLabel
                control={
                  <Checkbox
                    checked={values.tags.includes(code)}
                    onChange={(event) =>
                      update(
                        "tags",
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
          {errors.tags && <FormHelperText error>{errors.tags}</FormHelperText>}
        </Grid>
        <Grid size={{ xs: 12 }}>
          <Button
            aria-describedby={errors.image ? "location-image-error" : undefined}
            aria-invalid={Boolean(errors.image)}
            component="label"
            variant="outlined"
          >
            {values.image ? "Zameni izabranu sliku" : "Izaberi sliku lokacije"}
            <input
              accept={imageAccept}
              hidden
              onChange={handleImageChange}
              required={requireImage && !values.image}
              type="file"
            />
          </Button>
          <Typography
            id={errors.image ? "location-image-error" : undefined}
            color={errors.image ? "error" : "text.secondary"}
            sx={{ ml: 1 }}
          >
            {errors.image ??
              (values.image
                ? `${values.image.name} · ${(values.image.size / 1024).toFixed(0)} KB`
                : requireImage
                  ? `Slika je obavezna za objavu. ${imageHint}`
                  : `Sliku možete zameniti. ${imageHint}`)}
          </Typography>
          {values.image && !errors.image ? (
            <ImagePreview image={values.image} />
          ) : !values.image && existingImageUrl ? (
            <Box
              component="img"
              src={existingImageUrl}
              alt="Trenutna slika lokacije"
              sx={{
                display: "block",
                mt: 2,
                maxWidth: "100%",
                maxHeight: 240,
                objectFit: "contain",
              }}
            />
          ) : null}
        </Grid>
      </Grid>
      <Stack
        sx={{
          alignItems: "center",
          flexDirection: "row",
          justifyContent: "flex-end",
          mt: 3,
        }}
      >
        {onCancel && (
          <Button disabled={isSaving} onClick={onCancel} size="large">
            Otkaži
          </Button>
        )}
        <Button
          disabled={isSaving || catalogUnavailable}
          size="large"
          type="submit"
          variant="contained"
        >
          {isSaving
            ? "Čuvanje…"
            : requireImage
              ? "Objavi lokaciju"
              : "Sačuvaj izmene"}
        </Button>
      </Stack>
    </Box>
  );
}
