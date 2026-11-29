import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: /api is proxied to Django so the browser sees one origin (same as Render rewrite in staging).
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://localhost:8000" } },
});
