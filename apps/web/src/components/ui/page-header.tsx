import * as React from "react";
import { IconPlus, IconSearch } from "@tabler/icons-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import { ClearableInput } from "./clearable-input";

export interface PageHeaderProps {
  /** Rótulo contextual superior no padrão Tabler (page-pretitle) */
  pretitle?: string;
  /** Título principal da página em h1 (page-title) */
  title: string;
  /** Subtítulo descritivo abaixo do título principal */
  subtitle?: string;
  /** Ícone opcional renderizado de forma limpa ao lado do título */
  icon?: React.ReactNode;
  /** Slot de botões e ações alinhado à direita */
  actions?: React.ReactNode;
  className?: string;
}

/**
 * Topo de Página Canônico no Padrão Tabler (com divisor inferior 'border-b border-border pb-4').
 * Renderizado diretamente sobre o fundo da página (sem caixa de Card), com pretitle opcional,
 * h1 de alto contraste e subtítulo à esquerda, e ações contextuais à direita.
 */
export const PageHeader: React.FC<PageHeaderProps> = ({
  pretitle,
  title,
  subtitle,
  icon,
  actions,
  className,
}) => {
  return (
    <div
      className={cn(
        "flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-4",
        className
      )}
    >
      <div className="min-w-0 space-y-0.5">
        {pretitle && (
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            {pretitle}
          </div>
        )}
        <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-foreground flex items-center gap-2.5">
          {icon && <span className="text-primary shrink-0 flex items-center">{icon}</span>}
          <span className="truncate">{title}</span>
        </h1>
        {subtitle && (
          <p className="text-xs sm:text-sm text-muted-foreground">{subtitle}</p>
        )}
      </div>

      {actions && (
        <div className="flex items-center gap-2 shrink-0 flex-wrap sm:flex-nowrap">
          {actions}
        </div>
      )}
    </div>
  );
};

export interface ListingHeaderProps extends PageHeaderProps {
  primaryActionLabel?: string;
  onPrimaryAction?: () => void;
  primaryActionIcon?: React.ReactNode;
}

export const ListingHeader: React.FC<ListingHeaderProps> = ({
  primaryActionLabel,
  onPrimaryAction,
  primaryActionIcon,
  actions,
  ...props
}) => {
  return (
    <PageHeader
      {...props}
      actions={
        <>
          {actions}
          {primaryActionLabel && (
            <Button size="sm" onClick={onPrimaryAction} className="gap-1.5 h-8 text-xs shadow-2xs">
              {primaryActionIcon ?? <IconPlus size={15} stroke={2} />}
              <span>{primaryActionLabel}</span>
            </Button>
          )}
        </>
      }
    />
  );
};

export interface FilterShortcutTab {
  id: string;
  label: string;
  count?: number;
  icon?: React.ReactNode;
}

export interface ListingFiltersProps {
  tabs?: FilterShortcutTab[];
  activeTab?: string;
  onTabChange?: (tabId: string) => void;
  leftSlot?: React.ReactNode;
  searchValue?: string;
  onSearchChange?: (val: string) => void;
  searchPlaceholder?: string;
  rightSlot?: React.ReactNode;
  kebabMenu?: React.ReactNode;
  className?: string;
}

export const ListingFilters: React.FC<ListingFiltersProps> = ({
  tabs = [],
  activeTab,
  onTabChange,
  leftSlot,
  searchValue = "",
  onSearchChange,
  searchPlaceholder = "Buscar registros...",
  rightSlot,
  kebabMenu,
  className,
}) => {
  return (
    <div
      className={cn(
        "flex flex-col lg:flex-row lg:items-center justify-between gap-3 rounded-lg border border-border bg-card px-3.5 py-2 shadow-2xs",
        className
      )}
    >
      {/* Lado Esquerdo: Abas Segmentadas com Contadores ou Slot Contextual */}
      {tabs.length > 0 ? (
        <div className="flex items-center flex-wrap gap-1 rounded-md bg-muted/50 p-1 border border-border/60">
          {tabs.map((tab) => {
            const isActive = tab.id === activeTab;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => onTabChange?.(tab.id)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-semibold transition-all",
                  isActive
                    ? "bg-background text-primary shadow-2xs border border-border"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                {tab.icon}
                <span>{tab.label}</span>
                {tab.count !== undefined && (
                  <span className="font-mono text-[10px] opacity-75">
                    ({tab.count})
                  </span>
                )}
              </button>
            );
          })}
        </div>
      ) : (
        leftSlot ?? <div className="hidden lg:block" />
      )}

      {/* Lado Direito: Busca com Lupa + Filtros Extras + Menu Kebab Global */}
      <div className="flex items-center gap-2 flex-wrap sm:flex-nowrap">
        {onSearchChange && (
          <ClearableInput
            value={searchValue}
            onChange={(e) => onSearchChange(e.target.value)}
            onClear={() => onSearchChange("")}
            placeholder={searchPlaceholder}
            leftIcon={<IconSearch size={14} />}
            containerClassName="w-full sm:w-64"
            className="h-8 text-xs"
          />
        )}
        {rightSlot}
        {kebabMenu}
      </div>
    </div>
  );
};
