import { useQuery } from "@tanstack/react-query";
import { locationImageVersionKey } from "../../shared/queryKeys";

export function LocationArtwork({
  locationId,
  name,
  waterType,
  large = false,
  imageUrl,
}: {
  locationId: string;
  name: string;
  waterType: string;
  large?: boolean;
  imageUrl?: string;
}) {
  const { data: version } = useQuery({
    queryKey: locationImageVersionKey(locationId),
    queryFn: () => 0,
    enabled: false,
    staleTime: Infinity,
  });
  const currentImage =
    imageUrl && version ? `${imageUrl}?v=${version}` : imageUrl;
  return (
    <div
      aria-label={`Ilustracija lokacije ${name}`}
      className={`location-art ${waterType === "Reka" ? "location-art-river" : ""}`}
      role="img"
      style={{
        height: large ? 260 : 176,
        ...(currentImage ? { backgroundImage: `url("${currentImage}")` } : {}),
      }}
    />
  );
}
