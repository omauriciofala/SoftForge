import * as React from "react";
import { IconPlus, IconSearch, IconSettings } from "@tabler/icons-react";
import { useRouter } from "@/core/router";
import {
  getFeatureBasePath,
  parseAppRouteSegments,
  resolveFeatureBySlug,
} from "@/features/registry";
import { useOptionalWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import { ClearableInput } from "./clearable-input";
import { ColumnSelector } from "./column-selector";
import { PageFullscreenMenu } from "./page-fullscreen-menu";

const LazySliceSettingsDrawer = React.lazy(() =>
  import("./slice-settings-drawer").then((m) => ({
    default: m.SliceSettingsDrawer,
  }))
);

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
  /** Habilita o Menu Kebab de Página com modo Tela Cheia, Copiar link e Abrir em nova aba */
  enableFullscreen?: boolean;
  /** Opções extras específicas da página exibidas dentro do Menu Kebab de Página */
  pageMenuItems?: React.ReactNode;
  className?: string;
}

/**
 * Topo de Página Compacto no Padrão Tabler:
 * - O título e subtítulo permanecem apenas para leitores de tela (`sr-only`), pois o Breadcrumb na Topbar já identifica a tela.
 * - Exibe no canto superior direito apenas as ações da página (quando houver), o botão de engrenagem (`h-8 w-8`) e opcionalmente o Menu Kebab de Página / Modo Tela Cheia (`<PageFullscreenMenu />`).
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
  enableFullscreen = false,
  pageMenuItems,
  className,
}) => {
  const wsCtx = useOptionalWorkspaces();
  const activeWorkspace = wsCtx?.activeWorkspace ?? null;
  const { segments } = useRouter();
  const [isSliceDrawerOpen, setIsSliceDrawerOpen] = React.useState(false);
  const [hasOpenedSliceDrawer, setHasOpenedSliceDrawer] = React.useState(false);

  const parsedSegments = React.useMemo(
    () => parseAppRouteSegments(segments),
    [segments]
  );
  const routeAppId = parsedSegments.matchedApp?.id;
  const routeSliceSegment = parsedSegments.sliceSegment;

  const resolvedFeature = React.useMemo(
    () => resolveFeatureBySlug(sliceId || routeSliceSegment, undefined, routeAppId),
    [sliceId, routeSliceSegment, routeAppId]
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
  const hasActions = Boolean(actions);
  const showPageMenu = Boolean(enableFullscreen || pageMenuItems);

  return (
    <>
      <div className="sr-only">
        <h1>{title}</h1>
        {subtitle && (
          <p className="text-muted-foreground truncate" title={subtitle}>
            {subtitle}
          </p>
        )}
      </div>

      {(hasActions || showOwnerGear || showPageMenu) && (
        <div
          className={cn(
            "!mt-0 flex flex-wrap items-center justify-end gap-2 -mb-2",
            className
          )}
        >
          {actions}
          {showOwnerGear ? (
            <button
              type="button"
              onClick={() => {
                setHasOpenedSliceDrawer(true);
                setIsSliceDrawerOpen(true);
              }}
              title={`Configurações do Slice: ${effectiveSliceLabel} (Exclusivo Owner)`}
              aria-label={`Configurações do Slice ${effectiveSliceLabel}`}
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-card text-muted-foreground hover:text-primary hover:border-primary/40 transition-colors shadow-2xs"
            >
              <IconSettings size={16} stroke={1.8} />
            </button>
          ) : null}
          {showPageMenu ? (
            <PageFullscreenMenu
              enableFullscreen={enableFullscreen}
              menuItems={pageMenuItems}
            />
          ) : null}
        </div>
      )}

      {showOwnerGear && (hasOpenedSliceDrawer || isSliceDrawerOpen) ? (
        <React.Suspense fallback={null}>
          <LazySliceSettingsDrawer
            open={isSliceDrawerOpen}
            onClose={() => setIsSliceDrawerOpen(false)}
            sliceId={effectiveSliceId}
            sliceLabel={effectiveSliceLabel}
            sliceSlug={effectiveSliceSlug}
            customSlot={sliceSettingsSlot}
          />
        </React.Suspense>
      ) : null}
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
  const combinedActions =
    actions || primaryActionLabel ? (
      <>
        {actions}
        {primaryActionLabel && (
          <Button size="sm" onClick={onPrimaryAction} className="gap-1.5 h-8 text-xs shadow-2xs">
            {primaryActionIcon ?? <IconPlus size={15} stroke={2} />}
            <span>{primaryActionLabel}</span>
          </Button>
        )}
      </>
    ) : undefined;

  return <PageHeader {...props} actions={combinedActions} />;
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
  showColumnSelector?: boolean;
  tableKey?: string;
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
  showColumnSelector = true,
  tableKey,
  className,
}) => {
  const effectiveSearch = search !== undefined ? search : searchValue ?? "";
  const isCustomFullWidthChildren =
    tabs.length === 0 && !leftSlot && !onSearchChange && !rightSlot && Boolean(children);
  const effectiveRightSlot = isCustomFullWidthChildren ? null : (rightSlot ?? children);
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
      ) : isCustomFullWidthChildren ? (
        <div className="flex-1 min-w-0">{children}</div>
      ) : (
        leftSlot ?? <div className="hidden lg:block" />
      )}

      {/* Lado Direito: Busca com Lupa + Filtros Extras + Menu Kebab Global + Seletor de Colunas */}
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
        {showColumnSelector && <ColumnSelector tableKey={tableKey} />}
      </div>
    </div>
  );
};
