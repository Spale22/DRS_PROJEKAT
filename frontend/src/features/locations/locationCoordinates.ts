const coordinateFormat = new Intl.NumberFormat("sr-Latn-RS", {
  maximumFractionDigits: 6,
  useGrouping: false,
});

export function formatCoordinates(latitude: number, longitude: number): string {
  return `${coordinateFormat.format(latitude)} / ${coordinateFormat.format(longitude)}`;
}
