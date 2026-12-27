"use client";

/**
 * Client-side gate for authenticated pages: waits for the session to
 * resolve, then either renders the shell or hands the visitor to /login.
 */
import { useEffect } from "react";
import { useRouter } from "next/navigation";

import { useAuth } from "@/lib/auth";
import { AppShell } from "@/components/app-shell";

export function SessionGate({ children }: { children: React.ReactNode }) {
  const { session } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (session.kind === "anonymous") router.replace("/login");
  }, [session, router]);

  if (session.kind !== "authenticated") {
    return (
      <div className="flex min-h-dvh items-center justify-center">
        <p className="text-sm text-muted-foreground">
          {session.kind === "loading" ? "Opening your ledger…" : "Redirecting to sign in…"}
        </p>
      </div>
    );
  }

  return <AppShell>{children}</AppShell>;
}
