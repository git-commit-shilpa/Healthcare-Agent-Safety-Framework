import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": {
        // 8000 unless the HASF launcher was told to use another backend port (HASF_BACKEND_PORT).
        target: `http://localhost:${process.env.HASF_BACKEND_PORT || 8000}`,
        changeOrigin: true,
      },
    },
  },
});
