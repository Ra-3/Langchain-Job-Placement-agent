import React from "react";
import { createRoot } from "react-dom/client";
import { Auth0Provider, useAuth0 } from "@auth0/auth0-react";
import Shell from "./ui/Shell.jsx";
import { ToastProvider } from "./ui/ToastProvider.jsx";
import "./styles.css";
import "./journey.css";

const auth0Config = {
  domain: import.meta.env.VITE_AUTH0_DOMAIN,
  clientId: import.meta.env.VITE_AUTH0_CLIENT_ID,
  audience: import.meta.env.VITE_AUTH0_AUDIENCE,
};
const auth0Enabled = Boolean(auth0Config.domain && auth0Config.clientId && auth0Config.audience);

function AuthenticatedApp() {
  const auth = useAuth0();
  return (
    <Shell
      auth={{
        ...auth,
        enabled: true,
        domain: auth0Config.domain,
        audience: auth0Config.audience,
      }}
    />
  );
}

function RootApp() {
  if (!auth0Enabled) return <Shell auth={{ enabled: false, isAuthenticated: false }} />;
  return (
    <Auth0Provider
      domain={auth0Config.domain}
      clientId={auth0Config.clientId}
      authorizationParams={{
        redirect_uri: window.location.origin,
        audience: auth0Config.audience,
      }}
      cacheLocation="localstorage"
    >
      <AuthenticatedApp />
    </Auth0Provider>
  );
}

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ToastProvider>
      <RootApp />
    </ToastProvider>
  </React.StrictMode>,
);
