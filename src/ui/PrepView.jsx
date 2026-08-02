import { useEffect, useState } from "react";
import {
  ArrowLeft,
  BellPlus,
  BellRing,
  BookmarkPlus,
  CalendarArrowDown,
  CheckCheck,
  Loader2,
  Newspaper,
  Play,
  Plus,
  SearchCheck,
  Trash2,
  Trophy,
  X,
} from "lucide-react";
import { api } from "../api/client";
import { useToast } from "./ToastProvider";
import useAccessToken from "./useAccessToken";

function formatWhen(value) {
  if (!value) return "—";
  try {
    return new Date(value).toLocaleString(undefined, {
      day: "numeric",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return value;
  }
}

export default function PrepView({ auth, onNavigate }) {
  const getToken = useAccessToken(auth);
  const { notify } = useToast();
  const [searches, setSearches] = useState([]);
  const [digest, setDigest] = useState([]);
  const [reminders, setReminders] = useState([]);
  const [achievements, setAchievements] = useState([]);
  const [busy, setBusy] = useState(null);
  const [searchForm, setSearchForm] = useState({ role: "", location: "", interval_hours: 24 });
  const [reminderForm, setReminderForm] = useState({ message: "", in_days: "3" });
  const [achievementForm, setAchievementForm] = useState({
    title: "",
    situation: "",
    action: "",
    result: "",
    metrics: "",
  });
  const [showAchievementForm, setShowAchievementForm] = useState(false);

  const fail = (title) => (error) =>
    notify({ title, description: error.message, intent: "danger" });

  const refresh = async () => {
    try {
      const token = await getToken();
      const [s, d, r, a] = await Promise.all([
        api.listSearches(token),
        api.getDigest(token),
        api.listReminders(token),
        api.listAchievements(token),
      ]);
      setSearches(s.searches || []);
      setDigest(d.items || []);
      setReminders(r.reminders || []);
      setAchievements(a.achievements || []);
    } catch (error) {
      fail("Could not load searches & prep")(error);
    }
  };

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const addSearch = async () => {
    if (!searchForm.role.trim()) {
      notify({ title: "Give the search a role", intent: "warning" });
      return;
    }
    setBusy("add-search");
    try {
      const token = await getToken();
      await api.createSearch(searchForm, token);
      setSearchForm({ role: "", location: "", interval_hours: 24 });
      await refresh();
      notify({ title: "Saved search created", description: "It runs automatically while the backend is up.", intent: "success" });
    } catch (error) {
      fail("Could not save the search")(error);
    } finally {
      setBusy(null);
    }
  };

  const runNow = async (id) => {
    setBusy(`run-${id}`);
    try {
      const token = await getToken();
      const result = await api.runSearch(id, token);
      await refresh();
      notify({
        title: "Search finished",
        description: `${result.new_items} new of ${result.checked} checked (duplicates skipped).`,
        intent: "success",
      });
    } catch (error) {
      fail("Search run failed")(error);
    } finally {
      setBusy(null);
    }
  };

  const toggleSearch = async (search) => {
    try {
      const token = await getToken();
      await api.updateSearch(search.id, { enabled: !search.enabled }, token);
      await refresh();
    } catch (error) {
      fail("Could not update the search")(error);
    }
  };

  const removeSearch = async (id) => {
    try {
      const token = await getToken();
      await api.deleteSearch(id, token);
      await refresh();
    } catch (error) {
      fail("Could not delete the search")(error);
    }
  };

  const saveDigestItem = async (id) => {
    setBusy(`save-${id}`);
    try {
      const token = await getToken();
      await api.saveDigestItem(id, token);
      await refresh();
      notify({ title: "Saved to tracker", description: "A workspace was created for it.", intent: "success" });
    } catch (error) {
      fail("Could not save the job")(error);
    } finally {
      setBusy(null);
    }
  };

  const dismissDigestItem = async (id) => {
    try {
      const token = await getToken();
      await api.reviewDigestItem(id, token);
      setDigest((items) => items.filter((item) => item.id !== id));
    } catch (error) {
      fail("Could not dismiss the job")(error);
    }
  };

  const clearDigest = async () => {
    try {
      const token = await getToken();
      await api.reviewAllDigest(token);
      setDigest([]);
    } catch (error) {
      fail("Could not clear the digest")(error);
    }
  };

  const addReminder = async () => {
    if (!reminderForm.message.trim()) {
      notify({ title: "Give the reminder a message", intent: "warning" });
      return;
    }
    setBusy("add-reminder");
    try {
      const token = await getToken();
      await api.createReminder(
        { message: reminderForm.message, in_days: Number(reminderForm.in_days) || 3 },
        token,
      );
      setReminderForm({ message: "", in_days: "3" });
      await refresh();
      notify({ title: "Reminder added", intent: "success" });
    } catch (error) {
      fail("Could not add the reminder")(error);
    } finally {
      setBusy(null);
    }
  };

  const completeReminder = async (id) => {
    try {
      const token = await getToken();
      await api.updateReminder(id, { done: true }, token);
      setReminders((items) => items.filter((item) => item.id !== id));
    } catch (error) {
      fail("Could not complete the reminder")(error);
    }
  };

  const exportIcs = async (reminder) => {
    try {
      const token = await getToken();
      const blob = await api.downloadReminderIcs(reminder.id, token);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `reminder-${reminder.id}.ics`;
      link.click();
      URL.revokeObjectURL(url);
      notify({ title: "Calendar event exported", description: "Import the .ics into Google/Apple Calendar.", intent: "success" });
    } catch (error) {
      fail("Export failed")(error);
    }
  };

  const addAchievement = async () => {
    if (!achievementForm.title.trim()) {
      notify({ title: "Give the achievement a title", intent: "warning" });
      return;
    }
    setBusy("add-achievement");
    try {
      const token = await getToken();
      await api.createAchievement(achievementForm, token);
      setAchievementForm({ title: "", situation: "", action: "", result: "", metrics: "" });
      setShowAchievementForm(false);
      await refresh();
      notify({ title: "Achievement stored", description: "It feeds STAR stories in interview prep.", intent: "success" });
    } catch (error) {
      fail("Could not store the achievement")(error);
    } finally {
      setBusy(null);
    }
  };

  const removeAchievement = async (id) => {
    try {
      const token = await getToken();
      await api.deleteAchievement(id, token);
      await refresh();
    } catch (error) {
      fail("Could not delete the achievement")(error);
    }
  };

  return (
    <div className="pv-shell">
      <header className="pv-header">
        <div>
          <p className="eyebrow">Step 6 of 6 · Prep &amp; follow-up</p>
          <h1>Prep &amp; follow-up</h1>
          <p className="pv-muted">
            Stay ready for interviews, review new matches, and keep every follow-up on schedule.
          </p>
        </div>
        {onNavigate && (
          <div className="pv-header-actions">
            <button className="button secondary" type="button" onClick={() => onNavigate("tracker")}>
              <ArrowLeft size={15} /> Applications
            </button>
          </div>
        )}
      </header>

      <div className="pv-columns">
        <div className="pv-stack">
          <section className="panel pv-panel">
            <div className="pv-subhead">
              <SearchCheck size={16} /> Saved searches
            </div>
            {searches.length ? (
              <ul className="pv-list">
                {searches.map((search) => (
                  <li key={search.id}>
                    <label className="pv-toggle">
                      <input
                        type="checkbox"
                        checked={search.enabled}
                        onChange={() => toggleSearch(search)}
                      />
                      <span>
                        <strong>{search.name}</strong>
                        <span className="pv-muted">
                          {" "}
                          every {search.interval_hours}h · last run {formatWhen(search.last_run_at)}
                        </span>
                      </span>
                    </label>
                    <span className="pv-actions">
                      <button
                        className="icon-button ghost tiny"
                        type="button"
                        title="Run now"
                        aria-label={`Run ${search.name} now`}
                        onClick={() => runNow(search.id)}
                      >
                        {busy === `run-${search.id}` ? <Loader2 className="spin" size={14} /> : <Play size={14} />}
                      </button>
                      <button
                        className="icon-button ghost tiny"
                        type="button"
                        title="Delete"
                        aria-label={`Delete ${search.name}`}
                        onClick={() => removeSearch(search.id)}
                      >
                        <Trash2 size={14} />
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="pv-muted">
                No saved searches yet — e.g. “Python backend, Bengaluru” checked daily.
              </p>
            )}
            <div className="pv-row wrap">
              <input
                className="grow"
                value={searchForm.role}
                placeholder="Role (e.g. Python Developer)"
                onChange={(event) => setSearchForm((f) => ({ ...f, role: event.target.value }))}
              />
              <input
                value={searchForm.location}
                placeholder="Location (optional)"
                onChange={(event) => setSearchForm((f) => ({ ...f, location: event.target.value }))}
              />
              <select
                className="pv-select"
                value={searchForm.interval_hours}
                onChange={(event) =>
                  setSearchForm((f) => ({ ...f, interval_hours: Number(event.target.value) }))
                }
                aria-label="Run interval"
              >
                <option value={6}>every 6h</option>
                <option value={12}>every 12h</option>
                <option value={24}>daily</option>
                <option value={168}>weekly</option>
              </select>
              <button className="button" type="button" disabled={busy === "add-search"} onClick={addSearch}>
                {busy === "add-search" ? <Loader2 className="spin" size={15} /> : <Plus size={15} />}
                Add
              </button>
            </div>
          </section>

          <section className="panel pv-panel">
            <div className="pv-subhead">
              <Newspaper size={16} /> New jobs digest
              {digest.length > 0 && (
                <span className="pv-actions">
                  <button className="button secondary tiny" type="button" onClick={clearDigest}>
                    <CheckCheck size={13} /> Mark all reviewed
                  </button>
                </span>
              )}
            </div>
            {digest.length ? (
              <ul className="pv-digest">
                {digest.map((item) => (
                  <li key={item.id}>
                    <div className="pv-digest-main">
                      <strong>{item.title}</strong>
                      <span className="pv-muted">
                        {item.company || "Unknown"}
                        {item.location ? ` · ${item.location}` : ""}
                        {item.match != null ? ` · ${item.match}% match` : ""}
                      </span>
                      {item.link && (
                        <a href={item.link} target="_blank" rel="noopener noreferrer">
                          View posting
                        </a>
                      )}
                    </div>
                    <span className="pv-actions">
                      <button
                        className="button secondary tiny"
                        type="button"
                        onClick={() => saveDigestItem(item.id)}
                        disabled={busy === `save-${item.id}`}
                      >
                        {busy === `save-${item.id}` ? (
                          <Loader2 className="spin" size={13} />
                        ) : (
                          <BookmarkPlus size={13} />
                        )}
                        Save
                      </button>
                      <button
                        className="icon-button ghost tiny"
                        type="button"
                        title="Dismiss"
                        aria-label="Dismiss job"
                        onClick={() => dismissDigestItem(item.id)}
                      >
                        <X size={14} />
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="pv-muted">
                Nothing new. Saved searches run automatically and only genuinely new, deduplicated
                jobs appear here.
              </p>
            )}
          </section>
        </div>

        <div className="pv-stack">
          <section className="panel pv-panel">
            <div className="pv-subhead">
              <BellRing size={16} /> Reminders
            </div>
            {reminders.length ? (
              <ul className="pv-list">
                {reminders.map((reminder) => (
                  <li key={reminder.id} className={reminder.overdue ? "overdue" : ""}>
                    <span>
                      <strong>{reminder.message}</strong>
                      <span className="pv-muted">
                        {" "}
                        {formatWhen(reminder.due_at)}
                        {reminder.application_label ? ` · ${reminder.application_label}` : ""}
                      </span>
                    </span>
                    <span className="pv-actions">
                      <button
                        className="icon-button ghost tiny"
                        type="button"
                        title="Export to calendar (.ics)"
                        aria-label="Export to calendar"
                        onClick={() => exportIcs(reminder)}
                      >
                        <CalendarArrowDown size={14} />
                      </button>
                      <button
                        className="icon-button ghost tiny"
                        type="button"
                        title="Mark done"
                        aria-label="Mark done"
                        onClick={() => completeReminder(reminder.id)}
                      >
                        <CheckCheck size={14} />
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="pv-muted">
                No open reminders. Moving an application to “Applied” creates a follow-up
                automatically.
              </p>
            )}
            <div className="pv-row wrap">
              <input
                className="grow"
                value={reminderForm.message}
                placeholder="e.g. Follow up with Acme"
                onChange={(event) => setReminderForm((f) => ({ ...f, message: event.target.value }))}
              />
              <select
                className="pv-select"
                value={reminderForm.in_days}
                onChange={(event) => setReminderForm((f) => ({ ...f, in_days: event.target.value }))}
                aria-label="Reminder offset"
              >
                <option value="1">in 1 day</option>
                <option value="3">in 3 days</option>
                <option value="5">in 5 days</option>
                <option value="7">in 1 week</option>
              </select>
              <button className="button" type="button" disabled={busy === "add-reminder"} onClick={addReminder}>
                {busy === "add-reminder" ? <Loader2 className="spin" size={15} /> : <BellPlus size={15} />}
                Add
              </button>
            </div>
          </section>

          <section className="panel pv-panel">
            <div className="pv-subhead">
              <Trophy size={16} /> Achievement library
              <span className="pv-actions">
                <button
                  className="button secondary tiny"
                  type="button"
                  onClick={() => setShowAchievementForm((visible) => !visible)}
                >
                  <Plus size={13} /> New
                </button>
              </span>
            </div>
            <p className="pv-muted">
              Store your strongest real projects once — interview prep turns them into STAR stories.
            </p>
            {showAchievementForm && (
              <div className="pv-stack pv-achievement-form">
                <input
                  value={achievementForm.title}
                  placeholder="Title (e.g. Scaled the payments API)"
                  onChange={(event) =>
                    setAchievementForm((f) => ({ ...f, title: event.target.value }))
                  }
                />
                <textarea
                  rows={2}
                  value={achievementForm.situation}
                  placeholder="Situation / challenge"
                  onChange={(event) =>
                    setAchievementForm((f) => ({ ...f, situation: event.target.value }))
                  }
                />
                <textarea
                  rows={2}
                  value={achievementForm.action}
                  placeholder="What you did"
                  onChange={(event) =>
                    setAchievementForm((f) => ({ ...f, action: event.target.value }))
                  }
                />
                <div className="pv-row">
                  <input
                    className="grow"
                    value={achievementForm.result}
                    placeholder="Result"
                    onChange={(event) =>
                      setAchievementForm((f) => ({ ...f, result: event.target.value }))
                    }
                  />
                  <input
                    value={achievementForm.metrics}
                    placeholder="Metrics (e.g. -85% latency)"
                    onChange={(event) =>
                      setAchievementForm((f) => ({ ...f, metrics: event.target.value }))
                    }
                  />
                </div>
                <div className="pv-row">
                  <button
                    className="button"
                    type="button"
                    disabled={busy === "add-achievement"}
                    onClick={addAchievement}
                  >
                    {busy === "add-achievement" ? <Loader2 className="spin" size={15} /> : <Plus size={15} />}
                    Save achievement
                  </button>
                </div>
              </div>
            )}
            {achievements.length ? (
              <ul className="pv-list">
                {achievements.map((achievement) => (
                  <li key={achievement.id}>
                    <span>
                      <strong>{achievement.title}</strong>
                      {achievement.metrics && (
                        <span className="pv-muted"> · {achievement.metrics}</span>
                      )}
                    </span>
                    <button
                      className="icon-button ghost tiny"
                      type="button"
                      title="Delete"
                      aria-label={`Delete ${achievement.title}`}
                      onClick={() => removeAchievement(achievement.id)}
                    >
                      <Trash2 size={14} />
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="pv-muted">No achievements stored yet.</p>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
