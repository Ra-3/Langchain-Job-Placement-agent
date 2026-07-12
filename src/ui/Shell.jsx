import { useState } from "react";
import { LayoutDashboard, MessagesSquare } from "lucide-react";
import App from "../App.jsx";
import AgentView from "./AgentView.jsx";

/**
 * Top-level switcher between the full dashboard (App) and the chat-first
 * Agent view. Both receive the same `auth` props and talk to the same backend
 * session APIs, so switching views does not lose backend memory.
 */
export default function Shell({ auth }) {
  const [view, setView] = useState("agent"); // default to the agent experience

  return (
    <>
      <div className="view-switch" role="tablist" aria-label="Choose view">
        <button
          role="tab"
          aria-selected={view === "agent"}
          className={`view-switch-btn${view === "agent" ? " active" : ""}`}
          type="button"
          onClick={() => setView("agent")}
        >
          <MessagesSquare size={16} />
          Agent Chat
        </button>
        <button
          role="tab"
          aria-selected={view === "dashboard"}
          className={`view-switch-btn${view === "dashboard" ? " active" : ""}`}
          type="button"
          onClick={() => setView("dashboard")}
        >
          <LayoutDashboard size={16} />
          Dashboard
        </button>
      </div>

      {view === "agent" ? <AgentView auth={auth} /> : <App auth={auth} />}
    </>
  );
}
