/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    // El backend permite este origen por CORS (FRONTEND_URL=http://localhost:5173).
    // Usa siempre "localhost", no "127.0.0.1": la cookie de sesión se comparte por nombre de host.
    host: "localhost",
    port: 5173,
    strictPort: true,
  },
  build: {
    chunkSizeWarningLimit: 900, // Mermaid se carga aparte, solo al mostrar un diagrama
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./src/pruebas/preparacion.ts"],
    css: false,
  },
});
