import { useEffect, useRef, useState } from "react";
import { Box, Button, Typography } from "@mui/material";
import { useAuth } from "../auth/authContext";
import { ApiError } from "../../shared/api/client";
import { imageError } from "./catchValidation";
import type { CatchRecord } from "./catchesApi";

export function ImagePreview({
  image,
  alt,
  thumbnail = false,
}: {
  image: Blob;
  alt: string;
  thumbnail?: boolean;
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
      sx={
        thumbnail
          ? {
              display: "block",
              width: "100%",
              height: "100%",
              minHeight: 0,
              objectFit: "cover",
            }
          : {
              display: "block",
              width: "100%",
              maxWidth: 320,
              maxHeight: 220,
              objectFit: "contain",
              borderRadius: 2,
            }
      }
    />
  );
}

export function CatchImage({
  item,
  thumbnail = false,
}: {
  item: CatchRecord;
  thumbnail?: boolean;
}) {
  const { client, sessionKey } = useAuth();
  const [image, setImage] = useState<Blob | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const path = item.image_url;

  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    void client
      .requestBlob(path, { signal: controller.signal })
      .then((blob) => {
        if (controller.signal.aborted) return;
        if (imageError(blob))
          throw new ApiError(
            "Slika ulova nije ispravna.",
            502,
            "invalid_response",
          );
        setImage(blob);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [client, path, sessionKey, attempt]);

  if (!path) return null;
  if (failed)
    return (
      <Box sx={thumbnail ? { px: 0.5, textAlign: "center" } : undefined}>
        <Typography variant={thumbnail ? "caption" : "body2"}>
          Slika nije dostupna.
        </Typography>
        <Button
          size="small"
          sx={
            thumbnail
              ? {
                  minWidth: 0,
                  p: 0.5,
                  fontSize: "0.68rem",
                  textTransform: "none",
                }
              : undefined
          }
          onClick={() => {
            setFailed(false);
            setImage(null);
            setAttempt((value) => value + 1);
          }}
        >
          Pokušaj ponovo
        </Button>
      </Box>
    );
  if (!image)
    return (
      <Typography
        role="status"
        variant={thumbnail ? "caption" : "body2"}
        sx={thumbnail ? { px: 0.5, textAlign: "center" } : undefined}
      >
        Učitavanje slike…
      </Typography>
    );
  return (
    <ImagePreview
      image={image}
      alt={`Slika ulova: ${item.species_name}`}
      thumbnail={thumbnail}
    />
  );
}
