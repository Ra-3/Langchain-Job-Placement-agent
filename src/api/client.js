const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000/api";

const startedTrace = (endpoint, route, status = "success") => ({
  id: `ui-${Math.random().toString(36).slice(2, 8)}`,
  endpoint,
  route,
  status,
  latencyMs: 0,
  startedAt: new Date().toISOString(),
});

const normalizeTrace = (trace, endpoint, route, status) => {
  if (!trace) return startedTrace(endpoint, route, status);

  return {
    id: trace.id,
    endpoint: trace.endpoint || endpoint,
    route: trace.route || route,
    status: trace.status || status,
    latencyMs: trace.latency_ms ?? trace.latencyMs ?? 0,
    startedAt: trace.started_at ?? trace.startedAt ?? new Date().toISOString(),
  };
};

const normalizeJob = (job, index = 0) => ({
  id: job.id || `job-${index + 1}`,
  title: job.title || "Untitled role",
  company: job.company || "Unknown company",
  location: job.location || "Location not specified",
  match: job.match ?? null,
  salary: job.salary || "",
  summary: job.summary || "No summary returned by the backend.",
  description:
    job.description ||
    job.job_description ||
    job.summary ||
    "No description returned by the backend.",
  requirements: Array.isArray(job.requirements) ? job.requirements : [],
  link: job.link || job.url || "",
  url: job.url || job.link || "",
  source: job.source || "",
});

const normalizeMemory = (memory = {}) => ({
  role: memory.role || "",
  city: memory.city || memory.location || "",
  experience: memory.experience || "",
  targetCompany: memory.target_company || memory.targetCompany || "",
  resumeText: memory.resume_text || memory.resumeText || "",
  extractedSkills: memory.extracted_skills || memory.extractedSkills || [],
  jobsViewed: (memory.jobs_viewed || memory.jobsViewed || []).map(normalizeJob),
  selectedJob: memory.selected_job ? normalizeJob(memory.selected_job) : null,
});

const normalizeStatus = (status, fallback = "success") => status || fallback;

// Cover-letter context: which job the letter targets, the posting link, and
// evidence-grounded tips for strengthening it.
const normalizeLetterMeta = (meta) =>
  meta
    ? {
        jobTitle: meta.job_title || "",
        companyName: meta.company_name || "",
        jobLink: meta.job_link || "",
        tips: Array.isArray(meta.optimization_tips) ? meta.optimization_tips : [],
      }
    : undefined;

async function parseJsonResponse(response) {
  const details = await response.json().catch(() => ({}));

  if (!response.ok) {
    const message =
      details.message ||
      details.detail?.[0]?.msg ||
      details.detail ||
      `Request failed with ${response.status}`;
    const error = new Error(Array.isArray(message) ? message.join(", ") : String(message));
    error.status = response.status;
    throw error;
  }

  return details;
}

async function requestJson(path, payload, token, method = "POST") {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: method === "GET" ? undefined : JSON.stringify(payload),
  });

  return parseJsonResponse(response);
}

async function requestMultipart(path, form, token) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: form,
  });

  return parseJsonResponse(response);
}

const adaptChat = (response) => {
  const status = normalizeStatus(response.status);
  const route = response.route || "UNKNOWN";
  return {
    status,
    route,
    assistantMessage: response.reply,
    jobs: Array.isArray(response.jobs) ? response.jobs.map(normalizeJob) : undefined,
    analysis: response.analysis,
    letter: response.letter,
    letterMeta: normalizeLetterMeta(response.letter_meta),
    company: response.company || undefined,
    questions: Array.isArray(response.questions) && response.questions.length
      ? response.questions
      : undefined,
    memoryPatch: normalizeMemory(response.memory),
    trace: normalizeTrace(response.trace, "/chat", route, status),
  };
};

const adaptJobSearch = (response) => {
  const status = normalizeStatus(response.status);
  const route = response.route || "JOB_SEARCH";
  const jobs = Array.isArray(response.jobs) ? response.jobs.map(normalizeJob) : [];
  return {
    status,
    route,
    assistantMessage:
      response.message ||
      (jobs.length
        ? `Found ${jobs.length} matching roles for ${response.query}.`
        : "No matching roles found. Try a broader role or location."),
    jobs,
    memoryPatch: normalizeMemory(response.memory),
    trace: normalizeTrace(response.trace, "/jobs/search", route, status),
  };
};

const adaptResumeUpload = (response) => {
  const status = normalizeStatus(response.status);
  const route = response.route || "RESUME_UPLOAD";
  return {
    status,
    route,
    assistantMessage: response.message || "Resume upload handled.",
    resumeText: response.resume_text || "",
    filename: response.filename || "resume",
    characters: response.characters || 0,
    memoryPatch: normalizeMemory(response.memory),
    trace: normalizeTrace(response.trace, "/resume/upload", route, status),
  };
};

const adaptResumeAnalysis = (response) => {
  const status = normalizeStatus(response.status);
  const route = response.route || "RESUME_ANALYSIS";
  return {
    status,
    route,
    assistantMessage: response.message || "Resume analysis complete.",
    analysis: {
      skills: response.extracted_skills || [],
      gaps: response.skill_gaps || [],
      suggestions: response.improvement_suggestions || [],
      comparedJobs: response.compared_jobs || 0,
    },
    // Job-targeted mode: evidence match against one specific posting.
    match: response.match || null,
    jobTitle: response.job_title || "",
    companyName: response.company_name || "",
    memoryPatch: normalizeMemory(response.memory),
    trace: normalizeTrace(response.trace, "/resume/analyze", route, status),
  };
};

const adaptCoverLetter = (response) => {
  const status = normalizeStatus(response.status);
  const route = response.route || "COVER_LETTER";
  return {
    status,
    route,
    assistantMessage: response.message || "Cover-letter request handled.",
    letter: response.cover_letter || "",
    letterMeta: normalizeLetterMeta({
      job_title: response.job_title,
      company_name: response.company_name,
      job_link: response.job_link,
      optimization_tips: response.optimization_tips,
    }),
    memoryPatch: normalizeMemory(response.memory),
    trace: normalizeTrace(response.trace, "/cover-letter/generate", route, status),
  };
};

export const api = {
  baseUrl: API_BASE_URL,
  endpoints: {
    chat: "/chat",
    searchJobs: "/jobs/search",
    uploadResume: "/resume/upload",
    analyzeResume: "/resume/analyze",
    generateCoverLetter: "/cover-letter/generate",
    memory: "/sessions/:sessionId/memory",
    health: "/health",
  },
  async sendChat(payload, token) {
    const response = await requestJson(
      "/chat",
      { session_id: payload.sessionId, message: payload.message },
      token,
    );
    return adaptChat(response);
  },
  // Server-sent events from POST /chat/stream. Calls handlers.onMeta /
  // handlers.onToken as frames arrive and resolves with the adapted final
  // response from the done event.
  async streamChat(payload, token, handlers = {}) {
    const response = await fetch(`${API_BASE_URL}/chat/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ session_id: payload.sessionId, message: payload.message }),
    });

    if (!response.ok || !response.body) {
      const error = new Error(`Stream request failed with ${response.status}`);
      error.status = response.status;
      throw error;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let donePayload = null;

    const handleFrame = (frame) => {
      let event = "message";
      let data = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event: ")) event = line.slice(7).trim();
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      if (!data) return;
      const parsed = JSON.parse(data);
      if (event === "meta") handlers.onMeta?.(parsed);
      else if (event === "token") handlers.onToken?.(parsed.text || "");
      else if (event === "done") donePayload = parsed;
    };

    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split("\n\n");
      buffer = frames.pop();
      frames.filter(Boolean).forEach(handleFrame);
    }
    if (buffer.trim()) handleFrame(buffer);

    if (!donePayload) {
      throw new Error("Stream ended without a final response.");
    }
    return adaptChat(donePayload);
  },
  async searchJobs(payload, token) {
    const response = await requestJson(
      "/jobs/search",
      {
        session_id: payload.sessionId,
        role: payload.role,
        location: payload.location,
        experience: payload.experience,
      },
      token,
    );
    return adaptJobSearch(response);
  },
  async uploadResume(payload, token) {
    const form = new FormData();
    form.append("file", payload.file);
    if (payload.sessionId) form.append("session_id", payload.sessionId);
    form.append("clear_memory", String(Boolean(payload.clearMemory)));
    const response = await requestMultipart("/resume/upload", form, token);
    return adaptResumeUpload(response);
  },
  async analyzeResume(payload, token) {
    const response = await requestJson(
      "/resume/analyze",
      {
        session_id: payload.sessionId,
        resume_text: payload.resumeText,
        target_role: payload.targetRole,
        jobs: payload.jobs,
        job: payload.job || null,
        analysis_type: payload.analysisType || null,
      },
      token,
    );
    return adaptResumeAnalysis(response);
  },
  async generateCoverLetter(payload, token) {
    const response = await requestJson(
      "/cover-letter/generate",
      {
        session_id: payload.sessionId,
        job: payload.job,
        job_title: payload.jobTitle,
        company_name: payload.companyName,
        job_description: payload.jobDescription,
        resume_text: payload.resumeText,
        tone: payload.tone || "professional",
        letter_type: payload.letterType || "application",
        // Studio manual mode; null/undefined keeps the LangChain defaults.
        system_prompt: payload.systemPrompt || null,
        extra_instructions: payload.extraInstructions || null,
        temperature: payload.temperature ?? null,
        use_company_intel: payload.useCompanyIntel ?? true,
      },
      token,
    );
    return adaptCoverLetter(response);
  },
  getCoverLetterControls: (token) => requestJson("/cover-letter/controls", undefined, token, "GET"),
  suggestCompany: (payload, token) =>
    requestJson("/company/suggest", { query: payload.query, role: payload.role || null }, token),
  getCompanyIntel: (payload, token) =>
    requestJson(
      "/company/intel",
      { session_id: payload.sessionId, company: payload.company, role: payload.role || null },
      token,
    ),
  async refineCoverLetter(payload, token) {
    const response = await requestJson(
      "/cover-letter/refine",
      {
        session_id: payload.sessionId,
        instruction: payload.instruction,
        cover_letter: payload.coverLetter || null,
      },
      token,
    );
    return adaptCoverLetter(response);
  },
  async resetMemory(sessionId, token) {
    return requestJson(`/sessions/${encodeURIComponent(sessionId)}/memory`, undefined, token, "DELETE");
  },
  async getSessionMemory(sessionId, token) {
    const response = await requestJson(
      `/sessions/${encodeURIComponent(sessionId)}/memory`,
      undefined,
      token,
      "GET",
    );
    return { sessionId: response.session_id, memory: normalizeMemory(response.memory) };
  },
  async extractDocument(payload, token) {
    const form = new FormData();
    form.append("file", payload.file);
    const response = await requestMultipart("/documents/extract", form, token);
    return {
      status: normalizeStatus(response.status),
      text: response.text || "",
      characters: response.characters || 0,
      filename: response.filename || "document",
      message: response.message || "",
    };
  },

  // ---- Personal: permanent profile -------------------------------------
  getProfile: (token) => requestJson("/profile", undefined, token, "GET"),
  updateProfile: (patch, token) => requestJson("/profile", patch, token, "PUT"),

  // ---- Personal: resume versions ----------------------------------------
  listResumes: (token) => requestJson("/resumes", undefined, token, "GET"),
  setMasterResume: (payload, token) => requestJson("/resumes/master", payload, token, "PUT"),
  createResumeVersion: (payload, token) => requestJson("/resumes", payload, token),
  getResumeVersion: (id, token) => requestJson(`/resumes/${id}`, undefined, token, "GET"),
  updateResumeVersion: (id, patch, token) => requestJson(`/resumes/${id}`, patch, token, "PATCH"),
  deleteResumeVersion: (id, token) => requestJson(`/resumes/${id}`, undefined, token, "DELETE"),
  tailorResume: (payload, token) => requestJson("/resumes/tailor", payload, token),

  // ---- Personal: application tracker ------------------------------------
  getBoard: (token) => requestJson("/applications/board", undefined, token, "GET"),
  listApplications: (status, token) =>
    requestJson(`/applications${status ? `?status=${encodeURIComponent(status)}` : ""}`, undefined, token, "GET"),
  createApplication: (payload, token) => requestJson("/applications", payload, token),
  getApplication: (id, token) => requestJson(`/applications/${id}`, undefined, token, "GET"),
  updateApplication: (id, patch, token) => requestJson(`/applications/${id}`, patch, token, "PATCH"),
  deleteApplication: (id, token) => requestJson(`/applications/${id}`, undefined, token, "DELETE"),
  generateAsset: (id, kind, token, tone) =>
    requestJson(`/applications/${id}/generate`, { kind, tone }, token),
  staleApplications: (days, token) =>
    requestJson(`/applications/stale?days=${days || 7}`, undefined, token, "GET"),

  // ---- Personal: saved searches + digest ---------------------------------
  listSearches: (token) => requestJson("/searches", undefined, token, "GET"),
  createSearch: (payload, token) => requestJson("/searches", payload, token),
  updateSearch: (id, patch, token) => requestJson(`/searches/${id}`, patch, token, "PATCH"),
  deleteSearch: (id, token) => requestJson(`/searches/${id}`, undefined, token, "DELETE"),
  runSearch: (id, token) => requestJson(`/searches/${id}/run`, {}, token),
  getDigest: (token) => requestJson("/digest", undefined, token, "GET"),
  reviewDigestItem: (id, token) => requestJson(`/digest/${id}/review`, {}, token),
  reviewAllDigest: (token) => requestJson("/digest/review-all", {}, token),
  saveDigestItem: (id, token) => requestJson(`/digest/${id}/save`, {}, token),

  // ---- Personal: reminders + achievements ---------------------------------
  listReminders: (token, includeDone = false) =>
    requestJson(`/reminders?include_done=${includeDone}`, undefined, token, "GET"),
  createReminder: (payload, token) => requestJson("/reminders", payload, token),
  updateReminder: (id, patch, token) => requestJson(`/reminders/${id}`, patch, token, "PATCH"),
  deleteReminder: (id, token) => requestJson(`/reminders/${id}`, undefined, token, "DELETE"),
  async downloadReminderIcs(id, token) {
    const response = await fetch(`${API_BASE_URL}/reminders/${id}/ics`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!response.ok) throw new Error(`Calendar export failed with ${response.status}`);
    return response.blob();
  },
  listAchievements: (token) => requestJson("/achievements", undefined, token, "GET"),
  createAchievement: (payload, token) => requestJson("/achievements", payload, token),
  updateAchievement: (id, patch, token) => requestJson(`/achievements/${id}`, patch, token, "PATCH"),
  deleteAchievement: (id, token) => requestJson(`/achievements/${id}`, undefined, token, "DELETE"),

  // ---- Personal: privacy ----------------------------------------------------
  getPrivacy: (token) => requestJson("/privacy", undefined, token, "GET"),
  updatePrivacySettings: (patch, token) => requestJson("/privacy/settings", patch, token, "PUT"),
  deleteAllData: (token) => requestJson("/privacy/data", undefined, token, "DELETE"),
  async checkHealth(token) {
    const response = await requestJson("/health", undefined, token, "GET");
    return {
      ...response,
      trace: startedTrace("/health", "SYSTEM", response.status || "ok"),
    };
  },
  async checkAuth(token) {
    const response = await requestJson("/auth/session", undefined, token, "GET");
    return {
      ...response,
      trace: startedTrace("/auth/session", "AUTH", response.status || "ok"),
    };
  },
};
