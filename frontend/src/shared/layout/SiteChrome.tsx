import { useContext, type ReactNode } from "react";
import { Waves } from "lucide-react";
import { Link, NavLink } from "react-router-dom";
import { AuthNavigation } from "../../features/auth/AuthNavigation";
import { AuthContext } from "../../features/auth/authContext";
import { mayWriteCatches } from "../../features/catches/catchConfig";
import "./angler.css";

export function SiteHeader({ action }: { action?: ReactNode }) {
  const user = useContext(AuthContext)?.user;

  return (
    <>
      <a className="angler-skip" href="#main">
        Preskoči na sadržaj
      </a>
      <header className="angler-header">
        <Link to="/" className="angler-brand">
          <span className="brand-mark">
            <Waves size={19} />
          </span>
          <span>
            Kraj Vode<small>RIBOLOVAČKA ZAJEDNICA</small>
          </span>
        </Link>
        <nav aria-label="Glavna navigacija" className="angler-primary-nav">
          <NavLink to="/" end>
            Početna
          </NavLink>
          <NavLink to="/locations" end>
            Lokacije
          </NavLink>
          {mayWriteCatches(user?.role) && (
            <NavLink to="/catches" end>
              Dnevnik ulova
            </NavLink>
          )}
          <NavLink to="/forecast" end>
            Prognoza
          </NavLink>
          {user && (
            <NavLink to="/authors/top" end>
              Top autori
            </NavLink>
          )}
          {user?.role === "admin" && (
            <NavLink to="/admin/statistics" end>
              Statistika
            </NavLink>
          )}
        </nav>
        <div className="angler-header-actions">
          <AuthNavigation />
          {user && (
            <NavLink
              className="join-button profile-button"
              to="/profile"
              end
              aria-label={`Moj profil: ${user.first_name} ${user.last_name}`}
            >
              {user.first_name} {user.last_name}
            </NavLink>
          )}
          {action}
        </div>
      </header>
    </>
  );
}

export function SiteFooter() {
  const user = useContext(AuthContext)?.user;

  return (
    <footer className="angler-footer">
      <div className="angler-footer-content">
        <div className="angler-footer-about">
          <Link
            to="/"
            className="angler-brand"
            aria-label="Kraj Vode - početna stranica"
          >
            <span className="brand-mark">
              <Waves size={17} />
            </span>{" "}
            Kraj Vode
          </Link>
          <p>
            Za sve koji vole mir na vodi, dobra mesta i priče koje ostaju posle
            ribolova.
          </p>
        </div>
        <nav className="angler-footer-nav" aria-label="Navigacija u podnožju">
          <p className="angler-footer-label">Istraži</p>
          <Link to="/locations" aria-label="Lokacije - podnožje">
            Lokacije
          </Link>
          {mayWriteCatches(user?.role) && (
            <Link to="/catches" aria-label="Dnevnik ulova - podnožje">
              Dnevnik ulova
            </Link>
          )}
          <Link to="/forecast" aria-label="Prognoza - podnožje">
            Prognoza
          </Link>
        </nav>
        <div className="angler-footer-note">
          <p className="angler-footer-label">Zajedno kraj vode</p>
          <p>
            Otkrij novu lokaciju i podeli iskustva sa ribolovačkom zajednicom.
          </p>
        </div>
      </div>
      <div className="angler-footer-bottom">
        <span>Kraj Vode · Ribolovačka zajednica</span>
        <a href="#main">Na vrh ↑</a>
      </div>
    </footer>
  );
}
