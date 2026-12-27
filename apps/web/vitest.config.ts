import fs from "fs";
import path from "path";
import react from "@vitejs/plugin-react";
import { type Plugin } from "vite";
import { defineConfig } from "vitest/config";

function tablerIconsFastMockPlugin(): Plugin {
  const virtualId = "\0virtual:tabler-icons-mock";
  let cachedCode: string | null = null;

  return {
    name: "tabler-icons-fast-mock",
    enforce: "pre",
    resolveId(source) {
      if (source === "@tabler/icons-react") {
        return virtualId;
      }
      return null;
    },
    load(id) {
      if (id !== virtualId) {
        return null;
      }
      if (cachedCode) {
        return cachedCode;
      }
      const entryPath = path.resolve(
        __dirname,
        "node_modules/@tabler/icons-react/dist/esm/tabler-icons-react.mjs",
      );
      const mockHelperPath = path
        .resolve(__dirname, "./src/test/tabler-icons-mock.tsx")
        .replace(/\\/g, "/");
      const raw = fs.readFileSync(entryPath, "utf8");
      const lines = [
        `import { createTablerIcon } from ${JSON.stringify(mockHelperPath)};`,
        `export const icons = {};`,
        `export const iconsList = [];`,
        `export function createReactComponent(_t, _name, iconName) { return createTablerIcon(iconName || _name || "IconMock"); }`,
        `const M = createTablerIcon("TablerIcon");`,
      ];
      const exportRegex = /\bdefault\s+as\s+(Icon[A-Za-z0-9_]+)\b/g;
      const seen = new Set<string>();
      const aliases: string[] = [];
      let m: RegExpExecArray | null;
      while ((m = exportRegex.exec(raw)) !== null) {
        const iconName = m[1];
        if (!seen.has(iconName)) {
          seen.add(iconName);
          aliases.push(`M as ${iconName}`);
        }
      }
      if (aliases.length > 0) {
        lines.push(`export { ${aliases.join(", ")} };`);
      }
      cachedCode = lines.join("\n");
      return cachedCode;
    },
  };
}

export default defineConfig({
  plugins: [tablerIconsFastMockPlugin(), react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  test: {
    environment: "happy-dom",
    pool: "threads",
    // Garante build de desenvolvimento do React DOM (act() disponível), independente
    // de NODE_ENV legado definido no shell/ambiente do agy1.
    // A flag da stack de desenvolvimento não pode vazar do container para os testes.
    env: { NODE_ENV: "test", VITE_SOFTFORGE_STACK: "" },
    setupFiles: ["./src/test/setup.ts"],
    // Requisições abortadas no teardown ainda logam; sem isto o Vitest 4 falha a suíte
    // com "Closing rpc while onUserConsoleLog was pending" mesmo com 100% aprovado.
    disableConsoleIntercept: true,
    clearMocks: true,
    restoreMocks: true,
    testTimeout: 15000,
    minWorkers: 1,
    maxWorkers: 5,
  },
});
