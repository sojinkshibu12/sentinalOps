import { shopLive } from "./shopLive";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { resolve } from "node:path";
import { readFileSync } from "node:fs";
const proxy = {
  "/api": {
    target: process.env.INCIDENT_API || "http://127.0.0.1:8080",
    changeOrigin: true,
  },
};
const server = { host: "127.0.0.1", port: 5173, strictPort: true, proxy };
const evaluation = resolve("../ml/evaluation/day13.json");
export default defineConfig({
  plugins: [
    react(),
    {
      name: "local-shop-live",
      configureServer(server) {
        server.middlewares.use(shopLive);
      },
      configurePreviewServer(server) {
        server.middlewares.use(shopLive);
      },
    },
  ],
  define: { __EVALUATION__: readFileSync(evaluation, "utf8") },
  server,
  preview: server,
});
