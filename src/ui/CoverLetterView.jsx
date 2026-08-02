import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  CheckCircle2,
  Copy,
  Download,
  Loader2,
  Mail,
  Maximize2,
  Paperclip,
  RefreshCcw,
  Send,
  SlidersHorizontal,
  Sparkles,
  X,
} from "lucide-react";
import { api } from "../api/client";
import {
  getRegisteredSelectedJob,
  getRegisteredSession,
} from "../api/sessionRegistry";
import { coverLetterTypes } from "../data/coverLetterTypes";
import { useToast } from "./ToastProvider";
import useAccessToken from "./useAccessToken";

const UPLOAD_ACCEPT = ".pdf,.docx,.txt,.md";

// Where the studio can import context from, in priority order.
const IMPORT_SCOPES = [
  { scope: "agent", label: "Agent Chat" },
  { scope: "dashboard", label: "Dashboard" },
];

const resumeSourceLabel = (source) => {
  if (!source) return "";
  if (source === "master") return "Using your master resume";
  if (source === "manual") return "Edited manually";
  if (source.startsWith("upload:")) return `Uploaded ${source.slice(7)}`;
  if (source.startsWith("session:")) return `Imported from ${source.slice(8)}`;
  return "";
};

// Dedicated session for the studio so company research is cached per visit
// without touching the dashboard/chat sessions.
const studioSessionId = `cover-${Math.random().toString(36).slice(2, 8)}`;

const LENGTHS = [
  { id: "short", label: "Short", instruction: "Keep the letter under 150 words." },
  { id: "standard", label: "Standard", instruction: "" },
  {
    id: "detailed",
    label: "Detailed",
    instruction: "Aim for 250-320 words with more detail on concrete achievements.",
  },
];

/**
 * Popup for the generation controls. Everything is auto-selected from the
 * backend's real LangChain defaults; switching to Manual hands the system
 * prompt and temperature to the user.
 */
function PromptControlsDialog({ controls, overrides, onChange, onClose }) {
  const manual = overrides.mode === "manual";
  const temperature = manual ? overrides.temperature : controls.temperature;
  const systemPrompt = manual ? overrides.systemPrompt : controls.system_prompt;

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  return (
    <div
      className="memory-dialog-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section
        className="memory-dialog prompt-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="Prompt and temperature controls"
      >
        <button
          className="icon-button ghost memory-dialog-close"
          type="button"
          onClick={onClose}
          aria-label="Close controls"
        >
          <X size={18} />
        </button>
        <h2>
          <SlidersHorizontal size={18} /> Prompt &amp; temperature
        </h2>
        <p className="prompt-dialog-note">
          Auto uses the LangChain-managed defaults shown below. Switch to Manual to take
          full control of this letter's system prompt and creativity.
        </p>

        <div className="prompt-mode-toggle" role="radiogroup" aria-label="Control mode">
          {[
            { id: "auto", label: "Auto", hint: "LangChain decides" },
            { id: "manual", label: "Manual", hint: "You control it" },
          ].map((mode) => (
            <button
              key={mode.id}
              type="button"
              role="radio"
              aria-checked={overrides.mode === mode.id}
              className={`prompt-mode-option${overrides.mode === mode.id ? " active" : ""}`}
              onClick={() =>
                onChange({
                  ...overrides,
                  mode: mode.id,
                  // Entering manual mode starts from the real defaults.
                  systemPrompt:
                    mode.id === "manual" && !overrides.systemPrompt
                      ? controls.system_prompt
                      : overrides.systemPrompt,
                  temperature:
                    mode.id === "manual" && overrides.temperature == null
                      ? controls.temperature
                      : overrides.temperature,
                })
              }
            >
              <strong>{mode.label}</strong>
              <span>{mode.hint}</span>
            </button>
          ))}
        </div>

        <label className="prompt-field">
          System prompt
          <textarea
            rows={5}
            value={systemPrompt || ""}
            disabled={!manual}
            onChange={(event) => onChange({ ...overrides, systemPrompt: event.target.value })}
          />
        </label>

        <label className="prompt-field">
          Temperature: <strong>{Number(temperature ?? 0).toFixed(2)}</strong>
          <input
            type="range"
            min="0"
            max="1"
            step="0.05"
            value={temperature ?? 0}
            disabled={!manual}
            onChange={(event) =>
              onChange({ ...overrides, temperature: Number(event.target.value) })
            }
          />
          <span className="prompt-scale">
            <em>0 Precise</em>
            <em>0.5 Balanced</em>
            <em>1 Creative</em>
          </span>
        </label>

        <details className="prompt-template">
          <summary>View the full prompt template</summary>
          <pre>{controls.user_template || "Template unavailable."}</pre>
        </details>

        <div className="memory-dialog-actions">
          <button
            className="button ghost"
            type="button"
            onClick={() =>
              onChange({ mode: "auto", systemPrompt: "", temperature: null })
            }
          >
            Reset to auto
          </button>
          <button className="button" type="button" onClick={onClose}>
            Done
          </button>
        </div>
      </section>
    </div>
  );
}

// Quick refinement instructions offered as one-tap chips in the compare view.
const QUICK_TWEAKS = [
  "Make it shorter",
  "More formal tone",
  "More enthusiastic",
  "Emphasize achievements with numbers",
  "Simplify the language",
];

/**
 * Full-window enhancement studio: the current letter and the enhanced version
 * side by side, with a chat to iterate. The original is never replaced until
 * the user explicitly accepts the enhanced version.
 */
function LetterCompareDialog({ letter, jobTitle, company, onRefine, onApply, onClose }) {
  const [current, setCurrent] = useState(letter);
  const [enhanced, setEnhanced] = useState("");
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [lastInstruction, setLastInstruction] = useState("");
  const dialogRef = useRef(null);
  const closeButtonRef = useRef(null);
  const returnFocusRef = useRef(null);
  const busyRef = useRef(false);

  useEffect(() => {
    busyRef.current = busy;
  }, [busy]);

  useEffect(() => {
    returnFocusRef.current = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeButtonRef.current?.focus();

    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        if (!busyRef.current) onClose();
        return;
      }
      if (event.key !== "Tab") return;

      const focusable = Array.from(
        dialogRef.current?.querySelectorAll(
          'button:not([disabled]), input:not([disabled]), [href], [tabindex]:not([tabindex="-1"])',
        ) || [],
      );
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = previousOverflow;
      returnFocusRef.current?.focus?.();
    };
  }, [onClose]);

  const wordCount = (text) => text.trim().split(/\s+/).filter(Boolean).length;

  const send = async (instructionText) => {
    const instruction = (instructionText ?? draft).trim();
    if (!instruction || busy) return;
    setBusy(true);
    try {
      // Iterate on the enhanced version when one exists, so instructions stack.
      const result = await onRefine(instruction, enhanced || current);
      if (result) {
        setEnhanced(result);
        setLastInstruction(instruction);
        setDraft("");
      }
    } finally {
      setBusy(false);
    }
  };

  const accept = () => {
    if (!enhanced) return;
    setCurrent(enhanced);
    onApply(enhanced);
    setEnhanced("");
    setLastInstruction("");
  };

  const discard = () => {
    setEnhanced("");
    setLastInstruction("");
  };

  return (
    <div
      className="memory-dialog-backdrop letter-compare-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !busy) onClose();
      }}
    >
      <section
        ref={dialogRef}
        className="memory-dialog letter-compare-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="letter-compare-title"
        aria-describedby="letter-compare-description"
        aria-busy={busy}
      >
        <header className="letter-compare-header">
          <div>
            <span className="letter-compare-kicker">
              <Sparkles size={14} /> Full-screen editing workspace
            </span>
            <h2 id="letter-compare-title">Compare and enhance your cover letter</h2>
            <p id="letter-compare-description">
              {jobTitle || company ? (
                <>
                  Tailoring {jobTitle || "this application"}
                  {company ? ` for ${company}` : ""}. Your current draft stays unchanged until
                  you accept an enhanced version.
                </>
              ) : (
                "Your current draft stays unchanged until you accept an enhanced version."
              )}
            </p>
          </div>
          <button
            ref={closeButtonRef}
            className="button secondary letter-compare-close"
            type="button"
            onClick={onClose}
            disabled={busy}
            aria-label="Close enhancement workspace"
          >
            <X size={16} /> Exit full screen
          </button>
        </header>

        <div className="letter-compare-grid">
          <div className="letter-compare-pane">
            <header>
              <strong>Current letter</strong>
              <span>{wordCount(current)} words</span>
            </header>
            <pre>{current}</pre>
          </div>
          <div className={`letter-compare-pane enhanced${enhanced ? "" : " empty"}`}>
            <header>
              <strong>Enhanced letter</strong>
              {enhanced ? (
                <span>
                  {wordCount(enhanced)} words · “{lastInstruction}”
                </span>
              ) : (
                <span>waiting for your instruction</span>
              )}
            </header>
            {enhanced ? (
              <>
                <pre>{enhanced}</pre>
                <div className="letter-compare-accept">
                  <button className="button tiny" type="button" onClick={accept}>
                    <CheckCircle2 size={14} /> Use this version
                  </button>
                  <button className="button ghost tiny" type="button" onClick={discard}>
                    Discard
                  </button>
                </div>
              </>
            ) : (
              <div className="letter-compare-placeholder">
                {busy
                  ? "Enhancing…"
                  : "Pick a quick tweak or type an instruction — the enhanced draft lands here for comparison."}
              </div>
            )}
          </div>
        </div>

        <footer className="letter-compare-footer">
          <div className="letter-compare-chips" aria-label="Quick enhancements">
            {QUICK_TWEAKS.map((tweak) => (
              <button
                key={tweak}
                type="button"
                className="agent-type-chip"
                disabled={busy}
                onClick={() => send(tweak)}
              >
                {tweak}
              </button>
            ))}
          </div>
          <div className="cover-chat-input letter-compare-composer">
            <label className="sr-only" htmlFor="letter-enhancement-instruction">
              Enhancement instruction
            </label>
            <input
              id="letter-enhancement-instruction"
              value={draft}
              placeholder="Tell me how to improve it — e.g. open with my strongest achievement"
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.nativeEvent.isComposing) send();
              }}
            />
            <button
              className="button"
              type="button"
              onClick={() => send()}
              disabled={busy || !draft.trim()}
            >
              {busy ? <Loader2 className="spin" size={15} /> : <Send size={15} />}
              {busy ? "Enhancing…" : "Enhance draft"}
            </button>
          </div>
          <span className="sr-only" aria-live="polite">
            {busy
              ? "Creating an enhanced cover letter."
              : enhanced
                ? "Enhanced cover letter ready for comparison."
                : ""}
          </span>
        </footer>
      </section>
    </div>
  );
}

export default function CoverLetterView({ auth, onNavigate }) {
  const getToken = useAccessToken(auth);
  const { notify } = useToast();

  const [form, setForm] = useState({ company: "", jobTitle: "", jobDescription: "" });
  const [resumeText, setResumeText] = useState("");
  const [resumeSource, setResumeSource] = useState(""); // "master" | "manual" | ""
  const [controls, setControls] = useState({ system_prompt: "", user_template: "", temperature: 0.7 });
  const [overrides, setOverrides] = useState({ mode: "auto", systemPrompt: "", temperature: null });
  const [showControls, setShowControls] = useState(false);

  const [suggestion, setSuggestion] = useState(null);
  const [suggesting, setSuggesting] = useState(false);
  const [intel, setIntel] = useState(null);
  const [researching, setResearching] = useState(false);
  const [emphasis, setEmphasis] = useState([]);

  const [tone, setTone] = useState("professional");
  const [letterType, setLetterType] = useState("application");
  const [letterTips, setLetterTips] = useState([]);
  const [length, setLength] = useState("standard");
  const [customNote, setCustomNote] = useState("");

  const [letter, setLetter] = useState("");
  const [generating, setGenerating] = useState(false);
  const [showCompare, setShowCompare] = useState(false);
  const [uploading, setUploading] = useState(null); // "resume" | "jd" | null
  const [syncing, setSyncing] = useState(false);
  const resumeFileRef = useRef(null);
  const jdFileRef = useRef(null);

  const fail = (title) => (error) =>
    notify({ title, description: error.message, intent: "danger" });

  // Pull whatever the agent chat or dashboard session already knows (uploaded
  // resume, selected job, target company) into the studio for fine-tuning.
  // Returns true when a session provided a resume. `overwrite` is used by the
  // explicit Sync button; the silent on-mount call only fills empty fields.
  const importFromSessions = async ({ silent = false, overwrite = false } = {}) => {
    setSyncing(true);
    try {
      const token = await getToken();
      for (const { scope, label } of IMPORT_SCOPES) {
        const id = getRegisteredSession(scope);
        const storedJob = getRegisteredSelectedJob(scope);
        if (!id && !storedJob) continue;
        let memory = {};
        if (id) {
          try {
            memory = (await api.getSessionMemory(id, token)).memory;
          } catch {
            if (!storedJob) continue;
          }
        }
        const job = storedJob || memory.selectedJob;
        if (!memory.resumeText && !job && !memory.targetCompany && !memory.role) continue;

        const pick = (own, incoming) =>
          overwrite ? incoming || own || "" : own || incoming || "";
        let resumeApplied = false;
        if (memory.resumeText && (overwrite || !resumeText.trim())) {
          setResumeText(memory.resumeText);
          setResumeSource(`session:${label}`);
          resumeApplied = true;
        }
        const next = {
          company: pick(form.company, job?.company || memory.targetCompany),
          jobTitle: pick(form.jobTitle, job?.title || memory.role),
          jobDescription: pick(form.jobDescription, job?.description || job?.summary),
        };
        if (next.company !== form.company) {
          setSuggestion(null);
          setIntel(null);
          setEmphasis([]);
        }
        setForm(next);
        if (!silent) {
          notify({
            title: `Imported from ${label}`,
            description: job
              ? `${job.title || "Selected job"} at ${job.company || "?"} plus session context.`
              : "Resume and session context copied over.",
            intent: "success",
          });
        }
        return resumeApplied;
      }
      if (!silent) {
        notify({
          title: "Nothing to import",
          description:
            "Upload a resume or select a job in the Agent Chat or Dashboard first, then sync again.",
          intent: "warning",
        });
      }
      return false;
    } catch (error) {
      if (!silent) fail("Import failed")(error);
      return false;
    } finally {
      setSyncing(false);
    }
  };

  // Auto-select everything on load: prompt/temperature defaults, then context
  // from the chat/dashboard sessions, then the master resume as fallback.
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const token = await getToken();
        const [controlsData, resumes, profile] = await Promise.all([
          api.getCoverLetterControls(token).catch(() => null),
          api.listResumes(token).catch(() => null),
          api.getProfile(token).catch(() => null),
        ]);
        if (!active) return;
        if (controlsData) setControls(controlsData);

        const sessionResumeApplied = await importFromSessions({ silent: true });
        if (!active) return;

        if (!sessionResumeApplied) {
          const master = (resumes?.versions || []).find((version) => version.is_master);
          if (master?.content) {
            setResumeText((current) => current || master.content);
            setResumeSource((current) => current || "master");
          }
        }
        const profileRole = profile?.profile?.role || profile?.role;
        if (profileRole) {
          setForm((current) => ({ ...current, jobTitle: current.jobTitle || profileRole }));
        }
      } catch {
        /* every prefill is best-effort */
      }
    })();
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Upload a resume or job description file; the extracted text lands in the
  // editable fields so it can be fine-tuned before generating.
  const handleUpload = (kind) => async (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setUploading(kind);
    try {
      const token = await getToken();
      const result = await api.extractDocument({ file }, token);
      if (result.status === "success" && result.text) {
        if (kind === "resume") {
          setResumeText(result.text);
          setResumeSource(`upload:${result.filename}`);
        } else {
          setForm((current) => ({ ...current, jobDescription: result.text }));
        }
        notify({
          title: kind === "resume" ? "Resume uploaded" : "Job description uploaded",
          description: result.message,
          intent: "success",
        });
      } else {
        notify({
          title: "Could not read that file",
          description: result.message || "Try a text-based PDF, DOCX, TXT, or Markdown file.",
          intent: "warning",
        });
      }
    } catch (error) {
      fail("Upload failed")(error);
    } finally {
      setUploading(null);
    }
  };

  const verifyCompany = async () => {
    const query = form.company.trim();
    if (!query || suggesting) return;
    setSuggesting(true);
    setSuggestion(null);
    try {
      const token = await getToken();
      const result = await api.suggestCompany({ query, role: form.jobTitle }, token);
      // Only worth showing when it differs from what the user typed or brings
      // alternatives; the user always has the final say.
      setSuggestion(result);
    } catch (error) {
      fail("Company lookup failed")(error);
    } finally {
      setSuggesting(false);
    }
  };

  const acceptCompany = (name) => {
    setForm((current) => ({ ...current, company: name }));
    setSuggestion(null);
    setIntel(null);
    setEmphasis([]);
  };

  const researchCompany = async () => {
    const company = form.company.trim();
    if (!company || researching) return;
    setResearching(true);
    try {
      const token = await getToken();
      const result = await api.getCompanyIntel(
        { sessionId: studioSessionId, company, role: form.jobTitle },
        token,
      );
      if (result.status === "success" && result.intel) {
        setIntel(result.intel);
        // Auto-select every research-backed emphasis; the user can switch any off.
        setEmphasis([
          ...(result.intel.tailoring_tips || []),
          ...(result.intel.tech_stack || []).map((tech) => `Emphasize ${tech} experience`),
        ]);
        notify({ title: "Company research ready", description: result.message, intent: "success" });
      } else {
        setIntel(null);
        notify({
          title: "Research unavailable",
          description: result.message || "Generating will proceed without company intel.",
          intent: "warning",
        });
      }
    } catch (error) {
      fail("Company research failed")(error);
    } finally {
      setResearching(false);
    }
  };

  const toggleEmphasis = (item) =>
    setEmphasis((current) =>
      current.includes(item) ? current.filter((entry) => entry !== item) : [...current, item],
    );

  const emphasisOptions = useMemo(() => {
    if (!intel) return [];
    return [
      ...(intel.tailoring_tips || []),
      ...(intel.tech_stack || []).map((tech) => `Emphasize ${tech} experience`),
    ];
  }, [intel]);

  const buildExtraInstructions = () => {
    const lines = [];
    const lengthRule = LENGTHS.find((entry) => entry.id === length)?.instruction;
    if (lengthRule) lines.push(lengthRule);
    emphasis.forEach((item) => lines.push(item));
    if (customNote.trim()) lines.push(customNote.trim());
    return lines.length ? lines.map((line) => `- ${line}`).join("\n") : null;
  };

  const generate = async () => {
    if (!form.company.trim() || !form.jobTitle.trim()) {
      notify({
        title: "Company and role required",
        description: "Fill in the company and job title before generating.",
        intent: "warning",
      });
      return;
    }
    if (!resumeText.trim()) {
      notify({
        title: "Resume required",
        description: "Paste a resume below or save a master resume in the Resumes tab.",
        intent: "warning",
      });
      return;
    }
    setGenerating(true);
    try {
      const token = await getToken();
      const manual = overrides.mode === "manual";
      const response = await api.generateCoverLetter(
        {
          sessionId: studioSessionId,
          jobTitle: form.jobTitle.trim(),
          companyName: form.company.trim(),
          jobDescription:
            form.jobDescription.trim() ||
            "Not provided - write from the company, the role, and the resume.",
          resumeText,
          tone,
          letterType,
          systemPrompt: manual ? overrides.systemPrompt : null,
          temperature: manual ? overrides.temperature : null,
          extraInstructions: buildExtraInstructions(),
          useCompanyIntel: true,
        },
        token,
      );
      if (response.letter) {
        setLetter(response.letter);
        setLetterTips(response.letterMeta?.tips || []);
        notify({
          title: "Cover letter ready",
          description: response.assistantMessage,
          intent: "success",
        });
      } else {
        notify({
          title: "Nothing generated",
          description: response.assistantMessage || "Try again with more details.",
          intent: "warning",
        });
      }
    } catch (error) {
      fail("Cover letter generation failed")(error);
    } finally {
      setGenerating(false);
    }
  };

  // Refinement for the side-by-side compare view: returns the enhanced text
  // without touching the studio's current letter (accepting is the user's call).
  const refineForCompare = async (instruction, currentText) => {
    try {
      const token = await getToken();
      const response = await api.refineCoverLetter(
        { sessionId: studioSessionId, instruction, coverLetter: currentText },
        token,
      );
      if (response.status === "success" && response.letter) return response.letter;
      notify({
        title: "Letter unchanged",
        description: response.assistantMessage,
        intent: "warning",
      });
      return null;
    } catch (error) {
      fail("Enhancement failed")(error);
      return null;
    }
  };

  const copyLetter = async () => {
    if (!letter) return;
    await navigator.clipboard.writeText(letter);
    notify({ title: "Copied", description: "Cover letter copied to clipboard.", intent: "success" });
  };

  const downloadLetter = () => {
    if (!letter) return;
    const blob = new Blob([letter], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `cover-letter-${form.company.trim().toLowerCase().replace(/\s+/g, "-") || "draft"}.txt`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const suggestionDiffers =
    suggestion && suggestion.name && suggestion.name.toLowerCase() !== suggestion.input.toLowerCase();

  return (
    <div className="pv-shell cover-letter-workspace">
      <header className="pv-header">
        <div>
          <p className="eyebrow">Step 4 of 6 · Application documents</p>
          <h1>Tailored cover letters</h1>
          <p className="pv-muted">
            Use the selected job, your resume evidence, and company context to create a focused draft.
          </p>
        </div>
        <div className="pv-header-actions">
          {onNavigate && (
            <button className="button secondary" type="button" onClick={() => onNavigate("agent")}>
              <ArrowLeft size={15} /> Jobs
            </button>
          )}
          <button
            className="button secondary"
            type="button"
            onClick={() => importFromSessions({ overwrite: true })}
            disabled={syncing}
            title="Pull the resume and selected job from the Agent Chat or Dashboard session"
          >
            {syncing ? <Loader2 className="spin" size={15} /> : <RefreshCcw size={15} />}
            Sync from chat
          </button>
          <button className="button secondary" type="button" onClick={() => setShowControls(true)}>
            <SlidersHorizontal size={15} /> Prompt &amp; temperature
            <span className="status-pill">{overrides.mode === "manual" ? "Manual" : "Auto"}</span>
          </button>
          {onNavigate && (
            <button className="button" type="button" onClick={() => onNavigate("tracker")}>
              Applications <ArrowRight size={15} />
            </button>
          )}
        </div>
      </header>

      <div className="cover-studio-grid">
        <section className="panel pv-panel">
          <h2>
            <Building2 size={16} /> Target
          </h2>

          <label className="prompt-field">
            Company
            <div className="company-verify-row">
              <input
                value={form.company}
                placeholder="e.g. TechNova"
                onChange={(event) => {
                  setForm((current) => ({ ...current, company: event.target.value }));
                  setSuggestion(null);
                }}
                onBlur={() => {
                  if (form.company.trim().length > 1 && !suggestion) verifyCompany();
                }}
              />
              <button
                className="button secondary"
                type="button"
                onClick={verifyCompany}
                disabled={suggesting || !form.company.trim()}
              >
                {suggesting ? <Loader2 className="spin" size={14} /> : <CheckCircle2 size={14} />}
                Verify
              </button>
            </div>
          </label>

          {suggestion && (
            <div className="company-suggestion" role="status">
              {suggestionDiffers ? (
                <>
                  <p>
                    Best match: <strong>{suggestion.name}</strong>
                    {suggestion.confidence && (
                      <span className={`status-pill confidence-${suggestion.confidence}`}>
                        {suggestion.confidence} confidence
                      </span>
                    )}
                  </p>
                  {suggestion.reason && <small>{suggestion.reason}</small>}
                  <div className="company-suggestion-actions">
                    <button className="button tiny" type="button" onClick={() => acceptCompany(suggestion.name)}>
                      Use “{suggestion.name}”
                    </button>
                    <button className="button secondary tiny" type="button" onClick={() => setSuggestion(null)}>
                      Keep “{suggestion.input}”
                    </button>
                  </div>
                </>
              ) : (
                <p>
                  <CheckCircle2 size={14} /> “{suggestion.name}” looks right.
                </p>
              )}
              {suggestion.alternatives?.length > 0 && (
                <div className="company-suggestion-alts">
                  <small>Did you mean:</small>
                  {suggestion.alternatives.map((alternative) => (
                    <button
                      key={alternative}
                      className="button secondary tiny"
                      type="button"
                      onClick={() => acceptCompany(alternative)}
                    >
                      {alternative}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          <label className="prompt-field">
            Job title
            <input
              value={form.jobTitle}
              placeholder="e.g. Python Developer"
              onChange={(event) => setForm((current) => ({ ...current, jobTitle: event.target.value }))}
            />
          </label>

          <div className="prompt-field">
            <span className="prompt-field-label-row">
              <span>
                Job description <small>(optional)</small>
              </span>
              <button
                className="button secondary tiny"
                type="button"
                onClick={() => jdFileRef.current?.click()}
                disabled={uploading === "jd"}
              >
                {uploading === "jd" ? <Loader2 className="spin" size={13} /> : <Paperclip size={13} />}
                Upload JD
              </button>
            </span>
            <textarea
              rows={4}
              value={form.jobDescription}
              placeholder="Paste or upload the posting, or leave empty for prospecting/networking letters"
              onChange={(event) =>
                setForm((current) => ({ ...current, jobDescription: event.target.value }))
              }
            />
            <input
              ref={jdFileRef}
              type="file"
              hidden
              accept={UPLOAD_ACCEPT}
              onChange={handleUpload("jd")}
            />
          </div>

          <button
            className="button secondary full"
            type="button"
            onClick={researchCompany}
            disabled={researching || !form.company.trim()}
          >
            {researching ? <Loader2 className="spin" size={15} /> : <Sparkles size={15} />}
            {researching ? "Researching…" : "Research this company"}
          </button>

          {intel && (
            <div className="company-intel">
              {intel.summary && <p>{intel.summary}</p>}
              {intel.hiring_insights?.length > 0 && (
                <ul>
                  {intel.hiring_insights.slice(0, 3).map((insight) => (
                    <li key={insight}>{insight}</li>
                  ))}
                </ul>
              )}
              {emphasisOptions.length > 0 && (
                <>
                  <small>Tailoring angles (all selected — switch off any you don't want):</small>
                  <div className="company-intel-chips">
                    {emphasisOptions.map((option) => (
                      <button
                        key={option}
                        type="button"
                        className={`intel-chip${emphasis.includes(option) ? " active" : ""}`}
                        onClick={() => toggleEmphasis(option)}
                      >
                        {option}
                      </button>
                    ))}
                  </div>
                </>
              )}
            </div>
          )}
        </section>

        <section className="panel pv-panel">
          <h2>
            <Mail size={16} /> Letter
          </h2>

          <div className="cover-studio-options">
            <label className="prompt-field">
              Letter type
              <select value={letterType} onChange={(event) => setLetterType(event.target.value)}>
                {coverLetterTypes.map((type) => (
                  <option key={type.id} value={type.id}>
                    {type.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="prompt-field">
              Tone
              <select value={tone} onChange={(event) => setTone(event.target.value)}>
                {(controls.tones || ["professional"]).map((option) => (
                  <option key={option} value={option}>
                    {option[0].toUpperCase() + option.slice(1)}
                  </option>
                ))}
              </select>
            </label>
            <label className="prompt-field">
              Length
              <select value={length} onChange={(event) => setLength(event.target.value)}>
                {LENGTHS.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <label className="prompt-field">
            Anything else to emphasize <small>(optional)</small>
            <input
              value={customNote}
              placeholder="e.g. mention I led a team of 4"
              onChange={(event) => setCustomNote(event.target.value)}
            />
          </label>

          <div className="prompt-field">
            <span className="prompt-field-label-row">
              <span>Resume</span>
              <button
                className="button secondary tiny"
                type="button"
                onClick={() => resumeFileRef.current?.click()}
                disabled={uploading === "resume"}
              >
                {uploading === "resume" ? (
                  <Loader2 className="spin" size={13} />
                ) : (
                  <Paperclip size={13} />
                )}
                Upload resume
              </button>
            </span>
            {resumeSourceLabel(resumeSource) && (
              <p className="cover-studio-resume-note">
                <CheckCircle2 size={13} /> {resumeSourceLabel(resumeSource)} (
                {resumeText.length} characters) — edit below to fine-tune.
              </p>
            )}
            <textarea
              rows={5}
              value={resumeText}
              placeholder="Paste or upload your resume, or use Sync from chat"
              onChange={(event) => {
                setResumeText(event.target.value);
                setResumeSource("manual");
              }}
            />
            <input
              ref={resumeFileRef}
              type="file"
              hidden
              accept={UPLOAD_ACCEPT}
              onChange={handleUpload("resume")}
            />
          </div>

          <button className="button full" type="button" onClick={generate} disabled={generating}>
            {generating ? <Loader2 className="spin" size={16} /> : <Mail size={16} />}
            {generating ? "Writing letter…" : "Generate cover letter"}
          </button>

          {letter && (
            <div className="cover-studio-output">
              <div className="cover-studio-output-toolbar">
                <div>
                  <span>Generated draft</span>
                  <small>{letter.trim().split(/\s+/).filter(Boolean).length} words</small>
                </div>
                <div className="cover-studio-output-actions">
                  <button
                    className="button secondary tiny cover-enhance-button"
                    type="button"
                    onClick={() => setShowCompare(true)}
                  >
                    <Sparkles size={14} /> Compare &amp; enhance <Maximize2 size={14} />
                  </button>
                  <button className="icon-button ghost" type="button" onClick={copyLetter} title="Copy" aria-label="Copy letter">
                    <Copy size={15} />
                  </button>
                  <button className="icon-button ghost" type="button" onClick={downloadLetter} title="Download" aria-label="Download letter">
                    <Download size={15} />
                  </button>
                </div>
              </div>
              <pre>{letter}</pre>
              {letterTips.length > 0 && (
                <div className="cover-studio-tips">
                  <h4>
                    <Sparkles size={14} /> How to optimize this letter
                  </h4>
                  <ul>
                    {letterTips.map((tip) => (
                      <li key={tip}>{tip}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </section>
      </div>

      {showControls && (
        <PromptControlsDialog
          controls={controls}
          overrides={overrides}
          onChange={setOverrides}
          onClose={() => setShowControls(false)}
        />
      )}

      {showCompare && letter && (
        <LetterCompareDialog
          letter={letter}
          jobTitle={form.jobTitle}
          company={form.company}
          onRefine={refineForCompare}
          onApply={(text) => setLetter(text)}
          onClose={() => setShowCompare(false)}
        />
      )}
    </div>
  );
}
