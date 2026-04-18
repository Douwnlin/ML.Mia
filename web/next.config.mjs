import nextPwa from "next-pwa";

const withPWA = nextPwa({
  dest: "public",
  register: true,
  skipWaiting: true,
  clientsClaim: true,
  cleanupOutdatedCaches: true,
  // OFF by default — stale SW/Workbox caches often cause “icons only, no Tailwind” in the browser.
  // Build with NEXT_ENABLE_PWA=1 when you explicitly want installable PWA + service worker.
  disable: process.env.NEXT_ENABLE_PWA !== "1",
  // Workbox default is 2 MiB; plotly.js + charts produce multi‑MB chunks.
  maximumFileSizeToCacheInBytes: 6 * 1024 * 1024,
});

/** @type {import('next').NextConfig} */
const nextConfig = {
  // Use `output: "standalone"` only for Docker images; it requires copying `.next/static` into
  // the standalone folder or CSS/JS will 404 and the UI looks unstyled (white page + default HTML).
  ...(process.env.NEXT_STANDALONE === "1" ? { output: "standalone" } : {}),
  experimental: {
    typedRoutes: true,
    // Smaller server/client bundles when importing from package barrels (tree-shake friendly).
    optimizePackageImports: ["framer-motion", "recharts", "react-plotly.js", "lightweight-charts"],
  },
  async headers() {
    return [
      {
        source: "/sw.js",
        headers: [{ key: "Cache-Control", value: "no-cache, no-store, must-revalidate" }],
      },
      {
        source: "/workbox-:hash*.js",
        headers: [{ key: "Cache-Control", value: "no-cache, no-store, must-revalidate" }],
      },
    ];
  },
};

export default withPWA(nextConfig);
