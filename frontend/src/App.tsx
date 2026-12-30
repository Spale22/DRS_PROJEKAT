import { useEffect, useRef, useState } from "react";
import { BrowserRouter, Navigate, useLocation } from "react-router-dom";
import { appConfig } from "./app/config";
import {
  authorIdFromPath,
  isKnownPagePath,
  legacyPagePaths,
  locationIdFromPath,
} from "./app/pageRoutes";
import { AuthorProfilePage } from "./features/authors/AuthorProfilePage";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider } from "./features/auth/AuthProvider";
import { useAuth } from "./features/auth/authContext";
import { AuthNotice } from "./features/auth/AuthNavigation";
import { LoginPage } from "./features/auth/LoginPage";
import { ProtectedRoute } from "./features/auth/ProtectedRoute";
import { HomeContent } from "./features/home/HomeContent";
import { ForecastPage } from "./features/forecast/ForecastPage";
import { CatchDiaryPage } from "./features/catches/CatchDiaryPage";
import { RegisterPage } from "./features/auth/RegisterPage";
import { ProfilePage } from "./features/auth/ProfilePage";
import LocationsAppContent from "./features/locations/LocationsAppContent";
import { LocationImageSync } from "./features/locations/locationImageSync";
import { RealtimeNotifications } from "./features/notifications/RealtimeNotifications";
import { AdminAuthorRequestsPage } from "./features/admin/AdminAuthorRequestsPage";
import { AdminUsersPage } from "./features/admin/AdminUsersPage";
import { AdminStatisticsPage } from "./features/reports/AdminStatisticsPage";
import { TopAuthorsPage } from "./features/reports/TopAuthorsPage";

type Page =
  | "home"
  | "browse"
  | "create"
  | "register"
  | "login"
  | "profile"
  | "admin"
  | "admin-users"
  | "top-authors"
  | "admin-statistics";

const pageTitles: Record<string, string> = {
  "/locations": "Lokacije",
  "/locations/new": "Nova lokacija",
  "/catches": "Dnevnik ulova",
  "/forecast": "Prognoza",
  "/register": "Registracija",
  "/login": "Prijava",
  "/profile": "Moj profil",
  "/authors/top": "Najbolje ocenjeni autori",
  "/admin/author-requests": "Zahtevi za ulogu autora",
  "/admin/users": "Upravljanje korisnicima",
  "/admin/statistics": "Statistika",
};

const queryClient = new QueryClient();

function pageFromPath(pathname: string): Page {
  if (pathname === "/admin/users") return "admin-users";
  if (pathname === "/admin/author-requests") return "admin";
  if (pathname === "/profile") return "profile";
  if (pathname === "/register") return "register";
  if (pathname === "/login") return "login";
  if (pathname === "/locations" || locationIdFromPath(pathname))
    return "browse";
  if (pathname === "/locations/new") return "create";
  if (pathname === "/authors/top") return "top-authors";
  if (pathname === "/admin/statistics") return "admin-statistics";
  return "home";
}

function LocationPages({ page }: { page: Page }) {
  const [homeSelectedId, setHomeSelectedId] = useState<string | null>(null);

  return (
    <>
      {page === "home" && <HomeContent onOpenDetails={setHomeSelectedId} />}
      <ProtectedRoute
        enabled={page === "browse" || page === "create"}
        roles={page === "create" ? ["author"] : ["fisher", "author", "admin"]}
      >
        <LocationsAppContent
          active={page === "browse" || page === "create"}
          page={page === "create" ? "create" : "browse"}
          homeSelectedId={page === "home" ? homeSelectedId : null}
          onCloseHomeDetails={() => setHomeSelectedId(null)}
        />
      </ProtectedRoute>
    </>
  );
}

function AppRoutes() {
  const { pathname, search, hash, state } = useLocation();
  const { sessionKey } = useAuth();
  const previousPath = useRef(pathname);
  const page = pageFromPath(pathname);
  const authorId = authorIdFromPath(pathname);
  const title = authorId
    ? "Profil autora"
    : locationIdFromPath(pathname)
      ? "Detalji lokacije"
      : pageTitles[pathname];
  useEffect(() => {
    document.title = title ? `${title} | ${appConfig.name}` : appConfig.name;
    if (previousPath.current === pathname) return;
    previousPath.current = pathname;
    const frame = requestAnimationFrame(() => {
      window.scrollTo(0, 0);
      const main = document.getElementById("main");
      main?.setAttribute("tabindex", "-1");
      main?.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(frame);
  }, [pathname, title]);
  const canonicalPath = legacyPagePaths.get(pathname);
  if (canonicalPath)
    return (
      <Navigate
        replace
        to={{ pathname: canonicalPath, search, hash }}
        state={state}
      />
    );
  if (!isKnownPagePath(pathname)) return <Navigate replace to="/" />;
  if (authorId)
    return (
      <>
        <ProtectedRoute>
          <AuthorProfilePage
            key={`${sessionKey}-${authorId}`}
            authorId={authorId}
          />
        </ProtectedRoute>
        <AuthNotice />
      </>
    );
  if (pathname === "/catches")
    return (
      <>
        <ProtectedRoute roles={["fisher", "author"]}>
          <CatchDiaryPage key={sessionKey} />
        </ProtectedRoute>
        <AuthNotice />
      </>
    );
  if (pathname === "/forecast")
    return (
      <>
        <ProtectedRoute>
          <ForecastPage key={sessionKey} />
        </ProtectedRoute>
        <AuthNotice />
      </>
    );
  return (
    <>
      {page === "login" && <LoginPage />}
      {page === "register" && <RegisterPage />}
      {page === "profile" && (
        <ProtectedRoute>
          <ProfilePage key={sessionKey} />
        </ProtectedRoute>
      )}
      {page === "admin" && (
        <ProtectedRoute roles={["admin"]}>
          <AdminAuthorRequestsPage key={sessionKey} />
        </ProtectedRoute>
      )}
      {page === "admin-users" && (
        <ProtectedRoute roles={["admin"]}>
          <AdminUsersPage key={sessionKey} />
        </ProtectedRoute>
      )}
      {page === "top-authors" && (
        <ProtectedRoute>
          <TopAuthorsPage key={sessionKey} />
        </ProtectedRoute>
      )}
      {page === "admin-statistics" && (
        <ProtectedRoute roles={["admin"]}>
          <AdminStatisticsPage key={sessionKey} />
        </ProtectedRoute>
      )}
      <LocationPages key={sessionKey} page={page} />
      <AuthNotice />
    </>
  );
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
        <RealtimeNotifications />
        <LocationImageSync />
      </AuthProvider>
    </QueryClientProvider>
  );
}

export default App;
