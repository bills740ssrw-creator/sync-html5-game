/**
 * Shared API client instance for the web app.
 *
 * The token is read from storage on every request so that a sign-in in one
 * tab is honoured everywhere, and a sign-out takes effect immediately.
 */
import { ApiClient } from "@agrisignal/api-client";

const TOKEN_KEY = "agrisignal.access_token";

export function loadToken(): string | undefined {
  if (typeof window === "undefined") return undefined;
  try {
    return window.localStorage.getItem(TOKEN_KEY) ?? undefined;
  } catch {
    return undefined;
  }
}

export function storeToken(token: string | undefined): void {
  if (typeof window === "undefined") return;
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_KEY);
    }
  } catch {
    // Private-mode storage failure: the session simply will not persist.
  }
}

export const api = new ApiClient({
  getToken: loadToken,
});
