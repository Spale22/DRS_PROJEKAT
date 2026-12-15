import { useEffect, useRef } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import type { FishingLocation } from '../../features/locations/locationTypes'

const serbia: L.LatLngBoundsExpression = [[42.2, 18.8], [46.2, 23.0]]

export function LocationsMap({ locations, selectedId, onSelect }: {
  locations: FishingLocation[]
  selectedId?: string
  onSelect: (id: string) => void
}) {
  const containerRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<L.Map | null>(null)
  const markersRef = useRef(new Map<string, L.CircleMarker>())
  const onSelectRef = useRef(onSelect)

  useEffect(() => {
    onSelectRef.current = onSelect
  }, [onSelect])

  useEffect(() => {
    const map = L.map(containerRef.current!, { scrollWheelZoom: false }).fitBounds(serbia)
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map)
    mapRef.current = map
    return () => {
      map.remove()
      mapRef.current = null
    }
  }, [])

  useEffect(() => {
    const map = mapRef.current!
    const markers = markersRef.current
    const group = L.layerGroup().addTo(map)

    for (const location of locations) {
      // textContent, da naziv koji unese korisnik ne bude protumačen kao HTML.
      const label = document.createElement('span')
      label.textContent = location.name
      const marker = L.circleMarker([location.latitude, location.longitude], { weight: 2, color: '#fff', fillOpacity: 1 })
        .bindTooltip(label)
        .on('click', () => onSelectRef.current(location.id))
        .addTo(group)
      markers.set(location.id, marker)
    }
    map.fitBounds(L.latLngBounds(serbia as L.LatLngTuple[]).extend(locations.map((l) => [l.latitude, l.longitude] as L.LatLngTuple)))

    return () => {
      group.remove()
      markers.clear()
    }
  }, [locations])

  useEffect(() => {
    markersRef.current.forEach((marker, id) => {
      const selected = id === selectedId
      marker.setRadius(selected ? 11 : 7).setStyle({ fillColor: selected ? '#d9480f' : '#0c7c59' })
      if (selected) marker.bringToFront()
    })
  }, [locations, selectedId])

  return (
  <div
    ref={containerRef}
    className="real-map"
    style={{ height: 420, isolation: 'isolate' }}
    aria-label="Mapa Srbije sa ribolovnim lokacijama"
  />
)
}
