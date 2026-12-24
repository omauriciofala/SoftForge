import React, { useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { IconSearch, IconX } from "@tabler/icons-react";
import { Input } from "@/components/ui/input";
import {
  buildMutationKey,
  parseDesignLoc,
  parseDesignPropsAttr,
  type DesignMutationItem,
} from "./types";

interface TextGridEntry {
  key: string;
  loc: string;
  file: string;
  line: number;
  col: number;
  kind: "text" | "prop";
  propName?: string;
  elementLabel: string;
  original: string;
  domEl: HTMLElement;
}

const STATIC_TEXT_PROPS = [
  "title",
  "subtitle",
  "label",
  "placeholder",
  "searchPlaceholder",
  "emptyTitle",
  "emptyDescription",
  "emptyMessage",
  "description",
] as const;

function scanScreenStaticEntries(): TextGridEntry[] {
  if (typeof document === "undefined") return [];
  const scope = document.querySelector("main") || document.body;
  const nodes = Array.from(scope.querySelectorAll<HTMLElement>("[data-sf-loc]"));
  const entries: TextGridEntry[] = [];
  const seen = new Set<string>();

  for (const el of nodes) {
    if (el.closest('[data-sf-design-ui="true"]')) continue;
    const loc = el.getAttribute("data-sf-loc") || "";
    const parsed = parseDesignLoc(loc);
    if (!parsed) continue;
    const compName = el.getAttribute("data-sf-comp") || el.tagName.toLowerCase();

    // 1. Static text props exposed via data-sf-props
    const propsObj = parseDesignPropsAttr(el.getAttribute("data-sf-props"));
    for (const propName of STATIC_TEXT_PROPS) {
      const rawVal = propsObj[propName];
      if (typeof rawVal === "string" && rawVal.trim().length > 0) {
        const key = buildMutationKey(loc, "prop", propName);
        if (!seen.has(key)) {
          seen.add(key);
          entries.push({
            key,
            loc,
            file: parsed.file,
            line: parsed.line,
            col: parsed.col,
            kind: "prop",
            propName,
            elementLabel: `${compName}.${propName}`,
            original: rawVal,
            domEl: el,
          });
        }
      }
    }

    // 2. Direct static text leaf (ignore dynamic expressions)
    if (el.getAttribute("data-sf-dynamic") === "true") continue;
    const hasNestedLoc = Boolean(el.querySelector("[data-sf-loc]"));
    if (hasNestedLoc) continue;

    const text = (el.textContent || "").replace(/\s+/g, " ").trim();
    if (!text || text.length > 160) continue;

    const key = buildMutationKey(loc, "text");
    if (!seen.has(key)) {
      seen.add(key);
      entries.push({
        key,
        loc,
        file: parsed.file,
        line: parsed.line,
        col: parsed.col,
        kind: "text",
        elementLabel: compName,
        original: text,
        domEl: el,
      });
    }
  }

  return entries;
}

export interface ScreenTextGridDrawerProps {
  open: boolean;
  mutations: Map<string, DesignMutationItem>;
  onQueueMutation: (item: DesignMutationItem, targetDom?: HTMLElement | null) => void;
  onClose: () => void;
}

export const ScreenTextGridDrawer: React.FC<ScreenTextGridDrawerProps> = ({
  open,
  mutations,
  onQueueMutation,
  onClose,
}) => {
  const [filter, setFilter] = useState("");
  const entries = useMemo(() => (open ? scanScreenStaticEntries() : []), [open]);

  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return entries;
    return entries.filter(
      (item) =>
        item.original.toLowerCase().includes(q) ||
        item.elementLabel.toLowerCase().includes(q) ||
        item.file.toLowerCase().includes(q)
    );
  }, [entries, filter]);

  if (!open) return null;

  const drawer = (
    <div
      data-sf-design-ui="true"
      data-testid="design-mode-text-grid-drawer"
      className="fixed inset-y-0 right-0 z-[75] w-full max-w-2xl border-l border-border bg-card text-card-foreground shadow-2xl flex flex-col"
    >
      <div className="h-12 px-4 border-b border-border flex items-center justify-between gap-3 shrink-0">
        <div className="min-w-0">
          <h2 className="text-sm font-bold truncate">Grade de Textos da Tela</h2>
          <p className="text-[11px] text-muted-foreground truncate">
            {entries.length} textos estáticos mapeados no código-fonte
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Fechar Grade de Textos"
          className="h-8 w-8 rounded-md flex items-center justify-center text-muted-foreground hover:bg-muted hover:text-foreground"
        >
          <IconX size={16} />
        </button>
      </div>

      <div className="p-3 border-b border-border shrink-0">
        <div className="relative">
          <IconSearch
            size={14}
            className="absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground"
          />
          <Input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filtrar texto, componente ou arquivo..."
            className="h-8 pl-8 text-xs"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto">
        {filtered.length === 0 ? (
          <div className="p-8 text-center text-xs text-muted-foreground">
            Nenhum texto estático encontrado nesta tela.
          </div>
        ) : (
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 bg-muted/90 backdrop-blur border-b border-border text-[11px] text-muted-foreground">
              <tr>
                <th className="text-left font-semibold px-3 py-2 w-36">Elemento</th>
                <th className="text-left font-semibold px-3 py-2 w-44">Atual</th>
                <th className="text-left font-semibold px-3 py-2">Novo</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filtered.map((item) => {
                const queued = mutations.get(item.key);
                const currentVal = queued ? String(queued.value) : item.original;
                const isDirty = Boolean(queued && String(queued.value) !== item.original);
                return (
                  <tr
                    key={item.key}
                    className={isDirty ? "bg-primary/5" : "hover:bg-muted/40"}
                  >
                    <td className="px-3 py-1.5 align-middle">
                      <div className="font-mono text-[11px] font-medium truncate max-w-[132px]" title={item.loc}>
                        {item.elementLabel}
                      </div>
                    </td>
                    <td className="px-3 py-1.5 align-middle text-muted-foreground">
                      <div className="truncate max-w-[168px]" title={item.original}>
                        {item.original}
                      </div>
                    </td>
                    <td className="px-3 py-1.5 align-middle">
                      <Input
                        value={currentVal}
                        onChange={(e) => {
                          onQueueMutation(
                            {
                              id: item.key,
                              loc: item.loc,
                              file: item.file,
                              line: item.line,
                              col: item.col,
                              kind: item.kind,
                              propName: item.propName,
                              value: e.target.value,
                              expectedOriginal: item.original,
                              elementLabel: item.elementLabel,
                              componentName: item.elementLabel,
                            },
                            item.domEl
                          );
                        }}
                        aria-label={`Editar ${item.original}`}
                        className="h-7 text-xs"
                      />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(drawer, document.body) : null;
};
