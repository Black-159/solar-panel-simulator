import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // `npm run dev` only; the normal start serves the built files from FastAPI.
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
  // Plotly is one 1 MB library. The app is local, so splitting it gains nothing.
  build: { chunkSizeWarningLimit: 1600 },
});
