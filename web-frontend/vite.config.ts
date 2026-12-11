import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
      "/_planner": {
        target: "http://127.0.0.1:8501",
        changeOrigin: true,
        ws: true,
      },
    },
  },
});
