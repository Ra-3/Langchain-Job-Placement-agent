import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowUpRight,
  Bot,
  BookmarkPlus,
  Building2,
  CheckCircle2,
  Copy,
  Download,
  FileText,
  Loader2,
  MapPin,
  Mail,
  Paperclip,
  RefreshCcw,
  Search,
  Send,
  Sparkles,
  User,
  Wrench,
  XCircle,
} from "lucide-react";
import { api } from "../api/client";
import { registerSession } from "../api/sessionRegistry";
import { useToast } from "./ToastProvider";
import MemoryChoiceDialog from "./MemoryChoiceDialog";
import jobAgentLogo from "../assets/job-agent-logo.svg";
import { coverLetterTypes as LETTER_TYPES } from "../data/coverLetterTypes";

const uuid = () =>
  globalThis.crypto?.randomUUID?.() ??
  `id-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

const ROLE_OPTIONS = [
  "Python Developer",
  "Backend Developer",
  "Full Stack Developer",
  "Frontend Developer",
  "Data Analyst",
  "Data Engineer",
  "AI/ML Engineer",
  "DevOps Engineer",
  "QA Engineer",
  "Java Developer",
];

const LOCATION_OPTIONS = [
  "Bengaluru",
  "Mumbai",
  "Pune",
  "Hyderabad",
  "Chennai",
  "Delhi NCR",
  "Kolkata",
  "Remote",
];

const EXPERIENCE_OPTIONS = ["Fresher", "1 year", "2 years", "3 years", "4 years", "5 years", "7 years", "10+ years"];

export const ANALYSIS_TYPES = [
  {
    id: "ats",
    label: "ATS Scan",
    desc: "How resume-screening software reads and scores you: keyword and skill coverage from the job description, so recruiters filtering hundreds of applications don't miss you.",
  },
  {
    id: "keywords",
    label: "Keyword Match",
    desc: "Compares your resume's words to the words in the job posting — a higher match means a more relevant resume.",
  },
  {
    id: "formatting",
    label: "Experience & Formatting",
    desc: "Checks work-history order, dates, and education; spots gaps and layouts that break automated parsing.",
  },
  {
    id: "human",
    label: "Human Review",
    desc: "Reads like a recruiter or hiring manager: achievements, relevant experience, and how well you tell your career story.",
  },
];

const busyLabels = {
  chat: "Thinking…",
  upload: "Reading your resume…",
  analyze: "Analyzing your resume…",
  cover: "Writing your cover letter…",
};

function newSessionId() {
  return `agent-${Math.random().toString(36).slice(2, 8)}`;
}

export default function AgentView({ auth }) {
  const { notify } = useToast();
  const [sessionId, setSessionId] = useState(newSessionId);

  // Keep the registry pointing at the live chat session so the Cover Letter
  // Studio can prefill from whatever was uploaded or selected here.
  useEffect(() => {
    registerSession("agent", sessionId);
  }, [sessionId]);

  const [messages, setMessages] = useState([
    {
      id: "welcome",
      sender: "assistant",
      kind: "text",
      text:
        "Hi! I'm your career assistant. Ask me to search for jobs, analyze your resume, or draft a cover letter — just chat naturally.",
    },
  ]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(null);
  const [token, setToken] = useState("");
  const [resumeText, setResumeText] = useState("");
  const [pendingPdf, setPendingPdf] = useState(null);
  // Guided-start selections: job criteria, analysis mode, cover-letter type.
  const [jobCriteria, setJobCriteria] = useState({ role: "", location: "", experience: "" });
  const [analysisType, setAnalysisType] = useState("");
  const [letterType, setLetterType] = useState("");
  const [lastJobs, setLastJobs] = useState([]);
  const fileInputRef = useRef(null);
  const endRef = useRef(null);

  const isWorking = busy !== null;
  // Fresh conversation: only the initial welcome message, nothing sent yet.
  const isEmpty = messages.length <= 1 && !isWorking;

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, busy]);

  // --- token handling (mirrors dashboard, kept minimal) ---
  useEffect(() => {
    let active = true;
    if (!auth.enabled || !auth.isAuthenticated) {
      setToken("");
      return () => {
        active = false;
      };
    }
    auth
      .getAccessTokenSilently({ cacheMode: "on", authorizationParams: { audience: auth.audience } })
      .then((t) => active && setToken(t))
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [auth.enabled, auth.isAuthenticated, auth.audience, auth.getAccessTokenSilently]);

  const getToken = async () => {
    if (!auth.enabled) return "";
    if (token) return token;
    const fresh = await auth.getAccessTokenSilently({
      authorizationParams: { audience: auth.audience },
    });
    setToken(fresh);
    return fresh;
  };

  const startLogin = () => {
    sessionStorage.setItem("pja:login-pending", "1");
    auth.loginWithRedirect();
  };

  // --- message helpers ---
  const push = (msg) => setMessages((cur) => [...cur, { id: uuid(), ...msg }]);

  const pushUser = (text) => push({ sender: "user", kind: "text", text });
  const pushAgent = (msg) => push({ sender: "assistant", ...msg });

  const ensureAuthed = () => {
    if (!auth.enabled) return true;
    if (!auth.isAuthenticated) {
      pushAgent({
        kind: "text",
        text: "You need to sign in before I can do that. Please log in to continue.",
        action: "login",
      });
      return false;
    }
    return true;
  };

  // --- core send ---
  const handleSend = async (overrideText) => {
    const text = typeof overrideText === "string" ? overrideText : input;
    if (!text.trim()) return;

    pushUser(text);
    setInput("");
    if (!ensureAuthed()) return;

    setBusy("chat");
    try {
      const accessToken = await getToken();
      const res = await api.sendChat({ sessionId, message: text }, accessToken);

      if (Array.isArray(res.jobs) && res.jobs.length) setLastJobs(res.jobs);

      // Show the tool step the agent took (route), then the reply + rich result.
      const toolStep = routeToTool(res.route, res.status);
      pushAgent({
        kind: "reply",
        route: res.route,
        status: res.status,
        text: res.assistantMessage,
        toolStep,
        jobs: res.jobs,
        analysis: res.analysis,
        letter: res.letter,
      });
    } catch (error) {
      pushAgent({ kind: "text", route: "ERROR", status: "error", text: error.message });
      notify({ title: "Chat failed", description: error.message, intent: "danger" });
    } finally {
      setBusy(null);
    }
  };

  const uploadResume = async (file, clearMemory = false) => {
    pushUser(`Attached resume: ${file.name}`);
    if (!ensureAuthed()) return;

    setBusy("upload");
    try {
      const accessToken = await getToken();
      const res = await api.uploadResume({ sessionId, file, clearMemory }, accessToken);
      if (res.resumeText) setResumeText(res.resumeText);
      pushAgent({ kind: "text", route: res.route, status: res.status, text: res.assistantMessage });

      if (res.status === "success") {
        // Let the user pick the analysis mode instead of auto-running one.
        pushAgent({
          kind: "analysis-choice",
          route: "RESUME_ANALYSIS",
          status: "needs_input",
          text: "Which analysis should I run on it?",
        });
      }
    } catch (error) {
      pushAgent({ kind: "text", route: "ERROR", status: "error", text: error.message });
    } finally {
      setBusy(null);
    }
  };

  const runAnalysis = async (type) => {
    if (!resumeText) {
      notify({ title: "Upload a resume first", intent: "warning" });
      return;
    }
    const mode = ANALYSIS_TYPES.find((entry) => entry.id === type);
    pushUser(`Run a ${mode ? mode.label : "resume"} analysis on my resume.`);
    if (!ensureAuthed()) return;

    setBusy("analyze");
    try {
      const accessToken = await getToken();
      const analysis = await api.analyzeResume(
        { sessionId, resumeText, analysisType: type },
        accessToken,
      );
      pushAgent({
        kind: "reply",
        route: "RESUME_ANALYSIS",
        status: analysis.status,
        text: analysis.assistantMessage,
        toolStep:
          analysis.status === "success"
            ? `${mode ? mode.label : "Resume analysis"} complete`
            : `${mode ? mode.label : "Resume analysis"} — search jobs to compare`,
        analysis: analysis.analysis,
      });
    } catch (error) {
      pushAgent({ kind: "text", route: "ERROR", status: "error", text: error.message });
    } finally {
      setBusy(null);
    }
  };

  const handleUpload = (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;

    if (file.name.toLowerCase().endsWith(".pdf")) {
      setPendingPdf(file);
      return;
    }

    uploadResume(file);
  };

  const resolvePdfMemoryChoice = (clearMemory) => {
    const file = pendingPdf;
    setPendingPdf(null);
    if (file) uploadResume(file, clearMemory);
  };

  const handleCoverLetter = async (job, type = "application") => {
    if (!ensureAuthed()) return;
    const style = LETTER_TYPES.find((entry) => entry.id === type);
    pushUser(
      `Write a ${style ? style.label.toLowerCase() : ""} cover letter for ${job.title} at ${job.company}.`,
    );
    setBusy("cover");
    try {
      const accessToken = await getToken();
      const res = await api.generateCoverLetter(
        { sessionId, job, resumeText, letterType: type },
        accessToken,
      );
      pushAgent({
        kind: "reply",
        route: "COVER_LETTER",
        status: res.status,
        text: res.assistantMessage,
        toolStep:
          res.status === "success"
            ? `Drafted ${style ? style.label.toLowerCase() : ""} letter for ${job.company}`
            : `Couldn't draft letter for ${job.company}`,
        letter: res.letter,
        letterJob: job,
      });
    } catch (error) {
      pushAgent({ kind: "text", route: "ERROR", status: "error", text: error.message });
    } finally {
      setBusy(null);
    }
  };

  const promptCoverLetterType = (job) => {
    setLetterType("");
    pushUser(`Selected ${job.title} at ${job.company}.`);
    pushAgent({
      kind: "cover-choice",
      route: "COVER_LETTER",
      status: "needs_input",
      text: "Which type of cover letter should I generate?",
      job,
    });
  };

  const submitJobSearch = () => {
    const { role, location, experience } = jobCriteria;
    if (!role || !location || !experience) return;
    const experiencePhrase =
      experience === "Fresher" ? "I'm a fresher" : `I have ${experience} of experience`;
    handleSend(`Find ${role} jobs in ${location}, ${experiencePhrase}.`);
  };

  const handleSaveJob = async (job) => {
    if (!ensureAuthed()) return;
    try {
      const accessToken = await getToken();
      const res = await api.createApplication({ job, session_id: sessionId }, accessToken);
      notify({
        title: res.created ? "Saved to tracker" : "Already in your tracker",
        description: res.created
          ? `${job.title} at ${job.company} now has its own workspace in the Tracker tab.`
          : "This job was saved earlier — open it from the Tracker tab.",
        intent: "success",
      });
    } catch (error) {
      notify({ title: "Could not save the job", description: error.message, intent: "danger" });
    }
  };

  const resetSession = () => {
    const sid = newSessionId();
    api.resetMemory(sessionId, token).catch(() => {});
    setSessionId(sid);
    setResumeText("");
    setMessages([
      {
        id: uuid(),
        sender: "assistant",
        kind: "text",
        text: "New session started. What would you like to do?",
      },
    ]);
    notify({ title: "New session", description: "Memory cleared.", intent: "success" });
  };

  const copyLetter = async (letter) => {
    await navigator.clipboard.writeText(letter);
    notify({ title: "Copied", description: "Cover letter copied to clipboard.", intent: "success" });
  };

  const downloadLetterPdf = async (letter, job) => {
    const { jsPDF } = await import("jspdf");
    const doc = new jsPDF({ unit: "pt", format: "a4" });
    const pageWidth = doc.internal.pageSize.getWidth();
    const pageHeight = doc.internal.pageSize.getHeight();
    const margin = 54;
    const label = job ? `${job.title} at ${job.company}` : "Job Application";

    doc.setProperties({ title: `Cover Letter - ${label}`, creator: "Job Agent" });
    doc.setTextColor(23, 54, 93);
    doc.setFont("helvetica", "bold");
    doc.setFontSize(18);
    doc.text("Cover Letter", margin, 62);
    doc.setTextColor(71, 84, 103);
    doc.setFontSize(10);
    doc.text(label, margin, 81);
    doc.text(new Date().toLocaleDateString(), pageWidth - margin, 81, { align: "right" });
    doc.setDrawColor(209, 222, 251);
    doc.line(margin, 94, pageWidth - margin, 94);

    doc.setTextColor(38, 50, 56);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(10.5);
    const lines = doc.splitTextToSize(letter, pageWidth - margin * 2);
    let y = 119;
    lines.forEach((line) => {
      if (y > pageHeight - margin) {
        doc.addPage();
        y = margin;
      }
      doc.text(line, margin, y);
      y += 15;
    });

    const safe = label.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60);
    doc.save(`cover-letter-${safe || "application"}.pdf`);
    notify({ title: "Downloaded", description: "Cover letter PDF saved.", intent: "success" });
  };

  return (
    <div className="agent-shell">
      <header className="agent-topbar">
        <div className="agent-brand">
          <div>
            <p className="agent-eyebrow">
              <Sparkles size={13} /> AI Agent
            </p>
            <h1>Agent Chat</h1>
          </div>
        </div>
        <button className="button secondary" type="button" onClick={resetSession} disabled={isWorking}>
          <RefreshCcw size={15} />
          New chat
        </button>
      </header>

      <div className="agent-thread" aria-label="Conversation">
        {isEmpty ? (
          <div className="agent-hero">
            <span className="agent-hero-mark">
              <img src={jobAgentLogo} alt="" aria-hidden="true" />
            </span>
            <h2 className="agent-hero-title">How can I help with your job search?</h2>
            <p className="agent-hero-sub">
              Pick your criteria below, or just type in the box — I can search live job
              listings, analyze your resume, and write tailored cover letters.
            </p>
            <div className="agent-hero-cards">
              {/* 1 — Job search criteria */}
              <div className="agent-hero-card form">
                <div className="agent-hero-card-head">
                  <span className="agent-hero-card-icon">
                    <Search size={17} />
                  </span>
                  <strong>Find jobs</strong>
                </div>
                <label className="agent-hero-field">
                  Job role
                  <select
                    value={jobCriteria.role}
                    onChange={(e) => setJobCriteria((c) => ({ ...c, role: e.target.value }))}
                  >
                    <option value="">Select a role…</option>
                    {ROLE_OPTIONS.map((role) => (
                      <option key={role} value={role}>{role}</option>
                    ))}
                  </select>
                </label>
                <label className="agent-hero-field">
                  Location
                  <select
                    value={jobCriteria.location}
                    onChange={(e) => setJobCriteria((c) => ({ ...c, location: e.target.value }))}
                  >
                    <option value="">Select a location…</option>
                    {LOCATION_OPTIONS.map((location) => (
                      <option key={location} value={location}>{location}</option>
                    ))}
                  </select>
                </label>
                <label className="agent-hero-field">
                  Experience
                  <select
                    value={jobCriteria.experience}
                    onChange={(e) => setJobCriteria((c) => ({ ...c, experience: e.target.value }))}
                  >
                    <option value="">Select experience…</option>
                    {EXPERIENCE_OPTIONS.map((experience) => (
                      <option key={experience} value={experience}>{experience}</option>
                    ))}
                  </select>
                </label>
                <button
                  className="button full agent-hero-send"
                  type="button"
                  disabled={
                    isWorking ||
                    !jobCriteria.role ||
                    !jobCriteria.location ||
                    !jobCriteria.experience
                  }
                  onClick={submitJobSearch}
                >
                  <Send size={14} /> Search jobs
                </button>
              </div>

              {/* 2 — Resume analysis (locked until a resume is uploaded) */}
              <div className={`agent-hero-card form${resumeText ? "" : " locked"}`}>
                <div className="agent-hero-card-head">
                  <span className="agent-hero-card-icon">
                    <FileText size={17} />
                  </span>
                  <strong>Analyze my resume</strong>
                </div>
                {!resumeText && (
                  <button
                    className="button secondary tiny agent-hero-unlock"
                    type="button"
                    disabled={isWorking}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <Paperclip size={13} /> Upload a resume to unlock
                  </button>
                )}
                <div className="agent-type-list">
                  {ANALYSIS_TYPES.map((mode) => (
                    <button
                      key={mode.id}
                      type="button"
                      className={`agent-type-chip${analysisType === mode.id ? " active" : ""}`}
                      disabled={!resumeText}
                      title={mode.desc}
                      onClick={() => setAnalysisType(mode.id)}
                    >
                      {mode.label}
                    </button>
                  ))}
                </div>
                <p className="agent-hero-note">
                  {analysisType
                    ? ANALYSIS_TYPES.find((mode) => mode.id === analysisType)?.desc
                    : "Choose how I should read it: like screening software, a keyword scanner, a format checker, or a human recruiter."}
                </p>
                <button
                  className="button full agent-hero-send"
                  type="button"
                  disabled={isWorking || !resumeText || !analysisType}
                  onClick={() => runAnalysis(analysisType)}
                >
                  <Send size={14} /> Analyze my resume
                </button>
              </div>

              {/* 3 — Cover letter (locked until resume + jobs exist) */}
              <div
                className={`agent-hero-card form${resumeText && lastJobs.length ? "" : " locked"}`}
              >
                <div className="agent-hero-card-head">
                  <span className="agent-hero-card-icon">
                    <Mail size={17} />
                  </span>
                  <strong>Draft a cover letter</strong>
                </div>
                <div className="agent-type-list">
                  {LETTER_TYPES.map((style) => (
                    <button
                      key={style.id}
                      type="button"
                      className={`agent-type-chip${letterType === style.id ? " active" : ""}`}
                      disabled={!resumeText || !lastJobs.length}
                      title={style.description}
                      onClick={() => setLetterType(style.id)}
                    >
                      {style.label}
                    </button>
                  ))}
                </div>
                <p className="agent-hero-note">
                  {letterType
                    ? LETTER_TYPES.find((style) => style.id === letterType)?.description
                    : "Upload a resume and search jobs first, then pick the letter type: application, prospecting, or networking."}
                </p>
                <button
                  className="button full agent-hero-send"
                  type="button"
                  disabled={isWorking || !resumeText || !lastJobs.length || !letterType}
                  onClick={() => handleCoverLetter(lastJobs[0], letterType)}
                >
                  <Send size={14} /> Write the letter
                </button>
              </div>
            </div>
          </div>
        ) : (
          <div className="agent-thread-inner">
            {messages.map((m) => (
              <MessageBubble
                key={m.id}
                message={m}
                auth={auth}
                onLogin={startLogin}
                onSelectJob={promptCoverLetterType}
                onGenerateCoverLetter={handleCoverLetter}
                letterType={letterType}
                onLetterTypeChange={setLetterType}
                onSaveJob={handleSaveJob}
                onCopyLetter={copyLetter}
                onDownloadLetter={downloadLetterPdf}
                onRunAnalysis={runAnalysis}
                busy={busy}
              />
            ))}

            {isWorking && (
              <div className="agent-msg from-agent" aria-live="polite">
                <span className="agent-avatar">
                  <Bot size={16} />
                </span>
                <div className="agent-bubble">
                  <div className="typing-indicator" aria-label="Agent is working">
                    <span></span>
                    <span></span>
                    <span></span>
                  </div>
                  <span className="agent-busy-label">{busyLabels[busy] || "Working…"}</span>
                </div>
              </div>
            )}
            <div ref={endRef} />
          </div>
        )}
      </div>

      <form
        className="agent-composer"
        onSubmit={(e) => {
          e.preventDefault();
          handleSend();
        }}
      >
        <button
          type="button"
          className="icon-button ghost"
          onClick={() => fileInputRef.current?.click()}
          disabled={isWorking}
          title="Attach resume (PDF, DOCX, TXT)"
          aria-label="Attach resume"
        >
          <Paperclip size={18} />
        </button>
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              handleSend();
            }
          }}
          placeholder="Message the agent — e.g. 'Find data analyst jobs in Pune'"
          rows={1}
        />
        <button
          className="icon-button send"
          type="submit"
          disabled={isWorking || !input.trim()}
          title="Send"
        >
          {isWorking ? <Loader2 className="spin" size={19} /> : <Send size={19} />}
        </button>
      </form>
      <p className="agent-composer-hint">
        Press <kbd>Enter</kbd> to send · <kbd>Shift</kbd>+<kbd>Enter</kbd> for a new line
      </p>
      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,.docx,.txt,.md"
        style={{ display: "none" }}
        onChange={handleUpload}
      />
      {pendingPdf && (
        <MemoryChoiceDialog
          fileName={pendingPdf.name}
          onCancel={() => setPendingPdf(null)}
          onKeep={() => resolvePdfMemoryChoice(false)}
          onClear={() => resolvePdfMemoryChoice(true)}
        />
      )}
    </div>
  );
}

function routeToTool(route, status) {
  const ok = status === "success";
  switch (route) {
    case "JOB_SEARCH":
      if (status === "no_results") return "Searched job listings — no matches";
      if (status === "fallback") return "Job search unavailable — showing fallback";
      return ok ? "Searched job listings" : "Job search needs more info";
    case "RESUME_ANALYSIS":
      return ok ? "Analyzed resume vs. jobs" : "Resume analysis needs more info";
    case "COVER_LETTER":
      return ok ? "Drafted cover letter" : "Cover letter needs more info";
    default:
      return null;
  }
}

const SUCCESS_STATUSES = new Set(["success", "ok"]);
const WARN_STATUSES = new Set(["needs_input", "needs_context", "no_results", "fallback"]);

// The tool step must reflect the ACTUAL outcome, not always show a green check.
function ToolStep({ step, status }) {
  let tone = "done";
  let Icon = CheckCircle2;
  if (status === "error") {
    tone = "error";
    Icon = XCircle;
  } else if (WARN_STATUSES.has(status)) {
    tone = "warn";
    Icon = AlertCircle;
  } else if (!SUCCESS_STATUSES.has(status)) {
    // Unknown/incomplete status -> don't claim success.
    tone = "warn";
    Icon = AlertCircle;
  }
  return (
    <div className={`agent-tool-step tone-${tone}`}>
      <Wrench size={13} />
      <span>{step}</span>
      <Icon size={13} className="agent-tool-status-icon" />
    </div>
  );
}

function MessageBubble({
  message,
  auth,
  onLogin,
  onSelectJob,
  onGenerateCoverLetter,
  letterType,
  onLetterTypeChange,
  onSaveJob,
  onCopyLetter,
  onDownloadLetter,
  onRunAnalysis,
  busy,
}) {
  const isUser = message.sender === "user";
  return (
    <div className={`agent-msg ${isUser ? "from-user" : "from-agent"}`}>
      <span className="agent-avatar">{isUser ? <User size={16} /> : <Bot size={16} />}</span>
      <div className="agent-bubble">
        {message.toolStep && (
          <ToolStep step={message.toolStep} status={message.status} />
        )}

        {message.text && <p className="agent-text">{message.text}</p>}

        {message.kind === "analysis-choice" && (
          <div className="agent-type-list in-chat">
            {ANALYSIS_TYPES.map((mode) => (
              <button
                key={mode.id}
                type="button"
                className="agent-type-chip"
                disabled={busy !== null}
                title={mode.desc}
                onClick={() => onRunAnalysis(mode.id)}
              >
                {mode.label}
              </button>
            ))}
          </div>
        )}

        {message.kind === "cover-choice" && message.job && (
          <div className="agent-cover-choice">
            <div className="agent-type-list in-chat" role="radiogroup" aria-label="Cover letter type">
              {LETTER_TYPES.map((type) => (
                <button
                  key={type.id}
                  type="button"
                  role="radio"
                  aria-checked={letterType === type.id}
                  className={`agent-type-chip${letterType === type.id ? " active" : ""}`}
                  disabled={busy !== null}
                  title={type.description}
                  onClick={() => {
                    onLetterTypeChange(type.id);
                    onGenerateCoverLetter(message.job, type.id);
                  }}
                >
                  {type.label}
                </button>
              ))}
            </div>
            <small>Choose one type to generate the letter immediately.</small>
          </div>
        )}

        {message.action === "login" && auth.enabled && !auth.isAuthenticated && (
          <button className="button agent-inline-login" type="button" onClick={onLogin}>
            Log in with Auth0
          </button>
        )}

        {Array.isArray(message.jobs) && message.jobs.length > 0 && (
          <div className="agent-jobs-grid">
            {message.jobs.map((job) => (
              <article className="agent-job-card" key={job.id}>
                <div className="agent-job-head">
                  <h4 title={job.title}>{job.title}</h4>
                  {job.match != null && (
                    <span
                      className="agent-job-match"
                      title={`${job.match}% match`}
                      aria-label={`${job.match}% match`}
                    >
                      {job.match}%
                    </span>
                  )}
                </div>
                <div className="agent-job-meta">
                  <span>
                    <Building2 size={13} /> {job.company}
                  </span>
                  <span>
                    <MapPin size={13} /> {job.location}
                  </span>
                </div>
                {job.summary && <p className="agent-job-summary">{job.summary}</p>}
                {job.requirements?.length > 0 && (
                  <div className="agent-skill-row">
                    {job.requirements.slice(0, 4).map((s) => (
                      <span key={s}>{s}</span>
                    ))}
                  </div>
                )}
                <div className="agent-job-actions">
                  {job.link && (
                    <a className="agent-job-link" href={job.link} target="_blank" rel="noopener noreferrer">
                      View posting <ArrowUpRight size={13} />
                    </a>
                  )}
                  <button
                    className="button secondary tiny"
                    type="button"
                    onClick={() => onSaveJob(job)}
                    disabled={busy !== null}
                    title="Save to the application tracker"
                  >
                    <BookmarkPlus size={14} />
                    Save
                  </button>
                  <button
                    className="button secondary tiny"
                    type="button"
                    onClick={() => onSelectJob(job)}
                    disabled={busy !== null}
                  >
                    <CheckCircle2 size={14} />
                    Select
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}

        {message.analysis && (
          <div className="agent-analysis">
            <div>
              <h5>
                <CheckCircle2 size={14} /> Skills found
              </h5>
              <div className="agent-skill-row">
                {(message.analysis.skills || []).length ? (
                  message.analysis.skills.map((s) => <span key={s}>{s}</span>)
                ) : (
                  <span className="agent-muted">None detected</span>
                )}
              </div>
            </div>
            <div>
              <h5>
                <FileText size={14} /> Skill gaps
              </h5>
              <div className="agent-skill-row gaps">
                {(message.analysis.gaps || []).length ? (
                  message.analysis.gaps.map((s) => <span key={s}>{s}</span>)
                ) : (
                  <span className="agent-muted">None</span>
                )}
              </div>
            </div>
            {(message.analysis.suggestions || []).length > 0 && (
              <div>
                <h5>
                  <Sparkles size={14} /> Suggestions
                </h5>
                <ul className="agent-suggestion-list">
                  {message.analysis.suggestions.map((s) => (
                    <li key={s}>{s}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        {message.letter && (
          <div className="agent-letter">
            <div className="agent-letter-head">
              <div className="agent-letter-title">
                <Mail size={15} />
                <div>
                  <strong>Cover Letter</strong>
                  {message.letterJob && (
                    <span className="agent-letter-sub">
                      {message.letterJob.title} · {message.letterJob.company}
                    </span>
                  )}
                </div>
              </div>
              <div className="agent-letter-tools">
                <button
                  className="icon-button ghost tiny"
                  type="button"
                  onClick={() => onCopyLetter(message.letter)}
                  title="Copy to clipboard"
                  aria-label="Copy cover letter"
                >
                  <Copy size={15} />
                </button>
                <button
                  className="icon-button ghost tiny"
                  type="button"
                  onClick={() => onDownloadLetter(message.letter, message.letterJob)}
                  title="Download as PDF"
                  aria-label="Download cover letter as PDF"
                >
                  <Download size={15} />
                </button>
              </div>
            </div>
            <div className="agent-letter-body">
              {message.letter
                .split(/\n{2,}/)
                .filter((p) => p.trim())
                .map((para, i) => (
                  <p key={i}>{para.trim()}</p>
                ))}
            </div>
            <div className="agent-letter-foot">
              {message.letter.trim().split(/\s+/).length} words · Ready to send
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
