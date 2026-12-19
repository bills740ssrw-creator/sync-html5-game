"use client";

/**
 * The authenticated application shell.
 *
 * Desktop: a quiet left rail. Mobile: a top bar with a scrollable nav. The
 * sign-out control and the user's name sit at the rail's foot, where a
 * ledger would keep the signature.
 */
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Flame, Sprout, Satellite, TriangleAlert, Waypoints } from "lucide-react";

import { useAuth } from "@/lib/auth";
import { ContourLines } from "@/components/contour";
import { Button } from "@/components/ui/button";

const NAV_ITEMS = [
  { href: "/dashboard", label: "Overview", icon: Waypoints },
  { href: "/farms", label: "Farms", icon: Sprout },
  { href: "/fires", label: "Fire watch", icon: Flame },
  { href: "/alerts", label: "Alerts", icon: TriangleAlert },
  { href: "/ingestion", label: "Data intake", icon: Satellite },
] as const;

function NavLink({ href, label, active }: { href: string; label: string; active: boolean }) {
  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      className={`rounded-md px-3 py-2 text-sm transition-colors hover:bg-secondary ${
        active ? "bg-secondary font-medium text-foreground" : "text-muted-foreground"
      }`}
    >
      {label}
    </Link>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { session, signOut } = useAuth();
  const user = session.kind === "authenticated" ? session.user : null;

  function handleSignOut() {
    signOut();
    router.replace("/login");
  }

  return (
    <div className="flex min-h-dvh flex-col md:flex-row">
      {/* Mobile top bar */}
      <header className="border-b border-border md:hidden">
        <div className="flex items-center justify-between px-4 py-3">
          <Link href="/dashboard" className="font-display text-lg">
            AgriSignal
          </Link>
          {user && (
            <Button variant="ghost" size="sm" onClick={handleSignOut}>
              Sign out
            </Button>
          )}
        </div>
        <nav aria-label="Primary" className="flex gap-1 overflow-x-auto px-2 pb-2">
          {NAV_ITEMS.map(({ href, label }) => (
            <NavLink
              key={href}
              href={href}
              label={label}
              active={pathname.startsWith(href)}
            />
          ))}
        </nav>
      </header>

      {/* Desktop rail */}
      <aside className="hidden w-60 shrink-0 flex-col justify-between border-r border-border px-4 py-6 md:flex">
        <div>
          <Link href="/dashboard" className="block px-3">
            <span className="font-display text-xl tracking-tight">AgriSignal</span>
            <ContourLines className="mt-2 h-8 w-32 text-primary/35 [&_path]:stroke-current [&_path]:stroke-[1.5]" />
          </Link>
          <nav aria-label="Primary" className="mt-8 flex flex-col gap-1">
            {NAV_ITEMS.map(({ href, label }) => (
              <NavLink
                key={href}
                href={href}
                label={label}
                active={pathname.startsWith(href)}
              />
            ))}
          </nav>
        </div>
        {user && (
          <div className="border-t border-border pt-4">
            <p className="truncate px-3 text-sm font-medium">{user.display_name}</p>
            <p className="truncate px-3 text-xs text-muted-foreground">{user.email}</p>
            <Button
              variant="ghost"
              size="sm"
              onClick={handleSignOut}
              className="mt-2 w-full justify-start px-3 text-muted-foreground"
            >
              Sign out
            </Button>
          </div>
        )}
      </aside>

      <main className="min-w-0 flex-1">
        <div className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6 md:py-10">{children}</div>
      </main>
    </div>
  );
}
