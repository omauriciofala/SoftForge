import React, { useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { IconColumns3, IconLayoutGrid, IconX } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  buildMutationKey,
  parseDesignLoc,
  parseDesignPropsAttr,
  type DesignMutationItem,
} from "./types";

interface PropFieldDef {
  name: string;
  label: string;
  type: "select" | "text" | "boolean";
  options?: Array<{ value: string; label: string }>;
}

const COMPONENT_PROP_SCHEMA: Record<string, PropFieldDef[]> = {
  Button: [
    {
      name: "variant",
      label: "Variante",
      type: "select",
      options: [
        { value: "default", label: "Padrão" },
        { value: "outline", label: "Contorno" },
        { value: "secondary", label: "Secundário" },
        { value: "ghost", label: "Fantasma" },
        { value: "destructive", label: "Destrutivo" },
        { value: "link", label: "Link" },
      ],
    },
    {
      name: "size",
      label: "Tamanho",
      type: "select",
      options: [
        { value: "default", label: "Padrão" },
        { value: "sm", label: "Pequeno" },
        { value: "lg", label: "Grande" },
        { value: "icon", label: "Ícone" },
      ],
    },
  ],
  Badge: [
    {
      name: "variant",
      label: "Variante",
      type: "select",
      options: [
        { value: "default", label: "Padrão" },
        { value: "secondary", label: "Secundário" },
        { value: "outline", label: "Contorno" },
        { value: "success", label: "Sucesso" },
        { value: "destructive", label: "Destrutivo" },
      ],
    },
  ],
  Input: [
    { name: "placeholder", label: "Placeholder", type: "text" },
    { name: "required", label: "Obrigatório", type: "boolean" },
    { name: "uppercase", label: "Maiúsculas", type: "boolean" },
  ],
  ClearableInput: [
    { name: "placeholder", label: "Placeholder", type: "text" },
    { name: "required", label: "Obrigatório", type: "boolean" },
    { name: "uppercase", label: "Maiúsculas", type: "boolean" },
  ],
  SearchableSelect: [
    { name: "placeholder", label: "Placeholder", type: "text" },
    { name: "searchPlaceholder", label: "Busca", type: "text" },
    { name: "emptyMessage", label: "Vazio", type: "text" },
    { name: "clearable", label: "Limpável", type: "boolean" },
  ],
  KpiCard: [
    { name: "label", label: "Rótulo", type: "text" },
    { name: "subtitle", label: "Subtítulo", type: "text" },
  ],
  KpiGrid: [
    {
      name: "cols",
      label: "Colunas",
      type: "select",
      options: [
        { value: "2", label: "2 colunas" },
        { value: "3", label: "3 colunas" },
        { value: "4", label: "4 colunas" },
      ],
    },
  ],
  PageHeader: [
    { name: "title", label: "Título", type: "text" },
    { name: "subtitle", label: "Subtítulo", type: "text" },
  ],
  ListingHeader: [
    { name: "title", label: "Título", type: "text" },
    { name: "subtitle", label: "Subtítulo", type: "text" },
  ],
  ListingFilters: [
    { name: "searchPlaceholder", label: "Placeholder de busca", type: "text" },
  ],
  DataTableCard: [
    { name: "title", label: "Título", type: "text" },
    { name: "subtitle", label: "Subtítulo", type: "text" },
    { name: "emptyTitle", label: "Título vazio", type: "text" },
    { name: "emptyDescription", label: "Descrição vazia", type: "text" },
  ],
  EmptyState: [
    { name: "title", label: "Título", type: "text" },
    { name: "description", label: "Descrição", type: "text" },
  ],
};

const GRID_SPAN_OPTIONS = [
  { value: "col-span-3", label: "3 cols" },
  { value: "col-span-4", label: "4 cols" },
  { value: "col-span-6", label: "6 cols" },
  { value: "col-span-8", label: "8 cols" },
  { value: "col-span-12", label: "12 cols" },
];

export interface ComponentPropsPopoverProps {
  targetEl: HTMLElement;
  mutations: Map<string, DesignMutationItem>;
  onQueueMutation: (item: DesignMutationItem, targetDom?: HTMLElement | null) => void;
  onClose: () => void;
}

export const ComponentPropsPopover: React.FC<ComponentPropsPopoverProps> = ({
  targetEl,
  mutations,
  onQueueMutation,
  onClose,
}) => {
  const loc = targetEl.getAttribute("data-sf-loc") || "";
  const compName = targetEl.getAttribute("data-sf-comp") || "";
  const parsedLoc = parseDesignLoc(loc);
  const initialProps = useMemo(
    () => parseDesignPropsAttr(targetEl.getAttribute("data-sf-props")),
    [targetEl]
  );

  const schemaFields = COMPONENT_PROP_SCHEMA[compName] || [];

  const tableHeaders = useMemo(() => {
    if (compName !== "DataTableCard") return [];
    const ths = Array.from(targetEl.querySelectorAll<HTMLElement>("th[data-sf-loc]"));
    return ths
      .filter((th) => th.getAttribute("data-sf-dynamic") !== "true")
      .map((th) => ({
        el: th,
        loc: th.getAttribute("data-sf-loc") || "",
        text: (th.textContent || "").trim(),
      }))
      .filter((item) => Boolean(item.loc) && Boolean(item.text));
  }, [compName, targetEl]);

  const currentColSpan = useMemo(() => {
    const cls = targetEl.className || "";
    const match = typeof cls === "string" ? cls.match(/\bcol-span-(3|4|6|8|12)\b/) : null;
    return match ? match[0] : "";
  }, [targetEl]);

  const [localValues, setLocalValues] = useState<Record<string, string | boolean>>(() => {
    const out: Record<string, string | boolean> = {};
    for (const field of schemaFields) {
      const mutKey = buildMutationKey(loc, "prop", field.name);
      const queued = mutations.get(mutKey);
      if (queued !== undefined) {
        out[field.name] =
          field.type === "boolean" ? Boolean(queued.value) : String(queued.value);
      } else if (initialProps[field.name] !== undefined) {
        out[field.name] =
          field.type === "boolean"
            ? Boolean(initialProps[field.name])
            : String(initialProps[field.name]);
      } else {
        out[field.name] = field.type === "boolean" ? false : "";
      }
    }
    return out;
  });

  const [selectedSpan, setSelectedSpan] = useState<string>(() => {
    const mutKey = buildMutationKey(loc, "grid_span");
    const queued = mutations.get(mutKey);
    return queued ? String(queued.value) : currentColSpan;
  });

  const [headerValues, setHeaderValues] = useState<Record<string, string>>(() => {
    const out: Record<string, string> = {};
    for (const th of tableHeaders) {
      const mutKey = buildMutationKey(th.loc, "text");
      const queued = mutations.get(mutKey);
      out[th.loc] = queued ? String(queued.value) : th.text;
    }
    return out;
  });

  if (!parsedLoc) return null;

  const rect = targetEl.getBoundingClientRect();
  const popoverWidth = 320;
  const viewportWidth = typeof window !== "undefined" ? window.innerWidth : 1280;
  const viewportHeight = typeof window !== "undefined" ? window.innerHeight : 720;
  const left = Math.min(Math.max(12, rect.left), Math.max(12, viewportWidth - popoverWidth - 16));
  const preferBelow = rect.bottom + 320 < viewportHeight;
  const top = preferBelow ? rect.bottom + 8 : Math.max(12, rect.top - 310);

  const handlePropChange = (field: PropFieldDef, nextVal: string | boolean) => {
    setLocalValues((prev) => ({ ...prev, [field.name]: nextVal }));
    const castValue =
      compName === "KpiGrid" && field.name === "cols"
        ? Number(nextVal)
        : field.type === "boolean"
          ? Boolean(nextVal)
          : String(nextVal);
    const original =
      initialProps[field.name] !== undefined ? String(initialProps[field.name]) : undefined;
    onQueueMutation(
      {
        id: buildMutationKey(loc, "prop", field.name),
        loc,
        file: parsedLoc.file,
        line: parsedLoc.line,
        col: parsedLoc.col,
        kind: "prop",
        propName: field.name,
        value: castValue,
        expectedOriginal: original,
        elementLabel: `${compName}.${field.name}`,
        componentName: compName,
      },
      targetEl
    );
  };

  const handleGridSpanChange = (span: string) => {
    setSelectedSpan(span);
    onQueueMutation(
      {
        id: buildMutationKey(loc, "grid_span"),
        loc,
        file: parsedLoc.file,
        line: parsedLoc.line,
        col: parsedLoc.col,
        kind: "grid_span",
        value: span,
        elementLabel: `${compName} (${span})`,
        componentName: compName,
      },
      targetEl
    );
  };

  const handleHeaderTextChange = (thLoc: string, thEl: HTMLElement, orig: string, next: string) => {
    setHeaderValues((prev) => ({ ...prev, [thLoc]: next }));
    const parsedTh = parseDesignLoc(thLoc);
    if (!parsedTh) return;
    onQueueMutation(
      {
        id: buildMutationKey(thLoc, "text"),
        loc: thLoc,
        file: parsedTh.file,
        line: parsedTh.line,
        col: parsedTh.col,
        kind: "text",
        value: next,
        expectedOriginal: orig,
        elementLabel: `Coluna: ${orig}`,
        componentName: "th",
      },
      thEl
    );
  };

  const content = (
    <div
      data-sf-design-ui="true"
      data-testid="design-mode-props-popover"
      style={{ top, left, width: popoverWidth }}
      className="fixed z-[72] rounded-lg border border-primary/40 bg-card text-card-foreground shadow-xl p-3 space-y-3"
      onClick={(e) => e.stopPropagation()}
    >
      <div className="flex items-center justify-between gap-2 border-b border-border pb-2">
        <div className="min-w-0">
          <div className="text-xs font-bold text-primary truncate">{compName}</div>
          <div className="text-[10px] text-muted-foreground font-mono truncate">{loc}</div>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Fechar inspetor"
          className="h-6 w-6 rounded flex items-center justify-center text-muted-foreground hover:bg-muted hover:text-foreground"
        >
          <IconX size={14} />
        </button>
      </div>

      {schemaFields.length > 0 && (
        <div className="space-y-2 max-h-56 overflow-y-auto pr-0.5">
          {schemaFields.map((field) => {
            const val = localValues[field.name];
            if (field.type === "select") {
              return (
                <label key={field.name} className="block space-y-1">
                  <span className="text-[11px] font-medium text-muted-foreground">
                    {field.label}
                  </span>
                  <select
                    value={String(val || "")}
                    onChange={(e) => handlePropChange(field, e.target.value)}
                    className="h-8 w-full rounded-md border border-input bg-background px-2 text-xs focus:outline-none focus:ring-1 focus:ring-primary"
                  >
                    <option value="">(manter atual)</option>
                    {(field.options || []).map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </label>
              );
            }
            if (field.type === "boolean") {
              return (
                <label
                  key={field.name}
                  className="flex items-center justify-between gap-2 rounded-md border border-border px-2.5 py-1.5 cursor-pointer"
                >
                  <span className="text-xs font-medium">{field.label}</span>
                  <input
                    type="checkbox"
                    checked={Boolean(val)}
                    onChange={(e) => handlePropChange(field, e.target.checked)}
                    className="h-3.5 w-3.5 accent-primary"
                  />
                </label>
              );
            }
            return (
              <label key={field.name} className="block space-y-1">
                <span className="text-[11px] font-medium text-muted-foreground">
                  {field.label}
                </span>
                <Input
                  value={String(val || "")}
                  onChange={(e) => handlePropChange(field, e.target.value)}
                  className="h-8 text-xs"
                  placeholder={`Definir ${field.label.toLowerCase()}...`}
                />
              </label>
            );
          })}
        </div>
      )}

      {tableHeaders.length > 0 && (
        <div className="space-y-1.5 border-t border-border pt-2">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold text-muted-foreground">
            <IconColumns3 size={13} />
            <span>Colunas da Tabela</span>
          </div>
          <div className="space-y-1.5 max-h-36 overflow-y-auto pr-0.5">
            {tableHeaders.map((th) => (
              <div key={th.loc} className="flex items-center gap-1.5">
                <Input
                  value={headerValues[th.loc] ?? th.text}
                  onChange={(e) =>
                    handleHeaderTextChange(th.loc, th.el, th.text, e.target.value)
                  }
                  className="h-7 text-xs"
                  aria-label={`Cabeçalho ${th.text}`}
                />
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="space-y-1.5 border-t border-border pt-2">
        <div className="flex items-center gap-1.5 text-[11px] font-semibold text-muted-foreground">
          <IconLayoutGrid size={13} />
          <span>Largura na Grade</span>
        </div>
        <div className="flex flex-wrap gap-1">
          {GRID_SPAN_OPTIONS.map((opt) => (
            <Button
              key={opt.value}
              type="button"
              size="sm"
              variant={selectedSpan === opt.value ? "default" : "outline"}
              className="h-6 px-2 text-[11px]"
              onClick={() => handleGridSpanChange(opt.value)}
            >
              {opt.label}
            </Button>
          ))}
        </div>
      </div>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(content, document.body) : null;
};
