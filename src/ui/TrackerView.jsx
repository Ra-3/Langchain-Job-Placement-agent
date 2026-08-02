import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  BadgeCheck,
  BellPlus,
  Building2,
  Calendar,
  ClipboardList,
  FileText,
  Loader2,
  Mail,
  MapPin,
  MessageSquareQuote,
  RefreshCcw,
  Search,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api/client";
import { useToast } from "./ToastProvider";
import useAccessToken from "./useAccessToken";

const STATUS_LABELS = {
  discovered: "Discovered",
  saved: "Saved",
  preparing: "Preparing",
  applied: "Applied",
  interview: "Interview",
  offer: "Offer",
  rejected: "Rejected",
};

const DRAWER_TABS = [
  { id: "overview", label: "Overview", icon: ClipboardList },
  { id: "match", label: "Match", icon: BadgeCheck },
  { id: "documents", label: "Documents", icon: FileText },
  { id: "interview", label: "Interview", icon: MessageSquareQuote },
];

function formatDate(value) {
  if (!value) return "—";
  try {
    return new Date(value).toLocaleDateString(undefined, {
      day: "numeric",
      month: "short",
      year: "numeric",
    });
  } catch {
    return value;
  }
}

export default function TrackerView({ auth, onNavigate, navigationRequest }) {
  const getToken = useAccessToken(auth);
  const { notify } = useToast();
  const [board, setBoard] = useState(null);
  const [statuses, setStatuses] = useState([]);
  const [detail, setDetail] = useState(null);
  const [tab, setTab] = useState("overview");
  const [busy, setBusy] = useState(null);
  const [form, setForm] = useState({});
  const [reminderDays, setReminderDays] = useState("3");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const handledNavigationRequest = useRef(null);

  const fail = (title) => (error) =>
    notify({ title, description: error.message, intent: "danger" });

  const refreshBoard = async () => {
    try {
      const token = await getToken();
      const data = await api.getBoard(token);
      setBoard(data.board);
      setStatuses(data.statuses);
    } catch (error) {
      fail("Could not load the tracker")(error);
    }
  };

  useEffect(() => {
    refreshBoard();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const openApplication = async (id, initialTab = "overview") => {
    setBusy(`open-${id}`);
    try {
      const token = await getToken();
      const data = await api.getApplication(id, token);
      setDetail(data.application);
      setForm({
        notes: data.application.notes || "",
        salary: data.application.salary || "",
        recruiter_name: data.application.recruiter_name || "",
        recruiter_contact: data.application.recruiter_contact || "",
        source_url: data.application.source_url || "",
      });
      setTab(DRAWER_TABS.some((item) => item.id === initialTab) ? initialTab : "overview");
      setConfirmDelete(false);
    } catch (error) {
      fail("Could not open the application")(error);
    } finally {
      setBusy(null);
    }
  };

  useEffect(() => {
    if (!navigationRequest?.applicationId || !navigationRequest.requestId) return;
    if (handledNavigationRequest.current === navigationRequest.requestId) return;
    handledNavigationRequest.current = navigationRequest.requestId;
    openApplication(navigationRequest.applicationId, navigationRequest.tab);
    // openApplication is intentionally driven only by a new shell navigation request.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [navigationRequest?.requestId]);

  const patchApplication = async (patch, label) => {
    if (!detail) return;
    setBusy("patch");
    try {
      const token = await getToken();
      const data = await api.updateApplication(detail.id, patch, token);
      setDetail((current) => ({ ...current, ...data.application }));
      await refreshBoard();
      if (label) notify({ title: label, intent: "success" });
    } catch (error) {
      fail("Update failed")(error);
    } finally {
      setBusy(null);
    }
  };

  const generate = async (kind, label) => {
    if (!detail) return;
    setBusy(kind);
    try {
      const token = await getToken();
      const data = await api.generateAsset(detail.id, kind, token);
      setDetail(data.application);
      notify({
        title: label,
        description: data.used_fallback
          ? "Generated offline (no LLM provider reachable)."
          : "Generated with the LLM.",
        intent: "success",
      });
    } catch (error) {
      fail(`${label} failed`)(error);
    } finally {
      setBusy(null);
    }
  };

  const addReminder = async () => {
    if (!detail) return;
    setBusy("reminder");
    try {
      const token = await getToken();
      await api.createReminder(
        {
          message: `Follow up on ${detail.title}${detail.company ? ` at ${detail.company}` : ""}`,
          in_days: Number(reminderDays) || 3,
          application_id: detail.id,
        },
        token,
      );
      await openApplication(detail.id);
      notify({ title: "Reminder added", intent: "success" });
    } catch (error) {
      fail("Reminder failed")(error);
    } finally {
      setBusy(null);
    }
  };

  const removeApplication = async () => {
    if (!detail) return;
    setBusy("delete");
    try {
      const token = await getToken();
      await api.deleteApplication(detail.id, token);
      setDetail(null);
      await refreshBoard();
      notify({ title: "Application deleted", intent: "success" });
    } catch (error) {
      fail("Delete failed")(error);
    } finally {
      setBusy(null);
    }
  };

  const copyText = async (text, label) => {
    await navigator.clipboard.writeText(text);
    notify({ title: `${label} copied`, intent: "success" });
  };

  const total = board
    ? Object.values(board).reduce((sum, column) => sum + column.length, 0)
    : 0;

  return (
    <div className="pv-shell">
      <header className="pv-header">
        <div>
          <p className="eyebrow">Step 5 of 6 · Applications pipeline</p>
          <h1>Applications pipeline</h1>
          <p className="pv-muted">
            Move each opportunity from saved to offer with its evidence, documents, and next action together.
          </p>
        </div>
        <div className="pv-header-actions">
          {onNavigate && (
            <button className="button secondary" type="button" onClick={() => onNavigate("cover")}>
              <ArrowLeft size={15} /> Cover letters
            </button>
          )}
          <span className="status-pill">{total} application{total === 1 ? "" : "s"}</span>
          <button className="button secondary" type="button" onClick={refreshBoard}>
            <RefreshCcw size={15} /> Refresh
          </button>
          {onNavigate && (
            <button className="button" type="button" onClick={() => onNavigate("prep")}>
              Prep &amp; follow-up <ArrowRight size={15} />
            </button>
          )}
        </div>
      </header>

      {board && total === 0 && (
        <div className="empty-state pv-empty">
          <Search size={24} />
          <p>
            No applications yet. Find a role in Agent Chat or save one from your job digest;
            each opportunity gets a workspace here.
          </p>
          {onNavigate && (
            <div className="pv-row">
              <button className="button" type="button" onClick={() => onNavigate("agent")}>
                <Search size={15} /> Find jobs
              </button>
              <button className="button secondary" type="button" onClick={() => onNavigate("resumes")}>
                <ArrowLeft size={15} /> Review resume
              </button>
            </div>
          )}
        </div>
      )}

      {board && total > 0 && (
        <div className="kanban" aria-label="Application board">
          {statuses.map((status) => (
            <section className={`kanban-col status-${status}`} key={status}>
              <header className="kanban-col-head">
                <h3>{STATUS_LABELS[status] || status}</h3>
                <span>{board[status]?.length || 0}</span>
              </header>
              <div className="kanban-col-body">
                {(board[status] || []).map((application) => (
                  <button
                    key={application.id}
                    type="button"
                    className="kanban-card"
                    onClick={() => openApplication(application.id)}
                  >
                    <div className="kanban-card-top">
                      <strong>{application.title}</strong>
                      {application.match_score != null && (
                        <span className="kanban-match">{application.match_score}%</span>
                      )}
                    </div>
                    <span className="kanban-company">
                      <Building2 size={12} /> {application.company || "Unknown"}
                    </span>
                    <span className="kanban-meta">
                      {application.location && (
                        <>
                          <MapPin size={11} /> {application.location} ·{" "}
                        </>
                      )}
                      {formatDate(application.updated_at)}
                    </span>
                  </button>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}

      {detail && (
        <div className="drawer-overlay" onClick={() => setDetail(null)}>
          <aside className="drawer" onClick={(event) => event.stopPropagation()}>
            <header className="drawer-head">
              <div>
                <h2>{detail.title}</h2>
                <p className="drawer-sub">
                  {detail.company || "Unknown company"}
                  {detail.location ? ` · ${detail.location}` : ""}
                  {detail.source_url && (
                    <>
                      {" · "}
                      <a href={detail.source_url} target="_blank" rel="noopener noreferrer">
                        posting <ArrowUpRight size={12} />
                      </a>
                    </>
                  )}
                </p>
              </div>
              <div className="drawer-head-actions">
                <select
                  className="pv-select"
                  value={detail.status}
                  onChange={(event) => patchApplication({ status: event.target.value }, "Status updated")}
                  aria-label="Application status"
                >
                  {statuses.map((status) => (
                    <option key={status} value={status}>
                      {STATUS_LABELS[status] || status}
                    </option>
                  ))}
                </select>
                <button
                  className="icon-button ghost"
                  type="button"
                  onClick={() => setDetail(null)}
                  aria-label="Close"
                >
                  <X size={18} />
                </button>
              </div>
            </header>

            <nav className="pv-tabs" role="tablist">
              {DRAWER_TABS.map(({ id, label, icon: Icon }) => (
                <button
                  key={id}
                  role="tab"
                  aria-selected={tab === id}
                  className={`pv-tab${tab === id ? " active" : ""}`}
                  type="button"
                  onClick={() => setTab(id)}
                >
                  <Icon size={14} /> {label}
                </button>
              ))}
            </nav>

            <div className="drawer-body">
              {tab === "overview" && (
                <div className="pv-stack">
                  {detail.job_description && (
                    <details className="pv-details" open>
                      <summary>Job description snapshot</summary>
                      <p className="pv-prewrap">{detail.job_description}</p>
                    </details>
                  )}
                  <div className="pv-field-grid">
                    <label>
                      Salary
                      <input
                        value={form.salary}
                        onChange={(event) => setForm((f) => ({ ...f, salary: event.target.value }))}
                        placeholder="e.g. 18-24 LPA"
                      />
                    </label>
                    <label>
                      Recruiter
                      <input
                        value={form.recruiter_name}
                        onChange={(event) =>
                          setForm((f) => ({ ...f, recruiter_name: event.target.value }))
                        }
                        placeholder="Name"
                      />
                    </label>
                    <label>
                      Recruiter contact
                      <input
                        value={form.recruiter_contact}
                        onChange={(event) =>
                          setForm((f) => ({ ...f, recruiter_contact: event.target.value }))
                        }
                        placeholder="Email / phone"
                      />
                    </label>
                    <label>
                      Source URL
                      <input
                        value={form.source_url}
                        onChange={(event) =>
                          setForm((f) => ({ ...f, source_url: event.target.value }))
                        }
                        placeholder="https://…"
                      />
                    </label>
                  </div>
                  <label className="pv-label">
                    Personal notes
                    <textarea
                      rows={4}
                      value={form.notes}
                      onChange={(event) => setForm((f) => ({ ...f, notes: event.target.value }))}
                      placeholder="Interview impressions, salary discussion, contacts…"
                    />
                  </label>
                  <div className="pv-row">
                    <button
                      className="button"
                      type="button"
                      disabled={busy === "patch"}
                      onClick={() => patchApplication(form, "Details saved")}
                    >
                      {busy === "patch" ? <Loader2 className="spin" size={15} /> : <BadgeCheck size={15} />}
                      Save details
                    </button>
                    <span className="pv-muted">
                      Applied: {formatDate(detail.applied_at)} · Created: {formatDate(detail.created_at)}
                    </span>
                  </div>

                  <div className="pv-subhead">
                    <Calendar size={15} /> Reminders
                  </div>
                  {(detail.reminders || []).length ? (
                    <ul className="pv-list">
                      {detail.reminders.map((reminder) => (
                        <li key={reminder.id} className={reminder.done ? "done" : reminder.overdue ? "overdue" : ""}>
                          <span>{reminder.message}</span>
                          <span className="pv-muted">{formatDate(reminder.due_at)}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="pv-muted">No reminders for this application yet.</p>
                  )}
                  <div className="pv-row">
                    <select
                      className="pv-select"
                      value={reminderDays}
                      onChange={(event) => setReminderDays(event.target.value)}
                      aria-label="Reminder offset"
                    >
                      <option value="1">in 1 day</option>
                      <option value="3">in 3 days</option>
                      <option value="5">in 5 days</option>
                      <option value="7">in 1 week</option>
                    </select>
                    <button
                      className="button secondary"
                      type="button"
                      disabled={busy === "reminder"}
                      onClick={addReminder}
                    >
                      {busy === "reminder" ? <Loader2 className="spin" size={15} /> : <BellPlus size={15} />}
                      Add follow-up reminder
                    </button>
                  </div>

                  <div className="pv-danger-row">
                    {confirmDelete ? (
                      <>
                        <span>Delete this application and its workspace?</span>
                        <button className="button danger" type="button" onClick={removeApplication}>
                          {busy === "delete" ? <Loader2 className="spin" size={15} /> : <Trash2 size={15} />}
                          Yes, delete
                        </button>
                        <button className="button secondary" type="button" onClick={() => setConfirmDelete(false)}>
                          Cancel
                        </button>
                      </>
                    ) : (
                      <button className="button secondary" type="button" onClick={() => setConfirmDelete(true)}>
                        <Trash2 size={15} /> Delete application
                      </button>
                    )}
                  </div>
                </div>
              )}

              {tab === "match" && (
                <div className="pv-stack">
                  <div className="pv-row">
                    <button
                      className="button"
                      type="button"
                      disabled={busy === "match"}
                      onClick={() => generate("match", "Match evidence updated")}
                    >
                      {busy === "match" ? <Loader2 className="spin" size={15} /> : <Sparkles size={15} />}
                      {detail.match_evidence ? "Recompute match" : "Compute match"}
                    </button>
                    {detail.match_evidence && (
                      <span className="pv-muted">
                        Confidence: <strong>{detail.match_evidence.confidence}</strong>
                        {detail.match_score != null && (
                          <>
                            {" · "}Score: <strong>{detail.match_score}%</strong>
                          </>
                        )}
                      </span>
                    )}
                  </div>
                  {detail.match_evidence ? (
                    <>
                      <p className="pv-muted">{detail.match_evidence.explanation}</p>
                      <table className="evidence-table">
                        <thead>
                          <tr>
                            <th>Requirement</th>
                            <th>Resume evidence</th>
                            <th>Result</th>
                          </tr>
                        </thead>
                        <tbody>
                          {detail.match_evidence.rows.map((row) => (
                            <tr key={row.requirement}>
                              <td>{row.requirement}</td>
                              <td className="evidence-cell">{row.evidence || "No evidence found"}</td>
                              <td>
                                <span className={`strength strength-${row.strength}`}>{row.strength}</span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </>
                  ) : (
                    <p className="pv-muted">
                      Compute the match to see requirement-by-requirement evidence from your resume.
                    </p>
                  )}
                </div>
              )}

              {tab === "documents" && (
                <div className="pv-stack">
                  <div className="pv-subhead">
                    <Mail size={15} /> Cover letter
                    <span className="pv-actions">
                      <button
                        className="button secondary tiny"
                        type="button"
                        disabled={busy === "cover_letter"}
                        onClick={() => generate("cover_letter", "Cover letter generated")}
                      >
                        {busy === "cover_letter" ? <Loader2 className="spin" size={13} /> : <Sparkles size={13} />}
                        {detail.cover_letter ? "Regenerate" : "Generate"}
                      </button>
                      {detail.cover_letter && (
                        <button
                          className="button secondary tiny"
                          type="button"
                          onClick={() => copyText(detail.cover_letter, "Cover letter")}
                        >
                          Copy
                        </button>
                      )}
                    </span>
                  </div>
                  {detail.cover_letter ? (
                    <pre className="pv-doc">{detail.cover_letter}</pre>
                  ) : (
                    <p className="pv-muted">No cover letter yet.</p>
                  )}

                  <div className="pv-subhead">
                    <Send size={15} /> Follow-up email
                    <span className="pv-actions">
                      <button
                        className="button secondary tiny"
                        type="button"
                        disabled={busy === "followup"}
                        onClick={() => generate("followup", "Follow-up email drafted")}
                      >
                        {busy === "followup" ? <Loader2 className="spin" size={13} /> : <Sparkles size={13} />}
                        {detail.followup_email ? "Regenerate" : "Generate"}
                      </button>
                      {detail.followup_email && (
                        <button
                          className="button secondary tiny"
                          type="button"
                          onClick={() => copyText(detail.followup_email, "Follow-up email")}
                        >
                          Copy
                        </button>
                      )}
                    </span>
                  </div>
                  {detail.followup_email ? (
                    <pre className="pv-doc">{detail.followup_email}</pre>
                  ) : (
                    <p className="pv-muted">Generate after applying — it uses your applied date.</p>
                  )}

                  <div className="pv-subhead">
                    <FileText size={15} /> Submitted resume
                  </div>
                  <p className="pv-muted">
                    {detail.resume_version
                      ? `Linked version: ${detail.resume_version.name}`
                      : "No version linked yet — tailor one in the Resumes tab and it will be linked here on save."}
                  </p>
                </div>
              )}

              {tab === "interview" && (
                <div className="pv-stack">
                  <div className="pv-row">
                    <button
                      className="button"
                      type="button"
                      disabled={busy === "interview"}
                      onClick={() => generate("interview", "Interview prep generated")}
                    >
                      {busy === "interview" ? <Loader2 className="spin" size={15} /> : <Sparkles size={15} />}
                      {detail.interview_prep ? "Regenerate prep" : "Generate prep"}
                    </button>
                    <button
                      className="button secondary"
                      type="button"
                      disabled={busy === "research"}
                      onClick={() => generate("research", "Company research drafted")}
                    >
                      {busy === "research" ? <Loader2 className="spin" size={15} /> : <Building2 size={15} />}
                      Company research
                    </button>
                  </div>

                  {detail.interview_prep && (
                    <>
                      {[
                        ["Technical questions", detail.interview_prep.technical_questions],
                        ["Behavioral questions", detail.interview_prep.behavioral_questions],
                        ["Questions to ask them", detail.interview_prep.questions_to_ask],
                        ["Your STAR stories", detail.interview_prep.star_stories],
                      ].map(([label, items]) =>
                        items?.length ? (
                          <div key={label}>
                            <div className="pv-subhead">{label}</div>
                            <ul className="pv-bullets">
                              {items.map((item) => (
                                <li key={item}>{item}</li>
                              ))}
                            </ul>
                          </div>
                        ) : null,
                      )}
                    </>
                  )}

                  {detail.company_research && (
                    <>
                      <div className="pv-subhead">Company research</div>
                      <pre className="pv-doc">{detail.company_research}</pre>
                    </>
                  )}

                  {!detail.interview_prep && !detail.company_research && (
                    <p className="pv-muted">
                      Generate likely questions, STAR stories from your achievement library, and a
                      research brief for this company.
                    </p>
                  )}
                </div>
              )}
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
