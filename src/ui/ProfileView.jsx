import { useEffect, useState } from "react";
import { ArrowRight, BadgeCheck, FileText, Loader2, UserRound } from "lucide-react";
import { api } from "../api/client";
import { useToast } from "./ToastProvider";
import useAccessToken from "./useAccessToken";

const EMPTY = {
  full_name: "",
  email: "",
  phone: "",
  headline: "",
  preferred_roles: "",
  preferred_locations: "",
  skills: "",
  experience: "",
  expected_salary: "",
  notice_period: "",
  remote_preference: "",
};

const toCsv = (list) => (Array.isArray(list) ? list.join(", ") : "");
const fromCsv = (text) =>
  text
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);

export default function ProfileView({ auth, onNavigate }) {
  const getToken = useAccessToken(auth);
  const { notify } = useToast();
  const [form, setForm] = useState(EMPTY);
  const [master, setMaster] = useState("");
  const [masterInfo, setMasterInfo] = useState(null);
  const [busy, setBusy] = useState(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const token = await getToken();
        const [{ profile }, resumes] = await Promise.all([
          api.getProfile(token),
          api.listResumes(token),
        ]);
        setForm({
          ...EMPTY,
          ...Object.fromEntries(
            Object.entries(profile).filter(([, value]) => value != null && typeof value !== "object"),
          ),
          preferred_roles: toCsv(profile.preferred_roles),
          preferred_locations: toCsv(profile.preferred_locations),
          skills: toCsv(profile.skills),
        });
        if (resumes.master) {
          setMaster(resumes.master.content || "");
          setMasterInfo(resumes.master);
        }
      } catch (error) {
        notify({ title: "Could not load the profile", description: error.message, intent: "danger" });
      } finally {
        setLoaded(true);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const set = (key) => (event) => setForm((current) => ({ ...current, [key]: event.target.value }));

  const saveProfile = async () => {
    setBusy("profile");
    try {
      const token = await getToken();
      await api.updateProfile(
        {
          ...form,
          preferred_roles: fromCsv(form.preferred_roles),
          preferred_locations: fromCsv(form.preferred_locations),
          skills: fromCsv(form.skills),
        },
        token,
      );
      notify({ title: "Profile saved", description: "Stored permanently on this machine.", intent: "success" });
      return true;
    } catch (error) {
      notify({ title: "Save failed", description: error.message, intent: "danger" });
      return false;
    } finally {
      setBusy(null);
    }
  };

  const saveMaster = async () => {
    setBusy("master");
    try {
      const token = await getToken();
      const data = await api.setMasterResume({ content: master }, token);
      setMasterInfo(data.master);
      notify({ title: "Master resume saved", description: "Tailored versions build on this.", intent: "success" });
    } catch (error) {
      notify({ title: "Save failed", description: error.message, intent: "danger" });
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="pv-shell">
      <header className="pv-header">
        <div>
          <p className="eyebrow">Step 1 of 6 · Profile setup</p>
          <h1>Build your career profile</h1>
          <p className="pv-muted">
            Set your target roles, preferences, and source resume before tailoring applications.
          </p>
        </div>
        {onNavigate && (
          <div className="pv-header-actions">
            <button
              className="button"
              type="button"
              disabled={busy === "profile"}
              onClick={async () => {
                if (await saveProfile()) onNavigate("resumes");
              }}
            >
              {busy === "profile" ? <Loader2 className="spin" size={15} /> : null}
              Save & continue <ArrowRight size={15} />
            </button>
          </div>
        )}
      </header>

      {!loaded ? (
        <div className="empty-state pv-empty">
          <Loader2 className="spin" size={22} />
          <p>Loading your profile…</p>
        </div>
      ) : (
        <div className="pv-columns">
          <section className="panel pv-panel">
            <div className="pv-subhead">
              <UserRound size={16} /> Career profile
            </div>
            <div className="pv-field-grid">
              <label>
                Full name
                <input value={form.full_name} onChange={set("full_name")} placeholder="Your name" />
              </label>
              <label>
                Email
                <input value={form.email} onChange={set("email")} placeholder="you@example.com" />
              </label>
              <label>
                Phone
                <input value={form.phone} onChange={set("phone")} placeholder="+91 …" />
              </label>
              <label>
                Headline
                <input value={form.headline} onChange={set("headline")} placeholder="e.g. Python Backend Developer" />
              </label>
              <label>
                Experience
                <input value={form.experience} onChange={set("experience")} placeholder="e.g. 3 years" />
              </label>
              <label>
                Expected salary
                <input value={form.expected_salary} onChange={set("expected_salary")} placeholder="e.g. 20 LPA" />
              </label>
              <label>
                Notice period
                <input value={form.notice_period} onChange={set("notice_period")} placeholder="e.g. 30 days" />
              </label>
              <label>
                Remote preference
                <select className="pv-select" value={form.remote_preference || ""} onChange={set("remote_preference")}>
                  <option value="">No preference</option>
                  <option value="remote">Remote</option>
                  <option value="hybrid">Hybrid</option>
                  <option value="onsite">On-site</option>
                </select>
              </label>
            </div>
            <label className="pv-label">
              Preferred roles <span className="pv-muted">(comma-separated)</span>
              <input value={form.preferred_roles} onChange={set("preferred_roles")} placeholder="e.g. Backend Developer, Marketing Manager, Nurse" />
            </label>
            <label className="pv-label">
              Preferred locations <span className="pv-muted">(comma-separated)</span>
              <input value={form.preferred_locations} onChange={set("preferred_locations")} placeholder="Bengaluru, Remote" />
            </label>
            <label className="pv-label">
              Skills <span className="pv-muted">(auto-filled from resume analysis; edit freely)</span>
              <input value={form.skills} onChange={set("skills")} placeholder="python, fastapi, docker" />
            </label>
            <div className="pv-row">
              <button className="button" type="button" disabled={busy === "profile"} onClick={saveProfile}>
                {busy === "profile" ? <Loader2 className="spin" size={15} /> : <BadgeCheck size={15} />}
                Save profile
              </button>
            </div>
          </section>

          <section className="panel pv-panel">
            <div className="pv-subhead">
              <FileText size={16} /> Master resume
              {masterInfo && (
                <span className="pv-muted pv-actions">
                  {masterInfo.characters} chars · updated {masterInfo.updated_at?.slice(0, 10)}
                </span>
              )}
            </div>
            <p className="pv-muted">
              The single source of truth for tailoring. Uploading a resume in the chat sets this
              automatically the first time; tailored versions may only reword what is written here.
            </p>
            <textarea
              className="pv-resume-input"
              rows={18}
              value={master}
              onChange={(event) => setMaster(event.target.value)}
              placeholder="Paste your full master resume here."
            />
            <div className="pv-row">
              <button className="button" type="button" disabled={busy === "master"} onClick={saveMaster}>
                {busy === "master" ? <Loader2 className="spin" size={15} /> : <BadgeCheck size={15} />}
                Save master resume
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
