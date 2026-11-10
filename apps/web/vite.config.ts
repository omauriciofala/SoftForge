import path from "path";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const envDir = path.resolve(__dirname, "../../");
  const env = loadEnv(mode, envDir, "");
  const targetApi = env.VITE_API_BASE_URL || "http://127.0.0.1:8002";

  return {
    plugins: [react()],
    envDir,
    resolve: {
      alias: {
        "@": path.resolve(__dirname, "./src"),
      },
    },
    server: {
      port: 5173,
      host: "0.0.0.0",
      // Em dev no agy1 o acesso chega via nginx (Traefik -> nginx -> web:5173)
      // com o Host do dominio publico; o Vite bloqueia Host desconhecido por
      // padrao (403). Listar explicitamente os hosts validos de dev.
      allowedHosts: ["dev-softforge.redepronta.com", "dev-softforge.agy1.redepronta.com", "localhost"],
      proxy: {
        "/api": {
          target: targetApi,
          changeOrigin: true,
          ws: true,
        },
      },
    },
  };
});
