import { useEffect, useState } from "react";
import {
  FileStack,
  Kanban,
  LayoutDashboard,
  LogIn,
  LogOut,
  Mail,
  MessagesSquare,
  SearchCheck,
  ShieldCheck,
  UserRound,
} from "lucide-react";
import App from "../App.jsx";
import AgentView from "./AgentView.jsx";
import TrackerView from "./TrackerView.jsx";
import ProfileView from "./ProfileView.jsx";
import ResumesView from "./ResumesView.jsx";
import PrepView from "./PrepView.jsx";
import PrivacyView from "./PrivacyView.jsx";
import CoverLetterView from "./CoverLetterView.jsx";
import jobAgentLogo from "../assets/job-agent-logo.svg";

const TABS = [
  { id: "agent", label: "Agent Chat", icon: MessagesSquare },
  { id: "cover", label: "Cover Letter", icon: Mail },
  { id: "tracker", label: "Application Tracker", icon: Kanban },
  { id: "prep", label: "Interview Prep", icon: SearchCheck },
  { id: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { id: "resumes", label: "Resumes", icon: FileStack },
  { id: "profile", label: "Profile", icon: UserRound },
  { id: "privacy", label: "Privacy", icon: ShieldCheck },
];

/**
 * Top-level navigation. The logo on the far left opens the Dashboard; the
 * tabs cover the personal views. Every view talks to the same backend, whose
 * memory and tracker data are persisted in the local database, so switching
 * views (or restarting the backend) never loses state.
 */
export default function Shell({ auth }) {
  const [view, setView] = useState("agent"); // default to the agent experience

  // Signed out (with Auth0 configured): every view except the chat needs the
  // API, so lock the tabs instead of letting them open and fail to load.
  const signedOut = auth.enabled && !auth.isAuthenticated;

  useEffect(() => {
    if (signedOut && view !== "agent") setView("agent");
  }, [signedOut, view]);

  const startLogin = () => {
    // Flag the attempt so the post-redirect load can show the success toast once.
    sessionStorage.setItem("pja:login-pending", "1");
    auth.loginWithRedirect();
  };

  return (
    <>
      <div className="view-switch" role="tablist" aria-label="Choose view">
        <button
          type="button"
          className={`view-switch-logo${view === "agent" ? " active" : ""}`}
          onClick={() => setView("agent")}
          title="Job Placement Agent home"
          aria-label="Job Placement Agent home"
        >
          <img src={jobAgentLogo} alt="" aria-hidden="true" />
        </button>
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            role="tab"
            aria-selected={view === id}
            className={`view-switch-btn${view === id ? " active" : ""}`}
            type="button"
            onClick={() => setView(id)}
            disabled={signedOut && id !== "agent"}
            title={signedOut && id !== "agent" ? `Log in to open ${label}` : undefined}
          >
            <Icon size={16} />
            <span className="view-switch-label">{label}</span>
          </button>
        ))}
        {auth.enabled && (
          <>
            <span className="view-switch-divider" aria-hidden="true" />
            {auth.isAuthenticated ? (
              <button
                type="button"
                className="view-switch-btn auth"
                title={auth.user?.name ? `Signed in as ${auth.user.name}` : "Log out"}
                onClick={() => auth.logout({ logoutParams: { returnTo: window.location.origin } })}
              >
                <LogOut size={16} />
                <span className="view-switch-label">Log out</span>
              </button>
            ) : (
              <button type="button" className="view-switch-btn auth login" onClick={startLogin}>
                <LogIn size={16} />
                <span className="view-switch-label">Log in</span>
              </button>
            )}
          </>
        )}
      </div>

      {view === "agent" && <AgentView auth={auth} />}
      {view === "cover" && <CoverLetterView auth={auth} />}
      {view === "tracker" && <TrackerView auth={auth} />}
      {view === "prep" && <PrepView auth={auth} />}
      {view === "resumes" && <ResumesView auth={auth} />}
      {view === "profile" && <ProfileView auth={auth} />}
      {view === "privacy" && <PrivacyView auth={auth} />}
      {view === "dashboard" && <App auth={auth} />}
    </>
  );
}
