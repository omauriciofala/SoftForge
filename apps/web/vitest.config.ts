import path from "path";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  test: {
    environment: "jsdom",
    // Garante build de desenvolvimento do React DOM (act() disponível), independente
    // de NODE_ENV legado definido no shell/ambiente do agy1.
    env: { NODE_ENV: "test" },
    setupFiles: ["./src/test/setup.ts"],
    clearMocks: true,
    restoreMocks: true,
    testTimeout: 15000,
    minWorkers: 1,
    maxWorkers: 2,
  },
});
