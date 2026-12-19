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

import { ApiError, type TokenResponse, type UserResponse } from "@agrisignal/api-client";

import { api, loadToken, storeToken } from "@/lib/api";

type Session =
  | { kind: "loading" }
  | { kind: "anonymous" }
  | { kind: "authenticated"; user: UserResponse };

interface AuthContextValue {
  session: Session;
  signIn: (token: TokenResponse) => void;
  signOut: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session>({ kind: "loading" });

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
      .catch(() => {
        if (!cancelled) {
          storeToken(undefined);
          setSession({ kind: "anonymous" });
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const signIn = useCallback((token: TokenResponse) => {
    storeToken(token.access_token);
    setSession({ kind: "authenticated", user: token.user });
  }, []);

  const signOut = useCallback(() => {
    storeToken(undefined);
    setSession({ kind: "anonymous" });
  }, []);

  const value = useMemo(() => ({ session, signIn, signOut }), [session, signIn, signOut]);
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
