"use client";

/**
 * Client-side gate for authenticated pages: waits for the session to
 * resolve, then either renders the shell or hands the visitor to /login.
 */
import { useEffect } from "react";
import { useRouter } from "next/navigation";

import { useAuth } from "@/lib/auth";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";

export function SessionGate({ children }: { children: React.ReactNode }) {
  const { session, retry } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (session.kind === "anonymous") router.replace("/login");
  }, [session, router]);

  if (session.kind === "unavailable") {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-4 text-center">
        <div>
          <p className="text-sm text-muted-foreground">Can&rsquo;t reach the server.</p>
          <p className="mt-1 text-xs text-muted-foreground">
            You are still signed in &mdash; the connection just dropped.
          </p>
        </div>
        <Button onClick={retry}>Try again</Button>
      </div>
    );
  }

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
