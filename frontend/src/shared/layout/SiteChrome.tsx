import { useContext, type ReactNode } from 'react'
import { Waves } from 'lucide-react'
import { Link, NavLink } from 'react-router-dom'
import { AuthNavigation } from '../../features/auth/AuthNavigation'
import { AuthContext } from '../../features/auth/authContext'
import { mayWriteCatches } from '../../features/catches/catchConfig'
import './angler.css'

export function SiteHeader({ action }: { action?: ReactNode }) {
  const user = useContext(AuthContext)?.user

  return (
    <>
      <a className="angler-skip" href="#main">Preskoči na sadržaj</a>
      <header className="angler-header">
        <Link to="/" className="angler-brand"><span className="brand-mark"><Waves size={19} /></span><span>Kraj Vode<small>RIBOLOVAČKA ZAJEDNICA</small></span></Link>
        <AuthNavigation />
        <div className="angler-header-menu">
          <nav aria-label="Glavna navigacija" className="angler-primary-nav">
            <NavLink to="/" end>Početna</NavLink>
            <NavLink to="/locations" end>Lokacije</NavLink>
            {mayWriteCatches(user?.role) && <NavLink to="/catches" end>Dnevnik ulova</NavLink>}
            <NavLink to="/forecast" end>Prognoza (u pripremi)</NavLink>
            {user && <NavLink to="/authors/top" end>Top autori</NavLink>}
            {user?.role === 'admin' && <NavLink to="/admin/statistics" end>Statistika</NavLink>}
          </nav>
          {action}
        </div>
      </header>
    </>
  )
}

export function SiteFooter() {
  return (
    <footer className="angler-footer"><Link to="/" className="angler-brand"><span className="brand-mark"><Waves size={17} /></span> Kraj Vode</Link><span>ZA LJUBAV PREMA VODI I SVEMU ŠTO NAS ČEKA NA NJOJ.</span><a href="#main">NA VRH ↑</a></footer>
  )
}
