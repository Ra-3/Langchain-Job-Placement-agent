import { useEffect, useState } from "react";
import { DatabaseZap, Loader2, ShieldCheck, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { clearRegisteredContexts } from "../api/sessionRegistry";
import { useToast } from "./ToastProvider";
import useAccessToken from "./useAccessToken";

const DATA_LABELS = {
  profile: "Profile",
  sessions: "Chat sessions",
  applications: "Applications",
  resume_versions: "Resume versions",
  saved_searches: "Saved searches",
  digest_items: "Digest items",
  reminders: "Reminders",
  achievements: "Achievements",
  app_settings: "App settings",
  knowledge_chunks: "Company research chunks",
  company_briefs: "Company research briefs",
};

export default function PrivacyView({ auth }) {
  const getToken = useAccessToken(auth);
  const { notify } = useToast();
  const [settings, setSettings] = useState(null);
  const [data, setData] = useState(null);
  const [storage, setStorage] = useState("");
  const [busy, setBusy] = useState(null);
  const [confirmText, setConfirmText] = useState("");

  const refresh = async () => {
    try {
      const token = await getToken();
      const response = await api.getPrivacy(token);
      setSettings(response.settings);
      setData(response.data);
      setStorage(response.storage);
    } catch (error) {
      notify({ title: "Could not load privacy status", description: error.message, intent: "danger" });
    }
  };

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const toggle = async (key) => {
    setBusy(key);
    try {
      const token = await getToken();
      const response = await api.updatePrivacySettings({ [key]: !settings[key] }, token);
      setSettings(response.settings);
      notify({ title: "Setting updated", intent: "success" });
    } catch (error) {
      notify({ title: "Update failed", description: error.message, intent: "danger" });
    } finally {
      setBusy(null);
    }
  };

  const wipe = async () => {
    setBusy("wipe");
    try {
      const token = await getToken();
      await api.deleteAllData(token);
      clearRegisteredContexts();
      window.dispatchEvent(new Event("pja:data-reset"));
      setConfirmText("");
      await refresh();
      notify({
        title: "All data deleted",
        description:
          "Profile, sessions, applications, resumes, searches, settings, and company research are gone.",
        intent: "success",
      });
    } catch (error) {
      notify({ title: "Delete failed", description: error.message, intent: "danger" });
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="pv-shell narrow">
      <header className="pv-header">
        <div>
          <p className="eyebrow">Your data stays yours</p>
          <h1>Privacy &amp; Data</h1>
        </div>
      </header>

      <section className="panel pv-panel">
        <div className="pv-subhead">
          <DatabaseZap size={16} /> Where your data lives
        </div>
        <p className="pv-muted">{storage || "Loading…"}</p>
        {data && (
          <div className="pv-data-grid">
            {Object.entries(DATA_LABELS).map(([key, label]) => (
              <div className="pv-data-cell" key={key}>
                <strong>{data[key] ?? 0}</strong>
                <span>{label}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="panel pv-panel">
        <div className="pv-subhead">
          <ShieldCheck size={16} /> Controls
        </div>
        {settings ? (
          <div className="pv-stack">
            <label className="pv-toggle big">
              <input
                type="checkbox"
                checked={settings.mask_pii}
                disabled={busy === "mask_pii"}
                onChange={() => toggle("mask_pii")}
              />
              <span>
                <strong>Mask personal details before LLM calls</strong>
                <span className="pv-muted">
                  Emails, phone numbers, links, and your name are redacted from resume text before
                  it is sent to Gemini/Groq. Skills and experience stay intact.
                </span>
              </span>
            </label>
            <label className="pv-toggle big">
              <input
                type="checkbox"
                checked={settings.confirm_external_actions}
                disabled={busy === "confirm_external_actions"}
                onChange={() => toggle("confirm_external_actions")}
              />
              <span>
                <strong>Confirm before external actions</strong>
                <span className="pv-muted">
                  The agent never applies to jobs, sends email, or creates calendar events on its
                  own — reminders export as .ics files you import yourself.
                </span>
              </span>
            </label>
          </div>
        ) : (
          <Loader2 className="spin" size={18} />
        )}
      </section>

      <section className="panel pv-panel danger">
        <div className="pv-subhead">
          <Trash2 size={16} /> Delete all my data
        </div>
        <p className="pv-muted">
          Removes the profile, every application and workspace, all resume versions, saved
          searches, digest items, reminders, achievements, settings, and pgvector company research
          from the local database. This cannot be undone.
        </p>
        <div className="pv-row">
          <input
            className="grow"
            value={confirmText}
            placeholder='Type "delete everything" to confirm'
            onChange={(event) => setConfirmText(event.target.value)}
          />
          <button
            className="button danger"
            type="button"
            disabled={confirmText.trim().toLowerCase() !== "delete everything" || busy === "wipe"}
            onClick={wipe}
          >
            {busy === "wipe" ? <Loader2 className="spin" size={15} /> : <Trash2 size={15} />}
            Delete everything
          </button>
        </div>
      </section>
    </div>
  );
}
