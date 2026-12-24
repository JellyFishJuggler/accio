import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev server proxies API and MCP calls to the local FastAPI app.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8013",
      "/mcp": "http://127.0.0.1:8013",
    },
  },
  build: { outDir: "dist", emptyOutDir: true },
});
