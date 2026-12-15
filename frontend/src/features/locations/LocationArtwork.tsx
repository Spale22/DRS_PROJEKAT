export function LocationArtwork({
  name,
  waterType,
  large = false,
}: {
  name: string
  waterType: string
  large?: boolean
}) {
  return (
    <div
      aria-label={`Ilustracija lokacije ${name}`}
      className={`location-art ${waterType === 'Reka' ? 'location-art-river' : ''}`}
      role="img"
      style={{ height: large ? 260 : 176 }}
    />
  )
}
