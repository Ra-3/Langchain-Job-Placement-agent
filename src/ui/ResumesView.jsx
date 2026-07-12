import { useEffect, useState } from "react";
import {
  BadgeCheck,
  Copy,
  FileText,
  GitCompareArrows,
  Loader2,
  Sparkles,
  Star,
  Trash2,
} from "lucide-react";
import { api } from "../api/client";
import { useToast } from "./ToastProvider";
import useAccessToken from "./useAccessToken";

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

export default function ResumesView({ auth }) {
  const getToken = useAccessToken(auth);
  const { notify } = useToast();
  const [versions, setVersions] = useState([]);
  const [applications, setApplications] = useState([]);
  const [selected, setSelected] = useState(null); // full version being viewed/edited
  const [busy, setBusy] = useState(null);
  const [tailorAppId, setTailorAppId] = useState("");
  const [proposal, setProposal] = useState(null);
  const [proposalName, setProposalName] = useState("");
  const [showDiff, setShowDiff] = useState(true);

  const fail = (title) => (error) =>
    notify({ title, description: error.message, intent: "danger" });

  const refresh = async () => {
    try {
      const token = await getToken();
      const [resumes, apps] = await Promise.all([
        api.listResumes(token),
        api.listApplications(null, token),
      ]);
      setVersions(resumes.versions || []);
      setApplications(apps.applications || []);
    } catch (error) {
      fail("Could not load resumes")(error);
    }
  };

  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const openVersion = async (id) => {
    try {
      const token = await getToken();
      const data = await api.getResumeVersion(id, token);
      setSelected(data.version);
    } catch (error) {
      fail("Could not open the version")(error);
    }
  };

  const saveSelected = async () => {
    if (!selected) return;
    setBusy("save");
    try {
      const token = await getToken();
      if (selected.is_master) {
        await api.setMasterResume({ content: selected.content, name: selected.name }, token);
      } else {
        await api.updateResumeVersion(
          selected.id,
          { content: selected.content, name: selected.name, notes: selected.notes },
          token,
        );
      }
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
      if (selected?.id === id) setSelected(null);
      await refresh();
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
    try {
      const token = await getToken();
      const data = await api.tailorResume({ application_id: Number(tailorAppId) }, token);
      setProposal(data);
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
    setBusy("approve");
    try {
      const token = await getToken();
      await api.createResumeVersion(
        {
          name: proposalName || "Tailored resume",
          content: proposal.proposed_content,
          notes: `Tailored from ${proposal.base_name}`,
          application_id: tailorAppId ? Number(tailorAppId) : null,
        },
        token,
      );
      setProposal(null);
      await refresh();
      notify({ title: "Version approved and saved", description: "Linked to the application.", intent: "success" });
    } catch (error) {
      fail("Approval failed")(error);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="pv-shell">
      <header className="pv-header">
        <div>
          <p className="eyebrow">One master, controlled variants — approval required</p>
          <h1>Resume Versions</h1>
        </div>
      </header>

      <div className="pv-columns">
        <section className="panel pv-panel">
          <div className="pv-subhead">
            <FileText size={16} /> Versions
          </div>
          {versions.length ? (
            <ul className="pv-version-list">
              {versions.map((version) => (
                <li key={version.id} className={selected?.id === version.id ? "active" : ""}>
                  <button type="button" className="pv-version-open" onClick={() => openVersion(version.id)}>
                    {version.is_master && <Star size={13} className="pv-star" />}
                    <span className="pv-version-name">{version.name}</span>
                    <span className="pv-muted">{version.characters} chars</span>
                  </button>
                  {!version.is_master && (
                    <button
                      className="icon-button ghost tiny"
                      type="button"
                      title="Delete version"
                      aria-label={`Delete ${version.name}`}
                      onClick={() => removeVersion(version.id)}
                    >
                      {busy === `delete-${version.id}` ? (
                        <Loader2 className="spin" size={14} />
                      ) : (
                        <Trash2 size={14} />
                      )}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p className="pv-muted">
              No versions yet — save a master resume in the Profile tab (or upload one in the chat).
            </p>
          )}

          <div className="pv-subhead">
            <Sparkles size={16} /> Tailor for a job
          </div>
          <p className="pv-muted">
            The agent only rewords and reorders what the master already proves — it never invents
            experience. You approve every change via the diff.
          </p>
          <div className="pv-row">
            <select
              className="pv-select grow"
              value={tailorAppId}
              onChange={(event) => setTailorAppId(event.target.value)}
              aria-label="Application to tailor for"
            >
              <option value="">Choose a tracked application…</option>
              {applications.map((application) => (
                <option key={application.id} value={application.id}>
                  {application.title} {application.company ? `@ ${application.company}` : ""}
                </option>
              ))}
            </select>
            <button className="button" type="button" disabled={busy === "tailor"} onClick={proposeTailored}>
              {busy === "tailor" ? <Loader2 className="spin" size={15} /> : <Sparkles size={15} />}
              Propose
            </button>
          </div>

          {selected && (
            <>
              <div className="pv-subhead">
                Editing: {selected.name} {selected.is_master && <span className="status-pill">master</span>}
              </div>
              <textarea
                className="pv-resume-input"
                rows={14}
                value={selected.content}
                onChange={(event) => setSelected((cur) => ({ ...cur, content: event.target.value }))}
              />
              <div className="pv-row">
                <button className="button" type="button" disabled={busy === "save"} onClick={saveSelected}>
                  {busy === "save" ? <Loader2 className="spin" size={15} /> : <BadgeCheck size={15} />}
                  Save changes
                </button>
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
              </div>
            </>
          )}
        </section>

        <section className="panel pv-panel">
          <div className="pv-subhead">
            <GitCompareArrows size={16} /> Proposed changes
            {proposal && (
              <span className="pv-actions">
                <button
                  className={`button secondary tiny${showDiff ? " active" : ""}`}
                  type="button"
                  onClick={() => setShowDiff(true)}
                >
                  Diff
                </button>
                <button
                  className={`button secondary tiny${!showDiff ? " active" : ""}`}
                  type="button"
                  onClick={() => setShowDiff(false)}
                >
                  Full text
                </button>
              </span>
            )}
          </div>

          {proposal ? (
            <>
              <p className="pv-muted">{proposal.note}</p>
              {showDiff ? (
                proposal.diff ? (
                  <DiffView diff={proposal.diff} />
                ) : (
                  <p className="pv-muted">No textual changes proposed.</p>
                )
              ) : (
                <textarea
                  className="pv-resume-input"
                  rows={16}
                  value={proposal.proposed_content}
                  onChange={(event) =>
                    setProposal((cur) => ({ ...cur, proposed_content: event.target.value }))
                  }
                />
              )}
              <label className="pv-label">
                Version name
                <input value={proposalName} onChange={(event) => setProposalName(event.target.value)} />
              </label>
              <div className="pv-row">
                <button className="button" type="button" disabled={busy === "approve"} onClick={approveProposal}>
                  {busy === "approve" ? <Loader2 className="spin" size={15} /> : <BadgeCheck size={15} />}
                  Approve &amp; save version
                </button>
                <button className="button secondary" type="button" onClick={() => setProposal(null)}>
                  Discard
                </button>
              </div>
            </>
          ) : (
            <div className="empty-state small">
              <GitCompareArrows size={22} />
              <p>Propose a tailored resume to review its diff against the master here.</p>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
