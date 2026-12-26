export function LocationArtwork({
  name,
  waterType,
  large = false,
  imageUrl,
}: {
  name: string;
  waterType: string;
  large?: boolean;
  imageUrl?: string;
}) {
  return (
    <div
      aria-label={`Ilustracija lokacije ${name}`}
      className={`location-art ${waterType === "Reka" ? "location-art-river" : ""}`}
      role="img"
      style={{
        height: large ? 260 : 176,
        ...(imageUrl ? { backgroundImage: `url("${imageUrl}")` } : {}),
      }}
    />
  );
}
