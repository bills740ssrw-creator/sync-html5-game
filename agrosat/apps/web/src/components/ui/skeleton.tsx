import * as React from "react";

import { cn } from "@/lib/utils";

/** A shimmer block for loading states. Purely decorative (aria-hidden). */
function Skeleton({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="skeleton"
      aria-hidden="true"
      className={cn("skeleton rounded-md", className)}
      {...props}
    />
  );
}

export { Skeleton };
