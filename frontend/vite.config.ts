import { defineConfig, type ProxyOptions } from "vite";
import react from "@vitejs/plugin-react";

const BACKEND_TARGET = process.env.VITE_BACKEND_TARGET || "http://127.0.0.1:8000";

function makeProxy(target: string): ProxyOptions {
  return {
    target,
    changeOrigin: true,
    configure: (proxy) => {
      proxy.on("error", (err, _req, res) => {
        if (res && "writeHead" in res && !res.headersSent) {
          res.writeHead(502, { "Content-Type": "application/json" });
          res.end(
            JSON.stringify({
              error: `Cannot connect to Twiggy Genie backend at ${target} (${err.message}). Start uvicorn from backend/ with: uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`,
              code: "BACKEND_UNREACHABLE",
              details: { target, reason: err.message },
            })
          );
        }
      });
    },
  };
}

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": makeProxy(BACKEND_TARGET),
      "/health": makeProxy(BACKEND_TARGET),
      "/mcp": makeProxy(BACKEND_TARGET),
    },
  },
});
