import * as React from "react";
import {
  IconBolt,
  IconCaretDownFilled,
  IconCaretUpFilled,
  IconChevronLeft,
  IconChevronRight,
  IconInbox,
} from "@tabler/icons-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import {
  TableColumnConfig,
  registerTableBaseColumns,
  useTableColumns,
} from "./column-selector";

export interface EmptyStateProps {
  title: string;
  description?: string;
  icon?: React.ReactNode;
  actionLabel?: string;
  onAction?: () => void;
  action?: React.ReactNode;
  className?: string;
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  title,
  description,
  icon,
  actionLabel,
  onAction,
  action,
  className,
  ...rest
}) => {
  const sfAttrs = Object.fromEntries(
    Object.entries(rest as Record<string, unknown>).filter(([k]) => k.startsWith("data-sf-"))
  );
  return (
    <div
      {...sfAttrs}
      className={cn(
        "flex flex-col items-center justify-center py-12 px-4 text-center",
        className
      )}
    >
      <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-muted text-muted-foreground">
        {icon ?? <IconInbox size={24} stroke={1.5} />}
      </div>
      <h3 className="text-sm font-semibold text-foreground">{title}</h3>
      {description && (
        <p className="mt-1 max-w-md text-xs text-muted-foreground">{description}</p>
      )}
      {action ? (
        <div className="mt-4">{action}</div>
      ) : (
        actionLabel &&
        onAction && (
          <Button size="sm" variant="outline" onClick={onAction} className="mt-4 h-8 text-xs">
            {actionLabel}
          </Button>
        )
      )}
    </div>
  );
};

export type DataTableSortDirection = "asc" | "desc";

export interface DataTableSortState {
  columnId: string;
  direction: DataTableSortDirection;
}

export function nextDateSortState(
  current: DataTableSortState | null,
  columnId: string
): DataTableSortState | null {
  if (!current || current.columnId !== columnId) {
    return { columnId, direction: "desc" };
  }
  if (current.direction === "desc") {
    return { columnId, direction: "asc" };
  }
  return null;
}

const EMPTY_DATE_VALUE_RE = /^(--|—|-|n\/a|sem\s+prazo)$/i;
const ISO_DATE_RE =
  /(?:^|[^\d])(\d{4})-(\d{2})-(\d{2})(?:[T\s](\d{2}):(\d{2})(?::(\d{2}))?)?(?=$|[^\d])/;
const BR_DATE_RE =
  /(?:^|[^\d])(\d{1,2})\/(\d{1,2})\/(\d{2,4})(?:\s*(?:[-–•,]|às|as)?\s*(\d{1,2}):(\d{2})(?::(\d{2}))?)?(?=$|[^\d])/;
const BR_DATE_START_RE = /^\d{1,2}\/\d{1,2}\/\d{2,4}(?=$|[^\d])/;
const ISO_DATE_START_RE = /^\d{4}-\d{2}-\d{2}(?=$|[^\d])/;

function toValidatedUtcTimestamp(
  year: number,
  month: number,
  day: number,
  hour = 0,
  minute = 0,
  second = 0
): number | null {
  if (
    month < 1 ||
    month > 12 ||
    day < 1 ||
    day > 31 ||
    hour < 0 ||
    hour > 23 ||
    minute < 0 ||
    minute > 59 ||
    second < 0 ||
    second > 59
  ) {
    return null;
  }
  const dt = new Date(Date.UTC(year, month - 1, day, hour, minute, second));
  if (
    dt.getUTCFullYear() !== year ||
    dt.getUTCMonth() !== month - 1 ||
    dt.getUTCDate() !== day
  ) {
    return null;
  }
  return dt.getTime();
}

export function parseDateSortTimestamp(raw: string): number | null {
  const trimmed = String(raw ?? "").trim();
  if (!trimmed || EMPTY_DATE_VALUE_RE.test(trimmed)) {
    return null;
  }

  const isoMatch = ISO_DATE_RE.exec(trimmed);
  const brMatch = BR_DATE_RE.exec(trimmed);

  type Candidate = {
    index: number;
    kind: "iso" | "br";
    match: RegExpExecArray;
  };
  const candidates: Candidate[] = [];
  if (isoMatch) {
    candidates.push({ index: isoMatch.index, kind: "iso", match: isoMatch });
  }
  if (brMatch) {
    candidates.push({ index: brMatch.index, kind: "br", match: brMatch });
  }
  if (candidates.length === 0) {
    return null;
  }

  candidates.sort((a, b) => a.index - b.index);
  const first = candidates[0];

  if (first.kind === "iso") {
    const year = Number(first.match[1]);
    const month = Number(first.match[2]);
    const day = Number(first.match[3]);
    const hour = first.match[4] !== undefined ? Number(first.match[4]) : 0;
    const minute = first.match[5] !== undefined ? Number(first.match[5]) : 0;
    const second = first.match[6] !== undefined ? Number(first.match[6]) : 0;
    return toValidatedUtcTimestamp(year, month, day, hour, minute, second);
  }

  const day = Number(first.match[1]);
  const month = Number(first.match[2]);
  const rawYear = Number(first.match[3]);
  const year = first.match[3].length === 2 ? 2000 + rawYear : rawYear;
  const hour = first.match[4] !== undefined ? Number(first.match[4]) : 0;
  const minute = first.match[5] !== undefined ? Number(first.match[5]) : 0;
  const second = first.match[6] !== undefined ? Number(first.match[6]) : 0;
  return toValidatedUtcTimestamp(year, month, day, hour, minute, second);
}

export interface TableSortIndicatorProps {
  direction?: DataTableSortDirection | null;
  className?: string;
}

export const TableSortIndicator: React.FC<TableSortIndicatorProps> = ({
  direction = null,
  className,
}) => {
  const isAsc = direction === "asc";
  const isDesc = direction === "desc";
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-flex flex-col items-center justify-center -space-y-1 shrink-0 leading-none",
        className
      )}
    >
      <IconCaretUpFilled
        size={10}
        className={cn(
          "transition-colors",
          isAsc
            ? "text-primary"
            : isDesc
              ? "text-muted-foreground/30"
              : "text-muted-foreground/40 group-hover/sort:text-muted-foreground/70"
        )}
      />
      <IconCaretDownFilled
        size={10}
        className={cn(
          "transition-colors",
          isDesc
            ? "text-primary"
            : isAsc
              ? "text-muted-foreground/30"
              : "text-muted-foreground/40 group-hover/sort:text-muted-foreground/70"
        )}
      />
    </span>
  );
};

export interface DataTablePaginationProps {
  page: number;
  pageSize: number;
  totalItems: number;
  onPageChange?: (nextPage: number) => void;
}

export interface DataTableCardProps {
  children: React.ReactNode;
  pagination?: DataTablePaginationProps;
  tableKey?: string;
  sort?: DataTableSortState | null;
  onSortChange?: (next: DataTableSortState | null) => void;
  className?: string;
}

function extractNodeText(node: React.ReactNode): string {
  if (node === null || node === undefined || typeof node === "boolean") {
    return "";
  }
  if (typeof node === "string" || typeof node === "number") {
    return String(node);
  }
  if (Array.isArray(node)) {
    return node.map(extractNodeText).join(" ");
  }
  if (React.isValidElement(node)) {
    const props = node.props as { children?: React.ReactNode };
    return extractNodeText(props.children);
  }
  return "";
}

function slugifyColumnLabel(raw: string, fallbackIndex: number): string {
  const normalized = raw
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return normalized || `col-${fallbackIndex}`;
}

interface DiscoveredColumn extends TableColumnConfig {
  originalIndex: number;
}

interface SortContextOptions {
  activeSort: DataTableSortState | null;
  isControlledSort: boolean;
  onToggleSort: (columnId: string) => void;
}

const EXACT_DATE_SLUGS = new Set([
  "data",
  "datas",
  "vencimento",
  "prazo",
  "prazo-sla",
  "emissao",
  "pagamento",
  "recebimento",
  "baixa",
  "ingresso",
  "validade",
  "competencia",
  "cadastro",
  "criacao",
  "atualizacao",
  "inicio",
  "termino",
  "conclusao",
  "agendamento",
  "previsao",
  "expiracao",
]);

const TEMPORAL_EM_SLUGS = new Set([
  "criado-em",
  "atualizado-em",
  "expira-em",
  "pago-em",
  "recebido-em",
  "baixado-em",
  "enviado-em",
  "publicado-em",
  "concluido-em",
  "fechado-em",
  "aberto-em",
  "iniciado-em",
  "finalizado-em",
  "agendado-em",
  "cadastrado-em",
  "registrado-em",
  "emitido-em",
  "aprovado-em",
  "assinado-em",
  "resolvido-em",
]);

function isDateColumnByHeader(columnId: string, label: string): boolean {
  const candidates = [columnId, slugifyColumnLabel(label, 0)];
  for (const raw of candidates) {
    const slug = raw.replace(/-\d+$/, "");
    if (!slug) continue;
    if (EXACT_DATE_SLUGS.has(slug) || TEMPORAL_EM_SLUGS.has(slug)) {
      return true;
    }
    if (
      slug.startsWith("data-") ||
      slug.startsWith("dt-") ||
      slug.startsWith("vencimento-") ||
      slug.startsWith("prazo-") ||
      slug.endsWith("-data") ||
      slug.endsWith("-vencimento") ||
      slug.endsWith("-prazo")
    ) {
      return true;
    }
  }
  return false;
}

function startsWithDateLiteral(raw: string): boolean {
  const trimmed = String(raw ?? "").trim();
  if (!BR_DATE_START_RE.test(trimmed) && !ISO_DATE_START_RE.test(trimmed)) {
    return false;
  }
  return parseDateSortTimestamp(trimmed) !== null;
}

function containsButtonElement(node: React.ReactNode): boolean {
  if (Array.isArray(node)) {
    return node.some(containsButtonElement);
  }
  if (!React.isValidElement(node)) {
    return false;
  }
  if (node.type === "button") {
    return true;
  }
  const props = node.props as { children?: React.ReactNode };
  if (props && props.children) {
    return containsButtonElement(props.children);
  }
  return false;
}

function extractFirstTrFromEntry(
  entry: React.ReactNode
): React.ReactElement<{ children?: React.ReactNode }> | null {
  if (!React.isValidElement(entry)) {
    return null;
  }
  if (entry.type === "tr") {
    return entry as React.ReactElement<{ children?: React.ReactNode }>;
  }
  if (entry.type === React.Fragment) {
    const fragProps = entry.props as { children?: React.ReactNode };
    const children = React.Children.toArray(fragProps.children);
    for (const child of children) {
      const found = extractFirstTrFromEntry(child);
      if (found) return found;
    }
  }
  return null;
}

function getRowCells(
  trEl: React.ReactElement<{ children?: React.ReactNode }>
): React.ReactElement<Record<string, any>>[] {
  return React.Children.toArray(trEl.props.children).filter(
    (c): c is React.ReactElement<Record<string, any>> => React.isValidElement(c)
  );
}

function extractCellSortTimestamp(
  cell: React.ReactElement<Record<string, any>>
): number | null {
  const explicitValue = cell.props["data-sort-value"];
  if (explicitValue !== undefined && explicitValue !== null) {
    const asString = String(explicitValue).trim();
    const parsed = parseDateSortTimestamp(asString);
    if (parsed !== null) {
      return parsed;
    }
    if (asString !== "" && Number.isFinite(Number(asString))) {
      return Number(asString);
    }
    return null;
  }
  return parseDateSortTimestamp(extractNodeText(cell.props.children));
}

function inspectAndTransformNode(
  node: React.ReactNode,
  resolvedColumns: TableColumnConfig[],
  onDiscover: (cols: TableColumnConfig[]) => void,
  sortContext: SortContextOptions
): React.ReactNode {
  if (Array.isArray(node)) {
    return React.Children.map(node, (child) =>
      inspectAndTransformNode(child, resolvedColumns, onDiscover, sortContext)
    );
  }

  if (!React.isValidElement(node)) {
    return node;
  }

  if (node.type === React.Fragment) {
    const fragProps = node.props as { children?: React.ReactNode };
    const mappedChildren = React.Children.map(fragProps.children, (child) =>
      inspectAndTransformNode(child, resolvedColumns, onDiscover, sortContext)
    );
    return React.cloneElement(node, fragProps, mappedChildren);
  }

  if (node.type === "table") {
    const tableProps = node.props as { children?: React.ReactNode };
    const tableChildren = React.Children.toArray(tableProps.children);

    const theadIdx = tableChildren.findIndex(
      (child) => React.isValidElement(child) && child.type === "thead"
    );
    if (theadIdx === -1) {
      return node;
    }

    const theadEl = tableChildren[theadIdx] as React.ReactElement<{
      children?: React.ReactNode;
    }>;
    const theadRows = React.Children.toArray(theadEl.props.children);
    const headerTrIdx = theadRows.findIndex(
      (r) => React.isValidElement(r) && r.type === "tr"
    );
    if (headerTrIdx === -1) {
      return node;
    }

    const headerTr = theadRows[headerTrIdx] as React.ReactElement<{
      children?: React.ReactNode;
    }>;
    const thNodes = React.Children.toArray(headerTr.props.children).filter(
      (c): c is React.ReactElement<Record<string, any>> =>
        React.isValidElement(c) && (c.type === "th" || c.type === "td")
    );

    if (
      thNodes.length < 2 ||
      thNodes.some((th) => Number(th.props.colSpan || 1) > 1)
    ) {
      return node;
    }

    const usedIds = new Set<string>();
    const discovered: DiscoveredColumn[] = thNodes.map((th, idx) => {
      const explicitLabel = th.props["data-col-label"];
      const rawText = extractNodeText(th.props.children).replace(/\s+/g, " ").trim();
      const label = explicitLabel || rawText || `Coluna ${idx + 1}`;
      let baseId =
        th.props["data-col-id"] || slugifyColumnLabel(label, idx);
      if (usedIds.has(baseId)) {
        baseId = `${baseId}-${idx}`;
      }
      usedIds.add(baseId);

      const isActionCol =
        baseId === "acoes" ||
        label.toLowerCase() === "ações" ||
        label.toLowerCase() === "acoes";
      const isLockedCol =
        Boolean(th.props["data-col-locked"]) ||
        isActionCol ||
        baseId === "selecao";
      const defaultVisible = th.props["data-col-default-visible"] !== false;

      return {
        id: baseId,
        label,
        visible: isLockedCol ? true : defaultVisible,
        locked: isLockedCol,
        defaultVisible,
        originalIndex: idx,
      };
    });

    onDiscover(
      discovered.map(({ originalIndex: _, ...rest }) => rest)
    );

    // Amostra o primeiro tbody para detectar colunas cujas células são datas
    const totalOriginalCols = thNodes.length;
    const firstTbodyEl = tableChildren.find(
      (section): section is React.ReactElement<{ children?: React.ReactNode }> =>
        React.isValidElement(section) && section.type === "tbody"
    );
    const sampleCellRows: React.ReactElement<Record<string, any>>[][] = [];
    if (firstTbodyEl) {
      const entries = React.Children.toArray(firstTbodyEl.props.children);
      for (const entry of entries) {
        if (sampleCellRows.length >= 12) break;
        const trEl = extractFirstTrFromEntry(entry);
        if (!trEl) continue;
        const cells = getRowCells(trEl);
        if (cells.length === totalOriginalCols) {
          sampleCellRows.push(cells);
        }
      }
    }

    const sortableByOrigIdx: boolean[] = thNodes.map((th, idx) => {
      const meta = discovered[idx];
      const isActionCol =
        meta.id === "acoes" ||
        meta.label.toLowerCase() === "ações" ||
        meta.label.toLowerCase() === "acoes";
      if (isActionCol || meta.id === "selecao") {
        return false;
      }
      if (containsButtonElement(th.props.children)) {
        return false;
      }
      const explicitSortable = th.props["data-sortable"];
      if (explicitSortable === false || explicitSortable === "false") {
        return false;
      }
      if (
        th.props["data-col-type"] === "date" ||
        explicitSortable === true ||
        explicitSortable === "true"
      ) {
        return true;
      }
      if (isDateColumnByHeader(meta.id, meta.label)) {
        return true;
      }
      if (sampleCellRows.length === 0) {
        return false;
      }
      let nonEmptyCount = 0;
      let dateMatchCount = 0;
      for (const rowCells of sampleCellRows) {
        const cell = rowCells[idx];
        if (!cell) continue;
        const rawText = extractNodeText(cell.props.children).trim();
        if (!rawText || EMPTY_DATE_VALUE_RE.test(rawText)) continue;
        nonEmptyCount += 1;
        if (startsWithDateLiteral(rawText)) {
          dateMatchCount += 1;
        }
      }
      return nonEmptyCount > 0 && dateMatchCount / nonEmptyCount >= 0.6;
    });

    // Determine active ordered indices
    const discoveredById = new Map(discovered.map((d) => [d.id, d]));
    let activeIndices: number[] = [];

    const hasUnregisteredDiscoveredCol =
      resolvedColumns.length > 0 &&
      discovered.some((d) => !resolvedColumns.some((rc) => rc.id === d.id));
    const isNaturalSubsetWithoutHidden =
      hasUnregisteredDiscoveredCol &&
      resolvedColumns.every((rc) => rc.visible) &&
      (() => {
        let prevIdx = -1;
        for (const rc of resolvedColumns) {
          const d = discoveredById.get(rc.id);
          if (!d) continue;
          if (d.originalIndex < prevIdx) return false;
          prevIdx = d.originalIndex;
        }
        return true;
      })();

    if (resolvedColumns.length > 0 && !isNaturalSubsetWithoutHidden) {
      const seen = new Set<string>();
      for (const rc of resolvedColumns) {
        const d = discoveredById.get(rc.id);
        if (d) {
          seen.add(d.id);
          if (rc.visible || d.locked) {
            activeIndices.push(d.originalIndex);
          }
        }
      }
      for (const d of discovered) {
        if (!seen.has(d.id) && d.visible) {
          activeIndices.push(d.originalIndex);
        }
      }
    }

    if (activeIndices.length === 0) {
      activeIndices = discovered
        .filter((d) => d.visible)
        .map((d) => d.originalIndex);
    }

    const isIdentityOrder =
      activeIndices.length === totalOriginalCols &&
      activeIndices.every((val, i) => val === i);

    const activeSort = sortContext.activeSort;
    const sortTargetOrigIdx = activeSort
      ? discovered.findIndex(
          (d, idx) => d.id === activeSort.columnId && sortableByOrigIdx[idx]
        )
      : -1;
    const shouldSortTbody =
      !sortContext.isControlledSort &&
      activeSort !== null &&
      sortTargetOrigIdx !== -1;

    const renderThCell = (origIdx: number) => {
      const th = thNodes[origIdx];
      const meta = discovered[origIdx];
      const isActionHeader =
        meta?.id === "acoes" ||
        meta?.label.toLowerCase() === "ações" ||
        meta?.label.toLowerCase() === "acoes";
      if (isActionHeader) {
        return React.cloneElement(
          th,
          {
            ...th.props,
            title: th.props.title || "Ações",
            "aria-label": th.props["aria-label"] || "Ações",
          },
          <span
            className="inline-flex h-3.5 items-center justify-center leading-none align-middle"
            title="Ações"
          >
            <IconBolt size={13} stroke={2} className="text-muted-foreground" />
            <span className="sr-only">Ações</span>
          </span>
        );
      }

      if (!sortableByOrigIdx[origIdx]) {
        return th;
      }

      const activeDir: DataTableSortDirection | null =
        activeSort && activeSort.columnId === meta.id
          ? activeSort.direction
          : null;
      const ariaSort: "ascending" | "descending" | "none" =
        activeDir === "asc"
          ? "ascending"
          : activeDir === "desc"
            ? "descending"
            : "none";
      const thClassName = String(th.props.className || "");
      const alignClass = /\btext-right\b/.test(thClassName)
        ? "justify-end"
        : /\btext-center\b/.test(thClassName)
          ? "justify-center"
          : "justify-start";
      const tooltip = !activeDir
        ? `Ordenar por ${meta.label} (mais recente primeiro)`
        : activeDir === "desc"
          ? `Ordenar por ${meta.label} (mais antiga primeiro)`
          : `Restaurar ordem padrão de ${meta.label}`;

      return React.cloneElement(
        th,
        {
          ...th.props,
          "aria-sort": ariaSort,
        },
        <button
          type="button"
          onClick={() => sortContext.onToggleSort(meta.id)}
          title={tooltip}
          data-sf-sort-trigger={meta.id}
          data-sf-sort-direction={activeDir ?? "none"}
          className={cn(
            "group/sort inline-flex w-full items-center gap-1.5 uppercase tracking-wider transition-colors hover:text-foreground focus:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-sm cursor-pointer",
            alignClass,
            activeDir && "text-foreground"
          )}
        >
          <span>{th.props.children}</span>
          <TableSortIndicator direction={activeDir} />
        </button>
      );
    };

    const newHeaderTr = React.cloneElement(
      headerTr,
      headerTr.props,
      activeIndices.map((origIdx) => renderThCell(origIdx))
    );
    const newTheadRows = [...theadRows];
    newTheadRows[headerTrIdx] = newHeaderTr;
    const newThead = React.cloneElement(theadEl, theadEl.props, newTheadRows);

    const newTableChildren = tableChildren.map((section, sIdx) => {
      if (sIdx === theadIdx) {
        return newThead;
      }
      if (
        React.isValidElement(section) &&
        (section.type === "tbody" || section.type === "tfoot")
      ) {
        const isTbody = section.type === "tbody";
        if (isIdentityOrder && !(isTbody && shouldSortTbody)) {
          return section;
        }
        const secEl = section as React.ReactElement<{
          children?: React.ReactNode;
        }>;
        let orderedEntries = React.Children.toArray(secEl.props.children);

        if (isTbody && shouldSortTbody && activeSort) {
          type ChildArrayItem = (typeof orderedEntries)[number];
          type SortableEntry = {
            entry: ChildArrayItem;
            slotIndex: number;
            pos: number;
            ts: number | null;
          };
          const sortableEntries: SortableEntry[] = [];
          orderedEntries.forEach((entry, slotIndex) => {
            const trEl = extractFirstTrFromEntry(entry);
            if (!trEl) return;
            const cells = getRowCells(trEl);
            if (cells.length !== totalOriginalCols) return;
            const targetCell = cells[sortTargetOrigIdx];
            sortableEntries.push({
              entry,
              slotIndex,
              pos: sortableEntries.length,
              ts: targetCell ? extractCellSortTimestamp(targetCell) : null,
            });
          });

          if (sortableEntries.length > 1) {
            const slots = sortableEntries.map((item) => item.slotIndex);
            sortableEntries.sort((a, b) => {
              if (a.ts === null && b.ts === null) return a.pos - b.pos;
              if (a.ts === null) return 1;
              if (b.ts === null) return -1;
              const diff =
                activeSort.direction === "asc" ? a.ts - b.ts : b.ts - a.ts;
              return diff !== 0 ? diff : a.pos - b.pos;
            });
            orderedEntries = [...orderedEntries];
            slots.forEach((slotIndex, i) => {
              orderedEntries[slotIndex] = sortableEntries[i].entry;
            });
          }
        }

        if (isIdentityOrder) {
          return React.cloneElement(secEl, secEl.props, orderedEntries);
        }

        const transformRowNode = (row: React.ReactNode): React.ReactNode => {
          if (!React.isValidElement(row)) {
            return row;
          }
          if (row.type === React.Fragment) {
            const fragProps = row.props as { children?: React.ReactNode };
            return React.cloneElement(
              row,
              fragProps,
              React.Children.map(fragProps.children, transformRowNode)
            );
          }
          if (row.type !== "tr") {
            return row;
          }
          const trEl = row as React.ReactElement<{
            children?: React.ReactNode;
          }>;
          const cells = getRowCells(trEl);
          if (cells.length === totalOriginalCols) {
            return React.cloneElement(
              trEl,
              trEl.props,
              activeIndices.map((origIdx) => cells[origIdx])
            );
          }
          if (
            cells.length === 1 &&
            Number(cells[0].props?.colSpan || 1) >= totalOriginalCols
          ) {
            return React.cloneElement(
              trEl,
              trEl.props,
              React.cloneElement(cells[0], {
                ...cells[0].props,
                colSpan: Math.max(1, activeIndices.length),
              })
            );
          }
          return row;
        };
        const rows = orderedEntries.map(transformRowNode);
        return React.cloneElement(secEl, secEl.props, rows);
      }
      return section;
    });

    const tableClassName = cn(
      (tableProps as { className?: string }).className,
      "sf-canonical-table"
    );
    return React.cloneElement(
      node,
      { ...tableProps, className: tableClassName },
      newTableChildren
    );
  }

  const elProps = node.props as { children?: React.ReactNode };
  if (elProps && elProps.children) {
    const mappedChildren = React.Children.map(elProps.children, (child) =>
      inspectAndTransformNode(child, resolvedColumns, onDiscover, sortContext)
    );
    return React.cloneElement(node, elProps, mappedChildren);
  }

  return node;
}

export interface ConfigurableTableProps {
  children: React.ReactNode;
  tableKey?: string;
  sort?: DataTableSortState | null;
  onSortChange?: (next: DataTableSortState | null) => void;
}

export const ConfigurableTable: React.FC<ConfigurableTableProps> = ({
  children,
  tableKey,
  sort,
  onSortChange,
}) => {
  const { tableKey: resolvedKey, columns } = useTableColumns(tableKey);
  const discoveredRef = React.useRef<TableColumnConfig[] | null>(null);
  const [internalSort, setInternalSort] =
    React.useState<DataTableSortState | null>(null);
  const isControlledSort = typeof onSortChange === "function";
  const activeSort = isControlledSort ? (sort ?? null) : internalSort;

  const handleToggleSort = React.useCallback(
    (columnId: string) => {
      const next = nextDateSortState(activeSort, columnId);
      if (isControlledSort) {
        onSortChange?.(next);
      } else {
        setInternalSort(next);
      }
    },
    [activeSort, isControlledSort, onSortChange]
  );

  const handleDiscover = React.useCallback((cols: TableColumnConfig[]) => {
    discoveredRef.current = cols;
  }, []);

  discoveredRef.current = null;
  const transformedChildren = inspectAndTransformNode(
    children,
    columns,
    handleDiscover,
    { activeSort, isControlledSort, onToggleSort: handleToggleSort }
  );

  React.useEffect(() => {
    if (discoveredRef.current && discoveredRef.current.length > 0) {
      registerTableBaseColumns(resolvedKey, discoveredRef.current);
    }
  });

  return <>{transformedChildren}</>;
};

export const DataTableCard: React.FC<DataTableCardProps> = ({
  children,
  pagination,
  tableKey,
  sort,
  onSortChange,
  className,
  ...rest
}) => {
  const sfAttrs = Object.fromEntries(
    Object.entries(rest as Record<string, unknown>).filter(([k]) => k.startsWith("data-sf-"))
  );
  const { tableKey: resolvedKey, columns } = useTableColumns(tableKey);
  const discoveredRef = React.useRef<TableColumnConfig[] | null>(null);
  const [internalSort, setInternalSort] =
    React.useState<DataTableSortState | null>(null);
  const isControlledSort = typeof onSortChange === "function";
  const activeSort = isControlledSort ? (sort ?? null) : internalSort;

  const handleToggleSort = React.useCallback(
    (columnId: string) => {
      const next = nextDateSortState(activeSort, columnId);
      if (isControlledSort) {
        onSortChange?.(next);
      } else {
        setInternalSort(next);
      }
    },
    [activeSort, isControlledSort, onSortChange]
  );

  const handleDiscover = React.useCallback((cols: TableColumnConfig[]) => {
    discoveredRef.current = cols;
  }, []);

  discoveredRef.current = null;
  const transformedChildren = inspectAndTransformNode(
    children,
    columns,
    handleDiscover,
    { activeSort, isControlledSort, onToggleSort: handleToggleSort }
  );

  React.useEffect(() => {
    if (discoveredRef.current && discoveredRef.current.length > 0) {
      registerTableBaseColumns(resolvedKey, discoveredRef.current);
    }
  });

  const totalPages = pagination
    ? Math.max(1, Math.ceil(pagination.totalItems / pagination.pageSize))
    : 1;
  const startItem =
    pagination && pagination.totalItems > 0
      ? (pagination.page - 1) * pagination.pageSize + 1
      : 0;
  const endItem = pagination
    ? Math.min(pagination.totalItems, pagination.page * pagination.pageSize)
    : 0;

  return (
    <div {...sfAttrs} className="space-y-2.5">
      {/* Moldura Canônica da Tabela (fecha na última linha de dados) */}
      <div
        className={cn(
          "overflow-x-auto rounded-lg border border-border bg-card shadow-2xs",
          className
        )}
      >
        {transformedChildren}
      </div>

      {/* Rodapé de Paginação Fora da Moldura da Grid */}
      {pagination && (
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-1 text-xs text-muted-foreground">
          <div>
            Exibindo <span className="font-semibold text-foreground">{startItem}</span> a{" "}
            <span className="font-semibold text-foreground">{endItem}</span> de{" "}
            <span className="font-semibold text-foreground">{pagination.totalItems}</span>{" "}
            registros
          </div>

          <div className="flex items-center gap-1.5">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={pagination.page <= 1}
              onClick={() => pagination.onPageChange?.(pagination.page - 1)}
              className="h-7 px-2 text-xs gap-1"
            >
              <IconChevronLeft size={13} />
              <span>Anterior</span>
            </Button>
            <span className="px-2 font-mono text-[11px] font-medium text-foreground">
              Pág. {pagination.page} / {totalPages}
            </span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={pagination.page >= totalPages}
              onClick={() => pagination.onPageChange?.(pagination.page + 1)}
              className="h-7 px-2 text-xs gap-1"
            >
              <span>Próxima</span>
              <IconChevronRight size={13} />
            </Button>
          </div>
        </div>
      )}
    </div>
  );
};
