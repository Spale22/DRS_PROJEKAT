import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { appConfig } from "../../app/config";
import { colors } from "../../shared/theme/colors";

export function LocationPickerMap({
  latitude,
  longitude,
  onSelect,
}: {
  latitude: number | null;
  longitude: number | null;
  onSelect: (latitude: number, longitude: number) => void;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markerRef = useRef<L.CircleMarker | null>(null);
  const onSelectRef = useRef(onSelect);

  useEffect(() => {
    onSelectRef.current = onSelect;
  }, [onSelect]);

  useEffect(() => {
    const map = L.map(containerRef.current!, {
      scrollWheelZoom: false,
    }).setView([44, 21], 6);
    const { url, maxZoom, attribution } = appConfig.map.tiles;
    L.tileLayer(url, { maxZoom, attribution }).addTo(map);
    map.on("click", (event: L.LeafletMouseEvent) => {
      const { lat, lng } = event.latlng.wrap();
      onSelectRef.current(Number(lat.toFixed(6)), Number(lng.toFixed(6)));
    });
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      markerRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (
      latitude === null ||
      longitude === null ||
      Math.abs(latitude) > 90 ||
      Math.abs(longitude) > 180
    ) {
      markerRef.current?.remove();
      markerRef.current = null;
      return;
    }
    if (markerRef.current) markerRef.current.setLatLng([latitude, longitude]);
    else
      markerRef.current = L.circleMarker([latitude, longitude], {
        radius: 8,
        color: colors.primary,
        fillColor: colors.primary,
      }).addTo(map);
    if (!map.getBounds().contains([latitude, longitude]))
      map.panTo([latitude, longitude]);
  }, [latitude, longitude]);

  return (
    <div
      ref={containerRef}
      style={{ height: 300, isolation: "isolate" }}
      aria-label="Mapa za izbor lokacije"
    />
  );
}
