import { useContext, type ReactNode } from 'react'
import { Waves } from 'lucide-react'
import { Link } from 'react-router-dom'
import { AuthNavigation } from '../../features/auth/AuthNavigation'
import { AuthContext } from '../../features/auth/authContext'
import './angler.css'

type Current = 'home' | 'locations' | 'create' | 'register' | 'login' | 'profile' | 'admin' | 'admin-users' | 'top-authors' | 'admin-statistics' | 'upcoming'

export function SiteHeader({ current, action }: { current: Current; action?: ReactNode }) {
  const user = useContext(AuthContext)?.user
  const navClass = (page: Current) => (current === page ? 'nav-current' : undefined)

  return (
    <>
      <a className="angler-skip" href="#main">Preskoči na sadržaj</a>
      <header className="angler-header">
        <Link to="/" className="angler-brand"><span className="brand-mark"><Waves size={19} /></span><span>Kraj Vode<small>RIBOLOVAČKA ZAJEDNICA</small></span></Link>
        <nav>
          <Link className={navClass('home')} to="/">Početna</Link>
          <Link className={navClass('locations')} to="/lokacije">Lokacije</Link>
          <Link to="/dnevnik">Dnevnik ulova (u pripremi)</Link>
          <Link to="/prognoza">Prognoza (u pripremi)</Link>
          {user && <Link className={navClass('top-authors')} to="/top-autori">Top autori</Link>}
          {user?.role === 'admin' && <Link className={navClass('admin-statistics')} to="/admin/statistika">Statistika</Link>}
        </nav>
        {action}<AuthNavigation />
      </header>
    </>
  )
}

export function SiteFooter() {
  return (
    <footer className="angler-footer"><Link to="/" className="angler-brand"><span className="brand-mark"><Waves size={17} /></span> Kraj Vode</Link><span>ZA LJUBAV PREMA VODI I SVEMU ŠTO NAS ČEKA NA NJOJ.</span><a href="#main">NA VRH ↑</a></footer>
  )
}
