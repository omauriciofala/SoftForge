#!/usr/bin/env node
/**
 * design_codemod_swap.mjs
 * Codemod AST determinístico para substituição de tags HTML legadas por componentes
 * canônicos de `@/components/ui/*` (ADR-0024 / Fase 2).
 *
 * Entrada JSON (stdin ou --input-file):
 * {
 *   "repoRoot": "/var/www/dev2-sf.redepronta.com",
 *   "dryRun": true | false,
 *   "items": [
 *     {
 *       "loc": "src/features/foo/FooView.tsx:42:8",
 *       "targetComponent": "Button" | "Input" | "ClearableInput" | "SearchableSelect"
 *     }
 *   ]
 * }
 */

import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const requireFromWeb = createRequire(
  new URL("../../apps/web/package.json", import.meta.url)
);
const requireFromVite = createRequire(
  requireFromWeb.resolve("vite/package.json")
);
const parser = requireFromWeb("@babel/parser");
const traverseModule = requireFromWeb("@babel/traverse");
const traverse = traverseModule.default || traverseModule;
const esbuild = requireFromVite("esbuild");

const COMPONENT_IMPORTS = {
  Button: { importPath: "@/components/ui/button", namedExport: "Button" },
  Input: { importPath: "@/components/ui/input", namedExport: "Input" },
  ClearableInput: { importPath: "@/components/ui/clearable-input", namedExport: "ClearableInput" },
  SearchableSelect: { importPath: "@/components/ui/searchable-select", namedExport: "SearchableSelect" },
};

const COMPLEX_INPUT_TYPES = new Set([
  "checkbox",
  "radio",
  "file",
  "hidden",
  "range",
  "color",
  "date",
  "datetime-local",
  "time",
  "month",
  "week",
]);

function parseLoc(rawLoc) {
  if (typeof rawLoc !== "string") {
    throw new Error("Coordenada 'loc' inválida.");
  }
  const match = rawLoc.match(/^(.+):(\d+):(\d+)$/);
  if (!match) {
    throw new Error(`Formato de coordenada 'loc' inválido: ${rawLoc}`);
  }
  return {
    relPath: match[1].replace(/\\/g, "/").replace(/^\/+/, ""),
    line: Number.parseInt(match[2], 10),
    column: Number.parseInt(match[3], 10),
  };
}

function resolveSafeSourceFile(repoRoot, relPath) {
  if (!relPath.startsWith("src/") || relPath.includes("..") || path.isAbsolute(relPath)) {
    throw new Error(`Caminho fora de apps/web/src/ rejeitado: ${relPath}`);
  }
  const webRoot = fs.realpathSync(path.resolve(repoRoot, "apps/web"));
  const srcRoot = fs.realpathSync(path.resolve(webRoot, "src"));
  const candidate = path.resolve(webRoot, relPath);
  if (!fs.existsSync(candidate)) {
    throw new Error(`Arquivo não encontrado: ${relPath}`);
  }
  const realCandidate = fs.realpathSync(candidate);
  if (realCandidate !== srcRoot && !realCandidate.startsWith(srcRoot + path.sep)) {
    throw new Error(`Symlink ou caminho fora de apps/web/src/ bloqueado: ${relPath}`);
  }
  return {
    absPath: realCandidate,
    normalizedRel: path.relative(webRoot, realCandidate).replace(/\\/g, "/"),
  };
}

function parseTsx(source, filename) {
  return parser.parse(source, {
    sourceType: "module",
    sourceFilename: filename,
    plugins: ["typescript", "jsx", "decorators-legacy"],
  });
}

function getTagName(nameNode) {
  if (!nameNode) return "";
  if (nameNode.type === "JSXIdentifier") return nameNode.name;
  return "";
}

function getAttr(opening, attrName) {
  for (const attr of opening.attributes || []) {
    if (attr.type === "JSXAttribute" && attr.name?.type === "JSXIdentifier" && attr.name.name === attrName) {
      return attr;
    }
  }
  return null;
}

function extractStaticString(attr) {
  if (!attr || !attr.value) return null;
  if (attr.value.type === "StringLiteral") return attr.value.value;
  if (
    attr.value.type === "JSXExpressionContainer" &&
    attr.value.expression?.type === "StringLiteral"
  ) {
    return attr.value.expression.value;
  }
  return null;
}

function hasSpreadOrRef(opening) {
  for (const attr of opening.attributes || []) {
    if (attr.type === "JSXSpreadAttribute") return true;
    if (attr.type === "JSXAttribute" && attr.name?.type === "JSXIdentifier" && attr.name.name === "ref") {
      return true;
    }
  }
  return false;
}

function findMatchingElement(ast, line, column) {
  let exact = null;
  let fallback = null;
  traverse(ast, {
    JSXElement(nodePath) {
      const openLoc = nodePath.node.openingElement?.loc?.start;
      if (!openLoc) return;
      if (openLoc.line === line && openLoc.column === column) {
        exact = nodePath.node;
        nodePath.stop();
        return;
      }
      if (openLoc.line === line && fallback === null) {
        fallback = nodePath.node;
      }
    },
  });
  return exact || fallback;
}

function buildSelectSwapPatch(element, source, loc) {
  const opening = element.openingElement;
  if (hasSpreadOrRef(opening) || getAttr(opening, "multiple")) {
    throw new Error(
      `COMPLEX_SWAP_REQUIRES_DEVTASK: <select> em ${loc} possui ref, spread ou multiple.`
    );
  }
  const nonEmptyChildren = (element.children || []).filter(
    (c) => !(c.type === "JSXText" && c.value.trim() === "")
  );
  if (
    nonEmptyChildren.length === 0 ||
    !nonEmptyChildren.every(
      (c) => c.type === "JSXElement" && getTagName(c.openingElement.name) === "option"
    )
  ) {
    throw new Error(
      `COMPLEX_SWAP_REQUIRES_DEVTASK: <select> em ${loc} possui opções dinâmicas e requer DevTask.`
    );
  }

  const options = [];
  for (const opt of nonEmptyChildren) {
    const valAttr = getAttr(opt.openingElement, "value");
    const optVal = extractStaticString(valAttr);
    const labelText = (opt.children || [])
      .map((ch) => (ch.type === "JSXText" ? ch.value : ""))
      .join(" ")
      .replace(/\s+/g, " ")
      .trim();
    if (optVal === null) {
      throw new Error(
        `COMPLEX_SWAP_REQUIRES_DEVTASK: <option> sem value estático em ${loc}.`
      );
    }
    options.push({ value: optVal, label: labelText || optVal });
  }

  const preservedAttrs = [];
  for (const attr of opening.attributes || []) {
    if (attr.type !== "JSXAttribute" || attr.name?.type !== "JSXIdentifier") continue;
    const name = attr.name.name;
    if (name === "onChange") {
      const rawExpr = source.slice(attr.value.start, attr.value.end);
      // Converte `{(e) => fn(e.target.value)}` ou `{e => fn(e.target.value)}`
      const arrowMatch = rawExpr.match(
        /^\{\s*\(?(\w+)\)?\s*=>\s*([\s\S]+?)\s*\}$/
      );
      if (!arrowMatch) {
        throw new Error(
          `COMPLEX_SWAP_REQUIRES_DEVTASK: onChange do <select> em ${loc} não é arrow simples.`
        );
      }
      const paramName = arrowMatch[1];
      const bodyExpr = arrowMatch[2];
      const valueAccessRe = new RegExp(`\\b${paramName}\\.(?:target|currentTarget)\\.value\\b`, "g");
      if (!valueAccessRe.test(bodyExpr)) {
        throw new Error(
          `COMPLEX_SWAP_REQUIRES_DEVTASK: onChange do <select> em ${loc} não usa ${paramName}.target.value.`
        );
      }
      const convertedBody = bodyExpr.replace(valueAccessRe, "val");
      preservedAttrs.push(`onChange={(val) => ${convertedBody}}`);
    } else if (["value", "disabled", "className", "aria-label"].includes(name)) {
      preservedAttrs.push(source.slice(attr.start, attr.end));
    }
  }

  const optionsLiteral = JSON.stringify(options);
  const attrStr = preservedAttrs.length > 0 ? " " + preservedAttrs.join(" ") : "";
  return [
    {
      start: element.start,
      end: element.end,
      replacement: `<SearchableSelect options={${optionsLiteral}}${attrStr} />`,
    },
  ];
}

function buildSwapPatches(element, source, targetComponent, loc) {
  const opening = element.openingElement;
  const tagName = getTagName(opening.name);

  if (tagName === "table") {
    throw new Error(
      `COMPLEX_SWAP_REQUIRES_DEVTASK: <table> em ${loc} exige adaptação de colunas via DevTask.`
    );
  }

  if (targetComponent === "SearchableSelect") {
    if (tagName !== "select") {
      throw new Error(`Tag <${tagName}> em ${loc} não pode ser trocada por SearchableSelect.`);
    }
    return buildSelectSwapPatch(element, source, loc);
  }

  if (hasSpreadOrRef(opening)) {
    throw new Error(
      `COMPLEX_SWAP_REQUIRES_DEVTASK: <${tagName}> em ${loc} possui ref ou spread e requer DevTask.`
    );
  }

  if (tagName === "input") {
    if (targetComponent !== "ClearableInput" && targetComponent !== "Input") {
      throw new Error(`Alvo incompatível '${targetComponent}' para <input> em ${loc}.`);
    }
    const typeVal = (extractStaticString(getAttr(opening, "type")) || "text").toLowerCase();
    if (COMPLEX_INPUT_TYPES.has(typeVal)) {
      throw new Error(
        `COMPLEX_SWAP_REQUIRES_DEVTASK: <input type="${typeVal}"> em ${loc} requer DevTask.`
      );
    }
    const patches = [
      {
        start: opening.name.start,
        end: opening.name.end,
        replacement: targetComponent,
      },
    ];
    if (element.closingElement) {
      patches.push({
        start: element.closingElement.name.start,
        end: element.closingElement.name.end,
        replacement: targetComponent,
      });
    }
    return patches;
  }

  if (tagName === "button") {
    if (targetComponent !== "Button") {
      throw new Error(`Alvo incompatível '${targetComponent}' para <button> em ${loc}.`);
    }
    const roleVal = extractStaticString(getAttr(opening, "role"));
    if (roleVal && roleVal !== "button") {
      throw new Error(
        `COMPLEX_SWAP_REQUIRES_DEVTASK: <button role="${roleVal}"> em ${loc} requer DevTask.`
      );
    }
    const patches = [
      {
        start: opening.name.start,
        end: opening.name.end,
        replacement: "Button",
      },
    ];
    if (element.closingElement) {
      patches.push({
        start: element.closingElement.name.start,
        end: element.closingElement.name.end,
        replacement: "Button",
      });
    }
    return patches;
  }

  throw new Error(
    `COMPLEX_SWAP_REQUIRES_DEVTASK: elemento <${tagName}> em ${loc} não é elegível para troca direta.`
  );
}

function buildImportPatch(ast, source, requiredComponents) {
  const existingByPath = new Map();
  let lastImportEnd = 0;

  for (const stmt of ast.program.body) {
    if (stmt.type === "ImportDeclaration") {
      lastImportEnd = Math.max(lastImportEnd, stmt.end);
      const srcVal = stmt.source.value;
      const specifiers = new Set();
      for (const spec of stmt.specifiers || []) {
        if (spec.type === "ImportSpecifier" && spec.imported?.type === "Identifier") {
          specifiers.add(spec.imported.name);
        }
      }
      existingByPath.set(srcVal, { node: stmt, specifiers });
    }
  }

  const patches = [];
  const newLines = [];

  for (const compName of requiredComponents) {
    const info = COMPONENT_IMPORTS[compName];
    if (!info) continue;
    const existing = existingByPath.get(info.importPath);
    if (existing) {
      if (existing.specifiers.has(info.namedExport)) {
        continue;
      }
      const rawImport = source.slice(existing.node.start, existing.node.end);
      const braceIdx = rawImport.lastIndexOf("}");
      if (braceIdx !== -1) {
        const beforeBrace = rawImport.slice(0, braceIdx).trimEnd();
        const needsComma = !beforeBrace.endsWith("{") && !beforeBrace.endsWith(",");
        const updatedImport =
          beforeBrace + (needsComma ? ", " : " ") + info.namedExport + " " + rawImport.slice(braceIdx);
        patches.push({
          start: existing.node.start,
          end: existing.node.end,
          replacement: updatedImport,
        });
        continue;
      }
    }
    newLines.push(`import { ${info.namedExport} } from "${info.importPath}";`);
  }

  if (newLines.length > 0) {
    const insertText = (lastImportEnd > 0 ? "\n" : "") + newLines.join("\n") + (lastImportEnd > 0 ? "" : "\n");
    patches.push({
      start: lastImportEnd,
      end: lastImportEnd,
      replacement: insertText,
    });
  }

  return patches;
}

function buildUnifiedDiff(relPath, before, after) {
  const oldLines = before.split("\n");
  const newLines = after.split("\n");
  const maxLen = Math.max(oldLines.length, newLines.length);
  const hunks = [];

  let i = 0;
  while (i < maxLen) {
    if (oldLines[i] === newLines[i]) {
      i += 1;
      continue;
    }
    const start = Math.max(0, i - 2);
    let end = i;
    while (end < maxLen && oldLines[end] !== newLines[end]) {
      end += 1;
    }
    const ctxEnd = Math.min(maxLen, end + 2);
    const hunkLines = [`@@ -${start + 1},${ctxEnd - start} +${start + 1},${ctxEnd - start} @@`];
    for (let idx = start; idx < ctxEnd; idx += 1) {
      const o = oldLines[idx];
      const n = newLines[idx];
      if (o === n) {
        if (o !== undefined) hunkLines.push(` ${o}`);
      } else {
        if (o !== undefined) hunkLines.push(`-${o}`);
        if (n !== undefined) hunkLines.push(`+${n}`);
      }
    }
    hunks.push(hunkLines.join("\n"));
    i = ctxEnd;
  }
  if (hunks.length === 0) return "";
  return [`--- a/apps/web/${relPath}`, `+++ b/apps/web/${relPath}`, ...hunks].join("\n");
}

export function runCodemodSwap(payload) {
  const repoRoot = payload.repoRoot;
  const dryRun = Boolean(payload.dryRun);
  const items = Array.isArray(payload.items) ? payload.items : [];

  if (!repoRoot || typeof repoRoot !== "string") {
    throw new Error("Campo obrigatório 'repoRoot' ausente.");
  }
  if (items.length === 0) {
    throw new Error("Lista 'items' vazia.");
  }

  const byFile = new Map();
  for (const item of items) {
    const targetComponent = String(item.targetComponent || "").trim();
    if (!COMPONENT_IMPORTS[targetComponent]) {
      throw new Error(`Componente alvo não suportado: ${targetComponent}`);
    }
    const { relPath, line, column } = parseLoc(item.loc);
    const { absPath, normalizedRel } = resolveSafeSourceFile(repoRoot, relPath);
    if (!byFile.has(absPath)) {
      byFile.set(absPath, { normalizedRel, items: [] });
    }
    byFile.get(absPath).items.push({ ...item, targetComponent, line, column });
  }

  const plannedWrites = [];
  const diffs = [];
  const touchedFiles = [];

  for (const [absPath, group] of byFile.entries()) {
    const original = fs.readFileSync(absPath, "utf8");
    const ast = parseTsx(original, group.normalizedRel);
    const patches = [];
    const requiredComponents = new Set();

    for (const item of group.items) {
      const element = findMatchingElement(ast, item.line, item.column);
      if (!element) {
        throw new Error(`NODE_NOT_FOUND: elemento JSX não encontrado em ${item.loc}.`);
      }
      const elPatches = buildSwapPatches(element, original, item.targetComponent, item.loc);
      patches.push(...elPatches);
      requiredComponents.add(item.targetComponent);
    }

    patches.push(...buildImportPatch(ast, original, requiredComponents));

    patches.sort((a, b) => b.start - a.start || b.end - a.end);
    for (let idx = 1; idx < patches.length; idx += 1) {
      if (patches[idx].end > patches[idx - 1].start) {
        throw new Error(
          `OVERLAPPING_SWAPS: duas substituições sobrepostas em ${group.normalizedRel}.`
        );
      }
    }

    let updated = original;
    for (const p of patches) {
      updated = updated.slice(0, p.start) + p.replacement + updated.slice(p.end);
    }

    if (updated === original) continue;

    try {
      parseTsx(updated, group.normalizedRel);
      esbuild.transformSync(updated, {
        loader: "tsx",
        jsx: "automatic",
        sourcefile: group.normalizedRel,
      });
    } catch (syntaxErr) {
      throw new Error(
        `SYNTAX_VALIDATION_FAILED em ${group.normalizedRel}: ${syntaxErr.message}`
      );
    }

    const fileDiff = buildUnifiedDiff(group.normalizedRel, original, updated);
    if (fileDiff) diffs.push(fileDiff);
    touchedFiles.push(`apps/web/${group.normalizedRel}`);
    plannedWrites.push({ absPath, updated });
  }

  if (!dryRun) {
    for (const item of plannedWrites) {
      fs.writeFileSync(item.absPath, item.updated, "utf8");
    }
  }

  return {
    ok: true,
    dryRun,
    touchedFiles,
    diff: diffs.join("\n\n"),
    swappedCount: items.length,
  };
}

async function readStdin() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  return Buffer.concat(chunks).toString("utf8");
}

async function main() {
  try {
    let raw = "";
    const inputIdx = process.argv.indexOf("--input-file");
    if (inputIdx !== -1 && process.argv[inputIdx + 1]) {
      raw = fs.readFileSync(process.argv[inputIdx + 1], "utf8");
    } else {
      raw = await readStdin();
    }
    const payload = JSON.parse(raw || "{}");
    const result = runCodemodSwap(payload);
    process.stdout.write(JSON.stringify(result) + "\n");
  } catch (err) {
    process.stdout.write(
      JSON.stringify({
        ok: false,
        error: err instanceof Error ? err.message : String(err),
      }) + "\n"
    );
    process.exitCode = 1;
  }
}

if (import.meta.url === `file://${process.argv[1]}`) {
  main();
}
