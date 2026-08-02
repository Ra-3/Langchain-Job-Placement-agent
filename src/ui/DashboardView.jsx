import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  BellRing,
  BriefcaseBusiness,
  Building2,
  Check,
  CheckCircle2,
  Circle,
  Clock3,
  FileCheck2,
  FileText,
  LoaderCircle,
  MapPin,
  Search,
  Sparkles,
  Target,
  TrendingUp,
  Trophy,
  UserRound,
} from "lucide-react";
import { api } from "../api/client";
import useAccessToken from "./useAccessToken";

const LOCAL_AUTH = {
  enabled: false,
  isAuthenticated: true,
  user: null,
};

const PIPELINE_ORDER = [
  "discovered",
  "saved",
  "preparing",
  "applied",
  "interview",
  "offer",
  "rejected",
];

const ACTIVE_STATUSES = new Set(["discovered", "saved", "preparing", "applied", "interview"]);

const STATUS_LABELS = {
  discovered: "Discovered",
  saved: "Saved",
  preparing: "Preparing",
  applied: "Applied",
  interview: "Interview",
  offer: "Offer",
  rejected: "Closed",
};

const JOURNEY_STEPS = [
  {
    title: "Set your direction",
    description: "Define the roles, locations, and work style you want.",
    icon: Target,
  },
  {
    title: "Build your resume foundation",
    description: "Keep one master resume ready for evidence-based tailoring.",
    icon: FileText,
  },
  {
    title: "Find matched roles",
    description: "Search live roles and review fresh matches in one place.",
    icon: Search,
  },
  {
    title: "Prepare each application",
    description: "Tailor the resume, cover letter, and company research together.",
    icon: FileCheck2,
  },
  {
    title: "Apply and follow up",
    description: "Track every submission and act on reminders before they go cold.",
    icon: TrendingUp,
  },
  {
    title: "Interview and land the role",
    description: "Turn the job context into focused preparation and a confident decision.",
    icon: Trophy,
  },
];

const emptyDashboardData = () => ({
  profile: {},
  resumes: { master: null, versions: [] },
  board: {},
  reminders: [],
  digest: [],
});

function hasValue(value) {
  if (Array.isArray(value)) return value.some((item) => String(item || "").trim());
  return Boolean(String(value || "").trim());
}

function firstValue(value) {
  if (Array.isArray(value)) return String(value.find((item) => hasValue(item)) || "");
  if (typeof value === "string") return value.split(",")[0]?.trim() || "";
  return "";
}

function firstName(value) {
  return String(value || "").trim().split(/\s+/)[0] || "";
}

function formatDate(value, includeTime = false) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    ...(includeTime ? { hour: "numeric", minute: "2-digit" } : {}),
  });
}

function resultValue(result, fallback) {
  return result?.status === "fulfilled" ? result.value : fallback;
}

function applicationTimestamp(application) {
  const value = application.updated_at || application.created_at || application.applied_at;
  const timestamp = value ? new Date(value).getTime() : 0;
  return Number.isNaN(timestamp) ? 0 : timestamp;
}

function statusClassName(status) {
  const suffix = String(status || "saved")
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "-");
  return `dashboard-home-status dashboard-home-status-${suffix}`;
}

function SignedOutPreview({ onLogin }) {
  return (
    <div className="dashboard-home-shell dashboard-home-shell-preview">
      <section className="dashboard-home-hero dashboard-home-hero-preview">
        <div className="dashboard-home-hero-copy">
          <p className="dashboard-home-eyebrow">
            <Sparkles size={15} aria-hidden="true" />
            One guided job-search workspace
          </p>
          <h1 className="dashboard-home-title">Move from job search to signed offer with a clear next step.</h1>
          <p className="dashboard-home-intro">
            Build your profile once, find relevant roles, tailor every application, and keep
            follow-ups and interviews moving without losing context between tools.
          </p>
        </div>
        <button className="dashboard-home-hero-action" type="button" onClick={onLogin}>
          <span className="dashboard-home-action-copy">
            <span className="dashboard-home-action-kicker">Start your placement plan</span>
            <strong className="dashboard-home-action-label">Log in to continue</strong>
          </span>
          <ArrowRight size={20} aria-hidden="true" />
        </button>
      </section>

      <section className="dashboard-home-journey" aria-labelledby="dashboard-home-preview-journey">
        <div className="dashboard-home-section-heading">
          <div className="dashboard-home-heading-copy">
            <p className="dashboard-home-section-kicker">The complete journey</p>
            <h2 id="dashboard-home-preview-journey">Six connected steps, one source of truth</h2>
          </div>
          <p className="dashboard-home-section-summary">
            Each stage carries the role, resume, and application context into the next.
          </p>
        </div>
        <ol className="dashboard-home-journey-list">
          {JOURNEY_STEPS.map(({ title, description, icon: Icon }, index) => (
            <li
              className={`dashboard-home-journey-step ${
                index === 0
                  ? "dashboard-home-journey-step-current"
                  : "dashboard-home-journey-step-upcoming"
              }`}
              key={title}
              aria-current={index === 0 ? "step" : undefined}
            >
              <span className="dashboard-home-step-marker">
                <Icon size={18} aria-hidden="true" />
              </span>
              <span className="dashboard-home-step-index">0{index + 1}</span>
              <h3>{title}</h3>
              <p>{description}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="dashboard-home-preview-benefits" aria-label="What the dashboard keeps organized">
        <article className="dashboard-home-preview-benefit">
          <Target size={20} aria-hidden="true" />
          <h2>One next action</h2>
          <p>Your home screen prioritizes the most useful move instead of presenting a console.</p>
        </article>
        <article className="dashboard-home-preview-benefit">
          <BriefcaseBusiness size={20} aria-hidden="true" />
          <h2>A live pipeline</h2>
          <p>Every saved role stays connected to its documents, status, and follow-up history.</p>
        </article>
        <article className="dashboard-home-preview-benefit">
          <BellRing size={20} aria-hidden="true" />
          <h2>Timely focus</h2>
          <p>New matches and due reminders surface together so opportunities do not go quiet.</p>
        </article>
      </section>
    </div>
  );
}

export default function DashboardView({ auth, onNavigate, onLogin }) {
  const resolvedAuth = auth || LOCAL_AUTH;
  const getToken = useAccessToken(resolvedAuth);
  const signedOut = Boolean(resolvedAuth.enabled && !resolvedAuth.isAuthenticated);
  const [dashboard, setDashboard] = useState(emptyDashboardData);
  const [loading, setLoading] = useState(!signedOut);
  const [failedSources, setFailedSources] = useState([]);
  const [searchForm, setSearchForm] = useState({
    role: "",
    location: "",
    experience: "",
  });
  const [searchError, setSearchError] = useState("");

  useEffect(() => {
    if (signedOut) {
      setLoading(false);
      setDashboard(emptyDashboardData());
      setFailedSources([]);
      return undefined;
    }

    let active = true;
    setLoading(true);
    setFailedSources([]);

    (async () => {
      try {
        const token = await getToken();
        const requests = [
          api.getProfile(token),
          api.listResumes(token),
          api.getBoard(token),
          api.listReminders(token),
          api.getDigest(token),
        ];
        const results = await Promise.allSettled(requests);
        if (!active) return;

        const profileResponse = resultValue(results[0], {});
        const resumeResponse = resultValue(results[1], {});
        const boardResponse = resultValue(results[2], {});
        const reminderResponse = resultValue(results[3], {});
        const digestResponse = resultValue(results[4], {});
        const profile = profileResponse?.profile || profileResponse || {};

        setDashboard({
          profile,
          resumes: {
            master: resumeResponse?.master || null,
            versions: Array.isArray(resumeResponse?.versions) ? resumeResponse.versions : [],
          },
          board: boardResponse?.board && typeof boardResponse.board === "object"
            ? boardResponse.board
            : {},
          reminders: Array.isArray(reminderResponse?.reminders)
            ? reminderResponse.reminders
            : [],
          digest: Array.isArray(digestResponse?.items) ? digestResponse.items : [],
        });

        setFailedSources(
          ["profile", "resumes", "application pipeline", "reminders", "job digest"].filter(
            (_, index) => results[index].status === "rejected",
          ),
        );

        setSearchForm((current) => ({
          role: current.role || firstValue(profile.preferred_roles),
          location: current.location || firstValue(profile.preferred_locations),
          experience: current.experience || String(profile.experience || ""),
        }));
      } catch {
        if (!active) return;
        setDashboard(emptyDashboardData());
        setFailedSources([
          "profile",
          "resumes",
          "application pipeline",
          "reminders",
          "job digest",
        ]);
      } finally {
        if (active) setLoading(false);
      }
    })();

    return () => {
      active = false;
    };
    // Token refreshes are handled inside useAccessToken; reload only when the auth state changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resolvedAuth.enabled, resolvedAuth.isAuthenticated]);

  const derived = useMemo(() => {
    const { profile, resumes, board, reminders, digest } = dashboard;
    const masterResume =
      resumes.master ||
      resumes.versions.find((version) => version.is_master || version.isMaster) ||
      null;
    const resumeReady = Boolean(
      masterResume &&
        (hasValue(masterResume.content) ||
          Number(masterResume.characters || masterResume.character_count || 0) > 0),
    );
    const profileReady = Boolean(
      hasValue(profile.preferred_roles) && (hasValue(profile.skills) || hasValue(profile.experience)),
    );

    const seenIds = new Set();
    const applications = [];
    const appendApplications = (status, items) => {
      if (!Array.isArray(items)) return;
      items.forEach((application, index) => {
        if (!application || typeof application !== "object") return;
        const key = application.id == null
          ? `${status}-${application.title || "role"}-${index}`
          : String(application.id);
        if (seenIds.has(key)) return;
        seenIds.add(key);
        applications.push({ ...application, status: application.status || status });
      });
    };

    PIPELINE_ORDER.forEach((status) => appendApplications(status, board[status]));
    Object.entries(board).forEach(([status, items]) => {
      if (!PIPELINE_ORDER.includes(status)) appendApplications(status, items);
    });

    const counts = applications.reduce((totals, application) => {
      const status = application.status || "saved";
      totals[status] = (totals[status] || 0) + 1;
      return totals;
    }, {});
    const activeApplications = applications
      .filter((application) => ACTIVE_STATUSES.has(application.status))
      .sort((a, b) => applicationTimestamp(b) - applicationTimestamp(a))
      .slice(0, 3);
    const activeCount = applications.filter((application) =>
      ACTIVE_STATUSES.has(application.status),
    ).length;
    const sentCount =
      (counts.applied || 0) +
      (counts.interview || 0) +
      (counts.offer || 0) +
      (counts.rejected || 0);
    const preparationCount =
      (counts.preparing || 0) +
      (counts.applied || 0) +
      (counts.interview || 0) +
      (counts.offer || 0) +
      (counts.rejected || 0);

    const readinessChecks = [
      hasValue(profile.full_name) || hasValue(resolvedAuth.user?.name),
      hasValue(profile.preferred_roles),
      hasValue(profile.preferred_locations) || hasValue(profile.remote_preference),
      hasValue(profile.experience),
      hasValue(profile.skills),
      resumeReady,
    ];
    const readiness = Math.round(
      (readinessChecks.filter(Boolean).length / readinessChecks.length) * 100,
    );
    const overdueReminders = reminders.filter((reminder) => {
      if (reminder.overdue) return true;
      const dueAt = reminder.due_at ? new Date(reminder.due_at).getTime() : Number.POSITIVE_INFINITY;
      return !Number.isNaN(dueAt) && dueAt < Date.now();
    });

    const milestoneChecks = [
      profileReady,
      resumeReady,
      applications.length > 0 || digest.length > 0,
      preparationCount > 0,
      sentCount > 0,
      (counts.offer || 0) > 0,
    ];
    const firstOpenStep = milestoneChecks.findIndex((complete) => !complete);

    let nextAction;
    if (!profileReady) {
      nextAction = {
        kicker: "Start with your target",
        label: "Complete your career profile",
        view: "profile",
      };
    } else if (!resumeReady) {
      nextAction = {
        kicker: "Build the source of truth",
        label: "Add your master resume",
        view: "resumes",
      };
    } else if (overdueReminders.length > 0) {
      nextAction = {
        kicker: `${overdueReminders.length} follow-up${overdueReminders.length === 1 ? "" : "s"} overdue`,
        label: "Handle your follow-ups",
        view: "prep",
        payload: { focus: "reminders" },
      };
    } else if ((counts.interview || 0) > 0) {
      const interview = applications.find((application) => application.status === "interview");
      nextAction = {
        kicker: "An interview is in motion",
        label: "Prepare for the conversation",
        view: "tracker",
        payload: { applicationId: interview?.id, tab: "interview" },
      };
    } else if (digest.length > 0) {
      nextAction = {
        kicker: `${digest.length} fresh match${digest.length === 1 ? "" : "es"} waiting`,
        label: "Review new job matches",
        view: "prep",
        payload: { focus: "digest" },
      };
    } else if (applications.length === 0) {
      nextAction = {
        kicker: "Your foundation is ready",
        label: "Find your first matched role",
        view: "agent",
        payload: {
          role: firstValue(profile.preferred_roles),
          location: firstValue(profile.preferred_locations),
          experience: String(profile.experience || ""),
        },
      };
    } else if ((counts.saved || 0) + (counts.preparing || 0) > 0) {
      nextAction = {
        kicker: "Move a saved role forward",
        label: "Prepare your next application",
        view: "tracker",
      };
    } else {
      nextAction = {
        kicker: "Keep the pipeline moving",
        label: "Review your applications",
        view: "tracker",
      };
    }

    return {
      activeApplications,
      activeCount,
      counts,
      digest,
      firstOpenStep,
      nextAction,
      profile,
      readiness,
      reminders,
      sentCount,
    };
  }, [dashboard, resolvedAuth.user?.name]);

  if (signedOut) return <SignedOutPreview onLogin={onLogin} />;

  const displayName = firstName(
    derived.profile.full_name ||
      resolvedAuth.user?.given_name ||
      resolvedAuth.user?.name,
  );

  const navigate = (view, payload) => {
    if (typeof onNavigate === "function") onNavigate(view, payload);
  };

  const submitSearch = (event) => {
    event.preventDefault();
    const role = searchForm.role.trim();
    if (!role) {
      setSearchError("Enter the role you want to find.");
      return;
    }
    setSearchError("");
    navigate("agent", {
      role,
      location: searchForm.location.trim(),
      experience: searchForm.experience.trim(),
    });
  };

  if (loading) {
    return (
      <div className="dashboard-home-shell" aria-busy="true">
        <section className="dashboard-home-loading" aria-live="polite">
          <LoaderCircle className="dashboard-home-loading-icon" size={24} aria-hidden="true" />
          <div>
            <p className="dashboard-home-section-kicker">Building your plan</p>
            <h1>Bringing your profile, pipeline, and next actions together…</h1>
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="dashboard-home-shell">
      <section className="dashboard-home-hero" aria-labelledby="dashboard-home-title">
        <div className="dashboard-home-hero-copy">
          <p className="dashboard-home-eyebrow">
            <Sparkles size={15} aria-hidden="true" />
            Your placement plan · {derived.readiness}% ready
          </p>
          <h1 className="dashboard-home-title" id="dashboard-home-title">
            {displayName
              ? `${displayName}, here is the shortest path to your next offer.`
              : "Here is the shortest path to your next offer."}
          </h1>
          <p className="dashboard-home-intro">
            Your profile, applications, new matches, and follow-ups are organized into one
            continuous job-search journey.
          </p>
          <div className="dashboard-home-readiness">
            <div className="dashboard-home-readiness-header">
              <span>Search readiness</span>
              <strong>{derived.readiness}%</strong>
            </div>
            <progress
              className="dashboard-home-readiness-progress"
              value={derived.readiness}
              max="100"
              aria-label={`Job-search readiness: ${derived.readiness}%`}
            >
              {derived.readiness}%
            </progress>
          </div>
        </div>
        <button
          className="dashboard-home-hero-action"
          type="button"
          onClick={() =>
            navigate(derived.nextAction.view, derived.nextAction.payload)
          }
        >
          <span className="dashboard-home-action-copy">
            <span className="dashboard-home-action-kicker">{derived.nextAction.kicker}</span>
            <strong className="dashboard-home-action-label">{derived.nextAction.label}</strong>
          </span>
          <ArrowRight size={20} aria-hidden="true" />
        </button>
      </section>

      {failedSources.length > 0 && (
        <div className="dashboard-home-notice" role="status">
          <Circle size={10} aria-hidden="true" />
          <span>
            Some live details are temporarily unavailable
            {failedSources.length < 5 ? ` (${failedSources.join(", ")})` : ""}. You can still
            continue with the rest of your plan.
          </span>
        </div>
      )}

      <section className="dashboard-home-search" aria-labelledby="dashboard-home-search-title">
        <div className="dashboard-home-search-heading">
          <div className="dashboard-home-heading-icon">
            <Search size={19} aria-hidden="true" />
          </div>
          <div>
            <p className="dashboard-home-section-kicker">Quick job search</p>
            <h2 id="dashboard-home-search-title">Start with a focused brief</h2>
          </div>
        </div>
        <form className="dashboard-home-search-form" onSubmit={submitSearch}>
          <label className="dashboard-home-field" htmlFor="dashboard-home-role">
            <span>Target role</span>
            <input
              id="dashboard-home-role"
              name="role"
              value={searchForm.role}
              onChange={(event) =>
                setSearchForm((current) => ({ ...current, role: event.target.value }))
              }
              placeholder="e.g. Backend Developer"
              autoComplete="organization-title"
              required
            />
          </label>
          <label className="dashboard-home-field" htmlFor="dashboard-home-location">
            <span>Location</span>
            <input
              id="dashboard-home-location"
              name="location"
              value={searchForm.location}
              onChange={(event) =>
                setSearchForm((current) => ({ ...current, location: event.target.value }))
              }
              placeholder="e.g. Bengaluru or Remote"
              autoComplete="address-level2"
            />
          </label>
          <label className="dashboard-home-field" htmlFor="dashboard-home-experience">
            <span>Experience</span>
            <input
              id="dashboard-home-experience"
              name="experience"
              value={searchForm.experience}
              onChange={(event) =>
                setSearchForm((current) => ({ ...current, experience: event.target.value }))
              }
              placeholder="e.g. 3 years"
            />
          </label>
          <button className="dashboard-home-search-submit" type="submit">
            Search with the agent
            <ArrowRight size={17} aria-hidden="true" />
          </button>
        </form>
        <p className="dashboard-home-field-error" aria-live="polite">
          {searchError}
        </p>
      </section>

      <section className="dashboard-home-journey" aria-labelledby="dashboard-home-journey-title">
        <div className="dashboard-home-section-heading">
          <div className="dashboard-home-heading-copy">
            <p className="dashboard-home-section-kicker">Your job-search journey</p>
            <h2 id="dashboard-home-journey-title">One stage leads into the next</h2>
          </div>
          <p className="dashboard-home-section-summary">
            Completed work stays connected, so you never have to rebuild context for the next step.
          </p>
        </div>
        <ol className="dashboard-home-journey-list">
          {JOURNEY_STEPS.map(({ title, description, icon: Icon }, index) => {
            const complete =
              derived.firstOpenStep === -1 || index < derived.firstOpenStep;
            const current = index === derived.firstOpenStep;
            const state = complete ? "complete" : current ? "current" : "upcoming";
            return (
              <li
                className={`dashboard-home-journey-step dashboard-home-journey-step-${state}`}
                key={title}
                aria-current={current ? "step" : undefined}
              >
                <span className="dashboard-home-step-marker">
                  {complete ? (
                    <Check size={18} aria-hidden="true" />
                  ) : (
                    <Icon size={18} aria-hidden="true" />
                  )}
                </span>
                <span className="dashboard-home-step-index">0{index + 1}</span>
                <h3>{title}</h3>
                <p>{description}</p>
                <span className="dashboard-home-step-status">
                  {complete ? "Complete" : current ? "Your next stage" : "Upcoming"}
                </span>
              </li>
            );
          })}
        </ol>
      </section>

      <section className="dashboard-home-metrics" aria-labelledby="dashboard-home-metrics-title">
        <div className="dashboard-home-section-heading">
          <div className="dashboard-home-heading-copy">
            <p className="dashboard-home-section-kicker">Pipeline health</p>
            <h2 id="dashboard-home-metrics-title">Your search, at a glance</h2>
          </div>
        </div>
        <dl className="dashboard-home-metric-list">
          <div className="dashboard-home-metric">
            <dt>Active roles</dt>
            <dd>{derived.activeCount}</dd>
            <span>Saved through interview</span>
          </div>
          <div className="dashboard-home-metric">
            <dt>Applications sent</dt>
            <dd>{derived.sentCount}</dd>
            <span>Including later-stage outcomes</span>
          </div>
          <div className="dashboard-home-metric">
            <dt>Interviews</dt>
            <dd>{derived.counts.interview || 0}</dd>
            <span>Conversations in progress</span>
          </div>
          <div className="dashboard-home-metric dashboard-home-metric-highlight">
            <dt>Offers</dt>
            <dd>{derived.counts.offer || 0}</dd>
            <span>Roles ready for a decision</span>
          </div>
        </dl>
      </section>

      <div className="dashboard-home-workspace">
        <section
          className="dashboard-home-applications"
          aria-labelledby="dashboard-home-applications-title"
        >
          <div className="dashboard-home-section-heading">
            <div className="dashboard-home-heading-copy">
              <p className="dashboard-home-section-kicker">Active applications</p>
              <h2 id="dashboard-home-applications-title">Roles currently moving</h2>
            </div>
            <span className="dashboard-home-section-count">{derived.activeCount} active</span>
          </div>

          {derived.activeApplications.length > 0 ? (
            <div className="dashboard-home-application-list">
              {derived.activeApplications.map((application, index) => {
                const applicationKey =
                  application.id == null
                    ? `${application.status}-${application.title}-${index}`
                    : application.id;
                const updated = formatDate(application.updated_at || application.created_at);
                return (
                  <button
                    className="dashboard-home-application"
                    type="button"
                    key={applicationKey}
                    onClick={() =>
                      navigate("tracker", { applicationId: application.id })
                    }
                    aria-label={`Open ${application.title || "application"}${
                      application.company ? ` at ${application.company}` : ""
                    }`}
                  >
                    <span className="dashboard-home-application-main">
                      <span className="dashboard-home-application-heading">
                        <strong>{application.title || "Untitled role"}</strong>
                        <span className={statusClassName(application.status)}>
                          {STATUS_LABELS[application.status] || application.status || "Saved"}
                        </span>
                      </span>
                      <span className="dashboard-home-application-meta">
                        <span>
                          <Building2 size={14} aria-hidden="true" />
                          {application.company || "Company not listed"}
                        </span>
                        {application.location && (
                          <span>
                            <MapPin size={14} aria-hidden="true" />
                            {application.location}
                          </span>
                        )}
                      </span>
                    </span>
                    <span className="dashboard-home-application-side">
                      {application.match_score != null && (
                        <strong className="dashboard-home-match">
                          {application.match_score}% match
                        </strong>
                      )}
                      {updated && <span>Updated {updated}</span>}
                      <ArrowRight size={17} aria-hidden="true" />
                    </span>
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="dashboard-home-empty">
              <BriefcaseBusiness size={23} aria-hidden="true" />
              <div>
                <h3>Your active pipeline will appear here.</h3>
                <p>
                  Search for a role, save a strong match, and the application will stay connected
                  to every document and follow-up.
                </p>
              </div>
            </div>
          )}
        </section>

        <section className="dashboard-home-focus" aria-labelledby="dashboard-home-focus-title">
          <div className="dashboard-home-section-heading">
            <div className="dashboard-home-heading-copy">
              <p className="dashboard-home-section-kicker">Today’s focus</p>
              <h2 id="dashboard-home-focus-title">Matches and follow-ups</h2>
            </div>
          </div>

          <div className="dashboard-home-focus-group">
            <div className="dashboard-home-focus-heading">
              <BellRing size={17} aria-hidden="true" />
              <h3>Reminders</h3>
              <span>{derived.reminders.length}</span>
            </div>
            {derived.reminders.length > 0 ? (
              <ul className="dashboard-home-focus-list">
                {derived.reminders.slice(0, 2).map((reminder, index) => {
                  const due = formatDate(reminder.due_at, true);
                  const overdue =
                    reminder.overdue ||
                    (reminder.due_at &&
                      !Number.isNaN(new Date(reminder.due_at).getTime()) &&
                      new Date(reminder.due_at).getTime() < Date.now());
                  return (
                    <li
                      className={`dashboard-home-focus-item ${
                        overdue ? "dashboard-home-focus-item-urgent" : ""
                      }`}
                      key={reminder.id ?? `${reminder.message}-${index}`}
                    >
                      <span className="dashboard-home-focus-item-icon">
                        <Clock3 size={15} aria-hidden="true" />
                      </span>
                      <span className="dashboard-home-focus-item-copy">
                        <strong>{reminder.message || "Application follow-up"}</strong>
                        <span>
                          {overdue ? "Overdue" : due ? `Due ${due}` : "No due date"}
                          {reminder.application_label
                            ? ` · ${reminder.application_label}`
                            : ""}
                        </span>
                      </span>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="dashboard-home-focus-empty">No follow-ups are due right now.</p>
            )}
          </div>

          <div className="dashboard-home-focus-group">
            <div className="dashboard-home-focus-heading">
              <Sparkles size={17} aria-hidden="true" />
              <h3>Fresh matches</h3>
              <span>{derived.digest.length}</span>
            </div>
            {derived.digest.length > 0 ? (
              <ul className="dashboard-home-focus-list">
                {derived.digest.slice(0, 2).map((item, index) => (
                  <li
                    className="dashboard-home-focus-item"
                    key={item.id ?? `${item.title}-${index}`}
                  >
                    <span className="dashboard-home-focus-item-icon">
                      <BriefcaseBusiness size={15} aria-hidden="true" />
                    </span>
                    <span className="dashboard-home-focus-item-copy">
                      <strong>{item.title || "Untitled role"}</strong>
                      <span>
                        {item.company || "Company not listed"}
                        {item.location ? ` · ${item.location}` : ""}
                        {item.match != null ? ` · ${item.match}% match` : ""}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="dashboard-home-focus-empty">
                New roles from saved searches will collect here.
              </p>
            )}
          </div>

          <button
            className="dashboard-home-focus-action"
            type="button"
            onClick={() => navigate("prep", { focus: "digest" })}
          >
            Review searches and reminders
            <ArrowRight size={16} aria-hidden="true" />
          </button>
        </section>
      </div>

      <section className="dashboard-home-continuity" aria-label="How your information stays connected">
        <span className="dashboard-home-continuity-icon">
          <CheckCircle2 size={19} aria-hidden="true" />
        </span>
        <div>
          <strong>Context carries forward automatically.</strong>
          <p>
            The role you choose informs resume tailoring, cover letters, interview preparation,
            and follow-ups throughout the application.
          </p>
        </div>
        <UserRound size={20} aria-hidden="true" />
      </section>
    </div>
  );
}
