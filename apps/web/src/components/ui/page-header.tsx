import * as React from "react";
import { createPortal } from "react-dom";
import { IconPlus, IconSearch, IconSettings } from "@tabler/icons-react";
import { useRouter } from "@/core/router";
import { getFeatureBasePath, resolveFeatureBySlug } from "@/features/registry";
import { useOptionalWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import { ClearableInput } from "./clearable-input";
import { SliceSettingsDrawer } from "./slice-settings-drawer";

/**
 * Store reativo leve para encaminhar os botões de ação de `<PageHeader />` / `<ListingHeader />`
 * diretamente para dentro da barra `<ListingFilters />` da página ativa, mantendo apenas o
 * botão de engrenagem fixo no canto superior direito real da tela (`top-4 right-6`).
 */
type HeaderBridgeState = {
  actions: React.ReactNode;
  filtersCount: number;
};

const headerBridge: HeaderBridgeState = {
  actions: null,
  filtersCount: 0,
};

const headerBridgeListeners = new Set<() => void>();

function notifyHeaderBridge() {
  headerBridgeListeners.forEach((fn) => fn());
}

function useHeaderBridge(): HeaderBridgeState {
  const [, forceRender] = React.useReducer((x: number) => x + 1, 0);
  React.useEffect(() => {
    headerBridgeListeners.add(forceRender);
    return () => {
      headerBridgeListeners.delete(forceRender);
    };
  }, []);
  return headerBridge;
}

export interface PageHeaderProps {
  /** Título principal da página em h1 (page-title) */
  title: string;
  /** Subtítulo descritivo abaixo do título principal */
  subtitle?: string;
  /** Slot de botões e ações (movido automaticamente para ListingFilters quando presente) */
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
 * Topo de Página Compacto no Padrão Tabler:
 * - O título e subtítulo permanecem apenas para leitores de tela (`sr-only`), pois o Breadcrumb na Topbar já identifica a tela.
 * - O botão de engrenagem (`h-8 w-8`) fica posicionado isoladamente no canto superior direito real do canvas (`absolute top-4 right-6 z-20`), fora do limite centralizado `max-w-6xl`, exatamente igual em `/app/home/inicio`.
 * - Botões de ação (`actions` / `primaryActionLabel`) são automaticamente absorvidos pela barra `<ListingFilters />` da página (ou exibidos na barra da página quando não houver `<ListingFilters />`).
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
  const bridge = useHeaderBridge();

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

  React.useLayoutEffect(() => {
    if (hideSliceSettings) return;
    headerBridge.actions = actions ?? null;
    notifyHeaderBridge();
    return () => {
      headerBridge.actions = null;
      notifyHeaderBridge();
    };
  }, [actions, hideSliceSettings]);

  const shouldRenderFallbackActions =
    Boolean(actions) && (hideSliceSettings || bridge.filtersCount === 0);

  const [portalTarget, setPortalTarget] = React.useState<HTMLElement | null>(() =>
    typeof document !== "undefined" ? document.getElementById("sf-main-canvas") : null
  );

  React.useLayoutEffect(() => {
    if (hideSliceSettings || typeof document === "undefined") return;
    setPortalTarget(document.getElementById("sf-main-canvas"));
  }, [hideSliceSettings]);

  const gearNode = !hideSliceSettings ? (
    <div className="absolute top-4 right-6 z-20 flex items-center gap-2">
      <div className="sr-only">
        <h1>{title}</h1>
        {subtitle && (
          <p className="text-muted-foreground truncate" title={subtitle}>
            {subtitle}
          </p>
        )}
      </div>

      {showOwnerGear && (
        <button
          type="button"
          onClick={() => setIsSliceDrawerOpen(true)}
          title={`Configurações do Slice: ${effectiveSliceLabel} (Exclusivo Owner)`}
          aria-label={`Configurações do Slice ${effectiveSliceLabel}`}
          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-card text-muted-foreground hover:text-primary hover:border-primary/40 transition-colors shadow-2xs"
        >
          <IconSettings size={16} stroke={1.8} />
        </button>
      )}
    </div>
  ) : (
    <div className="sr-only">
      <h1>{title}</h1>
      {subtitle && (
        <p className="text-muted-foreground truncate" title={subtitle}>
          {subtitle}
        </p>
      )}
    </div>
  );

  return (
    <>
      {!hideSliceSettings && portalTarget
        ? createPortal(gearNode, portalTarget)
        : gearNode}

      {shouldRenderFallbackActions && (
        <div
          className={cn(
            hideSliceSettings
              ? "flex flex-wrap items-center justify-end gap-2"
              : "flex flex-wrap items-center justify-end gap-2 rounded-lg border border-border bg-card px-3.5 py-2 shadow-2xs",
            className
          )}
        >
          {actions}
        </div>
      )}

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
  const bridge = useHeaderBridge();

  React.useLayoutEffect(() => {
    headerBridge.filtersCount += 1;
    notifyHeaderBridge();
    return () => {
      headerBridge.filtersCount = Math.max(0, headerBridge.filtersCount - 1);
      notifyHeaderBridge();
    };
  }, []);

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

      {/* Lado Direito: Busca com Lupa + Filtros Extras + Ações da Página + Menu Kebab Global */}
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
        {bridge.actions}
        {kebabMenu}
      </div>
    </div>
  );
};
