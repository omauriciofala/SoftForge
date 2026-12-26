import fs from "fs";
import path from "path";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv, type Plugin } from "vite";

function tablerIconsDirectImportPlugin(): Plugin {
  let iconMap: Map<string, string> | null = null;

  const getIconMap = (): Map<string, string> => {
    if (iconMap) return iconMap;
    iconMap = new Map<string, string>();
    const barrelPath = path.resolve(
      __dirname,
      "node_modules/@tabler/icons-react/dist/esm/tabler-icons-react.mjs"
    );
    if (!fs.existsSync(barrelPath)) return iconMap;
    const raw = fs.readFileSync(barrelPath, "utf8");
    const expRe = /export\s*\{([^}]+)\}\s*from\s*["']\.\/icons\/([^"']+)["']/g;
    let m: RegExpExecArray | null;
    while ((m = expRe.exec(raw)) !== null) {
      const file = m[2];
      for (const part of m[1].split(",")) {
        const aliasMatch = part.trim().match(/^default\s+as\s+([A-Za-z0-9_]+)$/);
        if (aliasMatch) {
          iconMap.set(aliasMatch[1], file);
        }
      }
    }
    return iconMap;
  };

  return {
    name: "sf-tabler-icons-direct-import",
    enforce: "pre",
    transform(code, id) {
      const cleanId = id.split("?")[0];
      if (
        cleanId.includes("/node_modules/") ||
        !/\.(?:tsx|ts|jsx|js)$/.test(cleanId) ||
        !code.includes("@tabler/icons-react")
      ) {
        return null;
      }

      const map = getIconMap();
      if (map.size === 0) return null;

      let changed = false;
      const rewritten = code.replace(
        /import\s+(type\s+)?\{([^}]+)\}\s*from\s*["']@tabler\/icons-react["']\s*;?/g,
        (fullMatch, isTypeOnly: string | undefined, specifiers: string) => {
          if (isTypeOnly) return fullMatch;

          const directLines: string[] = [];
          const typeSpecs: string[] = [];
          const fallbackSpecs: string[] = [];

          for (const rawPart of specifiers.split(",")) {
            const trimmed = rawPart.trim();
            if (!trimmed) continue;
            if (trimmed.startsWith("type ")) {
              typeSpecs.push(trimmed.slice(5).trim());
              continue;
            }
            const asMatch = trimmed.match(
              /^([A-Za-z0-9_]+)(?:\s+as\s+([A-Za-z0-9_]+))?$/
            );
            if (!asMatch) {
              fallbackSpecs.push(trimmed);
              continue;
            }
            const origName = asMatch[1];
            const localName = asMatch[2] || origName;
            const iconFile = map.get(origName);
            if (iconFile) {
              directLines.push(
                `import ${localName} from "@tabler/icons-react/dist/esm/icons/${iconFile}";`
              );
              changed = true;
            } else {
              fallbackSpecs.push(trimmed);
            }
          }

          if (!changed) return fullMatch;
          const out: string[] = [...directLines];
          if (typeSpecs.length > 0) {
            out.push(`import type { ${typeSpecs.join(", ")} } from "@tabler/icons-react";`);
          }
          if (fallbackSpecs.length > 0) {
            out.push(`import { ${fallbackSpecs.join(", ")} } from "@tabler/icons-react";`);
          }
          return out.join("\n");
        }
      );

      if (!changed) return null;
      return { code: rewritten, map: null };
    },
  };
}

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
      tablerIconsDirectImportPlugin(),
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
      // Só loopback por padrão; o container de dev expõe com `--host 0.0.0.0` (Dockerfile).
      host: "127.0.0.1",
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
