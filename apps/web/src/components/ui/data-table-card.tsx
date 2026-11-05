import * as React from "react";
import { IconChevronLeft, IconChevronRight, IconInbox } from "@tabler/icons-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";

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
  className?: string;
}

export const DataTableCard: React.FC<DataTableCardProps> = ({
  children,
  pagination,
  className,
}) => {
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
        {children}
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
