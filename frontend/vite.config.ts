import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  // Mermaid ships large layout engines that load only when a diagram is shown
  build: { chunkSizeWarningLimit: 1600 },
  server: {
    port: 3000,
    // The sample workflows live in the repository-level data folder
    fs: { allow: [".."] },
    proxy: Object.fromEntries(
      ["/workflows", "/reports", "/policy", "/audit", "/health", "/assessments"].map((path) => [
        path,
        { target: BACKEND_URL, changeOrigin: true },
      ])
    ),
  },
});
