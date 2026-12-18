import { useState } from 'react'
import { LocationsMap } from '../../shared/map/LocationsMap'
import type { FishingLocation } from '../locations/locationTypes'
import { useFilteredLocations } from '../locations/useFilteredLocations'
import { Link } from 'react-router-dom'
import { ArrowDown, ArrowRight, Bookmark, Compass, Fish, MapPin, Search, SlidersHorizontal, Star, Wind, Waves } from 'lucide-react'
import { SiteFooter, SiteHeader } from '../../shared/layout/SiteChrome'
import { AuthorAction } from '../auth/AuthNavigation'

const filters = ['Sve lokacije', 'Jezero', 'Reka']

export function HomeContent({ locations, favorites, onToggleFavorite, onOpenDetails }: {
  locations: FishingLocation[]
  favorites: string[]
  onToggleFavorite: (id: string) => void
  onOpenDetails: (location: FishingLocation) => void
}) {
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState(filters[0])
  const [selected, setSelected] = useState(locations[0]?.id)
  const filtered = useFilteredLocations(locations, query, filter, filters[0])
  const active = locations.find((spot) => spot.id === selected) ?? locations[0]

  return (
    <div className="angler-page">
      <SiteHeader current="home" action={<AuthorAction />} />
      <div className="notice-strip"><span className="notice-dot" /> Zajednica ribolovaca koji dele dobra mesta <span>·</span> <span>Podaci u ovom prikazu su demonstracioni</span></div>

      <main id="main">
        <section className="angler-hero">
          <div className="hero-copy">
            <div className="eyebrow"><span className="eyebrow-line" /> ZA ONE KOJI ZNAJU DA SAČEKAJU</div>
            <h1>Svako dobro mesto<br />ima <em>svoju priču.</em></h1>
            <p>Otkrijte ribolovne lokacije, iskustva ljudi kraj vode i ulove vredne pamćenja.</p>
            <Link className="hero-link" to="/lokacije">Istraži lokacije <ArrowDown size={16} /></Link>
          </div>
          <div className="hero-photo" role="img" aria-label="Jutarnja izmaglica iznad mirne vode">
            <div className="photo-caption"><span>01 / 03</span><span>Jutro na jezeru · 06:12</span></div>
            <div className="photo-mark">DOBRO MESTO.<br /><i>PRAVI TRENUTAK.</i></div>
          </div>
          <div className="hero-aside"><span className="aside-rule" /><span>BELEŽIMO<br />VODE SRBIJE</span><span>01 — 03</span></div>
        </section>

        <section className="explorer" id="lokacije">
          <div className="section-heading"><div><div className="eyebrow"><span className="eyebrow-line" /> TEREN, IZ PRVE RUKE</div><h2>Pronađi svoj <em>kutak.</em></h2></div><span className="sample-label">UZORAK LOKACIJA</span></div>
          <div className="explorer-grid">
            <div className="spot-column">
              <label className="search-box"><Search size={18} /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Pretraži mesto, vodu ili vrstu ribe" /><SlidersHorizontal size={17} /></label>
              <div className="filter-row" aria-label="Filtriraj lokacije">{filters.map((option) => <button key={option} className={filter === option ? 'filter-pill active' : 'filter-pill'} onClick={() => setFilter(option)}>{option}</button>)}<span className="spot-count">{filtered.length} mesta</span></div>
              <div className="spot-list">
                {filtered.map((spot) => (
                  <article key={spot.id} className={`spot-card ${selected === spot.id ? 'selected' : ''}`}>
                    <button className="spot-select" onClick={() => setSelected(spot.id)} aria-label={`Prikaži ${spot.name}`}>
                      <span
                        className={`spot-image location-art ${spot.waterType === 'Reka' ? 'location-art-river' : ''}`}
                        style={spot.imagePreviewUrl ? { backgroundImage: `url("${spot.imagePreviewUrl}")` } : undefined}
                      />
                      <span className="spot-info"><span className="spot-tag">{spot.waterType}</span><strong>{spot.name}</strong><span className="spot-region"><MapPin size={13} />{spot.recommendedSeason} · {spot.recommendedTimeOfDay}</span><span className="spot-meta"><span><Star size={13} fill="currentColor" /> {spot.ratingCount ? `${spot.rating.toFixed(1)} (${spot.ratingCount})` : 'Bez ocena'}</span><span>{spot.targetSpecies.join(' · ')}</span></span></span>
                    </button>
                    <button className="save-button" onClick={() => onToggleFavorite(spot.id)} aria-label={favorites.includes(spot.id) ? 'Ukloni iz sačuvanih' : 'Sačuvaj lokaciju'}><Bookmark size={17} fill={favorites.includes(spot.id) ? 'currentColor' : 'none'} /></button>
                  </article>
                ))}
                {filtered.length === 0 && <div className="empty-spots">Nema mesta za ovaj filter. Pokušajte drugi naziv ili tip vode.</div>}
              </div>
              <div className="demo-note">Sačuvana mesta se pamte samo dok je ova stranica otvorena.</div>
            </div>
            <div className="map-panel">
              <div className="map-topline"><span><Compass size={15} /> MAPA RIBOLOVNIH MESTA</span><span>{locations.length} LOKACIJA</span></div>
              <LocationsMap locations={locations} selectedId={active?.id} onSelect={setSelected} />
              {active && <div className="map-selected"><Waves size={18} /><div><small>IZABRANO MESTO</small><strong>{active.name}</strong><span>{active.latitude.toFixed(3)}, {active.longitude.toFixed(3)}</span></div><button aria-label="Detalji lokacije" onClick={() => onOpenDetails(active)}>
  <ArrowRight size={19} />
</button></div>}
            </div>
          </div>
        </section>

        <section className="field-notes" id="dnevnik">
          <div id="community-note"><div className="eyebrow"><span className="eyebrow-line" /> DNEVNIK KRAJ VODE</div><h2>Više od mesta.<br /><em>Trenuci koje nosiš.</em></h2><p>Ulovi, beleške i uslovi sa terena — složeni u jedan pregledan dnevnik.</p><span className="sample-label">PRIKAZ DEMONSTRACIONIH PODATAKA</span></div>
          <div className="field-cards">
            <article className="forecast-card" id="prognoza"><div className="mini-label"><Wind size={14} /> USLOVI NA VODI <span>PRIMER</span></div><h3>Jutro kraj vode</h3><p>Ovaj izgled prikazuje prognozu kao koncept. Stvarni vremenski podaci nisu povezani.</p><div className="weather-metrics"><span><b>18°</b><small>temperatura*</small></span><span><b>6 km/h</b><small>vetar*</small></span><span><b>62%</b><small>povoljnost*</small></span></div><div className="heuristic-note">* Ilustrativne vrednosti — ne predstavljaju aktuelnu prognozu.</div></article>
            <article className="catch-card"><div className="mini-label"><Fish size={14} /> IZ DNEVNIKA <span>UZORAK</span></div><div className="catch-stat"><strong>8,4 <small>kg</small></strong><span>Primer rekordnog ulova<br />sa ove lokacije</span></div><div className="catch-footer"><span>Šaran · ilustrativni unos</span><span>maj 2026</span></div></article>
          </div>
        </section>
      </main>
      <SiteFooter />
    </div>
  )
}
