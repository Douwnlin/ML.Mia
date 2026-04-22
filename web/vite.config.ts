import path from "node:path";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@mia/shared": path.resolve(__dirname, "../shared/src"),
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/sim": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/status": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/portfolio": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/decision": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/markets": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/health": { target: "http://127.0.0.1:8000", changeOrigin: true },
    },
  },
});
