import Link from "next/link";

import { ContourLines } from "@/components/contour";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="animate-fade-in flex min-h-dvh flex-col items-center justify-center gap-4 px-6 text-center">
      <ContourLines
        animated
        className="h-10 w-44 text-primary/45 [&_path]:stroke-current [&_path]:stroke-[1.5]"
      />
      <h1 className="font-display text-4xl tracking-tight">Not in the ledger.</h1>
      <p className="max-w-sm text-sm text-muted-foreground">
        That page does not exist, or it belongs to another account.
      </p>
      <Button asChild className="mt-2">
        <Link href="/">Back to the start</Link>
      </Button>
    </main>
  );
}
