import { useCallback, useEffect, useState } from "react";

import {
  buildBasicAuthHeader,
  fetchAuthStatus,
  setBasicAuthHeader as setApiAuthHeader,
  verifyBasicAuth
} from "../api";
import {
  clearAuthHeader,
  getStoredAuthHeader,
  persistAuthHeader
} from "../lib/auth";

/**
 * Owns the Basic-auth gate only. Data loading is deliberately elsewhere so the
 * app's flows stay: auth, route discovery, prediction routes.
 */
export function useAuth() {
  const [authRequired, setAuthRequired] = useState(false);
  const [authChecked, setAuthChecked] = useState(false);
  const [basicAuthHeader, setBasicAuthHeader] = useState<string | null>(() =>
    getStoredAuthHeader()
  );
  const [loginError, setLoginError] = useState<string | null>(null);
  const [isLoginSubmitting, setIsLoginSubmitting] = useState(false);

  const isAuthenticated = !authRequired || basicAuthHeader !== null;

  // Learn whether auth is on, once, on mount.
  useEffect(() => {
    let isMounted = true;
    fetchAuthStatus()
      .then((status) => {
        if (isMounted) setAuthRequired(status.auth_enabled);
      })
      .catch(() => {
        if (isMounted) setAuthRequired(false);
      })
      .finally(() => {
        if (isMounted) setAuthChecked(true);
      });
    return () => {
      isMounted = false;
    };
  }, []);

  // Keep the API layer's header in sync so every request carries it.
  useEffect(() => {
    setApiAuthHeader(basicAuthHeader);
  }, [basicAuthHeader]);

  const attemptLogin = useCallback(async (username: string, password: string) => {
    const header = buildBasicAuthHeader(username.trim(), password);
    setIsLoginSubmitting(true);
    setLoginError(null);
    try {
      await verifyBasicAuth(header);
      persistAuthHeader(header);
      // Set the API-layer header synchronously so the discovery request that
      // fires on this same state change already carries it.
      setApiAuthHeader(header);
      setBasicAuthHeader(header);
    } catch (error: unknown) {
      setLoginError(error instanceof Error ? error.message : "Unable to sign in.");
    } finally {
      setIsLoginSubmitting(false);
    }
  }, []);

  const signOut = useCallback(() => {
    clearAuthHeader();
    setLoginError(null);
    setApiAuthHeader(null);
    setBasicAuthHeader(null);
  }, []);

  return {
    authRequired,
    authChecked,
    isAuthenticated,
    loginError,
    isLoginSubmitting,
    attemptLogin,
    signOut
  };
}

export type AuthApi = ReturnType<typeof useAuth>;
