import * as React from "react";
import { createPortal } from "react-dom";
import {
  IconArrowDown,
  IconArrowUp,
  IconColumns,
  IconGripVertical,
  IconLock,
  IconRotateClockwise,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import { useActionMenuPortal } from "./action-menu";

export interface TableColumnConfig {
  id: string;
  label: string;
  visible: boolean;
  locked?: boolean;
  defaultVisible?: boolean;
}

export interface StoredColumnState {
  order: string[];
  hidden: string[];
}

type Listener = () => void;

interface TableRegistryEntry {
  baseColumns: TableColumnConfig[];
  listeners: Set<Listener>;
}

const registry = new Map<string, TableRegistryEntry>();

const DEFAULT_ROUTE_COLUMNS_BASE: Record<string, TableColumnConfig[]> = {
  "/design/tabelas-grids": [
    { id: "acoes", label: "Ações", visible: true, locked: true },
    { id: "protocolo", label: "Protocolo", visible: true },
    { id: "lpu", label: "LPU", visible: true },
    { id: "descricao-da-demanda", label: "Descrição da Demanda", visible: true },
    { id: "cidade-regional", label: "Cidade / Regional", visible: true },
    { id: "data", label: "Data", visible: true },
    { id: "valor", label: "Valor", visible: true },
    { id: "status", label: "Status", visible: true },
  ],
  "/sup/itens": [
    { id: "acoes", label: "Ações", visible: true, locked: true },
    { id: "codigo-sku", label: "Código SKU", visible: true },
    { id: "cod-solicitante", label: "Cód. Solicitante", visible: true },
    { id: "descricao-do-material", label: "Descrição do Material", visible: true },
    { id: "departamento", label: "Departamento", visible: true },
    { id: "un", label: "UN", visible: true },
    { id: "controle", label: "Controle", visible: true },
    { id: "custo-unit", label: "Custo Unit.", visible: true },
    { id: "saldo-atual", label: "Saldo Atual", visible: true },
  ],
  "/pes/todas": [
    { id: "id", label: "ID", visible: true },
    { id: "nome-razao-social", label: "Nome / Razão Social", visible: true },
    { id: "cpf-cnpj", label: "CPF / CNPJ", visible: true },
    { id: "contatos-whatsapp", label: "Contatos & WhatsApp", visible: true },
    { id: "papeis-vinculos", label: "Papéis & Vínculos", visible: true },
    { id: "cidade-uf", label: "Cidade / UF", visible: true },
    { id: "status", label: "Status", visible: true },
    { id: "acoes", label: "Ações", visible: true, locked: true },
  ],
  "/tkt/chamados": [
    { id: "acoes", label: "Ações", visible: true, locked: true },
    { id: "protocolo", label: "Protocolo", visible: true },
    { id: "chamado-facilidade", label: "Chamado & Facilidade", visible: true },
    { id: "segmento-canal", label: "Segmento / Canal", visible: true },
    { id: "cliente-localidade", label: "Cliente & Localidade", visible: true },
    { id: "prioridade", label: "Prioridade", visible: true },
    { id: "status", label: "Status", visible: true },
    { id: "vinculos-360", label: "Vínculos 360°", visible: true },
    { id: "prazo-sla", label: "Prazo SLA", visible: true },
  ],
  "/fin/fluxo": [
    { id: "data", label: "Data", visible: true },
    { id: "regime-status", label: "Regime / Status", visible: true },
    { id: "descricao-codigo", label: "Descrição & Código", visible: true },
    { id: "favorecido-cliente", label: "Favorecido / Cliente", visible: true },
    { id: "categoria-centro-de-custo", label: "Categoria & Centro de Custo", visible: true },
    { id: "conta-carteira", label: "Conta / Carteira", visible: true },
    { id: "valor-r", label: "Valor (R$)", visible: true },
    { id: "saldo-acumulado", label: "Saldo Acumulado", visible: true },
  ],
  "/fin/extrato": [
    { id: "data-da-baixa", label: "Data da Baixa", visible: true },
    { id: "conta-carteira", label: "Conta / Carteira", visible: true },
    { id: "historico-documento", label: "Histórico & Documento", visible: true },
    { id: "favorecido-origem", label: "Favorecido / Origem", visible: true },
    { id: "classificacao", label: "Classificação", visible: true },
    { id: "valor-efetivado", label: "Valor Efetivado", visible: true },
    { id: "saldo-apos-mov", label: "Saldo Após Mov.", visible: true },
    { id: "acoes", label: "Ações", visible: true, locked: true },
  ],
  "/fin/pagar": [
    { id: "vencimento", label: "Vencimento", visible: true },
    { id: "descricao-codigo", label: "Descrição & Código", visible: true },
    { id: "fornecedor", label: "Fornecedor", visible: true },
    { id: "classificacao", label: "Classificação", visible: true },
    { id: "valor-original", label: "Valor Original", visible: true },
    { id: "pago", label: "Pago", visible: true },
    { id: "saldo-aberto", label: "Saldo Aberto", visible: true },
    { id: "situacao", label: "Situação", visible: true },
    { id: "acoes", label: "Ações", visible: true, locked: true },
  ],
  "/fin/receber": [
    { id: "vencimento", label: "Vencimento", visible: true },
    { id: "descricao-codigo", label: "Descrição & Código", visible: true },
    { id: "cliente", label: "Cliente", visible: true },
    { id: "classificacao", label: "Classificação", visible: true },
    { id: "valor-original", label: "Valor Original", visible: true },
    { id: "recebido", label: "Recebido", visible: true },
    { id: "saldo-aberto", label: "Saldo Aberto", visible: true },
    { id: "situacao", label: "Situação", visible: true },
    { id: "acoes", label: "Ações", visible: true, locked: true },
  ],
  "/arq/inicio": [
    { id: "selecao", label: "Seleção", visible: true, locked: true },
    { id: "codigo", label: "Código", visible: true },
    { id: "arquivo", label: "Arquivo", visible: true },
    { id: "pessoas", label: "Pessoas", visible: true },
    { id: "tamanho", label: "Tamanho", visible: true },
    { id: "atualizado-em", label: "Atualizado em", visible: true },
    { id: "acoes", label: "Ações", visible: true, locked: true },
  ],
  "/arq/meus": [
    { id: "selecao", label: "Seleção", visible: true, locked: true },
    { id: "codigo", label: "Código", visible: true },
    { id: "arquivo", label: "Arquivo", visible: true },
    { id: "pessoas", label: "Pessoas", visible: true },
    { id: "tamanho", label: "Tamanho", visible: true },
    { id: "atualizado-em", label: "Atualizado em", visible: true },
    { id: "acoes", label: "Ações", visible: true, locked: true },
  ],
  "/arq/rede": [
    { id: "selecao", label: "Seleção", visible: true, locked: true },
    { id: "codigo", label: "Código", visible: true },
    { id: "arquivo", label: "Arquivo", visible: true },
    { id: "pessoas", label: "Pessoas", visible: true },
    { id: "tamanho", label: "Tamanho", visible: true },
    { id: "atualizado-em", label: "Atualizado em", visible: true },
    { id: "acoes", label: "Ações", visible: true, locked: true },
  ],
  "/arq/modulos": [
    { id: "selecao", label: "Seleção", visible: true, locked: true },
    { id: "codigo", label: "Código", visible: true },
    { id: "arquivo", label: "Arquivo", visible: true },
    { id: "pessoas", label: "Pessoas", visible: true },
    { id: "tamanho", label: "Tamanho", visible: true },
    { id: "atualizado-em", label: "Atualizado em", visible: true },
    { id: "acoes", label: "Ações", visible: true, locked: true },
  ],
  "/arq/acervo": [
    { id: "selecao", label: "Seleção", visible: true, locked: true },
    { id: "codigo", label: "Código", visible: true },
    { id: "arquivo", label: "Arquivo", visible: true },
    { id: "pessoas", label: "Pessoas", visible: true },
    { id: "tamanho", label: "Tamanho", visible: true },
    { id: "atualizado-em", label: "Atualizado em", visible: true },
    { id: "acoes", label: "Ações", visible: true, locked: true },
  ],
  "/arq/pastas": [
    { id: "selecao", label: "Seleção", visible: true, locked: true },
    { id: "codigo", label: "Código", visible: true },
    { id: "arquivo", label: "Arquivo", visible: true },
    { id: "pessoas", label: "Pessoas", visible: true },
    { id: "tamanho", label: "Tamanho", visible: true },
    { id: "atualizado-em", label: "Atualizado em", visible: true },
    { id: "acoes", label: "Ações", visible: true, locked: true },
  ],
  "/arq/lixo": [
    { id: "selecao", label: "Seleção", visible: true, locked: true },
    { id: "codigo", label: "Código", visible: true },
    { id: "arquivo", label: "Arquivo", visible: true },
    { id: "pessoas", label: "Pessoas", visible: true },
    { id: "tamanho", label: "Tamanho", visible: true },
    { id: "atualizado-em", label: "Atualizado em", visible: true },
    { id: "acoes", label: "Ações", visible: true, locked: true },
  ],
  "/arq/links": [
    { id: "item-compartilhado", label: "Item Compartilhado", visible: true },
    { id: "protecao", label: "Proteção", visible: true },
    { id: "downloads", label: "Downloads", visible: true },
    { id: "expira-em", label: "Expira em", visible: true },
    { id: "acoes", label: "Ações", visible: true, locked: true },
  ],
};

const DEFAULT_ROUTE_COLUMNS: Record<string, TableColumnConfig[]> = {
  ...DEFAULT_ROUTE_COLUMNS_BASE,
  "/d/sf-design/tabelas-grids": DEFAULT_ROUTE_COLUMNS_BASE["/design/tabelas-grids"],
  "/design-system/tabelas-grids": DEFAULT_ROUTE_COLUMNS_BASE["/design/tabelas-grids"],
  "/app/suprimentos/materiais": DEFAULT_ROUTE_COLUMNS_BASE["/sup/itens"],
  "/app/pessoas/todas": DEFAULT_ROUTE_COLUMNS_BASE["/pes/todas"],
  "/app/tickets/chamados": DEFAULT_ROUTE_COLUMNS_BASE["/tkt/chamados"],
  "/app/financas/fluxo-de-caixa": DEFAULT_ROUTE_COLUMNS_BASE["/fin/fluxo"],
  "/app/financas/extrato": DEFAULT_ROUTE_COLUMNS_BASE["/fin/extrato"],
  "/app/financas/contas-a-pagar": DEFAULT_ROUTE_COLUMNS_BASE["/fin/pagar"],
  "/app/financas/contas-a-receber": DEFAULT_ROUTE_COLUMNS_BASE["/fin/receber"],
  "/app/arquivos/inicio": DEFAULT_ROUTE_COLUMNS_BASE["/arq/inicio"],
  "/app/arquivos/meus-arquivos": DEFAULT_ROUTE_COLUMNS_BASE["/arq/meus"],
  "/app/arquivos/compartilhados": DEFAULT_ROUTE_COLUMNS_BASE["/arq/rede"],
  "/app/arquivos/modulos": DEFAULT_ROUTE_COLUMNS_BASE["/arq/modulos"],
  "/app/arquivos/acervo": DEFAULT_ROUTE_COLUMNS_BASE["/arq/acervo"],
  "/app/arquivos/pastas": DEFAULT_ROUTE_COLUMNS_BASE["/arq/pastas"],
  "/app/arquivos/lixeira": DEFAULT_ROUTE_COLUMNS_BASE["/arq/lixo"],
  "/app/arquivos/links": DEFAULT_ROUTE_COLUMNS_BASE["/arq/links"],
};

let currentUserId: string | null = null;
let userDbColumnsMap: Record<string, StoredColumnState> = {};
const debounceSaveTimers = new Map<string, number>();

export function resolveActiveTableKey(explicitKey?: string): string {
  if (explicitKey) return explicitKey;
  if (typeof window !== "undefined") {
    return window.location.pathname || "default-table";
  }
  return "default-table";
}

function getStorageKey(tableKey: string, userId?: string | null): string {
  const uid = userId ?? currentUserId;
  return uid
    ? `sf:table-cols:v2:${uid}:${tableKey}`
    : `sf:table-cols:v1:${tableKey}`;
}

function schedulePersistTableColumnToDb(
  tableKey: string,
  state: StoredColumnState | null
): void {
  if (!currentUserId || typeof window === "undefined") return;
  const existingTimer = debounceSaveTimers.get(tableKey);
  if (existingTimer) {
    window.clearTimeout(existingTimer);
  }
  const timer = window.setTimeout(() => {
    debounceSaveTimers.delete(tableKey);
    AXIOS_INSTANCE.put("/api/v1/auth/me/table-columns", {
      table_key: tableKey,
      state,
    }).catch(() => {
      // Fallback silencioso caso offline
    });
  }, 250);
  debounceSaveTimers.set(tableKey, timer);
}

export function hydrateUserTableColumnsConfig(
  userId: string,
  dbConfig?: Record<string, StoredColumnState> | null
): void {
  currentUserId = userId;
  const normalized: Record<string, StoredColumnState> = {};

  if (dbConfig && typeof dbConfig === "object") {
    for (const [key, val] of Object.entries(dbConfig)) {
      if (
        val &&
        Array.isArray(val.order) &&
        Array.isArray(val.hidden) &&
        (val.order.length > 0 || val.hidden.length > 0)
      ) {
        normalized[key] = {
          order: val.order.map(String),
          hidden: val.hidden.map(String),
        };
      }
    }
  }

  // Migra eventuais customizações locais v1 para o banco do usuário logado
  if (typeof window !== "undefined") {
    try {
      const legacyPrefix = "sf:table-cols:v1:";
      const legacyKeys: string[] = [];
      for (let i = 0; i < window.localStorage.length; i += 1) {
        const k = window.localStorage.key(i);
        if (k && k.startsWith(legacyPrefix)) {
          legacyKeys.push(k);
        }
      }
      for (const fullKey of legacyKeys) {
        const tKey = fullKey.slice(legacyPrefix.length);
        const raw = window.localStorage.getItem(fullKey);
        window.localStorage.removeItem(fullKey);
        if (!tKey || normalized[tKey] || !raw) continue;
        const parsed = JSON.parse(raw);
        if (parsed && Array.isArray(parsed.order) && Array.isArray(parsed.hidden)) {
          const state: StoredColumnState = {
            order: parsed.order.map(String),
            hidden: parsed.hidden.map(String),
          };
          normalized[tKey] = state;
          schedulePersistTableColumnToDb(tKey, state);
        }
      }

      // Sincroniza cache local v2 por usuário
      for (const [tKey, state] of Object.entries(normalized)) {
        window.localStorage.setItem(
          getStorageKey(tKey, userId),
          JSON.stringify(state)
        );
      }
    } catch {
      // ignore storage errors
    }
  }

  userDbColumnsMap = normalized;
  registry.forEach((entry) => {
    entry.listeners.forEach((fn) => fn());
  });
}

export function clearUserTableColumnsConfig(): void {
  currentUserId = null;
  userDbColumnsMap = {};
  registry.forEach((entry) => {
    entry.listeners.forEach((fn) => fn());
  });
}

function loadStoredState(tableKey: string): StoredColumnState | null {
  if (currentUserId && userDbColumnsMap[tableKey]) {
    return userDbColumnsMap[tableKey];
  }
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(getStorageKey(tableKey));
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed && Array.isArray(parsed.order) && Array.isArray(parsed.hidden)) {
      return parsed;
    }
  } catch {
    // ignore storage errors
  }
  return null;
}

function saveStoredState(tableKey: string, state: StoredColumnState | null): void {
  if (currentUserId) {
    if (!state) {
      delete userDbColumnsMap[tableKey];
    } else {
      userDbColumnsMap[tableKey] = state;
    }
    schedulePersistTableColumnToDb(tableKey, state);
  }
  if (typeof window === "undefined") return;
  try {
    if (!state) {
      window.localStorage.removeItem(getStorageKey(tableKey));
    } else {
      window.localStorage.setItem(getStorageKey(tableKey), JSON.stringify(state));
    }
  } catch {
    // ignore storage errors
  }
}

function ensureEntry(tableKey: string): TableRegistryEntry {
  let entry = registry.get(tableKey);
  if (!entry) {
    entry = {
      baseColumns: DEFAULT_ROUTE_COLUMNS[tableKey] || [],
      listeners: new Set(),
    };
    registry.set(tableKey, entry);
  }
  return entry;
}

function notifyListeners(tableKey: string): void {
  const entry = registry.get(tableKey);
  if (!entry) return;
  entry.listeners.forEach((fn) => fn());
}

export function registerTableBaseColumns(
  tableKey: string,
  columns: TableColumnConfig[]
): void {
  if (!columns.length) return;
  const entry = ensureEntry(tableKey);
  const prevSig = entry.baseColumns
    .map((c) => `${c.id}:${c.label}:${Boolean(c.locked)}:${c.defaultVisible ?? true}`)
    .join("|");
  const nextSig = columns
    .map((c) => `${c.id}:${c.label}:${Boolean(c.locked)}:${c.defaultVisible ?? true}`)
    .join("|");
  if (prevSig !== nextSig) {
    entry.baseColumns = columns;
    notifyListeners(tableKey);
  }
}

export function computeResolvedColumns(tableKey: string): TableColumnConfig[] {
  const entry = ensureEntry(tableKey);
  const base = entry.baseColumns;
  if (!base.length) return [];

  const stored = loadStoredState(tableKey);
  if (!stored) {
    return base.map((c) => ({
      ...c,
      visible: c.locked ? true : c.defaultVisible !== false,
    }));
  }

  const hiddenSet = new Set(stored.hidden);
  const byId = new Map(base.map((c) => [c.id, c]));
  const ordered: TableColumnConfig[] = [];
  const visited = new Set<string>();

  // If first column in base is locked (e.g. Ações or Seleção at col 0), keep it pinned at index 0
  if (base[0]?.locked) {
    ordered.push({ ...base[0], visible: true });
    visited.add(base[0].id);
  }

  // If last column in base is locked (e.g. Ações at last col), reserve it for the end
  const trailingLocked =
    base.length > 1 && base[base.length - 1]?.locked
      ? base[base.length - 1]
      : null;
  if (trailingLocked) {
    visited.add(trailingLocked.id);
  }

  for (const id of stored.order) {
    if (visited.has(id)) continue;
    const col = byId.get(id);
    if (col) {
      ordered.push({
        ...col,
        visible: col.locked ? true : !hiddenSet.has(col.id),
      });
      visited.add(id);
    }
  }

  for (const col of base) {
    if (!visited.has(col.id)) {
      ordered.push({
        ...col,
        visible: col.locked ? true : !hiddenSet.has(col.id),
      });
      visited.add(col.id);
    }
  }

  if (trailingLocked) {
    ordered.push({ ...trailingLocked, visible: true });
  }

  // Ensure at least 1 non-locked column remains visible
  const nonLockedVisible = ordered.filter((c) => !c.locked && c.visible);
  if (nonLockedVisible.length === 0) {
    const firstNonLocked = ordered.find((c) => !c.locked);
    if (firstNonLocked) {
      firstNonLocked.visible = true;
    }
  }

  return ordered;
}

export function isTableColumnsCustomized(tableKey: string): boolean {
  return loadStoredState(tableKey) !== null;
}

export function updateTableColumnsState(
  tableKey: string,
  nextColumns: TableColumnConfig[]
): void {
  const entry = ensureEntry(tableKey);
  const base = entry.baseColumns;
  const order = nextColumns.map((c) => c.id);
  const hidden = nextColumns
    .filter((c) => !c.locked && !c.visible)
    .map((c) => c.id);

  const isDefaultOrder =
    base.length === order.length && base.every((c, idx) => c.id === order[idx]);
  const defaultHidden = base
    .filter((c) => !c.locked && c.defaultVisible === false)
    .map((c) => c.id);
  const isDefaultHidden =
    hidden.length === defaultHidden.length &&
    hidden.every((id) => defaultHidden.includes(id));

  if (isDefaultOrder && isDefaultHidden) {
    saveStoredState(tableKey, null);
  } else {
    saveStoredState(tableKey, { order, hidden });
  }
  notifyListeners(tableKey);
}

export function resetTableColumnsState(tableKey: string): void {
  saveStoredState(tableKey, null);
  notifyListeners(tableKey);
}

export function useTableColumns(explicitKey?: string) {
  const tableKey = resolveActiveTableKey(explicitKey);
  const [, forceRender] = React.useReducer((x: number) => x + 1, 0);

  React.useEffect(() => {
    const entry = ensureEntry(tableKey);
    entry.listeners.add(forceRender);
    return () => {
      entry.listeners.delete(forceRender);
    };
  }, [tableKey]);

  const columns = computeResolvedColumns(tableKey);
  const customized = isTableColumnsCustomized(tableKey);

  const toggleColumn = React.useCallback(
    (colId: string) => {
      const current = computeResolvedColumns(tableKey);
      const target = current.find((c) => c.id === colId);
      if (!target || target.locked) return;

      const visibleNonLocked = current.filter((c) => !c.locked && c.visible);
      if (target.visible && visibleNonLocked.length <= 1) {
        return; // keep at least one data column visible
      }

      const updated = current.map((c) =>
        c.id === colId ? { ...c, visible: !c.visible } : c
      );
      updateTableColumnsState(tableKey, updated);
    },
    [tableKey]
  );

  const moveColumn = React.useCallback(
    (fromIndex: number, toIndex: number) => {
      const current = [...computeResolvedColumns(tableKey)];
      if (
        fromIndex < 0 ||
        toIndex < 0 ||
        fromIndex >= current.length ||
        toIndex >= current.length ||
        fromIndex === toIndex
      ) {
        return;
      }
      if (current[fromIndex]?.locked || current[toIndex]?.locked) {
        return;
      }
      const [moved] = current.splice(fromIndex, 1);
      current.splice(toIndex, 0, moved);
      updateTableColumnsState(tableKey, current);
    },
    [tableKey]
  );

  const resetColumns = React.useCallback(() => {
    resetTableColumnsState(tableKey);
  }, [tableKey]);

  const showAllColumns = React.useCallback(() => {
    const current = computeResolvedColumns(tableKey);
    const updated = current.map((c) => ({ ...c, visible: true }));
    updateTableColumnsState(tableKey, updated);
  }, [tableKey]);

  return {
    tableKey,
    columns,
    customized,
    toggleColumn,
    moveColumn,
    resetColumns,
    showAllColumns,
  };
}

export interface ColumnSelectorProps {
  tableKey?: string;
  align?: "left" | "right" | "trigger-center";
  side?: "bottom" | "top";
  onOpenChange?: (open: boolean) => void;
  className?: string;
}

export const ColumnSelector: React.FC<ColumnSelectorProps> = ({
  tableKey,
  align = "right",
  side = "bottom",
  onOpenChange,
  className,
}) => {
  const {
    columns,
    customized,
    toggleColumn,
    moveColumn,
    resetColumns,
    showAllColumns,
  } = useTableColumns(tableKey);
  const { open, updateOpen, coords, triggerRef, menuRef } = useActionMenuPortal({
    align,
    side,
    onOpenChange,
    highlightTableRow: false,
  });
  const [dragIdx, setDragIdx] = React.useState<number | null>(null);
  const [dragOverIdx, setDragOverIdx] = React.useState<number | null>(null);

  if (columns.length === 0) {
    return null;
  }

  const visibleCount = columns.filter((c) => c.visible).length;
  const visibleNonLockedCount = columns.filter(
    (c) => !c.locked && c.visible
  ).length;
  const hiddenCount = columns.filter((c) => !c.locked && !c.visible).length;

  return (
    <div className="relative inline-flex shrink-0">
      <button
        ref={triggerRef}
        type="button"
        data-sf-column-selector-trigger="true"
        onClick={(e) => {
          e.stopPropagation();
          updateOpen(!open);
        }}
        title="Selecionar e ordenar colunas da grade"
        aria-label="Selecionar colunas da grade"
        aria-expanded={open}
        className={cn(
          "relative inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-border bg-background text-muted-foreground shadow-2xs transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring cursor-pointer",
          open && "border-primary bg-primary/10 text-primary ring-1 ring-primary/30",
          !open && customized && "border-primary/50 text-primary bg-primary/5",
          className
        )}
      >
        <IconColumns size={15} stroke={1.8} />
        {customized && (
          <span
            className="absolute top-0.5 right-0.5 h-1.5 w-1.5 rounded-full bg-primary"
            aria-hidden="true"
          />
        )}
      </button>

      {open &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={menuRef}
            role="dialog"
            aria-label="Configuração de colunas da tabela"
            data-testid="column-selector-content"
            style={coords}
            onClick={(e) => e.stopPropagation()}
            className="fixed z-[100] w-72 max-w-[calc(100vw-16px)] max-h-[calc(100vh-16px)] rounded-xl border border-border bg-card text-card-foreground shadow-xl overflow-hidden animate-in fade-in-0 zoom-in-95 duration-100"
          >
            <div className="flex items-center justify-between gap-2 border-b border-border bg-muted/30 px-3.5 py-2.5">
              <div className="flex items-center gap-1.5 min-w-0">
                <IconColumns size={14} className="text-primary shrink-0" />
                <span className="text-xs font-bold text-foreground truncate">
                  Colunas da Grade
                </span>
                <span className="font-mono text-[10px] text-muted-foreground shrink-0">
                  ({visibleCount}/{columns.length})
                </span>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                {hiddenCount > 0 && (
                  <button
                    type="button"
                    onClick={showAllColumns}
                    className="text-[11px] font-semibold text-primary hover:underline cursor-pointer"
                    title="Mostrar todas as colunas preservando a ordem atual"
                  >
                    Mostrar todas
                  </button>
                )}

                {customized && (
                  <button
                    type="button"
                    onClick={resetColumns}
                    className="inline-flex items-center gap-1 text-[11px] font-semibold text-primary hover:underline cursor-pointer"
                    title="Restaurar colunas e ordem padrão"
                  >
                    <IconRotateClockwise size={12} />
                    <span>Restaurar</span>
                  </button>
                )}
              </div>
            </div>

          <div className="max-h-72 overflow-y-auto divide-y divide-border/50 p-1.5">
            {columns.map((col, idx) => {
              const isLocked = Boolean(col.locked);
              const canMoveUp =
                !isLocked && idx > 0 && !columns[idx - 1]?.locked;
              const canMoveDown =
                !isLocked &&
                idx < columns.length - 1 &&
                !columns[idx + 1]?.locked;
              const isLastVisibleDataCol =
                !isLocked && col.visible && visibleNonLockedCount <= 1;

              return (
                <div
                  key={col.id}
                  draggable={!isLocked}
                  onDragStart={() => {
                    if (!isLocked) setDragIdx(idx);
                  }}
                  onDragOver={(e) => {
                    if (isLocked || dragIdx === null || dragIdx === idx) return;
                    e.preventDefault();
                    setDragOverIdx(idx);
                  }}
                  onDragLeave={() => {
                    if (dragOverIdx === idx) setDragOverIdx(null);
                  }}
                  onDrop={(e) => {
                    e.preventDefault();
                    if (dragIdx !== null && dragIdx !== idx && !isLocked) {
                      moveColumn(dragIdx, idx);
                    }
                    setDragIdx(null);
                    setDragOverIdx(null);
                  }}
                  onDragEnd={() => {
                    setDragIdx(null);
                    setDragOverIdx(null);
                  }}
                  className={cn(
                    "flex items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-xs transition-colors",
                    dragOverIdx === idx && "bg-primary/10 border border-primary/30",
                    isLocked ? "opacity-75 bg-muted/20" : "hover:bg-muted/40"
                  )}
                >
                  <div className="flex items-center gap-2 min-w-0 flex-1">
                    {isLocked ? (
                      <span
                        className="inline-flex w-4 items-center justify-center text-muted-foreground"
                        title="Coluna fixa obrigatória"
                      >
                        <IconLock size={13} />
                      </span>
                    ) : (
                      <span
                        className="inline-flex w-4 items-center justify-center text-muted-foreground/70 hover:text-foreground cursor-grab active:cursor-grabbing"
                        title="Arraste para reordenar"
                      >
                        <IconGripVertical size={14} />
                      </span>
                    )}

                    <label className="flex items-center gap-2 min-w-0 flex-1 cursor-pointer select-none text-xs font-normal text-foreground">
                      <input
                        type="checkbox"
                        checked={col.visible}
                        disabled={isLocked || isLastVisibleDataCol}
                        onChange={() => toggleColumn(col.id)}
                        className="h-3.5 w-3.5 rounded border-border accent-primary cursor-pointer disabled:cursor-not-allowed"
                      />
                      <span
                        className={cn(
                          "truncate",
                          !col.visible && "text-muted-foreground line-through"
                        )}
                      >
                        {col.label}
                      </span>
                    </label>
                  </div>

                  {!isLocked ? (
                    <div className="flex items-center gap-0.5 shrink-0">
                      <button
                        type="button"
                        disabled={!canMoveUp}
                        onClick={() => moveColumn(idx, idx - 1)}
                        title="Mover coluna para cima"
                        aria-label={`Mover ${col.label} para cima`}
                        className="p-1 rounded text-muted-foreground hover:text-foreground hover:bg-muted disabled:opacity-30 disabled:pointer-events-none cursor-pointer"
                      >
                        <IconArrowUp size={12} />
                      </button>
                      <button
                        type="button"
                        disabled={!canMoveDown}
                        onClick={() => moveColumn(idx, idx + 1)}
                        title="Mover coluna para baixo"
                        aria-label={`Mover ${col.label} para baixo`}
                        className="p-1 rounded text-muted-foreground hover:text-foreground hover:bg-muted disabled:opacity-30 disabled:pointer-events-none cursor-pointer"
                      >
                        <IconArrowDown size={12} />
                      </button>
                    </div>
                  ) : (
                    <span className="text-[10px] font-mono uppercase text-muted-foreground px-1">
                      Fixa
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        </div>,
          document.body
        )}
    </div>
  );
};
