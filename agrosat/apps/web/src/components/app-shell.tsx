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
import {
  Flame,
  LogOut,
  Satellite,
  Sprout,
  TriangleAlert,
  Waypoints,
  type LucideIcon,
} from "lucide-react";

import { useAuth } from "@/lib/auth";
import { ContourLines } from "@/components/contour";
import { Button } from "@/components/ui/button";

const NAV_ITEMS: ReadonlyArray<{
  href: string;
  label: string;
  icon: LucideIcon;
}> = [
  { href: "/dashboard", label: "Overview", icon: Waypoints },
  { href: "/farms", label: "Farms", icon: Sprout },
  { href: "/fires", label: "Fire watch", icon: Flame },
  { href: "/alerts", label: "Alerts", icon: TriangleAlert },
  { href: "/ingestion", label: "Data intake", icon: Satellite },
];

function NavLink({
  href,
  label,
  icon: Icon,
  active,
}: {
  href: string;
  label: string;
  icon: LucideIcon;
  active: boolean;
}) {
  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      className={`group flex shrink-0 items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors duration-200 md:gap-3 ${
        active
          ? "bg-secondary font-medium text-foreground"
          : "text-muted-foreground hover:bg-secondary/60 hover:text-foreground"
      }`}
    >
      <Icon
        aria-hidden="true"
        className={`size-4 transition-colors duration-200 ${
          active ? "text-primary" : "text-muted-foreground group-hover:text-foreground"
        }`}
      />
      {label}
    </Link>
  );
}

function initials(name: string): string {
  const letters = name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
  return letters || "A";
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
      <header className="sticky top-0 z-20 border-b border-border bg-background md:hidden">
        <div className="flex items-center justify-between px-4 py-3">
          <Link href="/dashboard" className="font-display text-lg tracking-tight">
            AgroSat
          </Link>
          {user && (
            <Button variant="ghost" size="sm" onClick={handleSignOut}>
              <LogOut aria-hidden="true" className="size-4" />
              Sign out
            </Button>
          )}
        </div>
        <nav aria-label="Primary" className="flex gap-1 overflow-x-auto px-2 pb-2">
          {NAV_ITEMS.map(({ href, label, icon }) => (
            <NavLink
              key={href}
              href={href}
              label={label}
              icon={icon}
              active={pathname.startsWith(href)}
            />
          ))}
        </nav>
      </header>

      {/* Desktop rail */}
      <aside className="sticky top-0 hidden h-dvh w-64 shrink-0 flex-col justify-between border-r border-border px-4 py-6 md:flex">
        <div>
          <Link href="/dashboard" className="block px-3">
            <span className="font-display text-xl tracking-tight">AgroSat</span>
            <ContourLines
              animated
              className="mt-2 h-8 w-32 text-primary/35 [&_path]:stroke-current [&_path]:stroke-[1.5]"
            />
          </Link>
          <nav aria-label="Primary" className="mt-8 flex flex-col gap-1">
            {NAV_ITEMS.map(({ href, label, icon }) => (
              <NavLink
                key={href}
                href={href}
                label={label}
                icon={icon}
                active={pathname.startsWith(href)}
              />
            ))}
          </nav>
        </div>
        {user && (
          <div className="border-t border-border pt-4">
            <div className="flex items-center gap-3 px-2">
              <span
                aria-hidden="true"
                className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-medium text-primary"
              >
                {initials(user.display_name)}
              </span>
              <div className="min-w-0">
                <p className="truncate text-sm font-medium">{user.display_name}</p>
                <p className="truncate text-xs text-muted-foreground">{user.email}</p>
              </div>
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={handleSignOut}
              className="mt-2 w-full justify-start gap-2 px-3 text-muted-foreground"
            >
              <LogOut aria-hidden="true" className="size-4" />
              Sign out
            </Button>
          </div>
        )}
      </aside>

      <main className="min-w-0 flex-1">
        <div key={pathname} className="animate-fade-in mx-auto w-full max-w-5xl px-4 py-8 sm:px-6 md:py-10">
          {children}
        </div>
      </main>
    </div>
  );
}
