#!/usr/bin/env node
/**
 * design_xray_scanner.mjs
 * Scanner AST de Raio-X para /d/sf-design (ADR-0024 / Fase 2).
 *
 * Varre `apps/web/src/features/**\/*.tsx` usando `@babel/parser` + `@babel/traverse`
 * e produz relatório estruturado:
 * - Adoção de componentes oficiais registrados em `apps/web/src/components/ui/registry.json`
 * - Tags HTML legadas (`<button>`, `<input>`, `<select>`, `<table>`) classificadas em `direto` vs `complexo`
 * - Violações automáticas de `DESIGN.md` (termo com `" / "`, coluna `#` decorativa, botão "Salvar ...", subtítulo/banner redundante)
 * - Trava de integridade do registro (hashes SHA-256 + teto anti-regressão `--check-registry`)
 */

import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const requireFromWeb = createRequire(
  new URL("../../apps/web/package.json", import.meta.url)
);
const parser = requireFromWeb("@babel/parser");
const traverseModule = requireFromWeb("@babel/traverse");
const traverse = traverseModule.default || traverseModule;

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

const SLASH_SYNONYM_RE = /[A-Za-zÀ-ÿ0-9]\s+\/\s+[A-Za-zÀ-ÿ0-9]/;
const OBVIOUS_BANNER_RE = /^(?:gerencie|administre|aqui você pode|visualize e gerencie)\b/i;

function parseArgs(argv) {
  const args = {
    repoRoot: path.resolve(new URL("../..", import.meta.url).pathname),
    targetDir: null,
    registryPath: null,
    checkRegistry: false,
    json: true,
  };
  for (let i = 2; i < argv.length; i += 1) {
    const token = argv[i];
    if (token === "--repo-root" && argv[i + 1]) {
      args.repoRoot = path.resolve(argv[++i]);
    } else if (token === "--target-dir" && argv[i + 1]) {
      args.targetDir = path.resolve(argv[++i]);
    } else if (token === "--registry" && argv[i + 1]) {
      args.registryPath = path.resolve(argv[++i]);
    } else if (token === "--check-registry") {
      args.checkRegistry = true;
    } else if (token === "--json") {
      args.json = true;
    }
  }
  return args;
}

function walkTsxFiles(rootDir) {
  const results = [];
  if (!fs.existsSync(rootDir)) return results;

  function visit(currentDir) {
    for (const entry of fs.readdirSync(currentDir, { withFileTypes: true })) {
      const full = path.join(currentDir, entry.name);
      if (entry.isDirectory()) {
        if (entry.name === "__tests__" || entry.name === "node_modules") continue;
        visit(full);
      } else if (
        entry.isFile() &&
        entry.name.endsWith(".tsx") &&
        !entry.name.endsWith(".test.tsx") &&
        !entry.name.endsWith(".spec.tsx")
      ) {
        results.push(full);
      }
    }
  }

  visit(rootDir);
  results.sort();
  return results;
}

function getJsxTagName(nameNode) {
  if (!nameNode) return "";
  if (nameNode.type === "JSXIdentifier") return nameNode.name;
  if (nameNode.type === "JSXMemberExpression") {
    return `${getJsxTagName(nameNode.object)}.${nameNode.property.name}`;
  }
  return "";
}

function getAttr(openingEl, attrName) {
  for (const attr of openingEl.attributes || []) {
    if (attr.type === "JSXAttribute" && attr.name?.type === "JSXIdentifier" && attr.name.name === attrName) {
      return attr;
    }
  }
  return null;
}

function hasSpreadOrRef(openingEl) {
  for (const attr of openingEl.attributes || []) {
    if (attr.type === "JSXSpreadAttribute") return true;
    if (attr.type === "JSXAttribute" && attr.name?.type === "JSXIdentifier" && attr.name.name === "ref") {
      return true;
    }
  }
  return false;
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

function extractStaticChildrenText(children) {
  const parts = [];
  for (const child of children || []) {
    if (child.type === "JSXText") {
      parts.push(child.value);
    } else if (
      child.type === "JSXExpressionContainer" &&
      child.expression?.type === "StringLiteral"
    ) {
      parts.push(child.expression.value);
    }
  }
  return parts.join(" ").replace(/\s+/g, " ").trim();
}

function classifyLegacyElement(tagName, element) {
  const opening = element.openingElement;
  const spreadOrRef = hasSpreadOrRef(opening);

  if (tagName === "table") {
    return {
      suggestedComponent: "DataTableCard",
      classification: "complexo",
      reason: "Tabela HTML exige revisão de colunas, paginação e estado vazio.",
    };
  }

  if (tagName === "input") {
    const typeVal = (extractStaticString(getAttr(opening, "type")) || "text").toLowerCase();
    if (COMPLEX_INPUT_TYPES.has(typeVal)) {
      return {
        suggestedComponent: typeVal === "checkbox" ? "Switch" : "Input",
        classification: "complexo",
        reason: `Input nativo type="${typeVal}" requer revisão manual.`,
      };
    }
    if (spreadOrRef) {
      return {
        suggestedComponent: "ClearableInput",
        classification: "complexo",
        reason: "Input com ref ou spread de propriedades requer revisão.",
      };
    }
    return {
      suggestedComponent: "ClearableInput",
      classification: "direto",
      reason: "Input textual compatível com troca automática por ClearableInput.",
    };
  }

  if (tagName === "select") {
    const hasMultiple = Boolean(getAttr(opening, "multiple"));
    const children = (element.children || []).filter(
      (c) => !(c.type === "JSXText" && c.value.trim() === "")
    );
    const allStaticOptions =
      children.length > 0 &&
      children.every(
        (c) => c.type === "JSXElement" && getJsxTagName(c.openingElement.name) === "option"
      );

    if (spreadOrRef || hasMultiple || !allStaticOptions) {
      return {
        suggestedComponent: "SearchableSelect",
        classification: "complexo",
        reason: "Select com opções dinâmicas ou múltiplos valores exige adaptação.",
      };
    }
    return {
      suggestedComponent: "SearchableSelect",
      classification: "direto",
      reason: "Select com opções estáticas compatível com SearchableSelect.",
    };
  }

  if (tagName === "button") {
    if (spreadOrRef) {
      return {
        suggestedComponent: "Button",
        classification: "complexo",
        reason: "Botão nativo com ref ou spread exige revisão.",
      };
    }
    const roleVal = extractStaticString(getAttr(opening, "role"));
    if (roleVal && roleVal !== "button") {
      return {
        suggestedComponent: "Button",
        classification: "complexo",
        reason: `Botão com papel semântico customizado role="${roleVal}".`,
      };
    }
    return {
      suggestedComponent: "Button",
      classification: "direto",
      reason: "Botão nativo simples elegível para troca direta por Button.",
    };
  }

  return null;
}

function checkRegistryIntegrity(repoRoot, registry, legacyCountsByTag) {
  const webDir = path.join(repoRoot, "apps", "web");
  const mismatchedHashes = [];
  const missingFiles = [];
  const regressions = [];

  for (const comp of registry.components || []) {
    const absPath = path.join(webDir, comp.file);
    if (!fs.existsSync(absPath)) {
      missingFiles.push({ component: comp.name, file: comp.file });
      continue;
    }
    const actualHash = crypto.createHash("sha256").update(fs.readFileSync(absPath)).digest("hex");
    if (comp.sha256 && actualHash !== comp.sha256) {
      mismatchedHashes.push({
        component: comp.name,
        file: comp.file,
        expected: comp.sha256,
        actual: actualHash,
      });
    }
  }

  const maxLegacyDirect = registry.regressionBaselines?.maxLegacyDirect || {};
  for (const [tag, limit] of Object.entries(maxLegacyDirect)) {
    const current = legacyCountsByTag[tag]?.direct || 0;
    if (typeof limit === "number" && current > limit) {
      regressions.push({
        tag,
        currentDirect: current,
        maxAllowed: limit,
      });
    }
  }

  return {
    ok: missingFiles.length === 0 && mismatchedHashes.length === 0 && regressions.length === 0,
    missingFiles,
    mismatchedHashes,
    regressions,
  };
}

export function scanRepository({ repoRoot, targetDir, registryPath }) {
  const resolvedRegistryPath =
    registryPath || path.join(repoRoot, "apps", "web", "src", "components", "ui", "registry.json");
  const registry = JSON.parse(fs.readFileSync(resolvedRegistryPath, "utf8"));
  const resolvedTargetDir = targetDir || path.join(repoRoot, "apps", "web", "src", "features");
  const webRoot = path.join(repoRoot, "apps", "web");

  const canonicalNames = new Set((registry.components || []).map((c) => c.name));
  const canonicalCounts = {};
  for (const name of canonicalNames) canonicalCounts[name] = 0;

  const legacyItems = [];
  const violations = [];
  const legacyCountsByTag = {
    button: { total: 0, direct: 0, complex: 0 },
    input: { total: 0, direct: 0, complex: 0 },
    select: { total: 0, direct: 0, complex: 0 },
    table: { total: 0, direct: 0, complex: 0 },
  };
  const legacyBySuggested = {};

  const files = walkTsxFiles(resolvedTargetDir);

  for (const absFile of files) {
    const source = fs.readFileSync(absFile, "utf8");
    const lines = source.split("\n");
    const relFromWeb = absFile.startsWith(webRoot + path.sep)
      ? path.relative(webRoot, absFile).replace(/\\/g, "/")
      : path.relative(repoRoot, absFile).replace(/\\/g, "/");

    let ast;
    try {
      ast = parser.parse(source, {
        sourceType: "module",
        sourceFilename: relFromWeb,
        plugins: ["typescript", "jsx", "decorators-legacy"],
      });
    } catch {
      continue;
    }

    let insideDataTableCardDepth = 0;

    traverse(ast, {
      JSXElement: {
        enter(nodePath) {
          const el = nodePath.node;
          const opening = el.openingElement;
          const tagName = getJsxTagName(opening.name);
          const locStart = opening.loc?.start;
          const line = locStart?.line || 1;
          const column = locStart?.column || 0;
          const loc = `${relFromWeb}:${line}:${column}`;
          const snippet = (lines[line - 1] || "").trim().slice(0, 140);

          if (tagName === "DataTableCard") {
            insideDataTableCardDepth += 1;
          }

          if (canonicalNames.has(tagName)) {
            canonicalCounts[tagName] = (canonicalCounts[tagName] || 0) + 1;
          }

          // Tags HTML legadas (ignora <table> quando já é filho canônico de <DataTableCard>)
          if (
            (tagName === "button" || tagName === "input" || tagName === "select" || tagName === "table") &&
            !(tagName === "table" && insideDataTableCardDepth > 0)
          ) {
            const info = classifyLegacyElement(tagName, el);
            if (info) {
              legacyCountsByTag[tagName].total += 1;
              if (info.classification === "direto") {
                legacyCountsByTag[tagName].direct += 1;
              } else {
                legacyCountsByTag[tagName].complex += 1;
              }
              const sComp = info.suggestedComponent;
              if (!legacyBySuggested[sComp]) {
                legacyBySuggested[sComp] = { total: 0, direct: 0, complex: 0 };
              }
              legacyBySuggested[sComp].total += 1;
              if (info.classification === "direto") legacyBySuggested[sComp].direct += 1;
              else legacyBySuggested[sComp].complex += 1;

              legacyItems.push({
                id: `${loc}:${tagName}`,
                file: relFromWeb,
                line,
                column,
                loc,
                tag: tagName,
                suggestedComponent: sComp,
                classification: info.classification,
                reason: info.reason,
                snippet,
              });
            }
          }

          // Regras DESIGN.md:
          // 1) Coluna '#' decorativa em <th>
          if (tagName === "th") {
            const thText = extractStaticChildrenText(el.children);
            if (thText === "#" || thText === "Nº") {
              violations.push({
                id: `${loc}:decorative_hash_column`,
                rule: "decorative_hash_column",
                severity: "warning",
                file: relFromWeb,
                line,
                column,
                loc,
                text: thText,
                message: `Coluna decorativa "${thText}" proibida pelo DESIGN.md.`,
              });
            }
          }

          // 2) Botão "Salvar ..." prolixo
          if (tagName === "Button" || tagName === "button") {
            const btnText = extractStaticChildrenText(el.children);
            if (/^Salv(?:ar|ando)\s+\S+/i.test(btnText)) {
              violations.push({
                id: `${loc}:verbose_save_button`,
                rule: "verbose_save_button",
                severity: "warning",
                file: relFromWeb,
                line,
                column,
                loc,
                text: btnText,
                message: `Botão prolixo "${btnText}" — use apenas "Salvar".`,
              });
            }
          }

          // 3) Termos com " / " (sinônimo com barra) em texto estático ou props de rótulo
          const staticText = extractStaticChildrenText(el.children);
          if (staticText && SLASH_SYNONYM_RE.test(staticText) && !staticText.includes("http")) {
            violations.push({
              id: `${loc}:slash_synonym:text`,
              rule: "slash_synonym",
              severity: "warning",
              file: relFromWeb,
              line,
              column,
              loc,
              text: staticText.slice(0, 120),
              message: `Texto com barra de sinônimo (" / "): "${staticText.slice(0, 80)}".`,
            });
          }

          for (const propName of ["label", "title", "subtitle", "placeholder"]) {
            const propVal = extractStaticString(getAttr(opening, propName));
            if (!propVal) continue;
            if (SLASH_SYNONYM_RE.test(propVal) && !propVal.includes("http")) {
              violations.push({
                id: `${loc}:slash_synonym:${propName}`,
                rule: "slash_synonym",
                severity: "warning",
                file: relFromWeb,
                line,
                column,
                loc,
                text: propVal.slice(0, 120),
                message: `Prop ${propName} com barra de sinônimo (" / "): "${propVal.slice(0, 80)}".`,
              });
            }
            if (propName === "subtitle" && (propVal.length > 65 || OBVIOUS_BANNER_RE.test(propVal))) {
              violations.push({
                id: `${loc}:redundant_banner`,
                rule: "redundant_banner",
                severity: "info",
                file: relFromWeb,
                line,
                column,
                loc,
                text: propVal.slice(0, 120),
                message: `Subtítulo longo ou óbvio (${propVal.length} chars) — mantenha curto e objetivo.`,
              });
            }
          }
        },
        exit(nodePath) {
          const tagName = getJsxTagName(nodePath.node.openingElement.name);
          if (tagName === "DataTableCard" && insideDataTableCardDepth > 0) {
            insideDataTableCardDepth -= 1;
          }
        },
      },
    });
  }

  const totalCanonical = Object.values(canonicalCounts).reduce((a, b) => a + b, 0);
  const totalLegacy = legacyItems.length;
  const directLegacyCount = legacyItems.filter((i) => i.classification === "direto").length;
  const complexLegacyCount = legacyItems.filter((i) => i.classification === "complexo").length;
  const adoptionRate =
    totalCanonical + totalLegacy > 0
      ? Number(((totalCanonical / (totalCanonical + totalLegacy)) * 100).toFixed(1))
      : 100;

  const componentsReport = (registry.components || []).map((comp) => {
    const can = canonicalCounts[comp.name] || 0;
    const leg = legacyBySuggested[comp.name] || { total: 0, direct: 0, complex: 0 };
    const compRate =
      can + leg.total > 0 ? Number(((can / (can + leg.total)) * 100).toFixed(1)) : 100;
    return {
      name: comp.name,
      file: comp.file,
      category: comp.category,
      version: comp.version,
      sha256: comp.sha256,
      enforced: Boolean(comp.enforced),
      canonicalCount: can,
      legacyCount: leg.total,
      directCount: leg.direct,
      complexCount: leg.complex,
      adoptionRate: compRate,
    };
  });

  const registryIntegrity = checkRegistryIntegrity(repoRoot, registry, legacyCountsByTag);

  return {
    ok: true,
    scannedFiles: files.length,
    summary: {
      canonicalCount: totalCanonical,
      legacyCount: totalLegacy,
      directLegacyCount,
      complexLegacyCount,
      violationCount: violations.length,
      adoptionRate,
    },
    legacyCountsByTag,
    components: componentsReport,
    legacyItems,
    violations,
    registryIntegrity,
  };
}

function main() {
  const args = parseArgs(process.argv);
  try {
    const report = scanRepository(args);
    if (args.checkRegistry) {
      if (!report.registryIntegrity.ok) {
        process.stderr.write(
          `[FAIL] Registro de Design ou trava anti-regressão violados:\n${JSON.stringify(
            report.registryIntegrity,
            null,
            2
          )}\n`
        );
        process.exitCode = 1;
        return;
      }
      process.stdout.write(
        `[OK] [design-registry] ${report.components.length} componentes verificados com SHA-256 íntegro e 0 regressões (${report.scannedFiles} arquivos, adoção ${report.summary.adoptionRate}%).\n`
      );
      return;
    }
    process.stdout.write(JSON.stringify(report) + "\n");
  } catch (err) {
    process.stderr.write(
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
