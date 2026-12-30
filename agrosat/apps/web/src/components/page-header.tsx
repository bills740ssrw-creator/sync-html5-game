/**
 * Page head: serif title, one-line lede, and the contour mark used once
 * per page. Every page in the app opens with this — it is the rhythm.
 */
import { ContourLines } from "@/components/contour";

export function PageHeader({ title, lede }: { title: string; lede?: string }) {
  return (
    <header className="mb-8">
      <h1 className="animate-fade-up font-display text-3xl tracking-tight sm:text-4xl">
        {title}
      </h1>
      {lede && (
        <p
          className="animate-fade-up mt-2 max-w-2xl text-muted-foreground"
          style={{ animationDelay: "70ms" }}
        >
          {lede}
        </p>
      )}
      <ContourLines
        animated
        className="mt-5 h-8 w-44 text-primary/30 [&_path]:stroke-current [&_path]:stroke-[1.5]"
      />
    </header>
  );
}
