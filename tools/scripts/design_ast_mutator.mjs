#!/usr/bin/env node
/**
 * design_ast_mutator.mjs
 * Mutador AST cirúrgico para o Modo Design (ADR-0024 / Fase 1).
 *
 * Usa `@babel/parser` + `@babel/traverse` já instalados em `apps/web/node_modules`,
 * aplicando substituições apenas nos offsets `[start, end]` exatos dos nós JSX
 * (preservando 100% da formatação, comentários e linhas em branco ao redor) e
 * re-validando a sintaxe TSX antes de gravar qualquer arquivo.
 *
 * Entrada JSON (stdin ou --input-file):
 * {
 *   "repoRoot": "/var/www/dev-sf.redepronta.com",
 *   "dryRun": false,
 *   "mutations": [
 *     {
 *       "loc": "src/features/foo/FooView.tsx:42:8",
 *       "kind": "text" | "prop" | "grid_span",
 *       "propName": "placeholder",
 *       "expectedOriginal": "Buscar...",
 *       "newValue": "Filtrar..."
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

const ALLOWED_STRING_PROPS = new Set([
  "label",
  "title",
  "subtitle",
  "placeholder",
  "searchPlaceholder",
  "primaryActionLabel",
  "actionLabel",
  "emptyMessage",
  "emptyTitle",
  "emptyDescription",
  "description",
  "variant",
  "size",
  "className",
  "containerClassName",
  "triggerClassName",
  "aria-label",
]);

const ALLOWED_BOOLEAN_PROPS = new Set([
  "required",
  "uppercase",
  "clearable",
  "disabled",
]);

const ALLOWED_NUMBER_PROPS = new Set(["cols"]);

const COL_SPAN_TOKEN_RE = /\b(?:(?:sm|md|lg|xl):)?col-span-(?:1[0-2]|[1-9]|full)\b/g;

function normalizeWhitespace(value) {
  return String(value ?? "")
    .replace(/\s+/g, " ")
    .trim();
}

function parseLoc(rawLoc) {
  if (typeof rawLoc !== "string") {
    throw new Error("Coordenada 'loc' inválida.");
  }
  const match = rawLoc.match(/^(.+):(\d+):(\d+)$/);
  if (!match) {
    throw new Error(`Formato de coordenada 'loc' inválido: ${rawLoc}`);
  }
  const relPath = match[1].replace(/\\/g, "/").replace(/^\/+/, "");
  const line = Number.parseInt(match[2], 10);
  const column = Number.parseInt(match[3], 10);
  if (!Number.isInteger(line) || line < 1 || !Number.isInteger(column) || column < 0) {
    throw new Error(`Linha/coluna inválida em 'loc': ${rawLoc}`);
  }
  return { relPath, line, column };
}

function resolveSafeSourceFile(repoRoot, relPath) {
  if (
    !relPath.startsWith("src/") ||
    relPath.includes("..") ||
    path.isAbsolute(relPath)
  ) {
    throw new Error(`Caminho fora de apps/web/src/ rejeitado: ${relPath}`);
  }
  const webRoot = fs.realpathSync(path.resolve(repoRoot, "apps/web"));
  const srcRoot = fs.realpathSync(path.resolve(webRoot, "src"));
  const candidate = path.resolve(webRoot, relPath);
  if (!fs.existsSync(candidate)) {
    throw new Error(`Arquivo não encontrado: ${relPath}`);
  }
  const realCandidate = fs.realpathSync(candidate);
  if (
    realCandidate !== srcRoot &&
    !realCandidate.startsWith(srcRoot + path.sep)
  ) {
    throw new Error(`Symlink ou caminho fora de apps/web/src/ bloqueado: ${relPath}`);
  }
  return { absPath: realCandidate, normalizedRel: path.relative(webRoot, realCandidate).replace(/\\/g, "/") };
}

function parseTsx(source, filename) {
  return parser.parse(source, {
    sourceType: "module",
    sourceFilename: filename,
    plugins: ["typescript", "jsx", "decorators-legacy"],
  });
}

function formatJsxTextReplacement(newValue, leadingSpace, trailingSpace) {
  const str = String(newValue ?? "");
  const needsJsxExpr =
    /[{}<>]/.test(str) ||
    /^\s|\s$/.test(str) ||
    str.includes("\n") ||
    str.length === 0;
  if (needsJsxExpr) {
    return `${leadingSpace}{${JSON.stringify(str)}}${trailingSpace}`;
  }
  return `${leadingSpace}${str}${trailingSpace}`;
}

function isStaticTextChild(child) {
  if (child.type === "JSXText") return true;
  if (child.type === "JSXExpressionContainer") {
    const expr = child.expression;
    return (
      expr.type === "StringLiteral" ||
      expr.type === "NumericLiteral" ||
      expr.type === "JSXEmptyExpression"
    );
  }
  return false;
}

function hasDynamicExpressionChild(children) {
  for (const child of children) {
    if (child.type === "JSXExpressionContainer") {
      const expr = child.expression;
      if (
        expr.type !== "StringLiteral" &&
        expr.type !== "NumericLiteral" &&
        expr.type !== "JSXEmptyExpression"
      ) {
        return true;
      }
    }
  }
  return false;
}

function extractStaticChildText(children) {
  const parts = [];
  for (const child of children) {
    if (child.type === "JSXText") {
      parts.push(child.value);
    } else if (child.type === "JSXExpressionContainer") {
      if (child.expression.type === "StringLiteral") {
        parts.push(child.expression.value);
      } else if (child.expression.type === "NumericLiteral") {
        parts.push(String(child.expression.value));
      }
    }
  }
  return normalizeWhitespace(parts.join(""));
}

function findMatchingElement(ast, line, column) {
  let exactMatch = null;
  let sameLineFallback = null;
  traverse(ast, {
    JSXElement(nodePath) {
      const openLoc = nodePath.node.openingElement?.loc?.start;
      if (!openLoc) return;
      if (openLoc.line === line && openLoc.column === column) {
        exactMatch = nodePath.node;
        nodePath.stop();
        return;
      }
      if (openLoc.line === line && sameLineFallback === null) {
        sameLineFallback = nodePath.node;
      }
    },
  });
  return exactMatch || sameLineFallback;
}

function findAttribute(openingElement, propName) {
  for (const attr of openingElement.attributes || []) {
    if (attr.type === "JSXAttribute" && attr.name) {
      const name =
        attr.name.type === "JSXIdentifier"
          ? attr.name.name
          : attr.name.type === "JSXNamespacedName"
            ? `${attr.name.namespace.name}:${attr.name.name.name}`
            : null;
      if (name === propName) return attr;
    }
  }
  return null;
}

function extractStaticAttrString(attr) {
  if (!attr || !attr.value) return null;
  if (attr.value.type === "StringLiteral") return attr.value.value;
  if (
    attr.value.type === "JSXExpressionContainer" &&
    attr.value.expression.type === "StringLiteral"
  ) {
    return attr.value.expression.value;
  }
  return null;
}

function computeInsertOffset(openingElement, source) {
  // Insere antes do fechamento `>` ou `/>` da tag de abertura
  const end = openingElement.end;
  if (openingElement.selfClosing) {
    const idx = source.lastIndexOf("/>", end);
    return idx >= openingElement.start ? idx : end - 2;
  }
  const idx = source.lastIndexOf(">", end);
  return idx >= openingElement.start ? idx : end - 1;
}

function buildTextPatch(element, source, mutation) {
  const children = element.children || [];
  if (hasDynamicExpressionChild(children)) {
    throw new Error(
      `DYNAMIC_EXPRESSION_PROTECTED: elemento em ${mutation.loc} contém expressão dinâmica e não pode ser sobrescrito como texto estático.`
    );
  }

  const nonTrivialStatic = children.filter((child) => {
    if (!isStaticTextChild(child)) return false;
    if (child.type === "JSXText") return child.value.trim().length > 0;
    if (child.type === "JSXExpressionContainer") {
      return child.expression.type !== "JSXEmptyExpression";
    }
    return false;
  });

  if (nonTrivialStatic.length === 0) {
    throw new Error(
      `TEXT_NODE_NOT_FOUND: nenhum nó de texto estático encontrado em ${mutation.loc}.`
    );
  }

  const currentText = extractStaticChildText(nonTrivialStatic);
  if (
    mutation.expectedOriginal !== undefined &&
    mutation.expectedOriginal !== null &&
    String(mutation.expectedOriginal).trim() !== ""
  ) {
    const expectedNorm = normalizeWhitespace(mutation.expectedOriginal);
    if (expectedNorm !== currentText) {
      throw new Error(
        `STALE_ORIGINAL_MISMATCH: esperado "${expectedNorm}", encontrado "${currentText}" em ${mutation.loc}.`
      );
    }
  }

  const first = nonTrivialStatic[0];
  const last = nonTrivialStatic[nonTrivialStatic.length - 1];
  const start = first.start;
  const end = last.end;
  const rawSlice = source.slice(start, end);
  const leadingMatch = rawSlice.match(/^(\s*)/);
  const trailingMatch = rawSlice.match(/(\s*)$/);
  const leading = first.type === "JSXText" ? leadingMatch[1] : "";
  const trailing = last.type === "JSXText" ? trailingMatch[1] : "";

  return {
    start,
    end,
    replacement: formatJsxTextReplacement(mutation.newValue, leading, trailing),
  };
}

function buildPropPatch(element, source, mutation) {
  const opening = element.openingElement;
  const propName = String(mutation.propName || "").trim();
  if (!propName) {
    throw new Error(`propName ausente na mutação em ${mutation.loc}.`);
  }

  const isStringProp = ALLOWED_STRING_PROPS.has(propName);
  const isBoolProp = ALLOWED_BOOLEAN_PROPS.has(propName);
  const isNumProp = ALLOWED_NUMBER_PROPS.has(propName);

  if (!isStringProp && !isBoolProp && !isNumProp) {
    throw new Error(`Propriedade não permitida para mutação AST: ${propName}`);
  }

  const existing = findAttribute(opening, propName);

  // Remoção explícita de atributo
  if (mutation.newValue === null || mutation.newValue === undefined) {
    if (!existing) return null;
    let start = existing.start;
    if (start > opening.start && /\s/.test(source[start - 1])) {
      start -= 1;
    }
    return { start, end: existing.end, replacement: "" };
  }

  if (isStringProp) {
    const strVal = String(mutation.newValue);
    if (existing) {
      const currentVal = extractStaticAttrString(existing);
      if (
        existing.value &&
        existing.value.type !== "StringLiteral" &&
        !(
          existing.value.type === "JSXExpressionContainer" &&
          existing.value.expression.type === "StringLiteral"
        )
      ) {
        throw new Error(
          `DYNAMIC_PROP_PROTECTED: propriedade '${propName}' em ${mutation.loc} usa expressão dinâmica.`
        );
      }
      if (
        mutation.expectedOriginal !== undefined &&
        mutation.expectedOriginal !== null &&
        currentVal !== null &&
        normalizeWhitespace(mutation.expectedOriginal) !== normalizeWhitespace(currentVal)
      ) {
        throw new Error(
          `STALE_ORIGINAL_MISMATCH: prop '${propName}' esperava "${mutation.expectedOriginal}", encontrou "${currentVal}".`
        );
      }
      return {
        start: existing.value.start,
        end: existing.value.end,
        replacement: JSON.stringify(strVal),
      };
    }
    const insertAt = computeInsertOffset(opening, source);
    const prefix = insertAt > 0 && !/\s/.test(source[insertAt - 1]) ? " " : "";
    return {
      start: insertAt,
      end: insertAt,
      replacement: `${prefix}${propName}=${JSON.stringify(strVal)}`,
    };
  }

  if (isBoolProp) {
    const boolVal = Boolean(mutation.newValue);
    if (existing) {
      if (boolVal) {
        return { start: existing.start, end: existing.end, replacement: propName };
      }
      return {
        start: existing.start,
        end: existing.end,
        replacement: `${propName}={false}`,
      };
    }
    const insertAt = computeInsertOffset(opening, source);
    const prefix = insertAt > 0 && !/\s/.test(source[insertAt - 1]) ? " " : "";
    return {
      start: insertAt,
      end: insertAt,
      replacement: boolVal ? `${prefix}${propName}` : `${prefix}${propName}={false}`,
    };
  }

  if (isNumProp) {
    const numVal = Number(mutation.newValue);
    if (!Number.isFinite(numVal) || numVal < 1 || numVal > 12) {
      throw new Error(`Valor numérico inválido para '${propName}': ${mutation.newValue}`);
    }
    if (existing) {
      return {
        start: existing.start,
        end: existing.end,
        replacement: `${propName}={${Math.trunc(numVal)}}`,
      };
    }
    const insertAt = computeInsertOffset(opening, source);
    const prefix = insertAt > 0 && !/\s/.test(source[insertAt - 1]) ? " " : "";
    return {
      start: insertAt,
      end: insertAt,
      replacement: `${prefix}${propName}={${Math.trunc(numVal)}}`,
    };
  }

  return null;
}

function buildGridSpanPatch(element, source, mutation) {
  const opening = element.openingElement;
  const rawSpan = String(mutation.newValue || "").trim();
  const validSpan = /^(?:(?:sm|md|lg|xl):)?col-span-(?:1[0-2]|[1-9]|full)$/.test(rawSpan);
  if (!validSpan && rawSpan !== "") {
    throw new Error(`Classe de largura de grid inválida: ${rawSpan}`);
  }

  const targetProp =
    mutation.propName === "containerClassName" ? "containerClassName" : "className";
  const existing = findAttribute(opening, targetProp);

  if (existing) {
    const current = extractStaticAttrString(existing);
    if (current === null) {
      throw new Error(
        `DYNAMIC_PROP_PROTECTED: '${targetProp}' em ${mutation.loc} é dinâmico (ex.: cn(...)) e não suporta troca direta de col-span.`
      );
    }
    const cleaned = current.replace(COL_SPAN_TOKEN_RE, "").replace(/\s+/g, " ").trim();
    const updated = [cleaned, rawSpan].filter(Boolean).join(" ");
    return {
      start: existing.value.start,
      end: existing.value.end,
      replacement: JSON.stringify(updated),
    };
  }

  if (!rawSpan) return null;
  const insertAt = computeInsertOffset(opening, source);
  const prefix = insertAt > 0 && !/\s/.test(source[insertAt - 1]) ? " " : "";
  return {
    start: insertAt,
    end: insertAt,
    replacement: `${prefix}${targetProp}=${JSON.stringify(rawSpan)}`,
  };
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
  return [
    `--- a/apps/web/${relPath}`,
    `+++ b/apps/web/${relPath}`,
    ...hunks,
  ].join("\n");
}

function applyMutations(payload) {
  const repoRoot = payload.repoRoot;
  const dryRun = Boolean(payload.dryRun);
  const mutations = Array.isArray(payload.mutations) ? payload.mutations : [];

  if (!repoRoot || typeof repoRoot !== "string") {
    throw new Error("Campo obrigatório 'repoRoot' ausente.");
  }
  if (mutations.length === 0) {
    throw new Error("Lista 'mutations' vazia.");
  }

  // Agrupa por arquivo validado
  const byFile = new Map();
  for (const mut of mutations) {
    const { relPath, line, column } = parseLoc(mut.loc);
    const { absPath, normalizedRel } = resolveSafeSourceFile(repoRoot, relPath);
    if (!byFile.has(absPath)) {
      byFile.set(absPath, { normalizedRel, items: [] });
    }
    byFile.get(absPath).items.push({ ...mut, line, column });
  }

  const plannedWrites = [];
  const diffs = [];
  const touchedFiles = [];

  for (const [absPath, group] of byFile.entries()) {
    const original = fs.readFileSync(absPath, "utf8");
    const ast = parseTsx(original, group.normalizedRel);
    const patches = [];

    for (const mut of group.items) {
      const element = findMatchingElement(ast, mut.line, mut.column);
      if (!element) {
        throw new Error(
          `NODE_NOT_FOUND: nenhum elemento JSX encontrado em ${mut.loc}.`
        );
      }

      let patch = null;
      if (mut.kind === "text") {
        patch = buildTextPatch(element, original, mut);
      } else if (mut.kind === "prop") {
        patch = buildPropPatch(element, original, mut);
      } else if (mut.kind === "grid_span") {
        patch = buildGridSpanPatch(element, original, mut);
      } else {
        throw new Error(`Tipo de mutação desconhecido: ${mut.kind}`);
      }
      if (patch) patches.push(patch);
    }

    // Ordenar de trás para frente e rejeitar sobreposição de ranges
    patches.sort((a, b) => b.start - a.start || b.end - a.end);
    for (let idx = 1; idx < patches.length; idx += 1) {
      const prev = patches[idx - 1];
      const curr = patches[idx];
      if (curr.end > prev.start) {
        throw new Error(
          `OVERLAPPING_MUTATIONS: duas mutações no mesmo intervalo em ${group.normalizedRel}.`
        );
      }
    }

    let updated = original;
    for (const p of patches) {
      updated = updated.slice(0, p.start) + p.replacement + updated.slice(p.end);
    }

    if (updated === original) {
      continue;
    }

    // Validação sintática TSX + compilação esbuild (~15ms) obrigatória antes de escrever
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
    appliedCount: mutations.length,
  };
}

async function readStdin() {
  const chunks = [];
  for await (const chunk of process.stdin) {
    chunks.push(chunk);
  }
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
    const result = applyMutations(payload);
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

main();
