import React, {
  Component,
  createContext,
  useContext,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { IconAlertTriangle, IconRotate2, IconX } from "@tabler/icons-react";
import { Button } from "./button";

function createLazySliceSettingsDrawer() {
  return React.lazy(() =>
    import("./slice-settings-drawer").then((m) => ({
      default: m.SliceSettingsDrawer,
    }))
  );
}

const DefaultLazySliceSettingsDrawer = createLazySliceSettingsDrawer();

export type ShellDrawerRole = "owner" | "admin" | "member" | "viewer";

export interface ShellDrawerConfig {
  /** Oculta o botão hambúrguer do shell nesta visualização (ex.: hideSliceSettings) */
  hidden?: boolean;
  /** ID do slice para o Drawer central (<SliceSettingsDrawer />) */
  sliceId?: string;
  /** Rótulo legível do slice */
  sliceLabel?: string;
  /** Slug do slice */
  sliceSlug?: string;
  /** Slot customizado injetado dentro do <SliceSettingsDrawer /> */
  customSlot?: React.ReactNode;
  /** Permite exibir o botão para todos os papéis do workspace */
  allowAllRoles?: boolean;
  /** Lista explícita de papéis autorizados (ex.: ["owner", "admin"]) */
  allowedRoles?: ShellDrawerRole[];
  /** Tooltip do botão hambúrguer */
  title?: string;
  /** Rótulo acessível do botão hambúrguer */
  ariaLabel?: string;
  /** Estado aberto de um drawer customizado gerenciado pela própria View (ex.: Home) */
  isCustomDrawerOpen?: boolean;
  /** Callback de alternância para drawer customizado */
  onToggleCustomDrawer?: () => void;
}

export interface ShellDrawerTriggerState {
  showDrawerButton: boolean;
  isDrawerOpen: boolean;
  title: string;
  ariaLabel: string;
  onToggleDrawer: () => void;
}

interface ShellDrawerHostState {
  showDrawerButton: boolean;
  isCustomMode: boolean;
  open: boolean;
  hasOpened: boolean;
  sliceId: string;
  sliceLabel: string;
  sliceSlug: string;
  customSlot?: React.ReactNode;
  onClose: () => void;
}

interface ShellDrawerDefaults {
  pathname: string;
  hasWorkspace: boolean;
  workspaceRole?: ShellDrawerRole;
  defaultSliceId?: string;
  defaultSliceLabel?: string;
  defaultSliceSlug?: string;
}

function isRoleAllowed(
  reg: ShellDrawerConfig | null,
  workspaceRole?: ShellDrawerRole
): boolean {
  if (reg?.allowAllRoles) {
    return true;
  }
  if (reg?.allowedRoles && reg.allowedRoles.length > 0) {
    return Boolean(workspaceRole && reg.allowedRoles.includes(workspaceRole));
  }
  return workspaceRole === "owner";
}

class ShellDrawerStore {
  private defaults: ShellDrawerDefaults = {
    pathname: "",
    hasWorkspace: true,
  };

  private registrations = new Map<string, ShellDrawerConfig>();
  private isSliceDrawerOpen = false;
  private hasOpenedSliceDrawer = false;

  private triggerListeners = new Set<() => void>();
  private hostListeners = new Set<() => void>();

  private cachedTrigger: ShellDrawerTriggerState;
  private cachedHost: ShellDrawerHostState;

  constructor() {
    this.toggleDrawer = this.toggleDrawer.bind(this);
    this.closeSliceDrawer = this.closeSliceDrawer.bind(this);
    this.cachedTrigger = this.computeTriggerState();
    this.cachedHost = this.computeHostState();
  }

  private getActiveRegistration(): ShellDrawerConfig | null {
    let last: ShellDrawerConfig | null = null;
    for (const value of this.registrations.values()) {
      last = value;
    }
    return last;
  }

  private resolveEffectiveValues() {
    const reg = this.getActiveRegistration();
    const { hasWorkspace, workspaceRole, defaultSliceId, defaultSliceLabel, defaultSliceSlug } =
      this.defaults;

    const effectiveSliceId = reg?.sliceId || defaultSliceId || "";
    const effectiveSliceLabel = reg?.sliceLabel || defaultSliceLabel || effectiveSliceId || "Módulo";
    const effectiveSliceSlug = reg?.sliceSlug ?? defaultSliceSlug ?? "";
    const isCustomMode = Boolean(reg?.onToggleCustomDrawer);

    let showDrawerButton = false;
    if (!reg?.hidden) {
      if (isCustomMode) {
        showDrawerButton = isRoleAllowed(reg, workspaceRole);
      } else {
        showDrawerButton =
          hasWorkspace && Boolean(effectiveSliceId) && isRoleAllowed(reg, workspaceRole);
      }
    }

    const isDrawerOpen = showDrawerButton
      ? isCustomMode
        ? Boolean(reg?.isCustomDrawerOpen)
        : this.isSliceDrawerOpen
      : false;

    const title =
      reg?.title ||
      (isCustomMode
        ? "Configurar página"
        : `Configurações do Slice: ${effectiveSliceLabel} (Exclusivo Owner)`);

    const ariaLabel =
      reg?.ariaLabel ||
      (isCustomMode
        ? "Configurar página"
        : `Configurações do Slice ${effectiveSliceLabel}`);

    return {
      reg,
      showDrawerButton,
      isCustomMode,
      isDrawerOpen,
      effectiveSliceId,
      effectiveSliceLabel,
      effectiveSliceSlug,
      title,
      ariaLabel,
    };
  }

  private computeTriggerState(): ShellDrawerTriggerState {
    const resolved = this.resolveEffectiveValues();
    return {
      showDrawerButton: resolved.showDrawerButton,
      isDrawerOpen: resolved.isDrawerOpen,
      title: resolved.title,
      ariaLabel: resolved.ariaLabel,
      onToggleDrawer: this.toggleDrawer,
    };
  }

  private computeHostState(): ShellDrawerHostState {
    const resolved = this.resolveEffectiveValues();
    return {
      showDrawerButton: resolved.showDrawerButton,
      isCustomMode: resolved.isCustomMode,
      open: resolved.showDrawerButton && !resolved.isCustomMode && this.isSliceDrawerOpen,
      hasOpened: this.hasOpenedSliceDrawer,
      sliceId: resolved.effectiveSliceId,
      sliceLabel: resolved.effectiveSliceLabel,
      sliceSlug: resolved.effectiveSliceSlug,
      customSlot: resolved.reg?.customSlot,
      onClose: this.closeSliceDrawer,
    };
  }

  private emit(): void {
    const nextTrigger = this.computeTriggerState();
    const prevTrigger = this.cachedTrigger;
    if (
      prevTrigger.showDrawerButton !== nextTrigger.showDrawerButton ||
      prevTrigger.isDrawerOpen !== nextTrigger.isDrawerOpen ||
      prevTrigger.title !== nextTrigger.title ||
      prevTrigger.ariaLabel !== nextTrigger.ariaLabel
    ) {
      this.cachedTrigger = nextTrigger;
      this.triggerListeners.forEach((listener) => listener());
    }

    const nextHost = this.computeHostState();
    const prevHost = this.cachedHost;
    const slotChangedWhileOpen =
      (prevHost.open || nextHost.open) && prevHost.customSlot !== nextHost.customSlot;

    if (
      prevHost.showDrawerButton !== nextHost.showDrawerButton ||
      prevHost.isCustomMode !== nextHost.isCustomMode ||
      prevHost.open !== nextHost.open ||
      prevHost.hasOpened !== nextHost.hasOpened ||
      prevHost.sliceId !== nextHost.sliceId ||
      prevHost.sliceLabel !== nextHost.sliceLabel ||
      prevHost.sliceSlug !== nextHost.sliceSlug ||
      slotChangedWhileOpen
    ) {
      this.cachedHost = nextHost;
      this.hostListeners.forEach((listener) => listener());
    } else if (prevHost.customSlot !== nextHost.customSlot) {
      // Atualiza referência interna silenciosamente sem disparar re-render com o drawer fechado
      this.cachedHost = nextHost;
    }
  }

  setDefaults(next: ShellDrawerDefaults): void {
    const pathnameChanged = this.defaults.pathname !== next.pathname;
    const changed =
      pathnameChanged ||
      this.defaults.hasWorkspace !== next.hasWorkspace ||
      this.defaults.workspaceRole !== next.workspaceRole ||
      this.defaults.defaultSliceId !== next.defaultSliceId ||
      this.defaults.defaultSliceLabel !== next.defaultSliceLabel ||
      this.defaults.defaultSliceSlug !== next.defaultSliceSlug;

    if (!changed) {
      return;
    }

    this.defaults = next;
    if (pathnameChanged && this.isSliceDrawerOpen) {
      this.isSliceDrawerOpen = false;
    }
    this.emit();
  }

  register(id: string, config: ShellDrawerConfig): void {
    this.registrations.set(id, config);
    this.emit();
  }

  unregister(id: string): void {
    if (this.registrations.delete(id)) {
      this.emit();
    }
  }

  toggleDrawer(): void {
    const resolved = this.resolveEffectiveValues();
    if (!resolved.showDrawerButton) {
      return;
    }
    if (resolved.isCustomMode && resolved.reg?.onToggleCustomDrawer) {
      resolved.reg.onToggleCustomDrawer();
      return;
    }
    this.hasOpenedSliceDrawer = true;
    this.isSliceDrawerOpen = !this.isSliceDrawerOpen;
    this.emit();
  }

  closeSliceDrawer(): void {
    if (!this.isSliceDrawerOpen) {
      return;
    }
    this.isSliceDrawerOpen = false;
    this.emit();
  }

  subscribeTrigger = (listener: () => void): (() => void) => {
    this.triggerListeners.add(listener);
    return () => {
      this.triggerListeners.delete(listener);
    };
  };

  getTriggerSnapshot = (): ShellDrawerTriggerState => this.cachedTrigger;

  subscribeHost = (listener: () => void): (() => void) => {
    this.hostListeners.add(listener);
    return () => {
      this.hostListeners.delete(listener);
    };
  };

  getHostSnapshot = (): ShellDrawerHostState => this.cachedHost;
}

const ShellDrawerContext = createContext<ShellDrawerStore | null>(null);

export interface ShellDrawerProviderProps {
  pathname?: string;
  hasWorkspace?: boolean;
  workspaceRole?: ShellDrawerRole;
  defaultSliceId?: string;
  defaultSliceLabel?: string;
  defaultSliceSlug?: string;
  children: React.ReactNode;
}

export const ShellDrawerProvider: React.FC<ShellDrawerProviderProps> = ({
  pathname = "",
  hasWorkspace = true,
  workspaceRole,
  defaultSliceId,
  defaultSliceLabel,
  defaultSliceSlug,
  children,
}) => {
  const storeRef = useRef<ShellDrawerStore | null>(null);
  if (!storeRef.current) {
    storeRef.current = new ShellDrawerStore();
  }
  const store = storeRef.current;

  useLayoutEffect(() => {
    store.setDefaults({
      pathname,
      hasWorkspace,
      workspaceRole,
      defaultSliceId,
      defaultSliceLabel,
      defaultSliceSlug,
    });
  }, [store, pathname, hasWorkspace, workspaceRole, defaultSliceId, defaultSliceLabel, defaultSliceSlug]);

  return (
    <ShellDrawerContext.Provider value={store}>
      {children}
    </ShellDrawerContext.Provider>
  );
};

export function useRegisterShellDrawer(config: ShellDrawerConfig | null): void {
  const store = useContext(ShellDrawerContext);
  const regId = useId();
  const configRef = useRef(config);
  configRef.current = config;

  useLayoutEffect(() => {
    if (!store) return;
    if (configRef.current === null) {
      store.unregister(regId);
      return;
    }
    store.register(regId, configRef.current);
  });

  useLayoutEffect(() => {
    if (!store) return;
    return () => {
      store.unregister(regId);
    };
  }, [store, regId]);
}

export function useOptionalShellDrawerTrigger(): ShellDrawerTriggerState | null {
  const store = useContext(ShellDrawerContext);
  const fallbackStoreRef = useRef<ShellDrawerStore | null>(null);
  if (!store && !fallbackStoreRef.current) {
    fallbackStoreRef.current = new ShellDrawerStore();
  }
  const activeStore = store ?? fallbackStoreRef.current!;
  const snapshot = useSyncExternalStore(
    activeStore.subscribeTrigger,
    activeStore.getTriggerSnapshot,
    activeStore.getTriggerSnapshot
  );
  return store ? snapshot : null;
}

interface ShellDrawerErrorBoundaryProps {
  open: boolean;
  resetKey: string;
  sliceLabel: string;
  onClose: () => void;
  onRetry: () => void;
  children: React.ReactNode;
}

interface ShellDrawerErrorBoundaryState {
  error: Error | null;
}

class ShellDrawerErrorBoundary extends Component<
  ShellDrawerErrorBoundaryProps,
  ShellDrawerErrorBoundaryState
> {
  public state: ShellDrawerErrorBoundaryState = { error: null };

  public static getDerivedStateFromError(error: Error): ShellDrawerErrorBoundaryState {
    return { error };
  }

  public componentDidCatch(error: Error, errorInfo: React.ErrorInfo): void {
    console.error("ShellDrawerErrorBoundary capturou uma falha no drawer:", error, errorInfo);
  }

  public componentDidUpdate(prevProps: ShellDrawerErrorBoundaryProps): void {
    if (prevProps.resetKey !== this.props.resetKey && this.state.error !== null) {
      this.setState({ error: null });
    }
  }

  private handleRetry = (): void => {
    this.setState({ error: null });
    this.props.onRetry();
  };

  private handleClose = (): void => {
    this.setState({ error: null });
    this.props.onClose();
  };

  public render(): React.ReactNode {
    if (this.state.error) {
      if (!this.props.open) {
        return null;
      }
      return (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Falha ao carregar painel de ${this.props.sliceLabel}`}
          className="fixed inset-0 m-0 z-50 flex justify-end"
        >
          <div
            className="fixed inset-0 m-0 bg-black/50 backdrop-blur-xs transition-opacity animate-in fade-in-0 duration-150"
            onClick={this.handleClose}
          />
          <aside className="relative z-10 w-full max-w-sm h-full bg-card text-card-foreground border-l border-border shadow-2xl flex flex-col">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-2 shrink-0">
              <div className="flex items-center gap-2 min-w-0">
                <IconAlertTriangle size={16} className="text-destructive shrink-0" />
                <h2 className="text-sm font-bold text-foreground truncate">
                  Falha ao carregar painel
                </h2>
              </div>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={this.handleClose}
                className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground shrink-0"
                title="Fechar Painel (ESC)"
                aria-label="Fechar Painel"
              >
                <IconX size={15} />
              </Button>
            </div>
            <div className="flex-1 p-4 space-y-3 text-xs">
              <p className="text-muted-foreground leading-relaxed">
                Não foi possível abrir o painel lateral de{" "}
                <strong className="text-foreground">{this.props.sliceLabel}</strong>. A tela
                principal permanece intacta.
              </p>
              <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-destructive break-words">
                {this.state.error.message || "Erro inesperado ao carregar o painel lateral."}
              </div>
              <div className="flex items-center gap-2 pt-1">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={this.handleRetry}
                  className="h-8 text-xs gap-1.5"
                >
                  <IconRotate2 size={14} />
                  <span>Tentar novamente</span>
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={this.handleClose}
                  className="h-8 text-xs"
                >
                  Fechar
                </Button>
              </div>
            </div>
          </aside>
        </div>
      );
    }

    return this.props.children;
  }
}

export const ShellDrawerHost: React.FC = () => {
  const store = useContext(ShellDrawerContext);
  const fallbackStoreRef = useRef<ShellDrawerStore | null>(null);
  if (!store && !fallbackStoreRef.current) {
    fallbackStoreRef.current = new ShellDrawerStore();
  }
  const activeStore = store ?? fallbackStoreRef.current!;
  const hostState = useSyncExternalStore(
    activeStore.subscribeHost,
    activeStore.getHostSnapshot,
    activeStore.getHostSnapshot
  );
  const [retryNonce, setRetryNonce] = useState(0);
  const LazyDrawer = useMemo(
    () => (retryNonce === 0 ? DefaultLazySliceSettingsDrawer : createLazySliceSettingsDrawer()),
    [retryNonce]
  );

  if (
    !store ||
    !hostState.showDrawerButton ||
    hostState.isCustomMode ||
    !hostState.sliceId ||
    (!hostState.hasOpened && !hostState.open)
  ) {
    return null;
  }

  return (
    <ShellDrawerErrorBoundary
      open={hostState.open}
      resetKey={`${hostState.sliceId}:${hostState.open ? "open" : "closed"}:${retryNonce}`}
      sliceLabel={hostState.sliceLabel}
      onClose={hostState.onClose}
      onRetry={() => setRetryNonce((n) => n + 1)}
    >
      <React.Suspense fallback={null}>
        <LazyDrawer
          open={hostState.open}
          onClose={hostState.onClose}
          sliceId={hostState.sliceId}
          sliceLabel={hostState.sliceLabel}
          sliceSlug={hostState.sliceSlug}
          customSlot={hostState.customSlot}
        />
      </React.Suspense>
    </ShellDrawerErrorBoundary>
  );
};
