"use client";

/**
 * Session state for the web app.
 *
 * The bearer token lives in localStorage; the user object is hydrated from
 * `/auth/me` when a token exists. A 401 from any later request is the single
 * source of truth for "session ended" and clears the session exactly once.
 */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";

import { ApiError, type TokenResponse, type UserResponse } from "@agrosat/api-client";

import { api, loadToken, storeToken } from "@/lib/api";

type Session =
  | { kind: "loading" }
  | { kind: "anonymous" }
  /** The token is still stored, but the server could not be reached to check it. */
  | { kind: "unavailable" }
  | { kind: "authenticated"; user: UserResponse };

interface AuthContextValue {
  session: Session;
  signIn: (token: TokenResponse) => void;
  signOut: () => void;
  /** Re-run the session check after a transient failure. */
  retry: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const token = loadToken();
    if (!token) {
      setSession({ kind: "anonymous" });
      return;
    }
    let cancelled = false;
    api
      .me()
      .then((user) => {
        if (!cancelled) setSession({ kind: "authenticated", user });
      })
      .catch((error) => {
        if (cancelled) return;
        if (isAuthError(error)) {
          // The server said the session ended: drop the token.
          storeToken(undefined);
          setSession({ kind: "anonymous" });
          return;
        }
        // Transient failure (network blip, 5xx): keep the token so the user
        // is not signed out by an outage, and let them retry explicitly.
        setSession({ kind: "unavailable" });
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  const signIn = useCallback((token: TokenResponse) => {
    storeToken(token.access_token);
    setSession({ kind: "authenticated", user: token.user });
  }, []);

  const signOut = useCallback(() => {
    storeToken(undefined);
    setSession({ kind: "anonymous" });
  }, []);

  const retry = useCallback(() => {
    setSession({ kind: "loading" });
    setAttempt((value) => value + 1);
  }, []);

  const value = useMemo(
    () => ({ session, signIn, signOut, retry }),
    [session, signIn, signOut, retry],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}

/** True when an ApiError is an expired or missing session. */
export function isAuthError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}
