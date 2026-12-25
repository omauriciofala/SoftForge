import path from "path";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const envDir = path.resolve(__dirname, "../../");
  const env = loadEnv(mode, envDir, "");
  const targetApi = env.VITE_API_BASE_URL || "http://127.0.0.1:8002";
  const rawDesignFlag = String(
    process.env.VITE_DESIGN_MODE ?? env.VITE_DESIGN_MODE ?? ""
  )
    .trim()
    .toLowerCase();
  const isDevWorkspaceDir = /^dev2?[-.]/i.test(path.basename(envDir));
  const isDesignMode =
    rawDesignFlag === "true"
      ? true
      : rawDesignFlag === "false"
        ? false
        : isDevWorkspaceDir;

  return {
    plugins: [
      react(
        isDesignMode
          ? {
              babel: {
                plugins: [
                  path.resolve(__dirname, "./build/babel-plugin-sf-design-loc.cjs"),
                ],
              },
            }
          : undefined
      ),
    ],
    define: {
      __SF_DESIGN_MODE__: JSON.stringify(isDesignMode),
    },
    envDir,
    resolve: {
      alias: {
        "@": path.resolve(__dirname, "./src"),
      },
    },
    build: {
      minify: isDesignMode ? false : "esbuild",
      reportCompressedSize: !isDesignMode,
      rollupOptions: {
        output: {
          manualChunks(id) {
            if (!id.includes("node_modules")) return undefined;
            if (id.includes("pdfjs-dist")) {
            return "vendor-pdfjs";
          }
          if (id.includes("@xterm/")) {
              return "vendor-xterm";
            }
            if (id.includes("@tabler/icons-react")) {
              return "vendor-icons";
            }
            if (
              id.includes("@radix-ui/") ||
              id.includes("class-variance-authority") ||
              id.includes("clsx") ||
              id.includes("tailwind-merge")
            ) {
              return "vendor-ui";
            }
            if (id.includes("@tanstack/react-query") || id.includes("axios")) {
              return "vendor-query";
            }
            if (
              id.includes("/node_modules/react/") ||
              id.includes("/node_modules/react-dom/") ||
              id.includes("/node_modules/scheduler/")
            ) {
              return "vendor-react";
            }
            return undefined;
          },
        },
      },
    },
    server: {
      port: 5173,
      host: "0.0.0.0",
      // Em dev no agy1 o acesso chega via nginx (Traefik -> nginx -> web:5173)
      // com o Host do dominio publico; o Vite bloqueia Host desconhecido por
      // padrao (403). Listar explicitamente os hosts validos de dev.
      allowedHosts: [
        "dev-sf.redepronta.com",
        "dev-sf.agy1.redepronta.com",
        "dev-skills.redepronta.com",
        "skills.redepronta.com",
        "dev-skills.agy1.redepronta.com",
        "localhost",
      ],
      proxy: {
        "/api": {
          target: targetApi,
          changeOrigin: true,
          xfwd: true,
          ws: true,
        },
        "^/mcp(/.*)?$": {
          target: targetApi,
          changeOrigin: true,
          xfwd: true,
        },
        "^/health$": {
          target: targetApi,
          changeOrigin: true,
          xfwd: true,
        },
        "^/s/[^/?#]+": {
          target: targetApi,
          changeOrigin: true,
          xfwd: true,
        },
      },
    },
  };
});
