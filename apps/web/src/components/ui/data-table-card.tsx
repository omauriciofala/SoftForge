import * as React from "react";
import { IconBolt, IconChevronLeft, IconChevronRight, IconInbox } from "@tabler/icons-react";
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
}) => {
  return (
    <div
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

function inspectAndTransformNode(
  node: React.ReactNode,
  resolvedColumns: TableColumnConfig[],
  onDiscover: (cols: TableColumnConfig[]) => void
): React.ReactNode {
  if (Array.isArray(node)) {
    return React.Children.map(node, (child) =>
      inspectAndTransformNode(child, resolvedColumns, onDiscover)
    );
  }

  if (!React.isValidElement(node)) {
    return node;
  }

  if (node.type === React.Fragment) {
    const fragProps = node.props as { children?: React.ReactNode };
    const mappedChildren = React.Children.map(fragProps.children, (child) =>
      inspectAndTransformNode(child, resolvedColumns, onDiscover)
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

    const totalOriginalCols = thNodes.length;
    const isIdentityOrder =
      activeIndices.length === totalOriginalCols &&
      activeIndices.every((val, i) => val === i);

    const renderThCell = (origIdx: number) => {
      const th = thNodes[origIdx];
      const meta = discovered[origIdx];
      const isActionHeader =
        meta?.id === "acoes" ||
        meta?.label.toLowerCase() === "ações" ||
        meta?.label.toLowerCase() === "acoes";
      if (!isActionHeader) {
        return th;
      }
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
      if (isIdentityOrder) {
        return section;
      }
      if (
        React.isValidElement(section) &&
        (section.type === "tbody" || section.type === "tfoot")
      ) {
        const secEl = section as React.ReactElement<{
          children?: React.ReactNode;
        }>;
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
          const cells = React.Children.toArray(trEl.props.children).filter(
            (c): c is React.ReactElement<Record<string, any>> =>
              React.isValidElement(c)
          );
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
        const rows = React.Children.toArray(secEl.props.children).map(transformRowNode);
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
      inspectAndTransformNode(child, resolvedColumns, onDiscover)
    );
    return React.cloneElement(node, elProps, mappedChildren);
  }

  return node;
}

export interface ConfigurableTableProps {
  children: React.ReactNode;
  tableKey?: string;
}

export const ConfigurableTable: React.FC<ConfigurableTableProps> = ({
  children,
  tableKey,
}) => {
  const { tableKey: resolvedKey, columns } = useTableColumns(tableKey);
  const discoveredRef = React.useRef<TableColumnConfig[] | null>(null);

  const handleDiscover = React.useCallback((cols: TableColumnConfig[]) => {
    discoveredRef.current = cols;
  }, []);

  discoveredRef.current = null;
  const transformedChildren = inspectAndTransformNode(
    children,
    columns,
    handleDiscover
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
  className,
}) => {
  const { tableKey: resolvedKey, columns } = useTableColumns(tableKey);
  const discoveredRef = React.useRef<TableColumnConfig[] | null>(null);

  const handleDiscover = React.useCallback((cols: TableColumnConfig[]) => {
    discoveredRef.current = cols;
  }, []);

  discoveredRef.current = null;
  const transformedChildren = inspectAndTransformNode(
    children,
    columns,
    handleDiscover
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
    <div className="space-y-2.5">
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
