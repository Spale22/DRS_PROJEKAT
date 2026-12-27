import { useEffect, useRef, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Box, Button, Stack, Typography } from "@mui/material";
import { Camera } from "lucide-react";
import { ApiError } from "../../shared/api/client";
import { authorKeys } from "../../shared/queryKeys";
import { useAuth } from "./authContext";

const maxBytes = 5 * 1024 * 1024;
const imageTypes = ["image/jpeg", "image/png", "image/webp"];

function ImagePreview({
  image,
  alt,
  avatar = false,
}: {
  image: Blob;
  alt: string;
  avatar?: boolean;
}) {
  const element = useRef<HTMLImageElement>(null);
  useEffect(() => {
    const url = URL.createObjectURL(image);
    if (element.current) element.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [image]);
  return (
    <Box
      component="img"
      ref={element}
      alt={alt}
      sx={{
        width: avatar ? 80 : 144,
        height: avatar ? 80 : 144,
        objectFit: "cover",
        borderRadius: avatar ? "50%" : 3,
      }}
    />
  );
}

export function ProfileImageForm({
  identity,
  showControls = true,
  locked = false,
  onBusyChange,
  onFileChange,
}: {
  identity?: ReactNode;
  showControls?: boolean;
  locked?: boolean;
  onBusyChange?: (busy: boolean) => void;
  onFileChange?: (selected: boolean) => void;
}) {
  const { client, user, sessionKey, busy } = useAuth();
  const cache = useQueryClient();
  const key = ["me-image", user?.id, sessionKey];
  const path = `/api/v1/users/${user?.id}/image`;
  const [file, setFile] = useState<File | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const operation = useRef<AbortController | null>(null);
  const running = useRef(false);
  useEffect(() => () => operation.current?.abort(), []);

  const image = useQuery({
    queryKey: key,
    retry: false,
    refetchOnWindowFocus: false,
    queryFn: async ({ signal }) => {
      try {
        const blob = await client.requestBlob(path, { signal });
        if (
          !imageTypes.includes(blob.type) ||
          !blob.size ||
          blob.size > maxBytes
        ) {
          throw new ApiError(
            "Server je vratio neispravnu sliku.",
            502,
            "invalid_response",
          );
        }
        return blob;
      } catch (failure) {
        if (failure instanceof ApiError && failure.status === 404) return null;
        throw failure;
      }
    },
  });
  const canEdit = user?.role === "fisher" || user?.role === "author";
  const disabled =
    busy ||
    locked ||
    pending ||
    image.isPending ||
    image.isError ||
    image.isFetching;

  function choose(selected: File | null) {
    setSuccess("");
    setError("");
    setFile(null);
    onFileChange?.(false);
    if (!selected) return;
    if (
      !imageTypes.includes(selected.type) ||
      !selected.size ||
      selected.size > maxBytes
    ) {
      setError("Izaberite JPEG, PNG ili WebP sliku do 5 MiB.");
      if (input.current) input.current.value = "";
      return;
    }
    setFile(selected);
    onFileChange?.(true);
  }

  async function save(remove: boolean) {
    if (running.current || disabled || !canEdit || (!remove && !file)) return;
    running.current = true;
    onBusyChange?.(true);
    setPending(true);
    setError("");
    setSuccess("");
    const controller = new AbortController();
    operation.current = controller;
    try {
      await cache.cancelQueries({ queryKey: key });
      const form = new FormData();
      if (file && !remove) form.append("image", file);
      const result = await client.request("/api/v1/me/image", {
        method: remove ? "DELETE" : "PUT",
        signal: controller.signal,
        ...(remove ? {} : { body: form }),
      });
      if (controller.signal.aborted) return;
      if (
        !result ||
        typeof result !== "object" ||
        !("image_url" in result) ||
        result.image_url !== (remove ? null : path)
      ) {
        throw new ApiError(
          "Promena slike nije potvrđena. Proverite profil pre ponavljanja.",
          502,
          "invalid_response",
        );
      }
      setFile(null);
      onFileChange?.(false);
      if (input.current) input.current.value = "";
      setSuccess(
        remove ? "Profilna slika je uklonjena." : "Profilna slika je sačuvana.",
      );
      if (user?.role === "author")
        void cache.invalidateQueries({ queryKey: authorKeys.profile(user.id) });
      if (remove) cache.setQueryData(key, null);
      else await cache.invalidateQueries({ queryKey: key });
    } catch (failure) {
      if (controller.signal.aborted) return;
      const uncertain =
        !(failure instanceof ApiError) ||
        [0, 502, 503].includes(failure.status);
      setError(
        uncertain
          ? "Promena slike nije potvrđena. Osvežite prikaz pre ponovnog pokušaja."
          : (failure.fields.image ?? failure.message),
      );
    } finally {
      running.current = false;
      if (!controller.signal.aborted) {
        setPending(false);
        onBusyChange?.(false);
      }
    }
  }

  return (
    <Box
      component="section"
      aria-label={identity ? "Profilna slika" : undefined}
      aria-labelledby={identity ? undefined : "profile-image-heading"}
      aria-busy={pending}
    >
      <Stack spacing={2}>
        {!identity && (
          <Typography id="profile-image-heading" component="h2" variant="h6">
            Profilna slika
          </Typography>
        )}
        <Stack
          direction="row"
          spacing={2}
          sx={{ alignItems: "center", flexWrap: "wrap" }}
        >
          {image.isPending ? (
            <Typography role="status">Učitavanje slike…</Typography>
          ) : image.isError ? null : image.data ? (
            <ImagePreview
              image={image.data}
              alt="Sačuvana profilna slika"
              avatar
            />
          ) : (
            <Stack spacing={1}>
              <Box
                aria-hidden="true"
                sx={{
                  display: "grid",
                  placeItems: "center",
                  width: 80,
                  height: 80,
                  borderRadius: "50%",
                  bgcolor: "var(--app-section)",
                  color: "primary.main",
                  fontFamily: "Georgia, serif",
                  fontSize: 28,
                }}
              >
                {user?.first_name.charAt(0)}
                {user?.last_name.charAt(0)}
              </Box>
              {!identity && <Typography>Nemate profilnu sliku.</Typography>}
            </Stack>
          )}
          {identity}
        </Stack>
        {image.isError && (
          <Alert
            severity={
              image.error instanceof ApiError && image.error.status === 503
                ? "info"
                : "error"
            }
            action={
              <Button
                disabled={pending || busy || image.isFetching}
                onClick={() => {
                  setError("");
                  setSuccess("");
                  void image.refetch();
                }}
              >
                Osveži prikaz slike
              </Button>
            }
          >
            Profilna slika trenutno nije dostupna. Pokušajte kasnije.
          </Alert>
        )}
        {error && <Alert severity="error">{error}</Alert>}
        {success && <Alert severity="success">{success}</Alert>}
        {!image.isError && (!identity || error) && (
          <Button
            disabled={pending || busy || image.isFetching}
            onClick={() => {
              setError("");
              setSuccess("");
              void image.refetch();
            }}
          >
            Osveži prikaz slike
          </Button>
        )}
        {canEdit && showControls && (
          <>
            {(!identity || file) && (
              <Typography variant="body2">
                JPEG, PNG ili WebP, do 5 MiB i 4096 × 4096 piksela.
              </Typography>
            )}
            <Button
              component="label"
              variant="outlined"
              disabled={disabled}
              startIcon={<Camera size={16} />}
              sx={{
                alignSelf: identity ? "flex-start" : undefined,
                borderRadius: 99,
                textTransform: "none",
                "&:focus-within": {
                  outline: "2px solid",
                  outlineColor: "primary.dark",
                  outlineOffset: 2,
                },
              }}
            >
              {identity ? "Promeni sliku" : "Izaberite profilnu sliku"}
              <Box
                component="input"
                ref={input}
                id="profile-image-file"
                type="file"
                accept={imageTypes.join(",")}
                aria-label="Izaberite profilnu sliku"
                disabled={disabled}
                onChange={(event) => choose(event.target.files?.[0] ?? null)}
                sx={{
                  position: "absolute",
                  width: "1px",
                  height: "1px",
                  clipPath: "inset(50%)",
                  overflow: "hidden",
                }}
              />
            </Button>
            {file && (
              <>
                <Typography>{file.name} — pregled pre čuvanja</Typography>
                <ImagePreview image={file} alt="Pregled izabrane slike" />
                <Typography variant="body2">
                  Izabrana slika zamenjuje sačuvanu tek kada kliknete „Sačuvaj
                  sliku“.
                </Typography>
                <Button
                  disabled={disabled}
                  onClick={() => {
                    choose(null);
                    if (input.current) input.current.value = "";
                  }}
                >
                  Odustani od izbora
                </Button>
              </>
            )}
            {(!identity || file || image.data) && (
              <Stack
                direction="row"
                spacing={2}
                useFlexGap
                sx={{ flexWrap: "wrap" }}
              >
                {(!identity || file) && (
                  <Button
                    variant="contained"
                    disabled={disabled || !file}
                    onClick={() => void save(false)}
                  >
                    {pending ? "Obrada slike…" : "Sačuvaj sliku"}
                  </Button>
                )}
                {(!identity || image.data) && (
                  <Button
                    color="error"
                    disabled={disabled || !image.data}
                    onClick={() => void save(true)}
                  >
                    Ukloni sliku
                  </Button>
                )}
              </Stack>
            )}
          </>
        )}
      </Stack>
    </Box>
  );
}
