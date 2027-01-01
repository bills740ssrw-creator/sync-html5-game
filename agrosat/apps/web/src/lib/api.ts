/**
 * Shared API client instance for the web app.
 *
 * The token is read from storage on every request so that a sign-in in one
 * tab is honoured everywhere, and a sign-out takes effect immediately.
 */
import { ApiClient } from "@agrosat/api-client";

const TOKEN_KEY = "agrosat.access_token";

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

export interface FieldDirectoryEntry {
  fieldId: string;
  fieldName: string;
  farmName: string;
}

/**
 * Load every field of the signed-in user keyed by field id, so alerts and
 * summaries can say "Cardamom Plot" instead of a UUID.
 */
export async function loadFieldDirectory(): Promise<Map<string, FieldDirectoryEntry>> {
  const farms = await api.listFarms({ limit: 50 });
  const groups = await Promise.all(
    farms.items.map(async (farm) => {
      const fields = await api.listFields(farm.id, { limit: 200 });
      return fields.items.map((field) => ({
        fieldId: field.id,
        fieldName: field.name,
        farmName: farm.name,
      }));
    }),
  );
  return new Map(groups.flat().map((entry) => [entry.fieldId, entry]));
}
