import { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  Bot,
  BookmarkPlus,
  BriefcaseBusiness,
  Building2,
  CheckCircle2,
  Clipboard,
  Copy,
  Database,
  Download,
  FileText,
  KeyRound,
  Loader2,
  MapPin,
  Mail,
  Paperclip,
  Play,
  RefreshCcw,
  Search,
  Send,
  Server,
  ShieldCheck,
  Sparkles,
  Upload,
  User,
  Workflow,
  X,
} from "lucide-react";
import {
  SiFastapi,
  SiGooglegemini,
  SiJsonwebtokens,
  SiLangchain,
  SiPython,
  SiReact,
  SiVite,
} from "react-icons/si";
import { api } from "./api/client";
import { registerSelectedJob, registerSession } from "./api/sessionRegistry";
import {
  endpointCatalog,
  scenarioGroups,
  workflowSteps,
} from "./data/scenarios";
import { coverLetterTypes } from "./data/coverLetterTypes";
import architectureDiagram from "../diagram_architecture.png";
import passFailDiagram from "../diagram_passfail.png";
import langfuseLogo from "./assets/langfuse-icon.svg";
import jobAgentLogo from "./assets/job-agent-logo.svg";
import { useToast } from "./ui/ToastProvider";
import MemoryChoiceDialog from "./ui/MemoryChoiceDialog";

const uuid = () =>
  globalThis.crypto?.randomUUID?.() ??
  `id-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

const sessionId = `session-${Math.random().toString(36).slice(2, 8)}`;
// Let other views (Cover Letter Studio) pull this session's resume/job facts.
registerSession("dashboard", sessionId);

const starterMessages = [
  {
    id: "assistant-welcome",
    sender: "assistant",
    route: "SYSTEM",
    action: "lab_intro",
    text:
      "Use the test controls to run a structured job search, or send a free-form request here to inspect the agent route and response.",
  },
];

const statusLabel = {
  success: "Success",
  needs_input: "Needs input",
  needs_context: "Needs context",
  fallback: "Fallback",
  no_results: "No results",
  error: "Error",
};

function Auth0Logo({ size = 16, ...props }) {
  return (
    <svg
      width={size}
      height={Math.round(size * (64 / 53))}
      viewBox="0 0 53 64"
      fill="currentColor"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      {...props}
    >
      <path d="M3.37163 27.7823C13.8466 26.0536 22.0585 17.3818 23.7786 6.88966L24.3558 1.84681C24.4986 1.04545 23.9557 -0.0707301 22.9442 0.00940596C15.0295 0.627599 7.56046 3.24347 3.40592 4.9435C1.34294 5.79065 0 7.79405 0 10.0264V26.4772C0 27.4503 0.874338 28.1944 1.8344 28.0399L3.37163 27.788V27.7823Z" />
      <path d="M28.8312 6.89002C30.557 17.3821 38.7689 26.054 49.2381 27.7826L50.7753 28.0345C51.7354 28.1948 52.6097 27.4507 52.6097 26.4718V10.0211C52.6097 7.78869 51.2668 5.78529 49.2038 4.93814C45.0436 3.23238 37.5802 0.622239 29.6655 0.00404612C28.6483 -0.0760899 28.1282 1.05154 28.2483 1.84145L28.8254 6.8843L28.8312 6.89002Z" />
      <path d="M49.2301 32.3907C34.915 35.2184 28.2689 44.7488 28.2689 62.7909C28.2689 63.6953 29.166 64.3249 29.9204 63.8212C36.5036 59.3737 50.9902 47.7654 52.4818 33.2436C52.5389 31.4176 50.2588 32.2762 49.2301 32.3907Z" />
      <path d="M3.37691 32.3907C17.6921 35.2184 24.3382 44.7488 24.3382 62.7909C24.3382 63.6953 23.441 64.3249 22.6867 63.8212C16.1034 59.3737 1.6168 47.7654 0.125285 33.2436C0.0681382 31.4176 2.34828 32.2762 3.37691 32.3907Z" />
    </svg>
  );
}

function IconForScenario({ icon }) {
  if (icon === "file") return <FileText size={16} />;
  if (icon === "mail") return <Mail size={16} />;
  if (icon === "shield") return <ShieldCheck size={16} />;
  return <BriefcaseBusiness size={16} />;
}

const technologyStack = [
  { label: "LangChain", Icon: SiLangchain, color: "#1c3c3c" },
  { label: "FastAPI", Icon: SiFastapi, color: "#009688" },
  { label: "Python", Icon: SiPython, color: "#3776ab" },
  { label: "React", Icon: SiReact, color: "#087ea4" },
  { label: "Vite", Icon: SiVite, color: "#646cff" },
  { label: "Gemini", Icon: SiGooglegemini, color: "#4e75f6" },
  { label: "Auth0", Icon: Auth0Logo, color: "#eb5424" },
  { label: "JWT", Icon: SiJsonwebtokens, color: "#8b5cf6" },
];

function TechBadge({ label, Icon, color, monogram, logo }) {
  return (
    <span className="tech-badge" style={{ "--tech-color": color }} title={label}>
      {logo ? (
        <img className="tech-logo-image" src={logo} alt="" aria-hidden="true" />
      ) : Icon ? (
        <Icon aria-hidden="true" />
      ) : (
        <span className="tech-monogram">{monogram}</span>
      )}
      {label}
    </span>
  );
}

function DashboardConversationMessage({
  message,
  auth,
  busy,
  letterType,
  onLetterTypeChange,
  onLogin,
  onSelectJob,
  onSaveJob,
  onPrepareCoverLetter,
  onGenerateCoverLetter,
  jobForm,
  onJobFormChange,
  onSearchJobs,
  onUploadResume,
  onQuickReply,
}) {
  const isUser = message.sender === "user";
  const toolsAvailable = !auth.enabled || auth.isAuthenticated;
  const isWelcomeMessage = message.id === "assistant-welcome";
  const displayText = isWelcomeMessage ? starterMessages[0].text : message.text;

  return (
    <article className={`message-row ${isUser ? "from-user" : "from-agent"}`}>
      <span className="avatar" aria-hidden="true">
        {isUser ? <User size={16} /> : <Bot size={16} />}
      </span>
      <div className="message-bubble">
        <div className="message-meta">
          <strong>{isUser ? "You" : "Agent"}</strong>
          <span>{message.route || "AGENT"}</span>
        </div>
        {displayText && <p>{displayText}</p>}

        {message.action === "login" && auth.enabled && !auth.isAuthenticated && (
          <button className="button chat-login-button" type="button" onClick={onLogin}>
            <Auth0Logo size={15} />
            Log in with Auth0
          </button>
        )}

        {message.action === "job_search_setup" && toolsAvailable && (
          <div className="chat-job-search-form">
            <div className="chat-job-search-fields">
              <label>
                Role
                <input
                  value={jobForm.role}
                  placeholder="Any role — e.g. Nurse, Accountant, Python Developer"
                  onChange={(event) => onJobFormChange("role", event.target.value)}
                />
              </label>
              <label>
                Location
                <input
                  value={jobForm.location}
                  placeholder="Bengaluru or Remote"
                  onChange={(event) => onJobFormChange("location", event.target.value)}
                />
              </label>
              <label>
                Experience
                <input
                  value={jobForm.experience}
                  placeholder="3 years"
                  onChange={(event) => onJobFormChange("experience", event.target.value)}
                />
              </label>
            </div>
            <div className="chat-job-search-actions">
              <button className="button" type="button" onClick={onSearchJobs}>
                <Search size={15} /> Search jobs in chat
              </button>
              <button className="button secondary" type="button" onClick={onUploadResume}>
                <Paperclip size={15} /> Upload resume
              </button>
            </div>
            <small>After selecting a result, I’ll ask whether you want an application, prospecting, or networking letter.</small>
          </div>
        )}

        {message.action === "job_search_setup" && !toolsAvailable && (
          <button className="button chat-login-button" type="button" onClick={onLogin}>
            <Auth0Logo size={15} /> Log in to search jobs
          </button>
        )}

        {toolsAvailable && Array.isArray(message.jobs) && message.jobs.length > 0 && (
          <div className="agent-jobs-grid dashboard-chat-jobs">
            {message.jobs.map((job) => (
              <article className="agent-job-card" key={job.id}>
                <div className="agent-job-head">
                  <h4>{job.title}</h4>
                  {job.match != null && <span className="agent-job-match">{job.match}%</span>}
                </div>
                <div className="agent-job-meta">
                  <span><Building2 size={13} /> {job.company}</span>
                  <span><MapPin size={13} /> {job.location}</span>
                </div>
                {job.summary && <p className="agent-job-summary">{job.summary}</p>}
                <div className="agent-job-actions">
                  {job.link && (
                    <a className="agent-job-link" href={job.link} target="_blank" rel="noopener noreferrer">
                      View posting <ArrowUpRight size={13} />
                    </a>
                  )}
                  <button className="button secondary tiny" type="button" onClick={() => onSelectJob(job)}>
                    <CheckCircle2 size={14} /> Select
                  </button>
                  <button className="button secondary tiny" type="button" onClick={() => onSaveJob(job)}>
                    <BookmarkPlus size={14} /> Save
                  </button>
                  <button className="button tiny" type="button" onClick={() => onPrepareCoverLetter(job)}>
                    <Mail size={14} /> Cover letter
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}

        {toolsAvailable && Array.isArray(message.questions) && message.questions.length > 0 && (
          <div className="chat-clarify">
            {message.questions.map((question) => (
              <div className="chat-clarify-question" key={question.question}>
                <p>{question.question}</p>
                {Array.isArray(question.options) && question.options.length > 0 && (
                  <div className="chat-clarify-options">
                    {question.options.map((option) => (
                      <button
                        key={option}
                        className="button secondary tiny"
                        type="button"
                        onClick={() => onQuickReply(option)}
                      >
                        {option}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {toolsAvailable && message.action === "cover_letter_type" && message.job && (
          <div className="chat-cover-choice">
            <div className="cover-type-options" role="radiogroup" aria-label="Cover letter type">
              {coverLetterTypes.map((type) => (
                <button
                  key={type.id}
                  type="button"
                  role="radio"
                  aria-checked={letterType === type.id}
                  className={`cover-type-option${letterType === type.id ? " active" : ""}`}
                  disabled={busy === "cover"}
                  onClick={() => {
                    onLetterTypeChange(type.id);
                    onGenerateCoverLetter(message.job, type.id);
                  }}
                >
                  <strong>{type.label}</strong>
                  <span>{type.description}</span>
                </button>
              ))}
            </div>
            <small>Choose one type to generate the letter immediately.</small>
          </div>
        )}

        {message.letter && (
          <div className="dashboard-chat-letter">
            <div className="dashboard-chat-letter-heading">
              <span><Mail size={15} /> Cover letter</span>
              {(message.letterJob || message.letterMeta?.jobTitle) && (
                <small>
                  {message.letterJob?.title || message.letterMeta.jobTitle} ·{" "}
                  {message.letterJob?.company || message.letterMeta.companyName}
                </small>
              )}
              {message.letterMeta?.jobLink && (
                <a
                  href={message.letterMeta.jobLink}
                  target="_blank"
                  rel="noopener noreferrer"
                  title="Open the job-board posting this letter targets"
                >
                  View posting
                </a>
              )}
            </div>
            <div className="dashboard-chat-letter-body">
              {message.letter
                .split(/\n{2,}/)
                .filter((paragraph) => paragraph.trim())
                .map((paragraph, index) => <p key={index}>{paragraph.trim()}</p>)}
            </div>
            {(message.letterMeta?.tips || []).length > 0 && (
              <div className="dashboard-chat-letter-tips">
                <strong>How to optimize this letter</strong>
                <ul>
                  {message.letterMeta.tips.map((tip) => (
                    <li key={tip}>{tip}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
    </article>
  );
}

function CoverLetterChat({ visible, pending, onSend }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [thread, setThread] = useState([]);
  const threadRef = useRef(null);

  useEffect(() => {
    if (threadRef.current) {
      threadRef.current.scrollTop = threadRef.current.scrollHeight;
    }
  }, [thread, pending, open]);

  if (!visible) return null;

  const send = async () => {
    const instruction = draft.trim();
    if (!instruction || pending) return;
    setDraft("");
    setThread((current) => [...current, { id: uuid(), sender: "user", text: instruction }]);
    const note = await onSend(instruction);
    setThread((current) => [...current, { id: uuid(), sender: "assistant", text: note }]);
  };

  return (
    <div className="cover-chat">
      {open && (
        <div className="cover-chat-panel" role="dialog" aria-label="Cover letter chat">
          <div className="cover-chat-header">
            <span>
              <Sparkles size={14} /> Letter chat
            </span>
            <button
              className="icon-button ghost"
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Close letter chat"
            >
              <X size={14} />
            </button>
          </div>
          <div className="cover-chat-thread scrollable" ref={threadRef}>
            {thread.length === 0 && (
              <p className="cover-chat-hint">
                Ask for changes and I’ll rewrite the letter live — try “make it
                shorter”, “sound more confident”, or “mention my AWS experience”.
              </p>
            )}
            {thread.map((entry) => (
              <div key={entry.id} className={`cover-chat-message ${entry.sender}`}>
                {entry.text}
              </div>
            ))}
            {pending && (
              <div className="cover-chat-message assistant pending">
                <Loader2 className="spin" size={13} /> Updating the letter…
              </div>
            )}
          </div>
          <div className="cover-chat-input">
            <input
              value={draft}
              placeholder="e.g. Make it shorter and more direct"
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") send();
              }}
            />
            <button
              className="button tiny"
              type="button"
              onClick={send}
              disabled={pending || !draft.trim()}
              aria-label="Send letter instruction"
            >
              <Send size={13} />
            </button>
          </div>
        </div>
      )}
      <button
        className="cover-chat-fab"
        type="button"
        onClick={() => setOpen((current) => !current)}
        aria-expanded={open}
        aria-label="Refine the cover letter in chat"
      >
        <Sparkles size={16} />
        <span>Refine letter</span>
      </button>
    </div>
  );
}

function mergeMemory(current, patch = {}) {
  return {
    ...current,
    ...patch,
    jobsViewed: patch.jobsViewed || current.jobsViewed || [],
    selectedJob: Object.prototype.hasOwnProperty.call(patch, "selectedJob")
      ? patch.selectedJob
      : current.selectedJob,
  };
}

function compactTrace(trace) {
  if (!trace) return null;

  return {
    id: trace.id,
    endpoint: trace.endpoint,
    route: trace.route,
    status: trace.status,
    latencyMs: trace.latencyMs,
    startedAt: trace.startedAt,
  };
}

export default function App({ auth }) {
  const { notify } = useToast();
  const [messages, setMessages] = useState(starterMessages);
  const [chatText, setChatText] = useState("");
  // `busy` tracks non-chat tools (search, analysis, upload, cover generation).
  // Chat has separate pending state so its composer never becomes globally locked.
  const [busy, setBusy] = useState(null);
  const isWorking = busy !== null;
  // Chat requests are tracked separately so the dashboard composer remains
  // available while another tool is working (or while a prior reply streams).
  const [chatPendingCount, setChatPendingCount] = useState(0);
  const isChatWorking = chatPendingCount > 0;
  const [token, setToken] = useState("");
  const [memory, setMemory] = useState({
    role: "",
    city: "",
    experience: "",
    jobsViewed: [],
    selectedJob: null,
    resumeText: "",
    extractedSkills: [],
  });
  const [jobForm, setJobForm] = useState({
    role: "",
    location: "",
    experience: "",
  });
  const [jobFormPrefilled, setJobFormPrefilled] = useState(false);
  const [jobs, setJobs] = useState([]);
  const [selectedJobId, setSelectedJobId] = useState("");
  const [resumeText, setResumeText] = useState("");
  const [analysis, setAnalysis] = useState(null);
  const [coverLetter, setCoverLetter] = useState("");
  const [coverLetterType, setCoverLetterType] = useState("application");
  // Floating letter chat: pending state for one refine round-trip.
  const [coverChatPending, setCoverChatPending] = useState(false);
  const [activity, setActivity] = useState([]);
  const [lightbox, setLightbox] = useState(null);
  const [pendingPdf, setPendingPdf] = useState(null);
  const fileInputRef = useRef(null);
  const messagesEndRef = useRef(null);
  const coverPanelRef = useRef(null);

  // Keep the newest message / typing indicator in view.
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, chatPendingCount]);

  useEffect(() => {
    if (!lightbox) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") setLightbox(null);
    };
    window.addEventListener("keydown", onKeyDown);
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = "";
    };
  }, [lightbox]);

  // Bug 11 fix: only resolve to an explicitly selected job. Do not silently
  // fall back to jobs[0], which could target a different role than the user
  // thinks is selected after a new search replaces the list.
  const selectedJob = useMemo(() => {
    if (selectedJobId) {
      const match = jobs.find((job) => job.id === selectedJobId);
      if (match) return match;
    }
    if (memory.selectedJob && jobs.some((job) => job.id === memory.selectedJob.id)) {
      return memory.selectedJob;
    }
    return null;
  }, [jobs, memory.selectedJob, selectedJobId]);

  const authStatus = !auth.enabled
    ? "Auth0 not configured"
    : auth.isAuthenticated
      ? `Signed in${auth.user?.name ? ` as ${auth.user.name}` : ""}`
      : "Signed out";

  const tokenMatchesAuth0Config = (accessToken) => {
    try {
      const encodedPayload = accessToken.split(".")[1];
      const base64Payload = encodedPayload.replace(/-/g, "+").replace(/_/g, "/");
      const normalizedPayload = base64Payload.padEnd(Math.ceil(base64Payload.length / 4) * 4, "=");
      const payload = JSON.parse(atob(normalizedPayload));
      const audiences = Array.isArray(payload.aud) ? payload.aud : [payload.aud];
      const domain = String(auth.domain || "").replace(/^https?:\/\//, "").replace(/\/$/, "");
      return audiences.includes(auth.audience) && payload.iss === `https://${domain}/`;
    } catch {
      return false;
    }
  };

  const needsInteractiveGrant = (error) =>
    error?.error === "consent_required" || error?.error === "login_required";

  const fetchSilentAccessToken = (cacheMode = "off") => auth.getAccessTokenSilently({
    cacheMode,
    authorizationParams: { audience: auth.audience },
  });

  // Only call from a user-initiated action: the consent popup (and the
  // redirect fallback when the popup is blocked) require a user gesture.
  const fetchFreshAccessToken = async () => {
    try {
      return await fetchSilentAccessToken();
    } catch (error) {
      if (!needsInteractiveGrant(error)) throw error;
      try {
        return await auth.getAccessTokenWithPopup({
          authorizationParams: { audience: auth.audience },
        });
      } catch (popupError) {
        if (String(popupError?.message || "").toLowerCase().includes("popup")) {
          sessionStorage.setItem("pja:login-pending", "1");
          await auth.loginWithRedirect({
            authorizationParams: { audience: auth.audience },
          });
          throw new Error("The browser blocked the Auth0 popup. Redirecting to Auth0 to grant access instead.");
        }
        throw popupError;
      }
    }
  };

  const startLogin = () => {
    // Flag the attempt so the post-redirect page load can show a success toast
    // exactly once (and not on every refresh of an existing session).
    sessionStorage.setItem("pja:login-pending", "1");
    auth.loginWithRedirect();
  };

  useEffect(() => {
    if (!auth.enabled || !auth.isAuthenticated) return;
    if (sessionStorage.getItem("pja:login-pending") !== "1") return;
    sessionStorage.removeItem("pja:login-pending");
    notify({
      title: "Signed in",
      description: `Welcome${auth.user?.name ? ` ${auth.user.name}` : ""}! Auth0 session is active.`,
      intent: "success",
    });
  }, [auth.enabled, auth.isAuthenticated, auth.user, notify]);

  useEffect(() => {
    let active = true;
    if (!auth.enabled || !auth.isAuthenticated) {
      setToken("");
      return () => { active = false; };
    }
    fetchSilentAccessToken("on")
      .then((accessToken) => { if (active) setToken(accessToken); })
      .catch((error) => {
        // Consent/login prompts need a user gesture (popup or redirect), so
        // defer them to the next user-initiated API call instead of failing here.
        if (needsInteractiveGrant(error)) return;
        notify({
          title: "Auth0 token failed",
          description: error.message,
          intent: "danger",
        });
      });
    return () => { active = false; };
  }, [auth.enabled, auth.isAuthenticated, auth.getAccessTokenSilently, auth.audience, notify]);

  const requireAccessToken = async () => {
    if (!auth.enabled) return "";
    if (!auth.isAuthenticated) {
      throw new Error("Sign in with Auth0 before calling protected APIs.");
    }
    if (token && tokenMatchesAuth0Config(token)) return token;

    const accessToken = await fetchFreshAccessToken();
    if (!tokenMatchesAuth0Config(accessToken)) {
      throw new Error("Auth0 returned a token with the wrong issuer or audience. Check the Auth0 API Identifier and tenant domain.");
    }
    setToken(accessToken);
    return accessToken;
  };

  const pushActivity = (trace, label) => {
    const nextTrace = compactTrace(trace);
    if (!nextTrace) return;

    setActivity((current) => [
      {
        ...nextTrace,
        label,
      },
      ...current,
    ].slice(0, 8));
  };

  const appendMessage = (sender, text, route, status, action, details = {}) => {
    setMessages((current) => [
      ...current,
      {
        id: uuid(),
        sender,
        text,
        route,
        status,
        action,
        ...details,
      },
    ]);
  };

  // When Auth0 is enabled but the user is signed out, reply inside the chat
  // with a clickable Log in prompt instead of only a transient error toast.
  const promptLoginInChat = () => {
    appendMessage(
      "assistant",
      "You need to sign in before I can do that. Please log in to continue — you can use the button below or the Log in button at the top right.",
      "AUTH",
      "needs_input",
      "login",
    );
  };

  // Returns true if the request may proceed; otherwise posts the in-chat login
  // prompt and returns false.
  const ensureAuthed = () => {
    if (!auth.enabled) return true;
    if (!auth.isAuthenticated) {
      promptLoginInChat();
      return false;
    }
    return true;
  };

  const applyAgentResponse = (response, sourceLabel) => {
    if (response.memoryPatch) {
      setMemory((current) => mergeMemory(current, response.memoryPatch));
      setJobForm((current) => ({
        role: current.role || response.memoryPatch.role || "",
        location: current.location || response.memoryPatch.city || "",
        experience: current.experience || response.memoryPatch.experience || "",
      }));
      if (
        response.route === "RESUME_ANALYSIS" &&
        (response.memoryPatch.role || response.memoryPatch.city || response.memoryPatch.experience)
      ) {
        setJobFormPrefilled(true);
      }
    }

    if (response.jobs) {
      setJobs(response.jobs);
      setSelectedJobId(response.jobs[0]?.id || "");
    }

    if (response.analysis) {
      setAnalysis(response.analysis);
    }

    if (response.letter) {
      setCoverLetter(response.letter);
    }

    if (response.assistantMessage) {
      appendMessage(
        "assistant",
        response.assistantMessage,
        response.route,
        response.status,
        undefined,
        {
          jobs: response.jobs,
          analysis: response.analysis,
          letter: response.letter,
          letterJob: response.letterJob,
          letterMeta: response.letterMeta,
          letterType: response.letterType,
          questions: response.questions,
        },
      );
    }

    pushActivity(response.trace, sourceLabel);

    notify({
      title: `${response.trace?.endpoint || "API endpoint"} - ${statusLabel[response.status] || "Done"}`,
      description: `${response.route || "SYSTEM"} handled in ${response.trace?.latencyMs || 0} ms`,
      intent:
        response.status === "success"
          ? "success"
          : response.status === "error" || response.status === "fallback"
            ? "danger"
            : "warning",
    });
  };

  const handleHealthCheck = async () => {
    setBusy("health");
    notify({
      title: "GET /health",
      description: "Checking backend availability.",
      intent: "action",
    });

    try {
      const response = await api.checkHealth(token);
      pushActivity(response.trace, "Health check");
      notify({
        title: "GET /health - OK",
        description: `${response.service || "backend"} is ready.`,
        intent: "success",
      });
    } catch (error) {
      notify({
        title: "GET /health - failed",
        description: error.message,
        intent: "danger",
      });
    } finally {
      setBusy(null);
    }
  };

  const handleSendChat = async (overrideMessage) => {
    const message = typeof overrideMessage === "string" ? overrideMessage : chatText;
    if (!message.trim()) {
      notify({
        title: "POST /chat - validation",
        description: "Add a message before sending.",
        intent: "warning",
      });
      return;
    }

    appendMessage("user", message, "USER", "sent");
    setChatText("");

    if (!ensureAuthed()) return;

    setChatPendingCount((current) => current + 1);
    notify({
      title: "POST /chat",
      description: "Routing message through the agent pipeline.",
      intent: "action",
    });

    // Stream tokens into a placeholder assistant message; the done event
    // carries the full response (jobs, memory, analysis) as usual.
    const streamingId = uuid();
    let streamedText = "";
    const appendStreamedToken = (chunk) => {
      if (!chunk) return;
      streamedText += chunk;
      setMessages((current) => {
        if (!current.some((entry) => entry.id === streamingId)) {
          return [
            ...current,
            { id: streamingId, sender: "assistant", text: streamedText, route: "AGENT", status: "streaming" },
          ];
        }
        return current.map((entry) =>
          entry.id === streamingId ? { ...entry, text: streamedText } : entry,
        );
      });
    };

    try {
      const accessToken = await requireAccessToken();
      let response;
      try {
        response = await api.streamChat({ sessionId, message }, accessToken, {
          onToken: appendStreamedToken,
        });
      } catch (streamError) {
        if (streamedText) throw streamError;
        // Streaming unavailable (proxy, older backend): use the JSON endpoint.
        response = await api.sendChat({ sessionId, message, memory }, accessToken);
      }

      if (streamedText) {
        setMessages((current) =>
          current.map((entry) =>
            entry.id === streamingId
              ? {
                  ...entry,
                  text: response.assistantMessage || streamedText,
                  route: response.route,
                  status: response.status,
                  jobs: response.jobs,
                  analysis: response.analysis,
                  letter: response.letter,
                  letterJob: response.letterJob,
                  letterMeta: response.letterMeta,
                  letterType: response.letterType,
                  questions: response.questions,
                }
              : entry,
          ),
        );
        applyAgentResponse({ ...response, assistantMessage: undefined }, "Chat");
      } else {
        applyAgentResponse(response, "Chat");
      }
    } catch (error) {
      notify({
        title: "POST /chat - failed",
        description: error.message,
        intent: "danger",
      });
    } finally {
      setChatPendingCount((current) => Math.max(0, current - 1));
    }
  };

  const handleSearchJobs = async ({ announceInChat = false } = {}) => {
    if (!ensureAuthed()) return;
    if (!jobForm.role.trim()) {
      notify({
        title: "Add a target role",
        description: "Enter the role you want before searching.",
        intent: "warning",
      });
      return;
    }
    if (announceInChat) {
      appendMessage(
        "user",
        `Find ${jobForm.role} jobs${jobForm.location ? ` in ${jobForm.location}` : ""}${jobForm.experience ? ` for ${jobForm.experience} experience` : ""}.`,
        "USER",
        "sent",
      );
    }
    setBusy("search");
    notify({
      title: "POST /jobs/search",
      description: `${jobForm.role || "Role"} in ${jobForm.location || "location"}`,
      intent: "action",
    });

    try {
      const accessToken = await requireAccessToken();
      const response = await api.searchJobs({ ...jobForm, sessionId }, accessToken);
      applyAgentResponse(response, "Job search");
    } catch (error) {
      notify({
        title: "POST /jobs/search - failed",
        description: error.message,
        intent: "danger",
      });
    } finally {
      setBusy(null);
    }
  };

  const handleAnalyzeResume = async (override = {}) => {
    const text = override.resumeText ?? resumeText;
    const contextJobs = override.jobs ?? jobs;
    const targetRole = override.targetRole ?? (memory.role || jobForm.role);

    if (!ensureAuthed()) return;
    setBusy("analyze");
    notify({
      title: "POST /resume/analyze",
      description: "Extracting skills and comparing against viewed jobs.",
      intent: "action",
    });

    try {
      const accessToken = await requireAccessToken();
      const response = await api.analyzeResume(
        {
          resumeText: text,
          jobs: contextJobs,
          sessionId,
          targetRole,
        },
        accessToken,
      );
      setResumeText(text);
      applyAgentResponse({ ...response, route: "RESUME_ANALYSIS" }, "Resume analysis");
    } catch (error) {
      notify({
        title: "POST /resume/analyze - failed",
        description: error.message,
        intent: "danger",
      });
    } finally {
      setBusy(null);
    }
  };

  const uploadResumeFile = async (file, clearMemory = false) => {
    appendMessage("user", `Attached resume: ${file.name}`, "USER", "sent");
    if (!ensureAuthed()) return;

    setBusy("upload");
    notify({
      title: "POST /resume/upload",
      description: `Extracting text from ${file.name}.`,
      intent: "action",
    });

    try {
      const accessToken = await requireAccessToken();
      const response = await api.uploadResume(
        { sessionId, file, clearMemory },
        accessToken,
      );
      if (response.resumeText) {
        setResumeText(response.resumeText);
      }
      if (clearMemory && response.status === "success") {
        setMemory({
          role: "",
          city: "",
          experience: "",
          jobsViewed: [],
          selectedJob: null,
          resumeText: "",
          extractedSkills: [],
        });
        setJobs([]);
        setSelectedJobId("");
        setAnalysis(null);
        setCoverLetter("");
        setJobForm({ role: "", location: "", experience: "" });
        setJobFormPrefilled(false);
      }
      applyAgentResponse(response, "Resume upload");
      if (response.status === "success") {
        await handleAnalyzeResume({
          resumeText: response.resumeText,
          jobs: clearMemory ? [] : jobs,
          targetRole: clearMemory ? "" : undefined,
        });
      }
    } catch (error) {
      notify({
        title: "POST /resume/upload - failed",
        description: error.message,
        intent: "danger",
      });
    } finally {
      setBusy(null);
    }
  };

  const handleResumeFile = (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;

    if (file.name.toLowerCase().endsWith(".pdf")) {
      setPendingPdf(file);
      return;
    }

    uploadResumeFile(file);
  };

  const resolvePdfMemoryChoice = (clearMemory) => {
    const file = pendingPdf;
    setPendingPdf(null);
    if (file) uploadResumeFile(file, clearMemory);
  };

  const openResumePicker = () => fileInputRef.current?.click();

  const handleGenerateCoverLetter = async (override = {}) => {
    const job = override.job === null ? null : override.job || selectedJob;
    const resume = override.resumeText === null ? "" : override.resumeText || resumeText || memory.resumeText;
    const letterType = override.letterType || coverLetterType;

    if (!ensureAuthed()) return;
    setBusy("cover");
    notify({
      title: "POST /cover-letter/generate",
      description: job ? `${job.company} - ${job.title}` : "Awaiting selected job",
      intent: "action",
    });

    try {
      const accessToken = await requireAccessToken();
      const response = await api.generateCoverLetter(
        {
          job,
          resumeText: resume,
          sessionId,
          letterType,
        },
        accessToken,
      );
      applyAgentResponse(
        { ...response, route: "COVER_LETTER", letterJob: job, letterType },
        "Cover letter",
      );
    } catch (error) {
      notify({
        title: "POST /cover-letter/generate - failed",
        description: error.message,
        intent: "danger",
      });
    } finally {
      setBusy(null);
    }
  };

  const handleRunScenario = async (flow) => {
    if (flow.authFailure) {
      setBusy("scenario");
      notify({
        title: "GET /auth/session",
        description: "Checking an expired bearer token.",
        intent: "action",
      });
      try {
        await api.checkAuth("expired-token");
      } catch (error) {
        pushActivity(
          {
            id: `ui-${Math.random().toString(36).slice(2, 8)}`,
            endpoint: "/auth/session",
            route: "AUTH",
            status: "error",
            latencyMs: 0,
            startedAt: new Date().toISOString(),
          },
          flow.label,
        );
        notify({
          title: "GET /auth/session - 401",
          description: error.message,
          intent: "danger",
        });
      } finally {
        setBusy(null);
      }
      return;
    }

    if (flow.validationFailure) {
      notify({
        title: "POST /chat - 422",
        description: "The message field is required.",
        intent: "danger",
      });
      pushActivity(
        {
          id: `lf-${Math.random().toString(36).slice(2, 8)}`,
          endpoint: "/chat",
          route: "VALIDATION",
          status: "error",
          latencyMs: 32,
          startedAt: new Date().toISOString(),
        },
        flow.label,
      );
      return;
    }

    if (flow.route === "RESUME_ANALYSIS") {
      const contextJobs = flow.isolated ? [] : jobs;
      await handleAnalyzeResume({
        resumeText: flow.message,
        jobs: contextJobs,
      });
      return;
    }

    if (flow.route === "COVER_LETTER") {
      if (flow.id === "cover-pass") {
        const job = selectedJob;
        if (!job || !resumeText.trim()) {
          notify({
            title: "Scenario needs context",
            description: "Run a job search and paste a resume before this pass case.",
            intent: "warning",
          });
          return;
        }
        await handleGenerateCoverLetter({
          job,
          resumeText,
        });
        return;
      }

      if (flow.skipResume) {
        await handleGenerateCoverLetter({
          job: jobs[1] || selectedJob,
          resumeText: null,
        });
        return;
      }

      if (flow.id === "cover-no-job") {
        await handleGenerateCoverLetter({
          job: null,
          resumeText,
        });
        return;
      }
    }

    await handleSendChat(flow.message);
  };

  const handleSelectJob = (job, askForLetterType = false) => {
    registerSelectedJob("dashboard", job);
    setSelectedJobId(job.id);
    setMemory((current) => ({ ...current, selectedJob: job }));
    setCoverLetter("");
    notify({
      title: "Job selected",
      description: `Choose a letter type in Cover Letter Studio for ${job.company}.`,
      intent: "success",
    });
    if (askForLetterType) {
      appendMessage(
        "assistant",
        `What type of cover letter would you like for ${job.title} at ${job.company}?`,
        "COVER_LETTER",
        "needs_input",
        "cover_letter_type",
        { job },
      );
    }
  };

  const handlePrepareCoverLetter = (job, stayInChat = false) => {
    handleSelectJob(job, true);
    if (!stayInChat) {
      window.requestAnimationFrame(() => {
        coverPanelRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    }
  };

  const handleSaveJob = async (job) => {
    if (!ensureAuthed()) return;
    try {
      const accessToken = await requireAccessToken();
      const response = await api.createApplication({ job, session_id: sessionId }, accessToken);
      notify({
        title: response.created ? "Saved to tracker" : "Already in your tracker",
        description: `${job.title} at ${job.company}`,
        intent: "success",
      });
    } catch (error) {
      notify({
        title: "Could not save the job",
        description: error.message,
        intent: "danger",
      });
    }
  };

  const downloadAnalysisReport = () => {
    if (!analysis) return;

    const lines = [
      "# Resume Analysis Report",
      "",
      `- Generated: ${new Date().toLocaleString()}`,
      memory.role ? `- Target role: ${memory.role}` : null,
      memory.city ? `- Location: ${memory.city}` : null,
      `- Jobs compared: ${analysis.comparedJobs}`,
      memory.selectedJob ? `- Selected job: ${memory.selectedJob.title} at ${memory.selectedJob.company}` : null,
      "",
      "## Skills found",
      ...(analysis.skills.length ? analysis.skills.map((skill) => `- ${skill}`) : ["- None detected"]),
      "",
      "## Skill gaps",
      ...(analysis.gaps.length ? analysis.gaps.map((gap) => `- ${gap}`) : ["- None detected"]),
      "",
      "## Improvement suggestions",
      ...(analysis.suggestions.length ? analysis.suggestions.map((tip) => `- ${tip}`) : ["- None"]),
      "",
    ].filter((line) => line !== null);

    const blob = new Blob([lines.join("\n")], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "resume-analysis-report.md";
    link.click();
    URL.revokeObjectURL(url);
    notify({
      title: "Report downloaded",
      description: "resume-analysis-report.md saved.",
      intent: "success",
    });
  };

  const copyCoverLetter = async () => {
    if (!coverLetter) return;
    await navigator.clipboard.writeText(coverLetter);
    notify({
      title: "Cover letter copied",
      description: "Draft copied to clipboard.",
      intent: "success",
    });
  };

  // Floating letter chat: send one instruction, swap in the updated letter,
  // and return a short note for the mini thread.
  const handleRefineCoverLetter = async (instruction) => {
    if (auth.enabled && !auth.isAuthenticated) {
      promptLoginInChat();
      return "You need to log in first — I've added a login button in the main chat.";
    }
    setCoverChatPending(true);
    try {
      const accessToken = await requireAccessToken();
      const response = await api.refineCoverLetter(
        { sessionId, instruction, coverLetter },
        accessToken,
      );
      pushActivity(response.trace, "Letter refine");
      if (response.status === "success" && response.letter) {
        setCoverLetter(response.letter);
        notify({
          title: "POST /cover-letter/refine - Success",
          description: "Cover letter updated.",
          intent: "success",
        });
        return "Done — the letter in the panel is updated.";
      }
      notify({
        title: "POST /cover-letter/refine",
        description: response.assistantMessage,
        intent: "warning",
      });
      return response.assistantMessage || "I couldn't update the letter this time.";
    } catch (error) {
      notify({
        title: "POST /cover-letter/refine - failed",
        description: error.message,
        intent: "danger",
      });
      return `That didn't work: ${error.message}`;
    } finally {
      setCoverChatPending(false);
    }
  };

  const handleResetSession = async () => {
    registerSelectedJob("dashboard", null);
    setMemory({
      role: "",
      city: "",
      experience: "",
      jobsViewed: [],
      selectedJob: null,
      resumeText: "",
      extractedSkills: [],
    });
    setJobs([]);
    setSelectedJobId("");
    setResumeText("");
    setAnalysis(null);
    setCoverLetter("");
    setJobForm({ role: "", location: "", experience: "" });
    setJobFormPrefilled(false);
    setMessages(starterMessages);
    try {
      await api.resetMemory(sessionId, token);
    } catch {
      // Clearing local state is enough for the UX; ignore backend errors here.
    }
    notify({
      title: "Session reset",
      description: "Short-term memory cleared.",
      intent: "success",
    });
  };

  const downloadCoverLetterPdf = async () => {
    if (!coverLetter) return;

    const { jsPDF } = await import("jspdf");
    const document = new jsPDF({ unit: "pt", format: "a4" });
    const pageWidth = document.internal.pageSize.getWidth();
    const pageHeight = document.internal.pageSize.getHeight();
    const margin = 54;
    const contentWidth = pageWidth - margin * 2;
    const lineHeight = 15;
    const jobLabel = selectedJob
      ? `${selectedJob.title} at ${selectedJob.company}`
      : "Job Application";

    document.setProperties({
      title: `Cover Letter - ${jobLabel}`,
      subject: jobLabel,
      creator: "Job Agent",
    });
    document.setTextColor(23, 54, 93);
    document.setFont("helvetica", "bold");
    document.setFontSize(18);
    document.text("Cover Letter", margin, 62);
    document.setTextColor(71, 84, 103);
    document.setFontSize(10);
    document.text(jobLabel, margin, 81);
    document.text(new Date().toLocaleDateString(), pageWidth - margin, 81, { align: "right" });
    document.setDrawColor(209, 222, 251);
    document.line(margin, 94, pageWidth - margin, 94);

    document.setTextColor(38, 50, 56);
    document.setFont("helvetica", "normal");
    document.setFontSize(10.5);
    const lines = document.splitTextToSize(coverLetter, contentWidth);
    let y = 119;

    lines.forEach((line) => {
      if (y > pageHeight - margin) {
        document.addPage();
        y = margin;
      }
      document.text(line, margin, y);
      y += lineHeight;
    });

    const safeName = jobLabel
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "")
      .slice(0, 60);
    document.save(`cover-letter-${safeName || "application"}.pdf`);
    notify({
      title: "Cover letter downloaded",
      description: "PDF saved and ready to attach.",
      intent: "success",
    });
  };

  return (
    <div className="app-shell system-lab-shell">
      <header className="topbar">
        <div className="brand-block">
          <div>
            <p className="eyebrow brand-eyebrow">
              Developer utility <SiLangchain aria-label="LangChain" />
            </p>
            <h1>System Lab</h1>
            <p className="system-lab-intro">
              Test agent routes, session memory, provider health, and formatted outputs in one
              focused workspace.
            </p>
          </div>
        </div>
        <div className="topbar-actions">
          <span className="status-pill mono">
            <Server size={14} />
            {api.baseUrl}
          </span>
          <span className="status-pill">
            <KeyRound size={14} />
            {authStatus}
          </span>
          <button
            className="button secondary"
            type="button"
            onClick={handleHealthCheck}
            disabled={isWorking}
          >
            {busy === "health" ? <Loader2 className="spin" size={16} /> : <Activity size={16} />}
            Health
          </button>
        </div>
      </header>

      <section className="workspace">
        <aside className="left-rail panel">
          <section className="rail-section">
            <div className="section-heading">
              <BriefcaseBusiness size={17} />
              <h2>Job Search</h2>
            </div>
            {jobFormPrefilled && (
              <div className="resume-prefill-note">
                <CheckCircle2 size={16} />
                Resume details were shared here. Review them, then click Search Jobs.
              </div>
            )}
            <div className="form-grid rail-form">
              <label>
                Role
                <input
                  value={jobForm.role}
                  placeholder="e.g. Python Developer"
                  onChange={(event) =>
                    setJobForm((current) => ({ ...current, role: event.target.value }))
                  }
                />
              </label>
              <label>
                Location
                <input
                  value={jobForm.location}
                  placeholder="e.g. Pune"
                  onChange={(event) =>
                    setJobForm((current) => ({
                      ...current,
                      location: event.target.value,
                    }))
                  }
                />
              </label>
              <label>
                Experience
                <input
                  value={jobForm.experience}
                  placeholder="e.g. 2-4 years"
                  onChange={(event) =>
                    setJobForm((current) => ({
                      ...current,
                      experience: event.target.value,
                    }))
                  }
                />
              </label>
            </div>
            <button
              className="button full"
              type="button"
              onClick={handleSearchJobs}
              disabled={isWorking}
            >
              {busy === "search" ? <Loader2 className="spin" size={16} /> : <Search size={16} />}
              {busy === "search" ? "Searching…" : "Search Jobs"}
            </button>
          </section>

          <section className="rail-section">
            <div className="section-heading">
              <Database size={17} />
              <h2>Session Memory</h2>
              <button
                className="icon-button ghost tiny memory-reset"
                type="button"
                onClick={handleResetSession}
                disabled={isWorking}
                title="Reset session memory"
                aria-label="Reset session memory"
              >
                <RefreshCcw size={15} />
              </button>
            </div>
            <div className="memory-grid">
              <div className="memory-fact">
                <span className="memory-fact-label">Role</span>
                <span className="memory-fact-value">{memory.role || "Not set yet"}</span>
              </div>
              <div className="memory-fact">
                <span className="memory-fact-label">City</span>
                <span className="memory-fact-value">{memory.city || "Not set yet"}</span>
              </div>
              <div className="memory-fact">
                <span className="memory-fact-label">Experience</span>
                <span className="memory-fact-value">{memory.experience || "Not set yet"}</span>
              </div>
            </div>
            <div className="memory-facts">
              <span>{memory.jobsViewed?.length || jobs.length} jobs viewed</span>
              <span>{memory.extractedSkills?.length || 0} skills saved</span>
              <span>{memory.selectedJob?.company || "No selected job"}</span>
            </div>
          </section>

          <section className="rail-section">
            <div className="section-heading">
              <Play size={17} />
              <h2>Scenario Tester</h2>
            </div>
            <div className="scenario-stack">
              {scenarioGroups.map((group) => (
                <details className="scenario-group" key={group.id}>
                  <summary>
                    <IconForScenario icon={group.icon} />
                    {group.label}
                  </summary>
                  <div className="scenario-list">
                    {group.flows.map((flow) => (
                      <article className={`scenario-item tone-${flow.tone}`} key={flow.id}>
                        <div>
                          <strong>{flow.label}</strong>
                          <span>
                            {flow.endpoint} - {flow.route}
                          </span>
                          <p>{flow.result}</p>
                        </div>
                        <button
                          className="icon-button ghost"
                          type="button"
                          onClick={() => handleRunScenario(flow)}
                          title="Run scenario"
                        >
                          <Play size={16} />
                        </button>
                      </article>
                    ))}
                  </div>
                </details>
              ))}
            </div>
          </section>

          <details className="system-lab-reference">
            <summary>
              <Server size={17} />
              <span>
                <strong>Technical reference</strong>
                <small>Workflow, stack, and endpoint catalog</small>
              </span>
            </summary>
            <div className="system-lab-reference-body">
              <section className="rail-section">
                <div className="section-heading">
                  <Workflow size={17} />
                  <h2>Workflow</h2>
                </div>
                <ol className="workflow-list">
                  {workflowSteps.map((step) => (
                    <li key={step}>
                      <CheckCircle2 size={15} />
                      {step}
                    </li>
                  ))}
                </ol>
              </section>

              <section className="rail-section" aria-label="Technology stack">
                <div className="section-heading">
                  <Server size={17} />
                  <h2>Built With</h2>
                </div>
                <div className="technology-items rail-tech">
                  {technologyStack.map((technology) => (
                    <TechBadge key={technology.label} {...technology} />
                  ))}
                  <TechBadge label="Groq" monogram="GQ" color="#f55036" />
                  <TechBadge label="Langfuse" logo={langfuseLogo} color="#ff5d5f" />
                </div>
              </section>

              <section className="rail-section" aria-label="FastAPI endpoints">
                <div className="section-heading">
                  <SiFastapi className="fastapi-logo" aria-label="FastAPI" />
                  <h2>FastAPI Endpoints</h2>
                </div>
                <div className="endpoint-grid">
                  {endpointCatalog.map((endpoint) => (
                    <article key={endpoint.path}>
                      <span>{endpoint.method}</span>
                      <strong>{endpoint.path}</strong>
                      <p>{endpoint.purpose}</p>
                    </article>
                  ))}
                </div>
              </section>
            </div>
          </details>
        </aside>

        <section className="center-column">
          <details className="system-lab-diagrams">
            <summary>
              <Workflow size={17} />
              <span>
                <strong>Architecture diagrams</strong>
                <small>Open the system flow and pass/fail gates</small>
              </span>
            </summary>
            <div className="diagram-grid">
              <figure className="panel diagram-panel">
                <button
                  className="diagram-zoom"
                  type="button"
                  title="Click to enlarge"
                  onClick={() =>
                    setLightbox({ src: architectureDiagram, title: "Architecture Flow" })
                  }
                >
                  <img src={architectureDiagram} alt="Architecture flow diagram" />
                </button>
                <figcaption>Architecture Flow</figcaption>
              </figure>
              <figure className="panel diagram-panel">
                <button
                  className="diagram-zoom"
                  type="button"
                  title="Click to enlarge"
                  onClick={() =>
                    setLightbox({ src: passFailDiagram, title: "Pass and Fail Gates" })
                  }
                >
                  <img src={passFailDiagram} alt="Pass and fail decision flow diagram" />
                </button>
                <figcaption>Pass and Fail Gates</figcaption>
              </figure>
            </div>
          </details>

          <section className="chat-panel panel expanded dashboard-agent-chat">
            <div className="panel-header">
              <div>
                <p className="eyebrow">Primary agent surface</p>
                <h2>Agent Conversation</h2>
              </div>
              <div className="chat-header-actions">
                <span className="status-pill mono">
                  <Workflow size={14} />
                  {isChatWorking
                    ? `${chatPendingCount} response${chatPendingCount === 1 ? "" : "s"} in progress`
                    : `${messages.length} message${messages.length === 1 ? "" : "s"}`}
                </span>
              </div>
            </div>

              <div id="conversation-content" className="chat-content">
                <div
                  className="message-list dashboard-chat-thread scrollable"
                  aria-label="Conversation messages"
                >
                  {messages.map((message) => (
                    <DashboardConversationMessage
                      key={message.id}
                      message={message}
                      auth={auth}
                      busy={busy}
                      letterType={coverLetterType}
                      onLetterTypeChange={setCoverLetterType}
                      onLogin={startLogin}
                      onSelectJob={(job) => handleSelectJob(job, true)}
                      onSaveJob={handleSaveJob}
                      onPrepareCoverLetter={(job) => handlePrepareCoverLetter(job, true)}
                      onGenerateCoverLetter={(job, letterType) =>
                        handleGenerateCoverLetter({ job, letterType })
                      }
                      jobForm={jobForm}
                      onJobFormChange={(field, value) =>
                        setJobForm((current) => ({ ...current, [field]: value }))
                      }
                      onSearchJobs={() => handleSearchJobs({ announceInChat: true })}
                      onUploadResume={openResumePicker}
                      onQuickReply={(option) => handleSendChat(option)}
                    />
                  ))}

                  {isChatWorking && (
                    <article className="message-row from-agent" aria-live="polite">
                      <span className="avatar" aria-hidden="true">
                        <Bot size={16} />
                      </span>
                      <div className="message-bubble">
                        <div className="message-meta">
                          <strong>Agent</strong>
                          <span>Thinking…</span>
                        </div>
                        <div className="typing-indicator" aria-label="Agent is working">
                          <span></span>
                          <span></span>
                          <span></span>
                        </div>
                      </div>
                    </article>
                  )}
                  <div ref={messagesEndRef} />
                </div>

                <form
                  className="chat-composer"
                  onSubmit={(event) => {
                    event.preventDefault();
                    handleSendChat();
                  }}
                >
                  <textarea
                    value={chatText}
                    onChange={(event) => setChatText(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" && !event.shiftKey) {
                        event.preventDefault();
                        handleSendChat();
                      }
                    }}
                    placeholder="Ask for jobs, paste resume context, or request a cover letter"
                    rows={1}
                  />
                  <button
                    className="icon-button ghost"
                    type="button"
                    onClick={openResumePicker}
                    title="Attach resume (PDF, DOCX, TXT)"
                    aria-label="Attach resume"
                  >
                    <Paperclip size={18} />
                  </button>
                  <button className="icon-button send" type="submit" title="Send">
                    <Send size={19} />
                  </button>
                </form>
                <p className="dashboard-chat-hint">
                  The conversation stays available while other dashboard tools run · Enter to send · Shift+Enter for a new line
                </p>
              </div>
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.txt,.md"
              style={{ display: "none" }}
              onChange={handleResumeFile}
            />
          </section>

          <section className="panel tool-panel">
            <div className="panel-header compact">
              <div>
                <p className="eyebrow">Route 2</p>
                <h2>Resume Gap Analysis</h2>
              </div>
              <FileText size={19} />
            </div>
            <textarea
              className="resume-input"
              value={resumeText}
              placeholder="Paste your resume text here, or upload a PDF/DOCX below, to extract skills and compare against the jobs you have viewed."
              onChange={(event) => setResumeText(event.target.value)}
            />
            <div className="panel-actions">
              <button className="button secondary" type="button" onClick={openResumePicker} disabled={isWorking}>
                {busy === "upload" ? <Loader2 className="spin" size={16} /> : <Upload size={16} />}
                {busy === "upload" ? "Reading…" : "Upload PDF / DOCX"}
              </button>
              <button
                className="button"
                type="button"
                onClick={() => handleAnalyzeResume()}
                disabled={isWorking}
              >
                {busy === "analyze" ? <Loader2 className="spin" size={16} /> : <Clipboard size={16} />}
                {busy === "analyze" ? "Analyzing…" : "Analyze Resume"}
              </button>
            </div>
          </section>

        </section>

        <aside className="right-rail system-lab-outputs" aria-label="Agent outputs">
          <section className="panel analysis-panel">
            <div className="panel-header compact">
              <div>
                <p className="eyebrow">Resume response</p>
                <h2>Skill Gap</h2>
              </div>
              <button
                className="icon-button ghost"
                type="button"
                onClick={downloadAnalysisReport}
                disabled={!analysis}
                title="Download report (Markdown)"
              >
                <Download size={16} />
              </button>
            </div>
            {analysis ? (
              <div className="analysis-grid">
                <div>
                  <h3>Owned skills</h3>
                  <div className="skill-row">
                    {analysis.skills.map((skill) => (
                      <span key={skill}>{skill}</span>
                    ))}
                  </div>
                </div>
                <div>
                  <h3>Gaps</h3>
                  <div className="skill-row gaps">
                    {analysis.gaps.map((gap) => (
                      <span key={gap}>{gap}</span>
                    ))}
                  </div>
                </div>
                <div>
                  <h3>Suggestions</h3>
                  <ul className="suggestion-list">
                    {analysis.suggestions.map((suggestion) => (
                      <li key={suggestion}>{suggestion}</li>
                    ))}
                  </ul>
                </div>
              </div>
            ) : (
              <div className="empty-state small">
                <FileText size={22} />
                <p>No resume analysis yet.</p>
              </div>
            )}
          </section>

          <section className="panel cover-panel" ref={coverPanelRef}>
            <div className="panel-header compact">
              <div>
                <p className="eyebrow">Choose type, then generate</p>
                <h2>Cover Letter Studio</h2>
              </div>
              <div className="cover-actions">
                <button
                  className="icon-button ghost"
                  type="button"
                  onClick={downloadCoverLetterPdf}
                  disabled={!coverLetter}
                  title="Download PDF"
                  aria-label="Download cover letter as PDF"
                >
                  <Download size={16} />
                </button>
                <button
                  className="icon-button ghost"
                  type="button"
                  onClick={copyCoverLetter}
                  disabled={!coverLetter}
                  title="Copy"
                  aria-label="Copy cover letter"
                >
                  <Copy size={16} />
                </button>
              </div>
            </div>
            {selectedJob ? (
              <div className="cover-builder">
                <div className="cover-builder-job">
                  <span>Writing for</span>
                  <strong>{selectedJob.title}</strong>
                  <small>{selectedJob.company} · {selectedJob.location}</small>
                </div>
                <div className="cover-type-options" role="radiogroup" aria-label="Cover letter type">
                  {coverLetterTypes.map((type) => (
                    <button
                      key={type.id}
                      type="button"
                      role="radio"
                      aria-checked={coverLetterType === type.id}
                      className={`cover-type-option${coverLetterType === type.id ? " active" : ""}`}
                      onClick={() => setCoverLetterType(type.id)}
                    >
                      <strong>{type.label}</strong>
                      <span>{type.description}</span>
                    </button>
                  ))}
                </div>
                <button
                  className="button full"
                  type="button"
                  disabled={isWorking}
                  onClick={() =>
                    handleGenerateCoverLetter({ job: selectedJob, letterType: coverLetterType })
                  }
                >
                  {busy === "cover" ? <Loader2 className="spin" size={16} /> : <Mail size={16} />}
                  {busy === "cover"
                    ? "Writing letter…"
                    : `Generate ${coverLetterTypes.find((type) => type.id === coverLetterType)?.label || "Application"} letter`}
                </button>
              </div>
            ) : (
              <div className="empty-state small">
                <Mail size={22} />
                <p>Select a job to choose the letter type.</p>
              </div>
            )}
            {coverLetter && <pre>{coverLetter}</pre>}
          </section>

          <section className="panel activity-panel">
            <div className="panel-header compact">
              <div>
                <p className="eyebrow heading-with-logo">
                  Langfuse-ready trace log
                  <img className="langfuse-logo" src={langfuseLogo} alt="Langfuse" />
                </p>
                <h2>Activity &amp; Observability</h2>
              </div>
              <RefreshCcw size={18} />
            </div>
            {activity.length ? (
              <div className="activity-list" aria-live="polite">
                {activity.map((item) => (
                  <article key={`${item.id}-${item.startedAt}`}>
                    <div>
                      <strong>{item.endpoint}</strong>
                      <span>{item.label}</span>
                    </div>
                    <span className={`mini-status status-${item.status}`}>{item.status}</span>
                    <p>
                      {item.route} - {item.latencyMs} ms - {item.id}
                    </p>
                  </article>
                ))}
              </div>
            ) : (
              <div className="empty-state small">
                <Activity size={22} />
                <p>No API actions yet.</p>
              </div>
            )}
          </section>
        </aside>
      </section>

      <section className="jobs-band">
        <section className="panel jobs-panel">
          <div className="panel-header compact">
            <div>
              <p className="eyebrow">Formatted API response</p>
              <h2>Job Cards</h2>
            </div>
            <span className="status-pill">{jobs.length || 0} results</span>
          </div>
          {jobs.length ? (
            <div className="jobs-grid">
              {jobs.map((job) => (
                <article
                  className={`job-card ${selectedJobId === job.id ? "selected" : ""}`}
                  key={job.id}
                >
                  <div className="job-card-main">
                    <div>
                      <h3>{job.title}</h3>
                      <p>
                        {job.company} - {job.location}
                      </p>
                    </div>
                    {job.match != null && <span>{job.match}%</span>}
                  </div>
                  <p>{job.summary}</p>
                  <div className="skill-row">
                    {job.requirements.map((skill) => (
                      <span key={skill}>{skill}</span>
                    ))}
                  </div>
                  <div className="job-actions">
                    {job.link && (
                      <a
                        className="job-link"
                        href={job.link}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        View posting
                      </a>
                    )}
                    <button
                      className="button secondary"
                      type="button"
                      onClick={() => handleSelectJob(job, true)}
                    >
                      <CheckCircle2 size={16} />
                      Select
                    </button>
                    <button
                      className="button secondary"
                      type="button"
                      onClick={() => handleSaveJob(job)}
                      disabled={isWorking}
                      title="Save to the application tracker"
                    >
                      <BookmarkPlus size={16} />
                      Save
                    </button>
                    <button
                      className="button"
                      type="button"
                      onClick={() => handlePrepareCoverLetter(job)}
                    >
                      <Mail size={16} />
                      Cover Letter
                    </button>
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <div className="empty-state">
              <BriefcaseBusiness size={24} />
              <p>Run a job search or a job-search scenario to populate cards.</p>
            </div>
          )}
        </section>
      </section>

      <footer className="app-footer">
        <span className="footer-heart" aria-hidden="true">
          <img src={jobAgentLogo} alt="" />
        </span>
        <p>
          Powered by <strong>Rahul</strong> :)
        </p>
      </footer>

      {lightbox && (
        <div
          className="lightbox"
          role="dialog"
          aria-modal="true"
          aria-label={lightbox.title}
          onClick={() => setLightbox(null)}
        >
          <button
            className="icon-button lightbox-close"
            type="button"
            aria-label="Close preview"
            title="Close (Esc)"
            onClick={() => setLightbox(null)}
          >
            <X size={20} />
          </button>
          <figure onClick={(event) => event.stopPropagation()}>
            <img src={lightbox.src} alt={lightbox.title} />
            <figcaption>{lightbox.title}</figcaption>
          </figure>
        </div>
      )}
      {pendingPdf && (
        <MemoryChoiceDialog
          fileName={pendingPdf.name}
          onCancel={() => setPendingPdf(null)}
          onKeep={() => resolvePdfMemoryChoice(false)}
          onClear={() => resolvePdfMemoryChoice(true)}
        />
      )}
      <CoverLetterChat
        visible={Boolean(coverLetter)}
        pending={coverChatPending}
        onSend={handleRefineCoverLetter}
      />
    </div>
  );
}
