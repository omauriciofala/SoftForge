// @vitest-environment node
import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const WEB_SRC_DIR = path.resolve(__dirname, "../..");

const AXIOS_CALL_RE =
  /AXIOS_INSTANCE\.(?:get|post|put|patch|delete|request)\s*(?:<[\s\S]*?>)?\s*\(\s*([`"'])([\s\S]*?)\1/g;

function collectSourceFiles(dir: string): string[] {
  const entries = fs.readdirSync(dir, { withFileTypes: true });
  const files: string[] = [];
  for (const entry of entries) {
    const fullPath = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "__tests__" || entry.name === "node_modules") continue;
      files.push(...collectSourceFiles(fullPath));
      continue;
    }
    if (!/\.(ts|tsx)$/.test(entry.name)) continue;
    if (/\.(test|spec)\.(ts|tsx)$/.test(entry.name)) continue;
    files.push(fullPath);
  }
  return files;
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function validateBaseHelper(content: string, helperName: string): boolean {
  const fnRe = new RegExp(
    `(?:function\\s+${escapeRegExp(helperName)}\\b|(?:const|let|var)\\s+${escapeRegExp(helperName)}\\s*=)[\\s\\S]{0,400}?["'\`](/api/v1/[^"'\`]*|/health[^"'\`]*)["'\`]`,
    "m"
  );
  return fnRe.test(content);
}

describe("Guardrail Global de Rotas HTTP (AXIOS_INSTANCE)", () => {
  it("todas as chamadas AXIOS_INSTANCE em apps/web/src usam /api/v1/ (ou /health / URL absoluta)", () => {
    const files = collectSourceFiles(WEB_SRC_DIR);
    expect(files.length).toBeGreaterThan(0);

    const violations: string[] = [];

    for (const filePath of files) {
      const content = fs.readFileSync(filePath, "utf-8");
      const relPath = path.relative(WEB_SRC_DIR, filePath);

      let match: RegExpExecArray | null;
      AXIOS_CALL_RE.lastIndex = 0;
      while ((match = AXIOS_CALL_RE.exec(content)) !== null) {
        const rawUrl = match[2].trim();
        const line = content.slice(0, match.index).split("\n").length;

        if (
          rawUrl.startsWith("/api/v1/") ||
          rawUrl === "/health" ||
          rawUrl.startsWith("/health?") ||
          rawUrl.startsWith("http://") ||
          rawUrl.startsWith("https://")
        ) {
          continue;
        }

        if (rawUrl.startsWith("${")) {
          const exprMatch = /^\$\{\s*([A-Za-z_$][\w$]*)\s*(?:\(|$|\}|\[)/.exec(rawUrl);
          const helperName = exprMatch?.[1];
          if (helperName && validateBaseHelper(content, helperName)) {
            continue;
          }
        }

        violations.push(`${relPath}:${line}: ${rawUrl}`);
      }
    }

    expect(violations).toEqual([]);
  });
});
