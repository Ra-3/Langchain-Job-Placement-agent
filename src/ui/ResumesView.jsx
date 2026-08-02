import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  BadgeCheck,
  CheckCircle2,
  Copy,
  FileText,
  GitCompareArrows,
  Loader2,
  ShieldCheck,
  Sparkles,
  Star,
  Trash2,
} from "lucide-react";
import { api } from "../api/client";
import { useToast } from "./ToastProvider";
import useAccessToken from "./useAccessToken";

const TAILOR_AUDIENCES = [
  { id: "ats", label: "ATS", description: "Mirror verified keywords and standard headings." },
  { id: "human", label: "Recruiter", description: "Lead with relevant impact and a clear career story." },
  { id: "networking", label: "Referral", description: "Make the resume concise and easy to forward." },
];

const asList = (value) => (Array.isArray(value) ? value : []);

function itemText(item, fallback = "Review this item") {
  if (typeof item === "string") return item;
  if (!item || typeof item !== "object") return fallback;
  return item.message
    || item.context
    || item.label
    || item.title
    || item.name
    || item.claim
    || item.text
    || item.value
    || fallback;
}

function normalizeChecks(checks) {
  if (Array.isArray(checks)) return checks;
  if (!checks || typeof checks !== "object") return [];
  return Object.entries(checks).map(([label, value]) =>
    typeof value === "object" && value !== null
      ? { label: label.replace(/[_-]+/g, " "), ...value }
      : { label: label.replace(/[_-]+/g, " "), passed: Boolean(value) },
  );
}

function checkPassed(check) {
  if (typeof check === "boolean") return check;
  if (!check || typeof check !== "object") return false;
  if (typeof check.passed === "boolean") return check.passed;
  if (typeof check.ok === "boolean") return check.ok;
  return ["pass", "passed", "ready", "ok", "success"].includes(String(check.status || "").toLowerCase());
}

function matchScore(match) {
  if (typeof match === "number") return match;
  if (!match || typeof match !== "object") return null;
  const value = match.score ?? match.match_score ?? match.match;
  return typeof value === "number" ? value : null;
}

function evidenceDetail(item) {
  if (!item || typeof item !== "object") return "";
  return item.metrics || item.snippet || item.evidence || item.detail || item.content || item.source || "";
}

function ReadinessGate({ readiness, compact = false }) {
  if (!readiness || typeof readiness !== "object") return null;
  const blockers = asList(readiness.blockers);
  const warnings = asList(readiness.warnings);
  const checks = normalizeChecks(readiness.checks);
  const isBlocked = blockers.length > 0;
  const isReady = readiness.ready === true && !isBlocked;
  const score = typeof readiness.score === "number" ? readiness.score : null;

  return (
    <section
      className={`resume-readiness-gate${compact ? " compact" : ""}${isBlocked ? " is-blocked" : isReady ? " is-ready" : " needs-review"}`}
      role={isBlocked ? "alert" : "status"}
    >
      <div className="resume-readiness-head">
        <span className="resume-readiness-icon" aria-hidden="true">
          {isBlocked ? <AlertTriangle size={16} /> : <ShieldCheck size={16} />}
        </span>
        <span>
          <strong>{isBlocked ? "Fix before approval" : isReady ? "Ready to approve" : "Readiness review"}</strong>
          <small>
            {isBlocked
              ? `${blockers.length} hard blocker${blockers.length === 1 ? "" : "s"}`
              : warnings.length
                ? `${warnings.length} improvement${warnings.length === 1 ? "" : "s"} suggested`
                : "No hard blockers detected"}
          </small>
        </span>
        {score != null && <strong className="resume-readiness-score">{score}%</strong>}
      </div>

      {blockers.length > 0 && (
        <ul className="resume-readiness-list blockers">
          {blockers.map((blocker, index) => <li key={`${itemText(blocker)}-${index}`}>{itemText(blocker)}</li>)}
        </ul>
      )}
      {!compact && warnings.length > 0 && (
        <ul className="resume-readiness-list warnings">
          {warnings.map((warning, index) => <li key={`${itemText(warning)}-${index}`}>{itemText(warning)}</li>)}
        </ul>
      )}
      {checks.length > 0 && (
        <div className="resume-readiness-checks" aria-label="Resume readiness checks">
          {checks.map((check, index) => {
            const passed = checkPassed(check);
            return (
              <span className={passed ? "passed" : "pending"} key={`${itemText(check, `Check ${index + 1}`)}-${index}`}>
                {passed ? <CheckCircle2 size={12} /> : <AlertTriangle size={12} />}
                {itemText(check, `Check ${index + 1}`)}
              </span>
            );
          })}
        </div>
      )}
    </section>
  );
}

function DiffView({ diff }) {
  if (!diff) return null;
  return (
    <pre className="diff-view">
      {diff.split("\n").map((line, index) => {
        let tone = "";
        if (line.startsWith("+") && !line.startsWith("+++")) tone = "add";
        else if (line.startsWith("-") && !line.startsWith("---")) tone = "del";
        else if (line.startsWith("@@")) tone = "hunk";
        return (
          <span key={index} className={tone}>
            {line || " "}
            {"\n"}
          </span>
        );
      })}
    </pre>
  );
}

export default function ResumesView({ auth, onNavigate }) {
  const getToken = useAccessToken(auth);
  const { notify } = useToast();
  const [versions, setVersions] = useState([]);
  const [applications, setApplications] = useState([]);
  const [achievements, setAchievements] = useState([]);
  const [readiness, setReadiness] = useState(null);
  const [selected, setSelected] = useState(null); // full version being viewed/edited
  const [busy, setBusy] = useState(null);
  const [tailorAppId, setTailorAppId] = useState("");
  const [tailorStyle, setTailorStyle] = useState("ats");
  const [selectedAchievementIds, setSelectedAchievementIds] = useState([]);
  const [proposal, setProposal] = useState(null);
  const [proposalName, setProposalName] = useState("");
  const [claimsVerified, setClaimsVerified] = useState(false);
  const [showDiff, setShowDiff] = useState(true);
  const [loading, setLoading] = useState(true);

  const proposalReadiness = proposal?.readiness || readiness;
  const readinessBlockers = asList(proposalReadiness?.blockers);
  const unsupportedClaims = asList(proposal?.unsupported_claims);
  const hasUnsupportedClaims = unsupportedClaims.length > 0;
  // A proposal with only unsupported claims can still be approved after the
  // user explicitly verifies them. Readiness blockers remain non-overridable.
  const hardReadinessBlocked = readinessBlockers.length > 0
    || Boolean(proposal?.approval_blocked && !hasUnsupportedClaims);
  const approvalDisabled = busy === "approve"
    || hardReadinessBlocked
    || (hasUnsupportedClaims && !claimsVerified);
  const beforeScore = matchScore(proposal?.before_match);
  const afterScore = matchScore(proposal?.after_match);
  const usedEvidence = asList(proposal?.used_evidence);
  const evidenceCandidates = asList(proposal?.evidence_candidates);

  const fail = (title) => (error) =>
    notify({ title, description: error.message, intent: "danger" });

  const refresh = async ({ selectDefault = false } = {}) => {
    try {
      const token = await getToken();
      const [resumes, apps, evidence] = await Promise.all([
        api.listResumes(token),
        api.listApplications(null, token),
        api.listAchievements(token).catch(() => ({ achievements: [] })),
      ]);
      setVersions(resumes.versions || []);
      setApplications(apps.applications || []);
      setReadiness(resumes.readiness || null);
      const availableAchievements = evidence.achievements || [];
      setAchievements(availableAchievements);
      setSelectedAchievementIds((current) =>
        current.filter((id) => availableAchievements.some((achievement) => String(achievement.id) === String(id))),
      );
      if (selectDefault) {
        setSelected((current) => current || resumes.master || null);
      }
    } catch (error) {
      fail("Could not load resumes")(error);
    }
  };

  useEffect(() => {
    refresh({ selectDefault: true }).finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const openVersion = async (id) => {
    try {
      const token = await getToken();
      const data = await api.getResumeVersion(id, token);
      setSelected(data.version);
      setProposal(null);
      setClaimsVerified(false);
    } catch (error) {
      fail("Could not open the version")(error);
    }
  };

  const saveSelected = async () => {
    if (!selected) return;
    setBusy("save");
    try {
      const token = await getToken();
      let data;
      if (selected.is_master) {
        data = await api.setMasterResume({ content: selected.content, name: selected.name }, token);
      } else {
        data = await api.updateResumeVersion(
          selected.id,
          { content: selected.content, name: selected.name, notes: selected.notes },
          token,
        );
      }
      setSelected(data.master || data.version || selected);
      await refresh();
      notify({ title: "Version saved", intent: "success" });
    } catch (error) {
      fail("Save failed")(error);
    } finally {
      setBusy(null);
    }
  };

  const removeVersion = async (id) => {
    setBusy(`delete-${id}`);
    try {
      const token = await getToken();
      await api.deleteResumeVersion(id, token);
      const removedActiveVersion = selected?.id === id;
      if (removedActiveVersion) setSelected(null);
      await refresh({ selectDefault: removedActiveVersion });
      notify({ title: "Version deleted", intent: "success" });
    } catch (error) {
      fail("Delete failed")(error);
    } finally {
      setBusy(null);
    }
  };

  const proposeTailored = async () => {
    if (!tailorAppId) {
      notify({ title: "Pick an application first", intent: "warning" });
      return;
    }
    setBusy("tailor");
    setProposal(null);
    setClaimsVerified(false);
    try {
      const token = await getToken();
      const data = await api.tailorResume(
        {
          application_id: Number(tailorAppId),
          style: tailorStyle,
          achievement_ids: selectedAchievementIds,
        },
        token,
      );
      setProposal(data);
      setClaimsVerified(false);
      const application = applications.find((app) => String(app.id) === String(tailorAppId));
      setProposalName(
        application ? `${application.title} — ${application.company || "variant"}` : "Tailored resume",
      );
      notify({
        title: "Tailored draft ready",
        description: data.used_fallback
          ? "Offline fallback: emphasis notes only, resume text unchanged."
          : "Review the diff, then approve to save it as a version.",
        intent: "success",
      });
    } catch (error) {
      fail("Tailoring failed")(error);
    } finally {
      setBusy(null);
    }
  };

  const approveProposal = async () => {
    if (!proposal) return;
    if (hardReadinessBlocked) {
      notify({
        title: "Approval is blocked",
        description: "Resolve the resume readiness blockers shown above, then generate a fresh draft.",
        intent: "warning",
      });
      return;
    }
    if (hasUnsupportedClaims && !claimsVerified) {
      notify({
        title: "Verify the flagged claims",
        description: "Confirm that every unsupported claim is true before approving this version.",
        intent: "warning",
      });
      return;
    }
    setBusy("approve");
    try {
      const token = await getToken();
      const data = await api.createResumeVersion(
        {
          name: proposalName || "Tailored resume",
          content: proposal.proposed_content,
          notes: `Tailored from ${proposal.base_name}`,
          application_id: tailorAppId ? Number(tailorAppId) : null,
        },
        token,
      );
      setProposal(null);
      setClaimsVerified(false);
      setSelected(data.version);
      await refresh();
      notify({ title: "Version approved and saved", description: "Linked to the application.", intent: "success" });
    } catch (error) {
      fail("Approval failed")(error);
    } finally {
      setBusy(null);
    }
  };

  const discardProposal = () => {
    setProposal(null);
    setClaimsVerified(false);
  };

  const toggleAchievement = (achievementId) => {
    setSelectedAchievementIds((current) =>
      current.some((id) => String(id) === String(achievementId))
        ? current.filter((id) => String(id) !== String(achievementId))
        : [...current, achievementId],
    );
    setClaimsVerified(false);
  };

  return (
    <div className="pv-shell">
      <header className="pv-header">
        <div>
          <p className="eyebrow">Step 2 of 6 · Resume workspace</p>
          <h1>Build a resume for every role</h1>
          <p className="pv-muted">
            Keep one trusted master, then review and approve a tailored version for each role.
          </p>
        </div>
        {onNavigate && (
          <div className="pv-header-actions">
            <button className="button secondary" type="button" onClick={() => onNavigate("profile")}>
              <ArrowLeft size={15} /> Profile setup
            </button>
            <button className="button" type="button" onClick={() => onNavigate("agent")}>
              Discover jobs <ArrowRight size={15} />
            </button>
          </div>
        )}
      </header>

      <div className="resume-workspace-grid">
        <aside className="resume-workspace-sidebar" aria-label="Resume tools">
          <section className="panel pv-panel resume-library-panel">
            <div className="resume-panel-heading">
              <div>
                <p className="eyebrow">Your source documents</p>
                <h2>Resume library</h2>
              </div>
              <span className="status-pill">
                {versions.length} version{versions.length === 1 ? "" : "s"}
              </span>
            </div>

            {loading ? (
              <div className="resume-loading" role="status" aria-live="polite">
                <Loader2 className="spin" size={18} />
                Loading resumes…
              </div>
            ) : versions.length ? (
              <ul className="pv-version-list resume-version-list">
                {versions.map((version) => {
                  const isActive = selected?.id === version.id && !proposal;
                  return (
                    <li key={version.id} className={isActive ? "active" : ""}>
                      <button
                        type="button"
                        className="pv-version-open"
                        onClick={() => openVersion(version.id)}
                        aria-current={isActive ? "page" : undefined}
                      >
                        <span className="resume-version-icon" aria-hidden="true">
                          {version.is_master ? <Star size={14} /> : <FileText size={14} />}
                        </span>
                        <span className="resume-version-copy">
                          <span className="pv-version-name">{version.name}</span>
                          <span className="resume-version-meta">
                            {version.is_master ? "Master resume" : "Tailored version"} ·{" "}
                            {version.characters} characters
                          </span>
                        </span>
                      </button>
                      {!version.is_master && (
                        <button
                          className="icon-button ghost tiny resume-delete-button"
                          type="button"
                          title="Delete version"
                          aria-label={`Delete ${version.name}`}
                          onClick={() => {
                            if (window.confirm(`Delete “${version.name}”? This cannot be undone.`)) {
                              removeVersion(version.id);
                            }
                          }}
                        >
                          {busy === `delete-${version.id}` ? (
                            <Loader2 className="spin" size={14} />
                          ) : (
                            <Trash2 size={14} />
                          )}
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            ) : (
              <div className="resume-sidebar-empty">
                <FileText size={20} />
                <p>Add a master resume before creating tailored versions.</p>
                {onNavigate && (
                  <button className="button secondary full" type="button" onClick={() => onNavigate("profile")}>
                    Set up your master resume
                  </button>
                )}
              </div>
            )}
          </section>

          <section className="panel pv-panel resume-tailor-panel">
            <div className="resume-panel-heading">
              <div>
                <p className="eyebrow">Create a role-specific version</p>
                <h2>Tailor for a role</h2>
              </div>
              <Sparkles size={18} aria-hidden="true" />
            </div>
            <ol className="resume-tailor-steps" aria-label="Tailoring steps">
              <li><span>1</span>Choose a tracked role</li>
              <li><span>2</span>Choose audience and evidence</li>
              <li><span>3</span>Review every change</li>
            </ol>
            <ReadinessGate readiness={readiness} compact />
            {applications.length ? (
              <>
                <label className="pv-label" htmlFor="tailor-application">
                  Application
                  <select
                    id="tailor-application"
                    className="pv-select"
                    value={tailorAppId}
                    disabled={busy === "tailor" || Boolean(proposal)}
                    onChange={(event) => {
                      setTailorAppId(event.target.value);
                      setClaimsVerified(false);
                    }}
                  >
                    <option value="">Choose a tracked application…</option>
                    {applications.map((application) => (
                      <option key={application.id} value={application.id}>
                        {application.title} {application.company ? `@ ${application.company}` : ""}
                      </option>
                    ))}
                  </select>
                </label>

                <fieldset className="resume-audience-picker" disabled={busy === "tailor" || Boolean(proposal)}>
                  <legend>Optimize for</legend>
                  <div className="resume-audience-options" role="radiogroup" aria-label="Resume audience">
                    {TAILOR_AUDIENCES.map((audience) => (
                      <button
                        key={audience.id}
                        type="button"
                        role="radio"
                        aria-checked={tailorStyle === audience.id}
                        className={tailorStyle === audience.id ? "active" : ""}
                        title={audience.description}
                        onClick={() => {
                          setTailorStyle(audience.id);
                          setClaimsVerified(false);
                        }}
                      >
                        <strong>{audience.label}</strong>
                        <span>{audience.description}</span>
                      </button>
                    ))}
                  </div>
                </fieldset>

                <fieldset className="resume-achievement-picker" disabled={busy === "tailor" || Boolean(proposal)}>
                  <legend>
                    Evidence coach
                    {selectedAchievementIds.length > 0 && <span>{selectedAchievementIds.length} selected</span>}
                  </legend>
                  {achievements.length ? (
                    <div className="resume-achievement-list">
                      {achievements.map((achievement) => {
                        const checked = selectedAchievementIds.some(
                          (id) => String(id) === String(achievement.id),
                        );
                        return (
                          <label className={checked ? "selected" : ""} key={achievement.id}>
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleAchievement(achievement.id)}
                            />
                            <span>
                              <strong>{achievement.title}</strong>
                              {(achievement.metrics || asList(achievement.skills).length > 0) && (
                                <small>
                                  {achievement.metrics || asList(achievement.skills).slice(0, 3).join(" · ")}
                                </small>
                              )}
                            </span>
                          </label>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="resume-achievement-empty">
                      <span>No achievements saved yet. You can still tailor from the master resume.</span>
                      {onNavigate && (
                        <button className="button ghost tiny" type="button" onClick={() => onNavigate("prep")}>
                          Add evidence
                        </button>
                      )}
                    </div>
                  )}
                </fieldset>

                {proposal && (
                  <p className="resume-input-lock-note">Discard the current proposal to change its audience or evidence.</p>
                )}
                <button
                  className="button full"
                  type="button"
                  disabled={busy === "tailor" || !tailorAppId}
                  onClick={proposeTailored}
                >
                  {busy === "tailor" ? <Loader2 className="spin" size={15} /> : <Sparkles size={15} />}
                  {busy === "tailor" ? "Generating draft…" : proposal ? "Regenerate draft" : "Generate tailored draft"}
                </button>
              </>
            ) : (
              <div className="resume-sidebar-empty compact">
                <p>Save or track a job first, then return here to tailor your resume.</p>
                {onNavigate && (
                  <button className="button secondary full" type="button" onClick={() => onNavigate("agent")}>
                    Discover jobs <ArrowRight size={15} />
                  </button>
                )}
              </div>
            )}
            <p className="resume-grounding-note">
              CareerPilot uses only your master resume and the achievements you select.
            </p>
          </section>
        </aside>

        <section
          className={`panel resume-workspace-canvas${proposal ? " is-reviewing" : ""}`}
          aria-live="polite"
        >
          {loading ? (
            <div className="resume-canvas-empty">
              <Loader2 className="spin" size={24} />
              <h2>Opening your resume workspace</h2>
              <p>Your master and tailored versions will appear here.</p>
            </div>
          ) : proposal ? (
            <>
              <header className="resume-canvas-header">
                <div>
                  <p className="eyebrow">Review before saving</p>
                  <h2>Proposed changes</h2>
                  <p>{proposal.note}</p>
                </div>
                <div className="resume-review-toggle" aria-label="Proposal view">
                  <button
                    type="button"
                    aria-pressed={showDiff}
                    className={showDiff ? "active" : ""}
                    onClick={() => setShowDiff(true)}
                  >
                    <GitCompareArrows size={14} /> Changes
                  </button>
                  <button
                    type="button"
                    aria-pressed={!showDiff}
                    className={!showDiff ? "active" : ""}
                    onClick={() => setShowDiff(false)}
                  >
                    <FileText size={14} /> Full text
                  </button>
                </div>
              </header>

              <div className="resume-canvas-body">
                {(proposalReadiness || beforeScore != null || afterScore != null || usedEvidence.length > 0 || hasUnsupportedClaims) && (
                  <div className="resume-evidence-review">
                    {(beforeScore != null || afterScore != null) && (
                      <section className="resume-match-shift" aria-label="Resume match improvement">
                        <div>
                          <span>Before</span>
                          <strong>{beforeScore != null ? `${beforeScore}%` : "—"}</strong>
                        </div>
                        <ArrowRight size={18} aria-hidden="true" />
                        <div className={afterScore != null && beforeScore != null && afterScore > beforeScore ? "improved" : ""}>
                          <span>After</span>
                          <strong>{afterScore != null ? `${afterScore}%` : "—"}</strong>
                        </div>
                        <p>Evidence coverage against this job</p>
                      </section>
                    )}

                    <ReadinessGate readiness={proposalReadiness} />

                    {usedEvidence.length > 0 && (
                      <section className="resume-used-evidence">
                        <div className="resume-review-section-head">
                          <span>
                            <CheckCircle2 size={15} />
                            <strong>Evidence used</strong>
                          </span>
                          {evidenceCandidates.length > 0 && (
                            <small>{usedEvidence.length} of {evidenceCandidates.length} candidates selected</small>
                          )}
                        </div>
                        <ul>
                          {usedEvidence.map((item, index) => (
                            <li key={`${itemText(item, `Evidence ${index + 1}`)}-${index}`}>
                              <strong>{itemText(item, `Evidence ${index + 1}`)}</strong>
                              {evidenceDetail(item) && <span>{evidenceDetail(item)}</span>}
                            </li>
                          ))}
                        </ul>
                      </section>
                    )}

                    {hasUnsupportedClaims && (
                      <section className="resume-unsupported-claims" role="alert">
                        <div className="resume-review-section-head">
                          <span>
                            <AlertTriangle size={15} />
                            <strong>Claims needing verification</strong>
                          </span>
                        </div>
                        <p>These statements were not found in the selected resume evidence. Remove them or verify them from your own records.</p>
                        <ul>
                          {unsupportedClaims.map((claim, index) => (
                            <li key={`${itemText(claim, `Claim ${index + 1}`)}-${index}`}>
                              {itemText(claim, `Claim ${index + 1}`)}
                            </li>
                          ))}
                        </ul>
                        {!hardReadinessBlocked && (
                          <label className="resume-claim-acknowledgement">
                            <input
                              type="checkbox"
                              checked={claimsVerified}
                              onChange={(event) => setClaimsVerified(event.target.checked)}
                            />
                            <span>I verified these claims are true.</span>
                          </label>
                        )}
                      </section>
                    )}
                  </div>
                )}

                {showDiff ? (
                  proposal.diff ? (
                    <DiffView diff={proposal.diff} />
                  ) : (
                    <div className="resume-inline-notice">
                      <GitCompareArrows size={18} />
                      No textual changes were proposed.
                    </div>
                  )
                ) : (
                  <label className="resume-document-field">
                    Tailored resume content
                    <textarea
                      className="pv-resume-input"
                      rows={18}
                      value={proposal.proposed_content || ""}
                      onChange={(event) => {
                        setProposal((current) => ({
                          ...current,
                          proposed_content: event.target.value,
                        }));
                        setClaimsVerified(false);
                      }}
                    />
                  </label>
                )}
              </div>

              <footer className="resume-canvas-footer">
                <label className="pv-label resume-version-name-field">
                  Version name
                  <input
                    value={proposalName}
                    onChange={(event) => setProposalName(event.target.value)}
                  />
                </label>
                <div className="resume-canvas-actions">
                  <button className="button secondary" type="button" onClick={discardProposal}>
                    Discard
                  </button>
                  <button
                    className="button"
                    type="button"
                    disabled={approvalDisabled}
                    onClick={approveProposal}
                    title={
                      hardReadinessBlocked
                        ? "Resolve the readiness blockers before approval"
                        : hasUnsupportedClaims && !claimsVerified
                          ? "Verify the flagged claims before approval"
                          : "Approve and save this resume version"
                    }
                  >
                    {busy === "approve" ? <Loader2 className="spin" size={15} /> : <BadgeCheck size={15} />}
                    Approve &amp; save
                  </button>
                </div>
              </footer>
            </>
          ) : selected ? (
            <>
              <header className="resume-canvas-header">
                <div>
                  <p className="eyebrow">{selected.is_master ? "Resume foundation" : "Saved version"}</p>
                  <h2>{selected.name}</h2>
                  <p>
                    {selected.is_master
                      ? "Keep this complete and factual. Every tailored resume starts here."
                      : "Review or update this version before attaching it to an application."}
                  </p>
                </div>
                <div className="resume-canvas-status">
                  {selected.is_master && <span className="status-pill"><Star size={13} /> Master</span>}
                  <span>{selected.content?.length || 0} characters</span>
                </div>
              </header>

              <div className="resume-canvas-body resume-editor-body">
                <div className={`resume-editor-meta${selected.is_master ? " single" : ""}`}>
                  <label className="pv-label">
                    Resume name
                    <input
                      value={selected.name || ""}
                      onChange={(event) =>
                        setSelected((current) => ({ ...current, name: event.target.value }))
                      }
                    />
                  </label>
                  {!selected.is_master && (
                    <label className="pv-label">
                      Notes
                      <input
                        value={selected.notes || ""}
                        placeholder="Optional context for this version"
                        onChange={(event) =>
                          setSelected((current) => ({ ...current, notes: event.target.value }))
                        }
                      />
                    </label>
                  )}
                </div>
                <label className="resume-document-field">
                  Resume content
                  <textarea
                    className="pv-resume-input resume-document-editor"
                    rows={22}
                    value={selected.content || ""}
                    onChange={(event) =>
                      setSelected((current) => ({ ...current, content: event.target.value }))
                    }
                  />
                </label>
              </div>

              <footer className="resume-canvas-footer resume-editor-footer">
                <p>Changes stay private until you save them.</p>
                <div className="resume-canvas-actions">
                  <button
                    className="button secondary"
                    type="button"
                    onClick={async () => {
                      await navigator.clipboard.writeText(selected.content);
                      notify({ title: "Copied", intent: "success" });
                    }}
                  >
                    <Copy size={15} /> Copy
                  </button>
                  <button className="button" type="button" disabled={busy === "save"} onClick={saveSelected}>
                    {busy === "save" ? <Loader2 className="spin" size={15} /> : <BadgeCheck size={15} />}
                    Save changes
                  </button>
                </div>
              </footer>
            </>
          ) : (
            <div className="resume-canvas-empty">
              <FileText size={28} />
              <h2>Select a resume to begin</h2>
              <p>Choose a version from your library, or create a master resume in your profile.</p>
              {onNavigate && (
                <button className="button secondary" type="button" onClick={() => onNavigate("profile")}>
                  Open profile setup
                </button>
              )}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
