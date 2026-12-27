import { useQuery } from "@tanstack/react-query";
import { Box, Button, Typography } from "@mui/material";
import { useAuth } from "../auth/authContext";
import { ApiError } from "../../shared/api/client";
import { imageError } from "../../shared/imagePolicy";
import { catchKeys } from "../../shared/queryKeys";
import { useImagePreview } from "../../shared/useImagePreview";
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
  const element = useImagePreview(image);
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
  const path = item.image_url;
  const image = useQuery({
    queryKey: catchKeys.image(item.id, sessionKey),
    enabled: !!path,
    retry: false,
    retryOnMount: false,
    // Share the private blob only while the photo is on screen.
    gcTime: 0,
    staleTime: Infinity,
    queryFn: async ({ signal }) => {
      const blob = await client.requestBlob(path!, { signal });
      if (imageError(blob))
        throw new ApiError(
          "Slika ulova nije ispravna.",
          502,
          "invalid_response",
        );
      return blob;
    },
  });

  if (!path) return null;
  if (image.isError)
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
          onClick={() => void image.refetch()}
        >
          Pokušaj ponovo
        </Button>
      </Box>
    );
  if (!image.data)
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
      image={image.data}
      alt={`Slika ulova: ${item.species_name}`}
      thumbnail={thumbnail}
    />
  );
}
