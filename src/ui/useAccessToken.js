import { useCallback, useEffect, useState } from "react";

/**
 * Shared Auth0 token helper for the personal views: keeps a silently-fetched
 * token cached and returns an async getter that always resolves to a usable
 * token (or "" when Auth0 is not configured).
 */
export default function useAccessToken(auth) {
  const [token, setToken] = useState("");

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
      .then((fresh) => active && setToken(fresh))
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [auth.enabled, auth.isAuthenticated, auth.audience, auth.getAccessTokenSilently]);

  return useCallback(async () => {
    if (!auth.enabled) return "";
    if (token) return token;
    const fresh = await auth.getAccessTokenSilently({
      authorizationParams: { audience: auth.audience },
    });
    setToken(fresh);
    return fresh;
  }, [auth, token]);
}
