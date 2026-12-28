/**
 * Session-resilience tests (audit finding H2).
 *
 * A transient API failure must never erase the stored token: only an explicit
 * 401 from the server ends a session. The gate then offers a retry instead of
 * quietly redirecting a signed-in user to the login page.
 */
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { ApiError, type UserResponse } from "@agrosat/api-client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SessionGate } from "@/components/session-gate";
import { AuthProvider, useAuth } from "@/lib/auth";

vi.mock("@/lib/api", () => ({
  api: { me: vi.fn() },
  loadToken: vi.fn(() => "stored-token"),
  storeToken: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/dashboard",
}));

import { api, storeToken } from "@/lib/api";

const USER: UserResponse = {
  id: "00000000-0000-0000-0000-000000000001",
  email: "farmer@example.test",
  display_name: "Farmer",
  preferred_language: "en",
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
  last_login_at: null,
};

beforeEach(() => {
  vi.mocked(api.me).mockReset();
  vi.mocked(storeToken).mockClear();
});

describe("AuthProvider", () => {
  it("keeps the stored token when the session check fails transiently", async () => {
    vi.mocked(api.me).mockRejectedValueOnce(
      new ApiError(503, "service_unavailable", "database down"),
    );
    const { result } = renderHook(() => useAuth(), { wrapper: AuthProvider });

    await waitFor(() => expect(result.current.session.kind).toBe("unavailable"));
    expect(storeToken).not.toHaveBeenCalled();

    vi.mocked(api.me).mockResolvedValueOnce(USER);
    act(() => result.current.retry());

    await waitFor(() =>
      expect(result.current.session).toEqual({ kind: "authenticated", user: USER }),
    );
  });

  it("clears the token when the server rejects the session", async () => {
    vi.mocked(api.me).mockRejectedValueOnce(new ApiError(401, "unauthorized", "expired"));
    const { result } = renderHook(() => useAuth(), { wrapper: AuthProvider });

    await waitFor(() => expect(result.current.session.kind).toBe("anonymous"));
    expect(storeToken).toHaveBeenCalledWith(undefined);
  });
});

describe("SessionGate", () => {
  it("offers a retry instead of signing the user out after an outage", async () => {
    vi.mocked(api.me).mockRejectedValueOnce(new ApiError(500, "server_error", "boom"));
    render(
      <AuthProvider>
        <SessionGate>
          <p>dashboard content</p>
        </SessionGate>
      </AuthProvider>,
    );

    expect(await screen.findByText(/can.t reach the server/i)).toBeInTheDocument();
    expect(screen.queryByText("dashboard content")).not.toBeInTheDocument();

    vi.mocked(api.me).mockResolvedValueOnce(USER);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByText("dashboard content")).toBeInTheDocument();
  });
});
