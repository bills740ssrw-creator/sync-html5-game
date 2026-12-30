"use client";

import { useEffect } from "react";

import { ContourLines } from "@/components/contour";
import { Button } from "@/components/ui/button";

export default function ErrorPage({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <main className="animate-fade-in flex min-h-dvh flex-col items-center justify-center gap-4 px-6 text-center">
      <ContourLines
        animated
        className="h-10 w-44 text-primary/45 [&_path]:stroke-current [&_path]:stroke-[1.5]"
      />
      <h1 className="font-display text-4xl tracking-tight">Something went wrong.</h1>
      <p className="max-w-sm text-sm text-muted-foreground">
        The page could not load. Try again; if it keeps failing, the API may be down.
      </p>
      <Button onClick={reset} className="mt-2">
        Try again
      </Button>
    </main>
  );
}
