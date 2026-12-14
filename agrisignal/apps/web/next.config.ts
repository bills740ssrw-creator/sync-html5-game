import path from "node:path";
import { fileURLToPath } from "node:url";
import type { NextConfig } from "next";

const repoRoot = path.dirname(fileURLToPath(new URL("../../", import.meta.url)));

const nextConfig: NextConfig = {
  // Pin file tracing to this repository. Without this, Next.js walks up the
  // directory tree and can lock onto an unrelated ancestor lockfile (e.g. a
  // workspace in the user's home directory), which silently changes what gets
  // traced into the build output.
  outputFileTracingRoot: repoRoot,
  // The typed API client lives in the pnpm workspace as TypeScript source.
  transpilePackages: ["@agrisignal/api-client"],
  // `output: "standalone"` is intentionally NOT set: its file tracing creates
  // node_modules symlinks, which requires Windows Developer Mode / admin
  // rights and fails local Windows builds with EPERM. Inside Linux-based
  // Docker builds it would work; revisit when image size matters (see
  // infrastructure/docker/web.Dockerfile).
};

export default nextConfig;
