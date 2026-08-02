/**
 * Cross-view session registry. The dashboard and the agent chat each run
 * their own backend session; registering the live ids here (per browser tab)
 * lets other views - like the Cover Letter Studio - read those sessions'
 * memory (uploaded resume, selected job) and prefill from them.
 */
const key = (scope) => `pja:session:${scope}`;
const selectedJobKey = (scope) => `pja:selected-job:${scope}`;
const versionKey = (scope) => `pja:context-version:${scope}`;

// Monotonic change marker per scope. Any update to a scope's session, resume,
// or selected job bumps it; consumer views (Cover Letter Studio) compare it
// against the last version they applied and re-sync when it moved.
export const bumpContextVersion = (scope) => {
  try {
    sessionStorage.setItem(versionKey(scope), `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
  } catch {
    /* storage unavailable; consumers just won't auto-refresh */
  }
};

export const getContextVersion = (scope) => {
  try {
    return sessionStorage.getItem(versionKey(scope)) || "";
  } catch {
    return "";
  }
};

export const registerSession = (scope, id) => {
  try {
    sessionStorage.setItem(key(scope), id);
    bumpContextVersion(scope);
  } catch {
    /* storage unavailable (private mode); prefill simply won't happen */
  }
};

export const getRegisteredSession = (scope) => {
  try {
    return sessionStorage.getItem(key(scope)) || "";
  } catch {
    return "";
  }
};

export const registerSelectedJob = (scope, job) => {
  try {
    if (!job) {
      sessionStorage.removeItem(selectedJobKey(scope));
    } else {
      sessionStorage.setItem(selectedJobKey(scope), JSON.stringify(job));
    }
    bumpContextVersion(scope);
  } catch {
    /* storage unavailable or job is not serializable */
  }
};

export const getRegisteredSelectedJob = (scope) => {
  try {
    const stored = sessionStorage.getItem(selectedJobKey(scope));
    if (!stored) return null;
    const job = JSON.parse(stored);
    return job && typeof job === "object" && !Array.isArray(job) ? job : null;
  } catch {
    return null;
  }
};

export const clearRegisteredContexts = () => {
  try {
    const prefixes = [
      "pja:session:",
      "pja:selected-job:",
      "pja:context-version:",
    ];
    Object.keys(sessionStorage)
      .filter((storedKey) => prefixes.some((prefix) => storedKey.startsWith(prefix)))
      .forEach((storedKey) => sessionStorage.removeItem(storedKey));
  } catch {
    /* storage unavailable; backend deletion is still authoritative */
  }
};
