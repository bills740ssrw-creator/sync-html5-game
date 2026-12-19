import Link from "next/link";

import { ContourLines } from "@/components/contour";

export default function AuthLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <div className="mx-auto flex min-h-dvh w-full max-w-sm flex-col justify-center px-6 py-12">
      <Link href="/" className="mb-10 w-fit">
        <span className="font-display text-2xl tracking-tight">AgriSignal</span>
        <ContourLines className="mt-1 h-8 w-40 text-primary/35 [&_path]:stroke-current [&_path]:stroke-[1.5]" />
      </Link>
      {children}
    </div>
  );
}
