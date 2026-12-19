import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Built assets are served same-origin by FastAPI under /assets.
export default defineConfig({
  plugins: [react()],
  build: { outDir: "dist", assetsDir: "assets", sourcemap: false },
  server: {
    proxy: {
      "/v1": "http://127.0.0.1:8000",
      "/health": "http://127.0.0.1:8000",
    },
  },
});
