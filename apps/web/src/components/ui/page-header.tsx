import * as React from "react";
import { IconPlus, IconSearch, IconSettings } from "@tabler/icons-react";
import { useRouter } from "@/core/router";
import { getFeatureBasePath, resolveFeatureBySlug } from "@/features/registry";
import { useOptionalWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import { ClearableInput } from "./clearable-input";
import { SliceSettingsDrawer } from "./slice-settings-drawer";

export interface PageHeaderProps {
  /** Título principal da página em h1 (page-title) */
  title: string;
  /** Subtítulo descritivo abaixo do título principal */
  subtitle?: string;
  /** Slot de botões e ações alinhado à direita */
  actions?: React.ReactNode;
  /** ID explícito do slice para o Drawer de engrenagem do Owner (detectado da URL se omitido) */
  sliceId?: string;
  /** Rótulo explícito do slice para o Drawer de engrenagem */
  sliceLabel?: string;
  /** Slug explícito do slice */
  sliceSlug?: string;
  /** Slot opcional para injetar parâmetros customizados da fatia dentro do Drawer Central do Slice */
  sliceSettingsSlot?: React.ReactNode;
  /** Oculta o botão de engrenagem caso seja uma visualização interna de exemplo */
  hideSliceSettings?: boolean;
  className?: string;
}

/**
 * Topo de Página Canônico no Padrão Tabler (com divisor inferior 'border-b border-border pb-4').
 * Renderizado diretamente sobre o fundo da página (sem caixa de Card), com
 * h1 de alto contraste (sem ícone duplicado) e subtítulo em 1 linha à esquerda,
 * ações contextuais à direita e botão de engrenagem exclusivo para Owner abrindo o Drawer Central do Slice.
 */
export const PageHeader: React.FC<PageHeaderProps> = ({
  title,
  subtitle,
  actions,
  sliceId,
  sliceLabel,
  sliceSlug,
  sliceSettingsSlot,
  hideSliceSettings = false,
  className,
}) => {
  const wsCtx = useOptionalWorkspaces();
  const activeWorkspace = wsCtx?.activeWorkspace ?? null;
  const { segments } = useRouter();
  const [isSliceDrawerOpen, setIsSliceDrawerOpen] = React.useState(false);

  const isAppPrefixed =
    (segments[0]?.toLowerCase() === "app" || segments[0]?.toLowerCase() === "apps") &&
    segments.length >= 2;
  const routeAppSlug = isAppPrefixed ? segments[1] : undefined;
  const routeSliceSegment = isAppPrefixed ? segments[2] : segments[0];

  const resolvedFeature = React.useMemo(
    () => resolveFeatureBySlug(sliceId || routeSliceSegment, undefined, routeAppSlug),
    [sliceId, routeSliceSegment, routeAppSlug]
  );

  const effectiveSliceId =
    sliceId || resolvedFeature?.id || routeSliceSegment || "core";
  const effectiveSliceLabel = sliceLabel || resolvedFeature?.label || title;
  const effectiveSliceSlug =
    sliceSlug ||
    (resolvedFeature
      ? getFeatureBasePath(resolvedFeature).replace(/^\//, "")
      : routeSliceSegment || "");
  const isOwner = activeWorkspace?.role === "owner";
  const showOwnerGear = isOwner && !hideSliceSettings && Boolean(effectiveSliceId);

  return (
    <>
      <div
        className={cn(
          "flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-4",
          className
        )}
      >
        <div className="min-w-0 space-y-0.5">
          <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-foreground truncate">
            {title}
          </h1>
          {subtitle && (
            <p
              className="text-xs sm:text-sm text-muted-foreground truncate"
              title={subtitle}
            >
              {subtitle}
            </p>
          )}
        </div>

        {(actions || showOwnerGear) && (
          <div className="flex items-center gap-2 shrink-0 flex-wrap sm:flex-nowrap">
            {actions}
            {showOwnerGear && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setIsSliceDrawerOpen(true)}
                title={`Configurações do Slice: ${effectiveSliceLabel} (Exclusivo Owner)`}
                aria-label={`Configurações do Slice ${effectiveSliceLabel}`}
                className="h-8 w-8 p-0 text-muted-foreground hover:text-primary hover:border-primary/50 shadow-2xs"
              >
                <IconSettings size={16} stroke={1.9} />
              </Button>
            )}
          </div>
        )}
      </div>

      {showOwnerGear && (
        <SliceSettingsDrawer
          open={isSliceDrawerOpen}
          onClose={() => setIsSliceDrawerOpen(false)}
          sliceId={effectiveSliceId}
          sliceLabel={effectiveSliceLabel}
          sliceSlug={effectiveSliceSlug}
          customSlot={sliceSettingsSlot}
        />
      )}
    </>
  );
};

export interface ListingHeaderProps extends PageHeaderProps {
  primaryActionLabel?: string;
  onPrimaryAction?: () => void;
  primaryActionIcon?: React.ReactNode;
  count?: number;
  countLabel?: string;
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
  search?: string;
  onSearchChange?: (val: string) => void;
  searchPlaceholder?: string;
  rightSlot?: React.ReactNode;
  children?: React.ReactNode;
  onReset?: () => void;
  kebabMenu?: React.ReactNode;
  className?: string;
}

export const ListingFilters: React.FC<ListingFiltersProps> = ({
  tabs = [],
  activeTab,
  onTabChange,
  leftSlot,
  searchValue,
  search,
  onSearchChange,
  searchPlaceholder = "Buscar registros...",
  rightSlot,
  children,
  kebabMenu,
  className,
}) => {
  const effectiveSearch = search !== undefined ? search : searchValue ?? "";
  const effectiveRightSlot = rightSlot ?? children;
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
            value={effectiveSearch}
            onChange={(e) => onSearchChange(e.target.value)}
            onClear={() => onSearchChange("")}
            placeholder={searchPlaceholder}
            leftIcon={<IconSearch size={14} />}
            containerClassName="w-full sm:w-64"
            className="h-8 text-xs"
          />
        )}
        {effectiveRightSlot}
        {kebabMenu}
      </div>
    </div>
  );
};
