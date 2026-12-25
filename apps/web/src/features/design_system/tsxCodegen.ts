/**
 * Gerador determinístico de código React/TSX limpo para o Palco Visual Grid 12 (ADR-0024 Fase 3).
 * Zero dependência de biblioteca de builder ou runtime JSON no código produzido.
 */

export type StageColSpan = 3 | 4 | 6 | 8 | 12;

export interface StageNode {
  id: string;
  component: string;
  colSpan: StageColSpan;
  props: Record<string, string | boolean | number>;
}

export interface BlueprintCodegenInput {
  componentName: string;
  title: string;
  subtitle?: string;
  nodes: StageNode[];
}

const IMPORT_MAP: Record<string, { path: string; named: string[] }> = {
  Button: { path: "@/components/ui/button", named: ["Button"] },
  Input: { path: "@/components/ui/input", named: ["Input"] },
  ClearableInput: { path: "@/components/ui/clearable-input", named: ["ClearableInput"] },
  SearchableSelect: { path: "@/components/ui/searchable-select", named: ["SearchableSelect"] },
  KpiCard: { path: "@/components/ui/kpi-card", named: ["KpiCard"] },
  StatusBadge: { path: "@/components/ui/status-badge", named: ["StatusBadge"] },
  Badge: { path: "@/components/ui/badge", named: ["Badge"] },
  Switch: { path: "@/components/ui/switch", named: ["Switch"] },
  EmptyState: { path: "@/components/ui/empty-state", named: ["EmptyState"] },
  Card: { path: "@/components/ui/card", named: ["Card", "CardContent", "CardHeader", "CardTitle"] },
  DataTableCard: { path: "@/components/ui/data-table-card", named: ["DataTableCard"] },
};

function sanitizeIdentifier(raw: string): string {
  const cleaned = raw.replace(/[^A-Za-z0-9]/g, "");
  if (!cleaned) return "BlueprintScreen";
  return cleaned[0].toUpperCase() + cleaned.slice(1);
}

function escapeStr(val: unknown): string {
  return JSON.stringify(String(val ?? ""));
}

function renderNodeJsx(node: StageNode): string {
  const p = node.props || {};
  const str = (key: string, fallback = "") => String(p[key] ?? fallback);
  const bool = (key: string) => Boolean(p[key]);

  switch (node.component) {
    case "Button": {
      const variant = str("variant", "default");
      const size = str("size", "sm");
      const label = str("label", "Confirmar");
      return `<Button variant=${escapeStr(variant)} size=${escapeStr(size)}>${label}</Button>`;
    }
    case "Input": {
      const placeholder = str("placeholder", "Digite o valor...");
      const extra = bool("uppercase") ? " uppercase" : "";
      return `<Input placeholder=${escapeStr(placeholder)}${extra} />`;
    }
    case "ClearableInput": {
      const placeholder = str("placeholder", "Pesquisar...");
      return `<ClearableInput placeholder=${escapeStr(placeholder)} />`;
    }
    case "SearchableSelect": {
      const placeholder = str("placeholder", "Selecionar...");
      return `<SearchableSelect options={[]} placeholder=${escapeStr(placeholder)} />`;
    }
    case "KpiCard": {
      const label = str("label", "Indicador");
      const value = str("value", "0");
      const variant = str("variant", "default");
      const subtitle = str("subtitle", "");
      const subAttr = subtitle ? ` subtitle=${escapeStr(subtitle)}` : "";
      return `<KpiCard label=${escapeStr(label)} value=${escapeStr(value)} variant=${escapeStr(variant)}${subAttr} />`;
    }
    case "StatusBadge": {
      const variant = str("variant", "success");
      const label = str("label", "Ativo");
      const dotAttr = bool("dot") ? " dot" : "";
      return `<StatusBadge variant=${escapeStr(variant)}${dotAttr}>${label}</StatusBadge>`;
    }
    case "Badge": {
      const variant = str("variant", "default");
      const label = str("label", "Etiqueta");
      return `<Badge variant=${escapeStr(variant)}>${label}</Badge>`;
    }
    case "Switch": {
      return `<Switch checked={false} onCheckedChange={() => {}} />`;
    }
    case "EmptyState": {
      const title = str("title", "Nenhum registro");
      const desc = str("description", "Adicione um item para começar.");
      return `<EmptyState title=${escapeStr(title)} description=${escapeStr(desc)} />`;
    }
    case "DataTableCard": {
      return [
        `<DataTableCard>`,
        `            <table className="w-full text-left text-xs border-collapse">`,
        `              <thead>`,
        `                <tr className="border-b border-border bg-muted/40">`,
        `                  <th className="px-3 py-2">Código</th>`,
        `                  <th className="px-3 py-2">Descrição</th>`,
        `                  <th className="px-3 py-2">Status</th>`,
        `                </tr>`,
        `              </thead>`,
        `              <tbody className="divide-y divide-border" />`,
        `            </table>`,
        `          </DataTableCard>`,
      ].join("\n");
    }
    default: {
      const title = str("title", node.component);
      return [
        `<Card className="border-border">`,
        `            <CardHeader className="py-3 px-4 border-b border-border">`,
        `              <CardTitle className="text-xs font-bold">${title}</CardTitle>`,
        `            </CardHeader>`,
        `            <CardContent className="p-4 text-xs text-muted-foreground">`,
        `              Conteúdo de ${title}`,
        `            </CardContent>`,
        `          </Card>`,
      ].join("\n");
    }
  }
}

export function generateBlueprintTsx(input: BlueprintCodegenInput): string {
  const safeCompName = sanitizeIdentifier(input.componentName);
  const safeTitle = (input.title || safeCompName).trim();
  const safeSubtitle = (input.subtitle || "Tela gerada pelo Estúdio Visual.").trim().slice(0, 62);

  const importsByPath = new Map<string, Set<string>>();
  importsByPath.set("@/components/ui/page-header", new Set(["PageHeader"]));

  for (const node of input.nodes) {
    const meta = IMPORT_MAP[node.component] || IMPORT_MAP.Card;
    if (!importsByPath.has(meta.path)) {
      importsByPath.set(meta.path, new Set());
    }
    for (const sym of meta.named) {
      importsByPath.get(meta.path)!.add(sym);
    }
  }

  const importLines = Array.from(importsByPath.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([modPath, symbols]) => {
      const sorted = Array.from(symbols).sort().join(", ");
      return `import { ${sorted} } from "${modPath}";`;
    });

  const renderedNodes =
    input.nodes.length === 0
      ? `        <div className="col-span-12 text-xs text-muted-foreground">Palco vazio.</div>`
      : input.nodes
          .map((node) => {
            const span = [3, 4, 6, 8, 12].includes(node.colSpan) ? node.colSpan : 12;
            return [
              `        <div className="col-span-12 md:col-span-${span}">`,
              `          ${renderNodeJsx(node)}`,
              `        </div>`,
            ].join("\n");
          })
          .join("\n");

  return [
    `import React from "react";`,
    ...importLines,
    ``,
    `export const ${safeCompName}: React.FC = () => {`,
    `  return (`,
    `    <div className="space-y-4">`,
    `      <PageHeader title=${escapeStr(safeTitle)} subtitle=${escapeStr(safeSubtitle)} />`,
    `      <div className="grid grid-cols-12 gap-4">`,
    renderedNodes,
    `      </div>`,
    `    </div>`,
    `  );`,
    `};`,
    ``,
    `export default ${safeCompName};`,
    ``,
  ].join("\n");
}
