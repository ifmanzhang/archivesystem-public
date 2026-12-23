import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => ({
  plugins: [react()],
  build: {
    manifest: true,
    rollupOptions: {
      output: {
        // React is shared by the shell and lazy feature slices. Keeping it in a
        // stable vendor chunk prevents either side from absorbing the runtime.
        manualChunks: {
          "react-vendor": ["react", "react-dom", "react-dom/client"],
        },
      },
    },
  },
  server: {
    host: "127.0.0.1",
    port: mode === "e2e" ? 5174 : 5173,
    strictPort: true,
    ...(mode === "e2e"
      ? {}
      : {
          proxy: {
            "/api": "http://127.0.0.1:8001",
          },
        }),
  },
}));
