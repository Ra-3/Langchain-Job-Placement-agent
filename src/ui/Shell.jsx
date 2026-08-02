import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import {
  BriefcaseBusiness,
  ChevronRight,
  ClipboardCheck,
  Code2,
  FileStack,
  Home,
  LogIn,
  LogOut,
  Mail,
  Menu,
  SearchCheck,
  ShieldCheck,
  Sparkles,
  UserRound,
  X,
} from "lucide-react";
import jobAgentLogo from "../assets/job-agent-logo.svg";

const DashboardView = lazy(() => import("./DashboardView.jsx"));
const AgentView = lazy(() => import("./AgentView.jsx"));
const TrackerView = lazy(() => import("./TrackerView.jsx"));
const ProfileView = lazy(() => import("./ProfileView.jsx"));
const ResumesView = lazy(() => import("./ResumesView.jsx"));
const PrepView = lazy(() => import("./PrepView.jsx"));
const PrivacyView = lazy(() => import("./PrivacyView.jsx"));
const CoverLetterView = lazy(() => import("./CoverLetterView.jsx"));
const SystemLab = lazy(() => import("../App.jsx"));

const JOURNEY = [
  {
    id: "dashboard",
    label: "Overview",
    shortLabel: "Home",
    description: "Your next best action",
    icon: Home,
  },
  {
    id: "profile",
    label: "Career profile",
    shortLabel: "Profile",
    description: "Goals and preferences",
    icon: UserRound,
    step: 1,
  },
  {
    id: "resumes",
    label: "Resume workspace",
    shortLabel: "Resume",
    description: "Master and tailored versions",
    icon: FileStack,
    step: 2,
  },
  {
    id: "agent",
    label: "Discover jobs",
    shortLabel: "Jobs",
    description: "Search and compare matches",
    icon: BriefcaseBusiness,
    step: 3,
  },
  {
    id: "cover",
    label: "Cover letters",
    shortLabel: "Letters",
    description: "Tailor your application",
    icon: Mail,
    step: 4,
  },
  {
    id: "tracker",
    label: "Applications",
    shortLabel: "Track",
    description: "Move every role forward",
    icon: ClipboardCheck,
    step: 5,
  },
  {
    id: "prep",
    label: "Prep & follow-up",
    shortLabel: "Prep",
    description: "Interviews and reminders",
    icon: SearchCheck,
    step: 6,
  },
];

const UTILITIES = [
  { id: "privacy", label: "Privacy & data", icon: ShieldCheck },
  { id: "lab", label: "System lab", icon: Code2 },
];

const ALL_VIEWS = new Set([...JOURNEY, ...UTILITIES].map((item) => item.id));

function viewFromLocation() {
  const candidate = window.location.hash.replace(/^#\/?/, "");
  return ALL_VIEWS.has(candidate) ? candidate : "dashboard";
}

function LoadingView() {
  return (
    <div className="product-view-loading" role="status" aria-live="polite">
      <span className="product-loading-mark">
        <Sparkles size={18} />
      </span>
      <span>Opening your workspace…</span>
    </div>
  );
}

export default function Shell({ auth }) {
  const [view, setView] = useState(viewFromLocation);
  const [viewPayloads, setViewPayloads] = useState({});
  const [visited, setVisited] = useState(() => new Set([viewFromLocation()]));
  const [mobileOpen, setMobileOpen] = useState(false);

  const signedOut = auth.enabled && !auth.isAuthenticated;
  const allItems = useMemo(() => [...JOURNEY, ...UTILITIES], []);
  const currentItem = allItems.find((item) => item.id === view) || JOURNEY[0];

  const isLocked = useCallback(
    (id) => signedOut && id !== "dashboard" && id !== "agent",
    [signedOut],
  );

  const navigate = useCallback(
    (id, payload) => {
      if (!ALL_VIEWS.has(id) || isLocked(id)) return;
      if (payload) {
        setViewPayloads((current) => ({
          ...current,
          [id]: { ...payload, requestId: Date.now() },
        }));
      }
      setView(id);
      setVisited((current) => new Set([...current, id]));
      setMobileOpen(false);
      window.history.pushState(null, "", `#${id}`);
      window.requestAnimationFrame(() => {
        document.querySelector("#product-main-content")?.focus({ preventScroll: true });
      });
    },
    [isLocked],
  );

  useEffect(() => {
    const syncFromLocation = () => {
      const next = viewFromLocation();
      if (isLocked(next)) {
        setView("dashboard");
        window.history.replaceState(null, "", "#dashboard");
        return;
      }
      setView(next);
      setVisited((current) => new Set([...current, next]));
    };
    window.addEventListener("popstate", syncFromLocation);
    window.addEventListener("hashchange", syncFromLocation);
    return () => {
      window.removeEventListener("popstate", syncFromLocation);
      window.removeEventListener("hashchange", syncFromLocation);
    };
  }, [isLocked]);

  useEffect(() => {
    const resetMountedWorkspaces = () => {
      setViewPayloads({});
      setVisited(new Set(["privacy"]));
    };
    window.addEventListener("pja:data-reset", resetMountedWorkspaces);
    return () => window.removeEventListener("pja:data-reset", resetMountedWorkspaces);
  }, []);

  useEffect(() => {
    if (signedOut && isLocked(view)) navigate("dashboard");
  }, [isLocked, navigate, signedOut, view]);

  const startLogin = () => {
    sessionStorage.setItem("pja:login-pending", "1");
    auth.loginWithRedirect();
  };

  const renderView = (id) => {
    const common = { auth, onNavigate: navigate };
    if (id === "dashboard") {
      return <DashboardView {...common} onLogin={startLogin} />;
    }
    if (id === "agent") {
      return <AgentView {...common} initialSearch={viewPayloads.agent} />;
    }
    if (id === "profile") return <ProfileView {...common} />;
    if (id === "resumes") return <ResumesView {...common} />;
    if (id === "cover") return <CoverLetterView {...common} />;
    if (id === "tracker") {
      return <TrackerView {...common} navigationRequest={viewPayloads.tracker} />;
    }
    if (id === "prep") return <PrepView {...common} />;
    if (id === "privacy") return <PrivacyView {...common} />;
    if (id === "lab") return <SystemLab auth={auth} />;
    return null;
  };

  return (
    <div className="product-shell">
      <a className="skip-link" href="#product-main-content">
        Skip to main content
      </a>

      <button
        className="product-mobile-menu"
        type="button"
        onClick={() => setMobileOpen((current) => !current)}
        aria-expanded={mobileOpen}
        aria-controls="product-sidebar"
        aria-label={mobileOpen ? "Close navigation" : "Open navigation"}
      >
        {mobileOpen ? <X size={20} /> : <Menu size={20} />}
      </button>

      {mobileOpen && (
        <div
          className="product-sidebar-backdrop"
          aria-hidden="true"
          onClick={() => setMobileOpen(false)}
        />
      )}

      <aside
        id="product-sidebar"
        className={`product-sidebar${mobileOpen ? " is-open" : ""}`}
        aria-label="Career journey navigation"
      >
        <button
          type="button"
          className="product-brand"
          onClick={() => navigate("dashboard")}
          aria-label="CareerPilot overview"
        >
          <span className="product-brand-mark">
            <img src={jobAgentLogo} alt="" aria-hidden="true" />
          </span>
          <span>
            <strong>CareerPilot</strong>
            <small>AI placement workspace</small>
          </span>
        </button>

        <div className="product-nav-label">Your journey</div>
        <nav className="product-nav" aria-label="Primary">
          {JOURNEY.map(({ id, label, description, icon: Icon, step }) => {
            const active = view === id;
            const locked = isLocked(id);
            return (
              <button
                key={id}
                type="button"
                className={`product-nav-item${active ? " active" : ""}`}
                onClick={() => navigate(id)}
                disabled={locked}
                aria-current={active ? "page" : undefined}
                title={locked ? `Log in to open ${label}` : undefined}
              >
                <span className="product-nav-icon">
                  <Icon size={18} />
                </span>
                <span className="product-nav-copy">
                  <strong>
                    {step && <span className="product-step-number">{step}</span>}
                    {label}
                  </strong>
                  <small>{description}</small>
                </span>
                <ChevronRight className="product-nav-arrow" size={15} />
              </button>
            );
          })}
        </nav>

        <div className="product-sidebar-spacer" />
        <div className="product-nav-label">Workspace</div>
        <nav className="product-nav product-nav-utility" aria-label="Workspace utilities">
          {UTILITIES.map(({ id, label, icon: Icon }) => {
            const active = view === id;
            const locked = isLocked(id);
            return (
              <button
                key={id}
                type="button"
                className={`product-nav-item compact${active ? " active" : ""}`}
                onClick={() => navigate(id)}
                disabled={locked}
                aria-current={active ? "page" : undefined}
              >
                <span className="product-nav-icon">
                  <Icon size={17} />
                </span>
                <span className="product-nav-copy">
                  <strong>{label}</strong>
                </span>
              </button>
            );
          })}
        </nav>
      </aside>

      <section
        className="product-workspace"
        aria-hidden={mobileOpen || undefined}
        inert={mobileOpen || undefined}
      >
        <header className="product-toolbar">
          <div className="product-toolbar-context">
            {currentItem.step ? (
              <>
                <span>Journey step {currentItem.step} of 6</span>
                <strong>{currentItem.label}</strong>
              </>
            ) : (
              <>
                <span>Career workspace</span>
                <strong>{currentItem.label}</strong>
              </>
            )}
          </div>

          <div className="product-toolbar-actions">
            {auth.enabled && (
              auth.isAuthenticated ? (
                <>
                  <span className="product-user">
                    <span className="product-user-avatar" aria-hidden="true">
                      {(auth.user?.name || auth.user?.email || "U").charAt(0).toUpperCase()}
                    </span>
                    <span>
                      <strong>{auth.user?.name || "Your account"}</strong>
                      <small>Signed in</small>
                    </span>
                  </span>
                  <button
                    type="button"
                    className="product-auth-button"
                    onClick={() =>
                      auth.logout({ logoutParams: { returnTo: window.location.origin } })
                    }
                  >
                    <LogOut size={16} />
                    <span>Log out</span>
                  </button>
                </>
              ) : (
                <button type="button" className="button product-login" onClick={startLogin}>
                  <LogIn size={16} />
                  Log in
                </button>
              )
            )}
          </div>
        </header>

        <main id="product-main-content" className="product-main" tabIndex={-1}>
          <Suspense fallback={<LoadingView />}>
            {Array.from(visited).map((id) => (
              <div
                key={id}
                className="product-view"
                hidden={id !== view}
                aria-hidden={id !== view}
              >
                {renderView(id)}
              </div>
            ))}
          </Suspense>
        </main>
      </section>

      <nav
        className="product-mobile-nav"
        aria-label="Mobile navigation"
        aria-hidden={mobileOpen || undefined}
        inert={mobileOpen || undefined}
      >
        {[
          JOURNEY[0],
          JOURNEY[3],
          JOURNEY[5],
          JOURNEY[6],
        ].map(({ id, shortLabel, icon: Icon }) => {
          const active = view === id;
          return (
            <button
              key={id}
              type="button"
              className={active ? "active" : ""}
              onClick={() => navigate(id)}
              disabled={isLocked(id)}
              aria-current={active ? "page" : undefined}
            >
              <Icon size={19} />
              <span>{shortLabel}</span>
            </button>
          );
        })}
        <button
          type="button"
          className={mobileOpen ? "active" : ""}
          onClick={() => setMobileOpen(true)}
          aria-expanded={mobileOpen}
        >
          <Menu size={19} />
          <span>More</span>
        </button>
      </nav>
    </div>
  );
}
