import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowDown,
  ArrowRight,
  Compass,
  Fish,
  MapPin,
  Star,
  Wind,
  Waves,
} from "lucide-react";
import { useAuth } from "../auth/authContext";
import { mayWriteCatches } from "../catches/catchConfig";
import { toFishingLocation } from "../locations/locationsApi";
import { formatCoordinates } from "../locations/locationCoordinates";
import { useLocations } from "../locations/useLocationsApi";
import { SiteFooter, SiteHeader } from "../../shared/layout/SiteChrome";
import { SectionIntro } from "../../shared/layout/ContentHeading";
import { LocationsMap } from "../../shared/map/LocationsMap";

export function HomeContent({
  onOpenDetails,
}: {
  onOpenDetails: (id: string) => void;
}) {
  const auth = useAuth();
  const [selected, setSelected] = useState<string>();
  const pageRef = useRef<HTMLDivElement>(null);
  const cards = useRef(new Map<string, HTMLElement>());
  const locationsQuery = useLocations(
    auth.client,
    "",
    "",
    1,
    auth.status === "authenticated",
  );
  const locations = useMemo(
    () => (locationsQuery.data?.items ?? []).map(toFishingLocation),
    [locationsQuery.data?.items],
  );
  const active = locations.find((spot) => spot.id === selected) ?? locations[0];

  useLayoutEffect(() => {
    const page = pageRef.current;
    const header = page?.querySelector<HTMLElement>(".angler-header");
    if (!page || !header) return;
    const update = () =>
      page.style.setProperty(
        "--home-header-height",
        `${header.offsetHeight}px`,
      );
    update();
    const observer = new ResizeObserver(update);
    observer.observe(header);
    return () => observer.disconnect();
  }, []);

  function selectOnMap(id: string) {
    setSelected(id);
    cards.current.get(id)?.scrollIntoView({
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "auto"
        : "smooth",
      block: "center",
    });
  }

  return (
    <div className="angler-page" ref={pageRef}>
      <SiteHeader />

      <main id="main">
        <section className="angler-hero">
          <div className="hero-copy">
            <div className="eyebrow">
              <span className="eyebrow-line" /> ZA ONE KOJI ZNAJU DA SAČEKAJU
            </div>
            <h1>
              Svako dobro mesto
              <br />
              ima <em>svoju priču.</em>
            </h1>
            <p>
              Otkrijte ribolovne lokacije, iskustva ljudi kraj vode i ulove
              vredne pamćenja.
            </p>
            <Link className="hero-link" to="/locations">
              Istraži lokacije <ArrowDown size={16} />
            </Link>
          </div>
          <div
            className="hero-photo"
            role="img"
            aria-label="Jutarnja izmaglica iznad mirne vode"
          >
            <div className="photo-caption">
              <span>01 / 03</span>
              <span>Jutro na jezeru · 06:12</span>
            </div>
            <div className="photo-mark">
              DOBRO MESTO.
              <br />
              <i>PRAVI TRENUTAK.</i>
            </div>
          </div>
          <div className="hero-aside">
            <span className="aside-rule" />
            <span>
              BELEŽIMO
              <br />
              VODE SRBIJE
            </span>
            <span>01 — 03</span>
          </div>
        </section>

        <section className="explorer" id="lokacije">
          <SectionIntro
            eyebrow="Teren, iz prve ruke"
            title={
              <>
                Pronađi svoj <em>kutak.</em>
              </>
            }
          />
          {auth.status === "checking" && (
            <p role="status">Proveravamo prijavu…</p>
          )}
          {auth.status === "anonymous" && (
            <p>
              Za pregled lokacija <Link className="inline-account-link" to="/login">prijavi se</Link>.
            </p>
          )}
          {auth.status === "unavailable" && (
            <p role="alert">
              Sesija trenutno nije dostupna.{" "}
              <button onClick={() => void auth.reload()}>Pokušaj ponovo</button>
            </p>
          )}
          {auth.status === "authenticated" && locationsQuery.isPending && (
            <p role="status">Učitavanje lokacija…</p>
          )}
          {auth.status === "authenticated" && locationsQuery.isError && (
            <p role="alert">
              Lokacije trenutno nisu dostupne.{" "}
              <button onClick={() => void locationsQuery.refetch()}>
                Pokušaj ponovo
              </button>
            </p>
          )}
          {auth.status === "authenticated" &&
            locationsQuery.isSuccess &&
            locations.length === 0 && <p>Još nema objavljenih lokacija.</p>}
          {auth.status === "authenticated" && locations.length > 0 && (
            <div className="explorer-grid">
              <div className="spot-column">
                <div className="spot-list">
                  {locations.map((spot) => (
                    <article
                      key={spot.id}
                      ref={(element) => {
                        if (element) cards.current.set(spot.id, element);
                        else cards.current.delete(spot.id);
                      }}
                      className={`spot-card ${active?.id === spot.id ? "selected" : ""}`}
                    >
                      <button
                        className="spot-select"
                        onClick={() => setSelected(spot.id)}
                        aria-label={`Prikaži ${spot.name}`}
                      >
                        <span
                          className={`spot-image location-art ${spot.waterType === "Reka" ? "location-art-river" : ""}`}
                          style={
                            spot.imagePreviewUrl
                              ? {
                                  backgroundImage: `url("${spot.imagePreviewUrl}")`,
                                }
                              : undefined
                          }
                        />
                        <span className="spot-info">
                          <span className="spot-tag">{spot.waterType}</span>
                          <strong>{spot.name}</strong>
                          <span className="spot-region">
                            <MapPin size={13} />
                            {spot.recommendedSeason} ·{" "}
                            {spot.recommendedTimeOfDay}
                          </span>
                          <span className="spot-meta">
                            <span>
                              <Star size={13} fill="currentColor" />{" "}
                              {spot.ratingCount
                                ? `${spot.rating.toFixed(1)} (${spot.ratingCount})`
                                : "Bez ocena"}
                            </span>
                            <span>{spot.targetSpecies.join(" · ")}</span>
                          </span>
                        </span>
                      </button>
                    </article>
                  ))}
                </div>
                <Link to="/locations">Pregledaj sve lokacije i detalje</Link>
              </div>
              <div className="map-panel">
                <div className="map-topline">
                  <span>
                    <Compass size={15} /> MAPA RIBOLOVNIH MESTA
                  </span>
                  <span>{locations.length} LOKACIJA NA OVOJ STRANICI</span>
                </div>
                <LocationsMap
                  locations={locations}
                  selectedId={active?.id}
                  onSelect={selectOnMap}
                />
                {active && (
                  <div className="map-selected">
                    <Waves size={18} />
                    <div>
                      <small>IZABRANO MESTO</small>
                      <strong>{active.name}</strong>
                      <span>
                        {formatCoordinates(active.latitude, active.longitude)}
                      </span>
                    </div>
                    <button
                      aria-label="Detalji lokacije"
                      onClick={() => onOpenDetails(active.id)}
                    >
                      <ArrowRight size={19} />
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}
        </section>

        <section className="field-notes" id="dnevnik">
          <div id="community-note">
            <SectionIntro
              eyebrow="Dnevnik kraj vode"
              title={
                <>
                  Više od mesta.
                  <br />
                  <em>Trenuci koje nosiš.</em>
                </>
              }
              description="Ulovi, beleške i uslovi sa terena — složeni u jedan pregledan dnevnik."
            />
          </div>
          <div className="field-cards">
            <article className="forecast-card" id="prognoza">
              <div className="mini-label">
                <Wind size={14} /> USLOVI NA VODI
              </div>
              <h3>Prognoza</h3>
              <p>
                <Link to="/forecast">Pogledaj prognozu za ribolov</Link>
              </p>
            </article>
            <article className="catch-card">
              <div className="mini-label">
                <Fish size={14} /> IZ DNEVNIKA
              </div>
              <h3>Dnevnik ulova</h3>
              <p>
                {mayWriteCatches(auth.user?.role) ? (
                  <Link to="/catches">Otvori svoj dnevnik ulova</Link>
                ) : (
                  <Link to="/locations">
                    Pogledaj ulove i rekorde na lokacijama
                  </Link>
                )}
              </p>
            </article>
          </div>
        </section>
      </main>
      <SiteFooter />
    </div>
  );
}
