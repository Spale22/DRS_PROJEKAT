import { useEffect, useId, useRef, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  MenuItem,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { ApiError } from "../../shared/api/client";
import { useAuth } from "../auth/authContext";
import { imageAccept, imageError } from "../../shared/imagePolicy";
import { catchConfig, mayWriteCatches } from "./catchConfig";
import {
  catchFailure,
  createCatch,
  updateCatch,
  type CatchPatch,
  type CatchRecord,
} from "./catchesApi";
import { useCatchSpecies, useRefreshCatches } from "./catchQueries";
import {
  catchPayload,
  catchResolver,
  type CatchFormValues,
} from "./catchValidation";
import { CatchImage, ImagePreview } from "./CatchImage";

export type CatchLocation = { id: string; name: string };

function today() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

export function CatchEditor({
  location,
  item,
  onClose,
  onSaved,
}: {
  location: CatchLocation;
  item?: CatchRecord;
  onClose: () => void;
  onSaved: () => void;
}) {
  const titleId = useId();
  const formId = useId();
  const { client, busy, user } = useAuth();
  const species = useCatchSpecies();
  const options = species.data ?? [];
  const refresh = useRefreshCatches();
  const operation = useRef<AbortController | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [fileError, setFileError] = useState("");
  const [removeImage, setRemoveImage] = useState(false);
  const [error, setError] = useState("");
  const [uncertain, setUncertain] = useState(false);
  const [defaultValues] = useState<CatchFormValues>(() =>
    item
      ? {
          species_id: item.species_id,
          weight_kg: String(item.weight_kg),
          length_cm: String(item.length_cm),
          caught_on: item.caught_on,
        }
      : { species_id: "", weight_kg: "", length_cm: "", caught_on: today() },
  );
  const {
    register,
    control,
    handleSubmit,
    setError: fieldError,
    formState: { errors, isSubmitting },
  } = useForm<CatchFormValues>({
    resolver: catchResolver,
    defaultValues,
  });
  useEffect(() => () => operation.current?.abort(), []);

  const allowed =
    mayWriteCatches(user?.role) &&
    (!item || (item.can_edit && item.user_id === user?.id));
  const locked = busy || isSubmitting || uncertain || !allowed;

  function clearFile() {
    setFile(null);
    setFileError("");
    if (fileInput.current) fileInput.current.value = "";
  }
  function selectFile(selected: File | null) {
    setFile(null);
    setFileError("");
    if (!selected) return;
    const message = imageError(selected);
    if (message) {
      setFileError(message);
      if (fileInput.current) fileInput.current.value = "";
      return;
    }
    setRemoveImage(false);
    setFile(selected);
  }

  async function submit(values: CatchFormValues) {
    if (
      operation.current ||
      !allowed ||
      busy ||
      uncertain ||
      fileError ||
      !species.isSuccess
    )
      return;
    // React Hook Form can set isSubmitting before calling submit; the ref prevents duplicate requests.
    if (!options.some((option) => option.id === values.species_id)) {
      fieldError("species_id", {
        type: "validate",
        message: "Izabrana vrsta više nije dostupna.",
      });
      return;
    }
    const payload = catchPayload(values);
    const changes: CatchPatch = {};
    if (item) {
      if (payload.species_id !== item.species_id)
        changes.species_id = payload.species_id;
      if (payload.weight_kg !== item.weight_kg)
        changes.weight_kg = payload.weight_kg;
      if (payload.length_cm !== item.length_cm)
        changes.length_cm = payload.length_cm;
      if (payload.caught_on !== item.caught_on)
        changes.caught_on = payload.caught_on;
      if (removeImage) changes.remove_image = true;
      if (!Object.keys(changes).length && !file) {
        setError("Nema promena za čuvanje.");
        return;
      }
    }
    const controller = new AbortController();
    const replacedImageId = file ? item?.id : undefined;
    operation.current = controller;
    setError("");
    try {
      if (item)
        await updateCatch(client, item, changes, file, controller.signal);
      else
        await createCatch(
          client,
          location.id,
          payload,
          file,
          controller.signal,
        );
      refresh(location.id, replacedImageId);
      if (!controller.signal.aborted) onSaved();
    } catch (failure) {
      const result = catchFailure(failure);
      if (result.uncertain) refresh(location.id, replacedImageId);
      if (controller.signal.aborted) return;
      setError(result.message);
      setUncertain(result.uncertain);
      if (failure instanceof ApiError) {
        for (const name of [
          "species_id",
          "weight_kg",
          "length_cm",
          "caught_on",
        ] as const) {
          if (failure.fields[name])
            fieldError(name, { type: "server", message: failure.fields[name] });
        }
        if (failure.fields.image) setFileError(failure.fields.image);
      }
    } finally {
      operation.current = null;
    }
  }

  function field(name: "weight_kg" | "length_cm" | "caught_on", label: string) {
    const { ref, ...binding } = register(name);
    const isDate = name === "caught_on";
    return (
      <TextField
        {...binding}
        inputRef={ref}
        fullWidth
        required
        disabled={locked}
        label={label}
        type={isDate ? "date" : "text"}
        error={!!errors[name]}
        helperText={errors[name]?.message}
        slotProps={
          isDate
            ? {
                inputLabel: { shrink: true },
                htmlInput: {
                  min: catchConfig.minDate,
                  max: catchConfig.maxDate,
                },
              }
            : {
                htmlInput: {
                  inputMode: "decimal",
                  maxLength: catchConfig.measurementTextLimit,
                },
              }
        }
      />
    );
  }

  return (
    <Dialog
      open
      fullWidth
      maxWidth="sm"
      aria-labelledby={titleId}
      onClose={() => {
        if (!operation.current && !isSubmitting) onClose();
      }}
    >
      <DialogTitle id={titleId}>
        {item ? "Izmeni ulov" : "Dodaj ulov"}
      </DialogTitle>
      <DialogContent>
        <Stack
          component="form"
          id={formId}
          noValidate
          onSubmit={(event) => void handleSubmit(submit)(event)}
          spacing={2.5}
          sx={{ pt: 1 }}
        >
          <Typography color="text.secondary">
            Lokacija: {location.name}
          </Typography>
          {error && (
            <Alert severity={uncertain ? "warning" : "error"}>{error}</Alert>
          )}
          {species.isPending && (
            <Typography role="status">Učitavanje vrsta riba…</Typography>
          )}
          {species.isError && (
            <Alert
              severity="error"
              action={
                <Button onClick={() => void species.refetch()}>
                  Pokušaj ponovo
                </Button>
              }
            >
              Vrste riba nisu dostupne.
            </Alert>
          )}
          {species.isSuccess && species.data.length === 0 && (
            <Alert severity="info">Nema dostupnih vrsta riba.</Alert>
          )}
          {species.data && (
            <Controller
              name="species_id"
              control={control}
              render={({ field: { ref, ...binding } }) => (
                <TextField
                  {...binding}
                  inputRef={ref}
                  select
                  label="Vrsta ribe"
                  required
                  fullWidth
                  disabled={locked || species.isError}
                  error={!!errors.species_id}
                  helperText={errors.species_id?.message}
                >
                  <MenuItem value="">Izaberite vrstu ribe</MenuItem>
                  {options.map((option) => (
                    <MenuItem key={option.id} value={option.id}>
                      {option.name}
                    </MenuItem>
                  ))}
                </TextField>
              )}
            />
          )}
          {field("weight_kg", "Težina (kg)")}
          {field("length_cm", "Dužina (cm)")}
          {field("caught_on", "Datum ulova")}
          {item?.image_url && !removeImage && !file && (
            <CatchImage item={item} />
          )}
          {file && (
            <ImagePreview image={file} alt="Pregled izabrane slike ulova" />
          )}
          <Stack
            direction={{ xs: "column", sm: "row" }}
            spacing={1}
            sx={{ alignItems: "flex-start" }}
          >
            <Button
              component="label"
              role={undefined}
              tabIndex={-1}
              variant="outlined"
              disabled={locked}
              sx={{
                "&:focus-within": { outline: "2px solid", outlineOffset: 2 },
              }}
            >
              {item?.image_url ? "Zameni sliku" : "Izaberi sliku (opciono)"}
              <input
                ref={fileInput}
                aria-label="Slika ulova"
                type="file"
                accept={imageAccept}
                disabled={locked}
                style={{
                  position: "absolute",
                  width: 1,
                  height: 1,
                  clipPath: "inset(50%)",
                }}
                onChange={(event) =>
                  selectFile(event.target.files?.[0] ?? null)
                }
              />
            </Button>
            {file && (
              <Button disabled={locked} onClick={clearFile}>
                Odbaci novu sliku
              </Button>
            )}
            {item?.image_url && !file && (
              <Button
                disabled={locked}
                onClick={() => {
                  clearFile();
                  setRemoveImage((value) => !value);
                }}
              >
                {removeImage
                  ? "Zadrži postojeću sliku"
                  : "Ukloni postojeću sliku"}
              </Button>
            )}
          </Stack>
          {file && <Typography variant="body2">{file.name}</Typography>}
          {fileError && (
            <Alert
              severity="error"
              action={
                <Button onClick={clearFile} disabled={locked}>
                  Odbaci
                </Button>
              }
            >
              {fileError}
            </Alert>
          )}
          {removeImage && (
            <Typography variant="body2">
              Postojeća slika će biti uklonjena nakon čuvanja.
            </Typography>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button disabled={isSubmitting} onClick={onClose}>
          {uncertain ? "Zatvori" : "Odustani"}
        </Button>
        <Button
          type="submit"
          form={formId}
          variant="contained"
          disabled={
            locked || !!fileError || !species.isSuccess || !options.length
          }
        >
          {isSubmitting ? "Čuvanje…" : "Sačuvaj ulov"}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
