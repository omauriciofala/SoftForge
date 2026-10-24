import * as React from "react";
import { IconPlus, IconSearch } from "@tabler/icons-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import { ClearableInput } from "./clearable-input";

export interface PageHeaderProps {
  title: string;
  subtitle?: string;
  icon?: React.ReactNode;
  badge?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}

export const PageHeader: React.FC<PageHeaderProps> = ({
  title,
  subtitle,
  icon,
  badge,
  actions,
  className,
}) => {
  return (
    <div
      className={cn(
        "flex min-h-[60px] flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-lg border border-border bg-card px-4 py-2.5 shadow-2xs",
        className
      )}
    >
      <div className="flex items-center gap-3 min-w-0">
        {icon && (
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary border border-primary/20">
            {icon}
          </div>
        )}
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <h1 className="text-sm font-bold uppercase tracking-wide text-foreground truncate">
              {title}
            </h1>
            {badge}
          </div>
          {subtitle && (
            <p className="text-xs text-muted-foreground truncate mt-0.5">{subtitle}</p>
          )}
        </div>
      </div>

      {actions && <div className="flex items-center gap-2 shrink-0">{actions}</div>}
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
            <Button size="sm" onClick={onPrimaryAction} className="gap-1.5 h-8 text-xs">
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
      {/* Lado Esquerdo: Abas Segmentadas com Contadores */}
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
                <span
                  className={cn(
                    "rounded-full px-1.5 py-0.2 font-mono text-[10px]",
                    isActive
                      ? "bg-primary/15 text-primary font-bold"
                      : "bg-muted text-muted-foreground"
                  )}
                >
                  {tab.count}
                </span>
              )}
            </button>
          );
        })}
      </div>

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
