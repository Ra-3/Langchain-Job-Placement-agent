import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowUpRight,
  Bot,
  BookmarkPlus,
  BriefcaseBusiness,
  CheckCircle2,
  ChevronRight,
  CircleCheck,
  Compass,
  Copy,
  Download,
  FileCheck2,
  FileText,
  ListChecks,
  Loader2,
  MapPin,
  Mail,
  Paperclip,
  RefreshCcw,
  Search,
  Send,
  Sparkles,
  Target,
  User,
  Wrench,
  X,
  XCircle,
} from "lucide-react";
import { api } from "../api/client";
import { bumpContextVersion, registerSelectedJob, registerSession } from "../api/sessionRegistry";
import { useToast } from "./ToastProvider";
import MemoryChoiceDialog from "./MemoryChoiceDialog";
import { coverLetterTypes as LETTER_TYPES } from "../data/coverLetterTypes";

const uuid = () =>
  globalThis.crypto?.randomUUID?.() ??
  `id-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

// Suggestions only — the role field is free text, so any job title works.
// Spread across industries so no one assumes the agent is tech-only.
const ROLE_OPTIONS = [
  // Software & data
  "Python Developer",
  "Full Stack Developer",
  "Data Analyst",
  "AI/ML Engineer",
  "DevOps Engineer",
  // Business & operations
  "Project Manager",
  "Business Analyst",
  "Operations Manager",
  "Customer Support Executive",
  // Sales & marketing
  "Digital Marketing Specialist",
  "Sales Executive",
  "Content Writer",
  // Finance & HR
  "Accountant",
  "Financial Analyst",
  "HR Recruiter",
  // Design
  "Graphic Designer",
  "UI/UX Designer",
  // Healthcare & education
  "Registered Nurse",
  "Pharmacist",
  "Teacher",
  // Other professions
  "Civil Engineer",
  "Mechanical Engineer",
  "Legal Associate",
  "Chef",
  "Retail Store Manager",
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

// Who the tailored resume must appeal to — every job is unique, and the
// choice stays in the user's hands. Ids match `style` on POST /resumes/tailor.
export const TAILOR_STYLES = [
  {
    id: "ats",
    label: "ATS screening",
    desc: "Mirrors the posting's exact keywords with standard headings so resume-screening software scores it highly.",
  },
  {
    id: "human",
    label: "Human recruiter",
    desc: "Leads with quantified achievements and a clear career story for a recruiter skimming 30 seconds.",
  },
  {
    id: "networking",
    label: "Networking / referral",
    desc: "Short, memorable, forwardable — gives a contact easy hooks to pitch you internally.",
  },
];

const busyLabels = {
  chat: "Thinking…",
  upload: "Reading your resume…",
  analyze: "Analyzing your resume…",
  fit: "Checking your fit for this job…",
  tailor: "Tailoring your resume…",
  cover: "Writing your cover letter…",
};

function newSessionId() {
  return `agent-${Math.random().toString(36).slice(2, 8)}`;
}

export default function AgentView({ auth, initialSearch, onNavigate }) {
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
  const [expandedJob, setExpandedJob] = useState(null);
  const fileInputRef = useRef(null);
  const endRef = useRef(null);

  const isWorking = busy !== null;
  // Fresh conversation: only the initial welcome message, nothing sent yet.
  const isEmpty = messages.length <= 1 && !isWorking;

  useEffect(() => {
    if (!initialSearch?.requestId) return;
    setJobCriteria((current) => ({
      role: initialSearch.role ?? current.role,
      location: initialSearch.location ?? current.location,
      experience: initialSearch.experience ?? current.experience,
    }));
  }, [initialSearch?.requestId]);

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

      // A fresh search resets the cross-view selection: an old pick must not
      // shadow this search's results in the Cover Letter Studio. The backend
      // session already tracks the new top match as its selected job.
      if (res.route === "JOB_SEARCH" && Array.isArray(res.jobs) && res.jobs.length) {
        registerSelectedJob("agent", null);
      }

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
        letterMeta: res.letterMeta,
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
      // A new resume changes this session's context for other views (the
      // Cover Letter Studio re-syncs when it sees the version move).
      bumpContextVersion("agent");
      pushAgent({ kind: "text", route: res.route, status: res.status, text: res.assistantMessage });

      if (res.status === "success") {
        // Offer the next step as tappable choices: jump straight into a job
        // search with the facts detected from the resume, or analyze it first.
        pushAgent({
          kind: "next-choice",
          route: "RESUME_UPLOAD",
          status: "needs_input",
          text: "What would you like to do next?",
          nextRole: res.memoryPatch?.role || "",
          nextCity: res.memoryPatch?.city || "",
        });
      }
    } catch (error) {
      pushAgent({ kind: "text", route: "ERROR", status: "error", text: error.message });
    } finally {
      setBusy(null);
    }
  };

  // "Analyze my resume" from the post-upload choice: show the mode chips.
  const showAnalysisChoice = () => {
    pushAgent({
      kind: "analysis-choice",
      route: "RESUME_ANALYSIS",
      status: "needs_input",
      text: "Which analysis should I run on it?",
    });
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
      // No jobs viewed yet ("needs_context"): offer to search right away with
      // the facts the analysis just stored.
      if (analysis.status === "needs_context") {
        pushAgent({
          kind: "next-choice",
          route: "JOB_SEARCH",
          status: "needs_input",
          text: "Want me to find jobs to compare it against?",
          nextRole: analysis.memoryPatch?.role || "",
          nextCity: analysis.memoryPatch?.city || "",
        });
      }
    } catch (error) {
      pushAgent({ kind: "text", route: "ERROR", status: "error", text: error.message });
    } finally {
      setBusy(null);
    }
  };

  // --- per-job targeting: fit report + tailored resume ---
  const requireResume = () => {
    if (resumeText) return true;
    notify({
      title: "Upload a resume first",
      description: "I need your resume to compare or tailor it for a job.",
      intent: "warning",
    });
    return false;
  };

  const handleFitReport = async (job) => {
    if (!requireResume() || !ensureAuthed()) return;
    registerSelectedJob("agent", job);
    pushUser(`How well does my resume fit ${job.title} at ${job.company}?`);
    setBusy("fit");
    try {
      const accessToken = await getToken();
      const res = await api.analyzeResume({ sessionId, resumeText, job }, accessToken);
      pushAgent({
        kind: "reply",
        route: "RESUME_ANALYSIS",
        status: res.status,
        text: res.assistantMessage,
        toolStep: `Fit report — ${job.title} at ${job.company}`,
        fit: {
          job,
          match: res.match,
          gaps: res.analysis?.gaps || [],
          suggestions: res.analysis?.suggestions || [],
        },
      });
    } catch (error) {
      pushAgent({ kind: "text", route: "ERROR", status: "error", text: error.message });
    } finally {
      setBusy(null);
    }
  };

  // Tailoring is per-job AND per-audience: the user picks who it must appeal to.
  const promptTailorStyle = (job) => {
    if (!requireResume()) return;
    registerSelectedJob("agent", job);
    pushUser(`Tailor my resume for ${job.title} at ${job.company}.`);
    pushAgent({
      kind: "tailor-choice",
      route: "RESUME_TAILOR",
      status: "needs_input",
      text: "Every job is unique — who should this version of your resume appeal to?",
      job,
    });
  };

  const handleTailorResume = async (job, style) => {
    if (!requireResume() || !ensureAuthed()) return;
    const styleMeta = TAILOR_STYLES.find((entry) => entry.id === style);
    setBusy("tailor");
    try {
      const accessToken = await getToken();
      const res = await api.tailorResume(
        {
          job: {
            title: job.title,
            company: job.company,
            job_description: job.description || job.summary,
            requirements: job.requirements,
            link: job.link || job.url || "",
          },
          resume_text: resumeText,
          style,
        },
        accessToken,
      );
      pushAgent({
        kind: "reply",
        route: "RESUME_TAILOR",
        status: res.used_fallback ? "fallback" : "success",
        text: res.note,
        toolStep: `Tailored for ${styleMeta ? styleMeta.label.toLowerCase() : "this job"} — ${job.company}`,
        tailored: {
          content: res.proposed_content,
          job,
          styleLabel: styleMeta ? styleMeta.label : "Balanced",
          usedFallback: Boolean(res.used_fallback),
        },
      });
    } catch (error) {
      pushAgent({ kind: "text", route: "ERROR", status: "error", text: error.message });
    } finally {
      setBusy(null);
    }
  };

  const copyTailored = async (content) => {
    await navigator.clipboard.writeText(content);
    notify({ title: "Copied", description: "Tailored resume copied to clipboard.", intent: "success" });
  };

  const downloadTailored = (content, job) => {
    const blob = new Blob([content], { type: "text/plain" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    const safe = (job?.company || "job").toLowerCase().replace(/[^a-z0-9]+/g, "-");
    link.download = `tailored-resume-${safe}.txt`;
    link.click();
    URL.revokeObjectURL(link.href);
    notify({ title: "Downloaded", description: "Tailored resume saved.", intent: "success" });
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
    registerSelectedJob("agent", job);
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
        letterMeta: res.letterMeta?.jobLink
          ? res.letterMeta
          : { ...res.letterMeta, jobLink: job.link || job.url || "" },
      });
    } catch (error) {
      pushAgent({ kind: "text", route: "ERROR", status: "error", text: error.message });
    } finally {
      setBusy(null);
    }
  };

  const promptCoverLetterType = (job) => {
    registerSelectedJob("agent", job);
    setLetterType("");
    pushUser(`Selected ${job.title} at ${job.company}.`);
    pushAgent({
      kind: "cover-choice",
      route: "COVER_LETTER",
      status: "needs_input",
      text: "This role is now your active application. Choose the letter you want to prepare next.",
      job,
    });
  };

  const submitJobSearch = () => {
    const { role, location, experience } = jobCriteria;
    if (!role.trim()) return;
    // Experience is optional — the backend never blocks a search on it.
    const locationPhrase = location.trim() ? ` in ${location.trim()}` : "";
    const experiencePhrase = !experience
      ? ""
      : experience === "Fresher"
        ? ", I'm a fresher"
        : `, I have ${experience} of experience`;
    handleSend(`Find ${role.trim()} jobs${locationPhrase}${experiencePhrase}.`);
  };

  const handleSaveJob = async (job, { quiet = false } = {}) => {
    if (!ensureAuthed()) return false;
    // Any job-specific action makes that job the active cross-view selection.
    registerSelectedJob("agent", job);
    try {
      const accessToken = await getToken();
      const res = await api.createApplication({ job, session_id: sessionId }, accessToken);
      if (!quiet) {
        notify({
          title: res.created ? "Saved to applications" : "Already in your applications",
          description: res.created
            ? `${job.title} at ${job.company} now has a preparation workspace.`
            : "This role is already saved and ready to continue.",
          intent: "success",
        });
      }
      return true;
    } catch (error) {
      notify({ title: "Could not save the job", description: error.message, intent: "danger" });
      return false;
    }
  };

  const startApplication = async (job) => {
    registerSelectedJob("agent", job);
    const saved = await handleSaveJob(job, { quiet: true });
    if (!saved) return;
    promptCoverLetterType(job);
  };

  const resetSession = () => {
    const sid = newSessionId();
    api.resetMemory(sessionId, token).catch(() => {});
    registerSelectedJob("agent", null);
    setSessionId(sid);
    setResumeText("");
    setExpandedJob(null);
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
              <Compass size={13} /> Step 3 · Discover
            </p>
            <h1>Find your next role</h1>
            <p className="agent-page-subtitle">
              Search live postings, compare fit, and turn the right role into an application.
            </p>
          </div>
        </div>
        <div className="agent-header-actions">
          <button
            className="button secondary"
            type="button"
            onClick={() => onNavigate?.("tracker")}
          >
            <ListChecks size={15} />
            Applications
          </button>
          <button className="button secondary" type="button" onClick={resetSession} disabled={isWorking}>
            <RefreshCcw size={15} />
            New search
          </button>
        </div>
      </header>

      <div className="agent-thread" aria-label="Job discovery workspace" aria-live="polite">
        {isEmpty ? (
          <div className="agent-hero agent-discovery-start">
            <div className="agent-hero-intro">
              <span className="agent-discovery-badge">
                <Sparkles size={14} /> Guided job discovery
              </span>
              <h2 className="agent-hero-title">Find work worth applying to.</h2>
              <p className="agent-hero-sub">
                Start with the role you want. We’ll help you review the fit, save the job,
                prepare your documents, and keep the application moving.
              </p>
            </div>

            <div className="agent-start-grid">
              <section className="agent-search-card" aria-labelledby="agent-search-title">
                <div className="agent-start-card-heading">
                  <span className="agent-hero-card-icon">
                    <Search size={18} />
                  </span>
                  <div>
                    <span>Start here</span>
                    <h3 id="agent-search-title">Search live job postings</h3>
                  </div>
                </div>

                <div className="agent-search-fields">
                  <label className="agent-hero-field">
                    Job role
                    <input
                      type="text"
                      list="agent-role-options"
                      placeholder="e.g. Data Analyst"
                      value={jobCriteria.role}
                      onChange={(event) =>
                        setJobCriteria((current) => ({ ...current, role: event.target.value }))
                      }
                    />
                    <datalist id="agent-role-options">
                      {ROLE_OPTIONS.map((role) => (
                        <option key={role} value={role} />
                      ))}
                    </datalist>
                  </label>
                  <label className="agent-hero-field">
                    Location
                    <input
                      type="text"
                      list="agent-location-options"
                      placeholder="City or Remote"
                      value={jobCriteria.location}
                      onChange={(event) =>
                        setJobCriteria((current) => ({
                          ...current,
                          location: event.target.value,
                        }))
                      }
                    />
                    <datalist id="agent-location-options">
                      {LOCATION_OPTIONS.map((location) => (
                        <option key={location} value={location} />
                      ))}
                    </datalist>
                  </label>
                  <label className="agent-hero-field">
                    Experience
                    <select
                      value={jobCriteria.experience}
                      onChange={(event) =>
                        setJobCriteria((current) => ({
                          ...current,
                          experience: event.target.value,
                        }))
                      }
                    >
                      <option value="">Any level</option>
                      {EXPERIENCE_OPTIONS.map((experience) => (
                        <option key={experience} value={experience}>
                          {experience}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>

                <div className="agent-popular-searches" aria-label="Popular role suggestions">
                  <span>Try:</span>
                  {["Data Analyst", "Project Manager", "Registered Nurse"].map((role) => (
                    <button
                      key={role}
                      type="button"
                      onClick={() =>
                        setJobCriteria((current) => ({ ...current, role }))
                      }
                    >
                      {role}
                    </button>
                  ))}
                </div>

                <button
                  className="button full agent-search-submit"
                  type="button"
                  disabled={
                    isWorking ||
                    !jobCriteria.role.trim()
                  }
                  onClick={submitJobSearch}
                >
                  <Search size={16} />
                  Search jobs
                  <ChevronRight size={16} />
                </button>
              </section>

              <aside className="agent-journey-card" aria-labelledby="agent-journey-title">
                <div className="agent-start-card-heading">
                  <span className="agent-hero-card-icon">
                    <Target size={18} />
                  </span>
                  <div>
                    <span>Your path</span>
                    <h3 id="agent-journey-title">From search to interview</h3>
                  </div>
                </div>
                <ol className="agent-mini-journey">
                  <li className="active">
                    <span>1</span>
                    <div>
                      <strong>Discover the right role</strong>
                      <small>Search, compare fit, and review the source.</small>
                    </div>
                  </li>
                  <li>
                    <span>2</span>
                    <div>
                      <strong>Prepare your application</strong>
                      <small>Tailor your resume and cover letter.</small>
                    </div>
                  </li>
                  <li>
                    <span>3</span>
                    <div>
                      <strong>Track every next step</strong>
                      <small>Follow-ups, interviews, and decisions.</small>
                    </div>
                  </li>
                </ol>

                <div className={`agent-resume-readiness${resumeText ? " ready" : ""}`}>
                  <span className="agent-resume-status-icon">
                    {resumeText ? <CircleCheck size={18} /> : <FileCheck2 size={18} />}
                  </span>
                  <div>
                    <strong>{resumeText ? "Resume ready for matching" : "Add a resume for better matches"}</strong>
                    <small>
                      {resumeText
                        ? "Your uploaded resume will be used when you analyze a role."
                        : "Optional now—you can upload it before preparing an application."}
                    </small>
                  </div>
                </div>

                {resumeText ? (
                  <>
                    <div className="agent-type-list compact">
                      {ANALYSIS_TYPES.slice(0, 2).map((mode) => (
                        <button
                          key={mode.id}
                          type="button"
                          className={`agent-type-chip${analysisType === mode.id ? " active" : ""}`}
                          onClick={() => setAnalysisType(mode.id)}
                        >
                          {mode.label}
                        </button>
                      ))}
                    </div>
                    <button
                      className="button secondary full"
                      type="button"
                      disabled={!analysisType || isWorking}
                      onClick={() => runAnalysis(analysisType)}
                    >
                      Analyze resume
                    </button>
                  </>
                ) : (
                  <button
                    className="button secondary full"
                    type="button"
                    disabled={isWorking}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <Paperclip size={15} /> Upload resume
                  </button>
                )}
              </aside>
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
                onStartApplication={startApplication}
                onGenerateCoverLetter={handleCoverLetter}
                letterType={letterType}
                onLetterTypeChange={setLetterType}
                onSaveJob={handleSaveJob}
                onNavigate={onNavigate}
                onCopyLetter={copyLetter}
                onDownloadLetter={downloadLetterPdf}
                onRunAnalysis={runAnalysis}
                onShowAnalysis={showAnalysisChoice}
                onQuickSearch={handleSend}
                onFitReport={handleFitReport}
                onTailorPrompt={promptTailorStyle}
                onTailorResume={handleTailorResume}
                onCopyTailored={copyTailored}
                onDownloadTailored={downloadTailored}
                onOpenJobDetails={setExpandedJob}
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
        <label className="sr-only" htmlFor="agent-message-input">
          Ask the career assistant
        </label>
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
          id="agent-message-input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              handleSend();
            }
          }}
          placeholder="Ask about a role, refine your search, or request career guidance"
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
      {expandedJob && (
        <JobDescriptionDialog
          job={expandedJob}
          busy={busy}
          onDismiss={() => setExpandedJob(null)}
          onSave={handleSaveJob}
          onFitReport={handleFitReport}
          onTailorPrompt={promptTailorStyle}
          onPrepare={startApplication}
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

function JobDescriptionDialog({
  job,
  busy,
  onDismiss,
  onSave,
  onFitReport,
  onTailorPrompt,
  onPrepare,
}) {
  const dialogRef = useRef(null);
  const closeButtonRef = useRef(null);
  const returnFocusRef = useRef(null);
  const safeId = String(job.id || "selected").replace(/[^a-zA-Z0-9_-]/g, "-");
  const titleId = `job-detail-title-${safeId}`;
  const descriptionId = `job-detail-description-${safeId}`;
  const details = String(job.description || job.summary || "").trim();
  const matchTone =
    job.match == null ? "unknown" : job.match >= 75 ? "strong" : job.match >= 50 ? "partial" : "gap";
  const matchLabel =
    matchTone === "strong"
      ? "Strong fit"
      : matchTone === "partial"
        ? "Potential fit"
        : matchTone === "gap"
          ? "Stretch role"
          : "Fit pending";

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return undefined;
    returnFocusRef.current = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    if (!dialog.open) dialog.showModal();
    closeButtonRef.current?.focus();
    return () => {
      document.body.style.overflow = previousOverflow;
      returnFocusRef.current?.focus?.();
    };
  }, []);

  const close = () => dialogRef.current?.close();

  return (
    <dialog
      ref={dialogRef}
      className="agent-job-detail-dialog"
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
      onClose={onDismiss}
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <article className="agent-job-detail-shell">
        <header className="agent-job-detail-header">
          <span className="agent-company-avatar" aria-hidden="true">
            {(job.company || "C").charAt(0).toUpperCase()}
          </span>
          <div>
            <span>{job.company || "Company not listed"}</span>
            <h2 id={titleId}>{job.title}</h2>
          </div>
          <button
            ref={closeButtonRef}
            className="icon-button ghost"
            type="button"
            onClick={close}
            aria-label="Close job description"
          >
            <X size={18} />
          </button>
        </header>

        <div className="agent-job-detail-body">
          <div className="agent-job-detail-summary">
            <div className="agent-job-detail-meta">
              <span>
                <MapPin size={15} /> {job.location || "Location not specified"}
              </span>
              {job.salary && (
                <span>
                  <BriefcaseBusiness size={15} /> {job.salary}
                </span>
              )}
              {job.source && <span className="agent-job-source">{job.source}</span>}
            </div>
            <span className={`agent-job-detail-match tone-${matchTone}`}>
              <strong>{job.match != null ? `${job.match}% match` : "Match pending"}</strong>
              <small>{matchLabel}</small>
            </span>
          </div>

          <section className="agent-job-detail-section" aria-labelledby={descriptionId}>
            <div className="agent-job-detail-section-heading">
              <div>
                <span>Role overview</span>
                <h3 id={descriptionId}>Job description</h3>
              </div>
              {job.link && (
                <a href={job.link} target="_blank" rel="noopener noreferrer">
                  Open original <ArrowUpRight size={14} />
                </a>
              )}
            </div>
            <div className="agent-job-detail-copy">
              {details || "This source did not include a written job description."}
            </div>
            <p className="agent-job-detail-note">
              Showing every detail supplied with this search result. Check the original posting
              for late changes from the employer.
            </p>
          </section>

          {job.requirements?.length > 0 && (
            <section className="agent-job-detail-section">
              <span className="agent-job-detail-kicker">What the posting emphasizes</span>
              <h3>Requirements and highlights</h3>
              <ul className="agent-job-detail-requirements">
                {job.requirements.map((requirement) => (
                  <li key={requirement}>
                    <CheckCircle2 size={15} /> <span>{requirement}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="agent-job-detail-section agent-job-detail-prep">
            <span className="agent-job-detail-kicker">Before you apply</span>
            <h3>Turn this posting into a stronger application</h3>
            <div>
              <button
                className="button secondary"
                type="button"
                onClick={() => onFitReport(job)}
                disabled={busy !== null}
              >
                <FileCheck2 size={15} /> Check my fit
              </button>
              <button
                className="button secondary"
                type="button"
                onClick={() => onTailorPrompt(job)}
                disabled={busy !== null}
              >
                <Wrench size={15} /> Tailor resume
              </button>
            </div>
          </section>
        </div>

        <footer className="agent-job-detail-footer">
          <button
            className="button secondary"
            type="button"
            onClick={() => onSave(job)}
            disabled={busy !== null}
          >
            <BookmarkPlus size={15} /> Save job
          </button>
          <button
            className="button"
            type="button"
            onClick={() => {
              close();
              onPrepare(job);
            }}
            disabled={busy !== null}
          >
            <Sparkles size={15} /> Prepare application <ChevronRight size={15} />
          </button>
        </footer>
      </article>
    </dialog>
  );
}

function MessageBubble({
  message,
  auth,
  onLogin,
  onStartApplication,
  onGenerateCoverLetter,
  letterType,
  onLetterTypeChange,
  onSaveJob,
  onNavigate,
  onCopyLetter,
  onDownloadLetter,
  onRunAnalysis,
  onShowAnalysis,
  onQuickSearch,
  onFitReport,
  onTailorPrompt,
  onTailorResume,
  onCopyTailored,
  onDownloadTailored,
  onOpenJobDetails,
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

        {message.kind === "next-choice" && (
          <div className="agent-next-choice">
            <button
              type="button"
              className="button tiny"
              disabled={busy !== null}
              title="Search live job listings using the details from your resume"
              onClick={() =>
                onQuickSearch(
                  message.nextRole
                    ? `Find ${message.nextRole} jobs${message.nextCity ? ` in ${message.nextCity}` : ""}.`
                    : "Find me jobs.",
                )
              }
            >
              <Search size={14} />
              {message.nextRole
                ? `Search ${message.nextRole} jobs${message.nextCity ? ` in ${message.nextCity}` : ""}`
                : "Search jobs"}
            </button>
            <button
              type="button"
              className="button secondary tiny"
              disabled={busy !== null}
              title="Check skills, gaps, and formatting before applying"
              onClick={onShowAnalysis}
            >
              <FileText size={14} /> Analyze my resume first
            </button>
          </div>
        )}

        {message.kind === "tailor-choice" && message.job && (
          <div className="agent-type-list in-chat" role="radiogroup" aria-label="Tailoring audience">
            {TAILOR_STYLES.map((style) => (
              <button
                key={style.id}
                type="button"
                role="radio"
                aria-checked={false}
                className="agent-type-chip"
                disabled={busy !== null}
                title={style.desc}
                onClick={() => onTailorResume(message.job, style.id)}
              >
                {style.label}
              </button>
            ))}
          </div>
        )}

        {message.fit && (
          <div className="agent-fit">
            {message.fit.match && (
              <div className="agent-fit-head">
                {message.fit.match.score != null && (
                  <span className="agent-job-match">{message.fit.match.score}%</span>
                )}
                <span className="agent-fit-confidence">
                  confidence: {message.fit.match.confidence || "low"}
                </span>
              </div>
            )}
            {(message.fit.match?.rows || []).length > 0 && (
              <div className="agent-fit-table-wrap">
                <table className="agent-fit-table">
                  <thead>
                    <tr>
                      <th>Requirement</th>
                      <th>Your evidence</th>
                      <th>Fit</th>
                    </tr>
                  </thead>
                  <tbody>
                    {message.fit.match.rows.map((row) => (
                      <tr key={row.requirement}>
                        <td>{row.requirement}</td>
                        <td>{row.evidence || "—"}</td>
                        <td>
                          <span className={`fit-chip fit-${row.strength}`}>{row.strength}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {(message.fit.suggestions || []).length > 0 && (
              <div className="agent-fit-suggestions">
                <h5>
                  <Sparkles size={14} /> To improve your odds
                </h5>
                <ul className="agent-suggestion-list">
                  {message.fit.suggestions.map((tip) => (
                    <li key={tip}>{tip}</li>
                  ))}
                </ul>
              </div>
            )}
            <div className="agent-next-choice">
              <button
                type="button"
                className="button tiny"
                disabled={busy !== null}
                title="Tailor your resume for this job to close the gaps above"
                onClick={() => onTailorPrompt(message.fit.job)}
              >
                <Wrench size={14} /> Tailor my resume for this job
              </button>
            </div>
          </div>
        )}

        {message.tailored && (
          <div className="agent-letter">
            <div className="agent-letter-head">
              <div className="agent-letter-title">
                <FileCheck2 size={15} />
                <div>
                  <strong>Tailored Resume — {message.tailored.styleLabel}</strong>
                  <span className="agent-letter-sub">
                    {message.tailored.job?.title} · {message.tailored.job?.company}
                  </span>
                </div>
              </div>
              <div className="agent-letter-tools">
                <button
                  className="icon-button ghost tiny"
                  type="button"
                  onClick={() => onCopyTailored(message.tailored.content)}
                  title="Copy to clipboard"
                  aria-label="Copy tailored resume"
                >
                  <Copy size={15} />
                </button>
                <button
                  className="icon-button ghost tiny"
                  type="button"
                  onClick={() => onDownloadTailored(message.tailored.content, message.tailored.job)}
                  title="Download as text"
                  aria-label="Download tailored resume"
                >
                  <Download size={15} />
                </button>
              </div>
            </div>
            <div className="agent-letter-body agent-tailored-body">
              <pre>{message.tailored.content}</pre>
            </div>
            <div className="agent-letter-foot">
              {message.tailored.usedFallback
                ? "Offline mode: emphasis notes prepended, original text unchanged"
                : "Only reworded and reordered from your real resume — nothing invented"}
            </div>
          </div>
        )}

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
            <small>Choose a letter type now, or prepare your tailored resume first.</small>
            <div className="agent-cover-path-actions">
              <button
                className="button ghost tiny"
                type="button"
                onClick={() => onNavigate?.("resumes")}
              >
                <FileText size={14} /> Tailor resume first
              </button>
              <button
                className="button ghost tiny"
                type="button"
                onClick={() => onNavigate?.("tracker")}
              >
                <ListChecks size={14} /> Open application workspace
              </button>
            </div>
          </div>
        )}

        {message.action === "login" && auth.enabled && !auth.isAuthenticated && (
          <button className="button agent-inline-login" type="button" onClick={onLogin}>
            Log in with Auth0
          </button>
        )}

        {Array.isArray(message.jobs) && message.jobs.length > 0 && (
          <div className="agent-results">
            <div className="agent-results-heading">
              <div>
                <span className="agent-results-kicker">Live results</span>
                <h3>{message.jobs.length} roles to review</h3>
              </div>
              <span className="agent-results-note">
                Review the source before applying
              </span>
            </div>
            <div className="agent-jobs-grid">
              {message.jobs.map((job) => {
                const matchTone =
                  job.match == null ? "unknown" : job.match >= 75 ? "strong" : job.match >= 50 ? "partial" : "gap";
                const matchLabel =
                  matchTone === "strong"
                    ? "Strong fit"
                    : matchTone === "partial"
                      ? "Potential fit"
                      : matchTone === "gap"
                        ? "Stretch role"
                        : "Fit pending";
                const summary = String(job.summary || "").trim();
                const summaryPreview =
                  summary.length > 320 ? `${summary.slice(0, 317).trimEnd()}…` : summary;
                return (
                  <article className="agent-job-card" key={job.id}>
                    <div className="agent-job-card-topline">
                      <span className="agent-company-avatar" aria-hidden="true">
                        {(job.company || "C").charAt(0).toUpperCase()}
                      </span>
                      <div className="agent-job-title-block">
                        <h4 title={job.title}>{job.title}</h4>
                        <span>{job.company}</span>
                      </div>
                      <span
                        className={`agent-job-match tone-${matchTone}`}
                        title={
                          job.match == null
                            ? "Upload a resume to calculate fit"
                            : `${job.match}% fit based on role, skills, and location`
                        }
                      >
                        {job.match != null ? `${job.match}%` : "—"}
                        <small>{matchLabel}</small>
                      </span>
                    </div>
                    <div className="agent-job-meta">
                      <span>
                        <MapPin size={14} /> {job.location}
                      </span>
                      {job.salary && (
                        <span>
                          <BriefcaseBusiness size={14} /> {job.salary}
                        </span>
                      )}
                      {job.source && (
                        <span className="agent-job-source" title={`Posting sourced from ${job.source}`}>
                          {job.source}
                        </span>
                      )}
                    </div>
                    {summaryPreview && <p className="agent-job-summary">{summaryPreview}</p>}
                    {(job.description || summary) && (
                      <button
                        className="agent-job-details-trigger"
                        type="button"
                        onClick={() => onOpenJobDetails(job)}
                        aria-haspopup="dialog"
                      >
                        <FileText size={14} /> View full description <ChevronRight size={14} />
                      </button>
                    )}
                    {job.requirements?.length > 0 && (
                      <div className="agent-job-skills">
                        <span>Posting highlights</span>
                        <div className="agent-skill-row">
                          {job.requirements.slice(0, 4).map((skill) => (
                            <span key={skill}>{skill}</span>
                          ))}
                          {job.requirements.length > 4 && (
                            <span>+{job.requirements.length - 4}</span>
                          )}
                        </div>
                      </div>
                    )}
                    <div className="agent-job-actions">
                      <div className="agent-job-actions-secondary">
                        {job.link && (
                          <a
                            className="agent-job-link"
                            href={job.link}
                            target="_blank"
                            rel="noopener noreferrer"
                          >
                            Open original <ArrowUpRight size={14} />
                          </a>
                        )}
                        <button
                          className="button ghost tiny"
                          type="button"
                          onClick={() => onSaveJob(job)}
                          disabled={busy !== null}
                          title="Save for later"
                        >
                          <BookmarkPlus size={14} />
                          Save
                        </button>
                        <button
                          className="button ghost tiny"
                          type="button"
                          onClick={() => onFitReport(job)}
                          disabled={busy !== null}
                          title="Requirement-by-requirement fit check of your resume against this posting"
                        >
                          <FileCheck2 size={14} />
                          Fit
                        </button>
                        <button
                          className="button ghost tiny"
                          type="button"
                          onClick={() => onTailorPrompt(job)}
                          disabled={busy !== null}
                          title="Tailor your resume for this job — you pick who it should appeal to"
                        >
                          <Wrench size={14} />
                          Tailor
                        </button>
                      </div>
                      <button
                        className="button agent-prepare-button"
                        type="button"
                        onClick={() => onStartApplication(job)}
                        disabled={busy !== null}
                      >
                        <Sparkles size={15} />
                        Prepare application
                        <ChevronRight size={15} />
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>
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
            <div className="agent-result-next">
              <div>
                <strong>Ready to improve this version?</strong>
                <span>Review and approve a role-specific resume in the Resume workspace.</span>
              </div>
              <button
                className="button secondary"
                type="button"
                onClick={() => onNavigate?.("resumes")}
              >
                Open resume workspace <ChevronRight size={15} />
              </button>
            </div>
          </div>
        )}

        {message.letter && (
          <div className="agent-letter">
            <div className="agent-letter-head">
              <div className="agent-letter-title">
                <Mail size={15} />
                <div>
                  <strong>Cover Letter</strong>
                  {(message.letterJob || message.letterMeta?.jobTitle) && (
                    <span className="agent-letter-sub">
                      {message.letterJob?.title || message.letterMeta.jobTitle} ·{" "}
                      {message.letterJob?.company || message.letterMeta.companyName}
                    </span>
                  )}
                </div>
              </div>
              <div className="agent-letter-tools">
                {message.letterMeta?.jobLink && (
                  <a
                    className="agent-job-link"
                    href={message.letterMeta.jobLink}
                    target="_blank"
                    rel="noopener noreferrer"
                    title="Open the job-board posting this letter targets"
                  >
                    View posting <ArrowUpRight size={13} />
                  </a>
                )}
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
            {(message.letterMeta?.tips || []).length > 0 && (
              <div className="agent-letter-tips">
                <h5>
                  <Sparkles size={14} /> How to optimize this letter
                </h5>
                <ul className="agent-suggestion-list">
                  {message.letterMeta.tips.map((tip) => (
                    <li key={tip}>{tip}</li>
                  ))}
                </ul>
              </div>
            )}
            <div className="agent-letter-foot">
              {message.letter.trim().split(/\s+/).length} words · Ready to send
            </div>
            <div className="agent-result-next">
              <div>
                <strong>Your application workspace is ready.</strong>
                <span>Track the role, confirm when you apply, and schedule the follow-up.</span>
              </div>
              <button
                className="button"
                type="button"
                onClick={() => onNavigate?.("tracker")}
              >
                Continue to applications <ChevronRight size={15} />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
