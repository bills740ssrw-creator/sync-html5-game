"use client";

/**
 * Client-side gate for authenticated pages: waits for the session to
 * resolve, then either renders the shell or hands the visitor to /login.
 */
import { useEffect } from "react";
import { useRouter } from "next/navigation";

import { useAuth } from "@/lib/auth";
import { AppShell } from "@/components/app-shell";
import { ContourLines } from "@/components/contour";
import { Button } from "@/components/ui/button";

function GateFrame({ children }: { children: React.ReactNode }) {
  return (
    <div className="animate-fade-in flex min-h-dvh flex-col items-center justify-center gap-5 px-6 text-center">
      <ContourLines
        animated
        className="h-8 w-36 text-primary/50 [&_path]:stroke-current [&_path]:stroke-[1.5]"
      />
      {children}
    </div>
  );
}

export function SessionGate({ children }: { children: React.ReactNode }) {
  const { session, retry } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (session.kind === "anonymous") router.replace("/login");
  }, [session, router]);

  if (session.kind === "unavailable") {
    return (
      <GateFrame>
        <div>
          <p className="text-sm text-muted-foreground">Can&rsquo;t reach the server.</p>
          <p className="mt-1 text-xs text-muted-foreground">
            You are still signed in &mdash; the connection just dropped.
          </p>
        </div>
        <Button onClick={retry}>Try again</Button>
      </GateFrame>
    );
  }

  if (session.kind !== "authenticated") {
    return (
      <GateFrame>
        <p className="text-sm text-muted-foreground">
          {session.kind === "loading" ? "Opening your ledger…" : "Redirecting to sign in…"}
        </p>
      </GateFrame>
    );
  }

  return <AppShell>{children}</AppShell>;
}
