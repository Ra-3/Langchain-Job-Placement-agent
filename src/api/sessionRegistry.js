/**
 * Cross-view session registry. The dashboard and the agent chat each run
 * their own backend session; registering the live ids here (per browser tab)
 * lets other views - like the Cover Letter Studio - read those sessions'
 * memory (uploaded resume, selected job) and prefill from them.
 */
const key = (scope) => `pja:session:${scope}`;

export const registerSession = (scope, id) => {
  try {
    sessionStorage.setItem(key(scope), id);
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
