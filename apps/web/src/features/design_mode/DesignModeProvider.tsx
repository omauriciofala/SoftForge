import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import {
  IconArrowBackUp,
  IconBrush,
  IconCheck,
  IconCode,
  IconLoader2,
  IconLock,
  IconTable,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { DesignModeOverlay } from "./DesignModeOverlay";
import { ScreenTextGridDrawer } from "./ScreenTextGridDrawer";
import type {
  DesignApplyResponse,
  DesignMutationItem,
  DesignPreviewResponse,
  DesignRevertResponse,
  DesignStatusResponse,
} from "./types";

interface ToastMessage {
  kind: "info" | "warning" | "error" | "success";
  message: string;
}

interface DomSnapshot {
  el: HTMLElement;
  kind: "text" | "prop" | "grid_span";
  propName?: string;
  originalText?: string;
  originalClassName?: string;
  originalAttr?: string | null;
}

interface DesignModeContextValue {
  active: boolean;
  mutations: Map<string, DesignMutationItem>;
  queueMutation: (item: DesignMutationItem, targetDom?: HTMLElement | null) => void;
  clearMutations: () => void;
}

const DesignModeContext = createContext<DesignModeContextValue | null>(null);

export function useDesignMode(): DesignModeContextValue | null {
  return useContext(DesignModeContext);
}

function applyLivePreview(
  item: DesignMutationItem,
  targetDom: HTMLElement | null | undefined,
  snapshots: Map<string, DomSnapshot>
): void {
  if (!targetDom) return;
  if (!snapshots.has(item.id)) {
    if (item.kind === "text") {
      snapshots.set(item.id, {
        el: targetDom,
        kind: "text",
        originalText: targetDom.textContent ?? "",
      });
    } else if (item.kind === "grid_span") {
      snapshots.set(item.id, {
        el: targetDom,
        kind: "grid_span",
        originalClassName: targetDom.className,
      });
    } else if (item.kind === "prop" && item.propName === "placeholder") {
      const inputEl =
        targetDom.tagName === "INPUT"
          ? targetDom
          : targetDom.querySelector<HTMLInputElement>("input");
      if (inputEl) {
        snapshots.set(item.id, {
          el: inputEl,
          kind: "prop",
          propName: "placeholder",
          originalAttr: inputEl.getAttribute("placeholder"),
        });
      }
    } else if (
      item.kind === "prop" &&
      (item.propName === "title" || item.propName === "aria-label")
    ) {
      snapshots.set(item.id, {
        el: targetDom,
        kind: "prop",
        propName: item.propName,
        originalAttr: targetDom.getAttribute(item.propName),
      });
    }
  }

  if (item.kind === "text") {
    targetDom.textContent = String(item.value);
  } else if (item.kind === "grid_span") {
    const cleaned = targetDom.className.replace(/\bcol-span-\d+\b/g, "").trim();
    targetDom.className = `${cleaned} ${String(item.value)}`.trim();
  } else if (item.kind === "prop" && item.propName === "placeholder") {
    const inputEl =
      targetDom.tagName === "INPUT"
        ? targetDom
        : targetDom.querySelector<HTMLInputElement>("input");
    if (inputEl) {
      inputEl.setAttribute("placeholder", String(item.value));
    }
  } else if (
    item.kind === "prop" &&
    (item.propName === "title" || item.propName === "aria-label")
  ) {
    targetDom.setAttribute(item.propName, String(item.value));
  }
}

function restoreLivePreviews(snapshots: Map<string, DomSnapshot>): void {
  for (const snap of snapshots.values()) {
    if (!snap.el || !snap.el.isConnected) continue;
    if (snap.kind === "text" && snap.originalText !== undefined) {
      snap.el.textContent = snap.originalText;
    } else if (snap.kind === "grid_span" && snap.originalClassName !== undefined) {
      snap.el.className = snap.originalClassName;
    } else if (
      snap.kind === "prop" &&
      (snap.propName === "placeholder" ||
        snap.propName === "title" ||
        snap.propName === "aria-label")
    ) {
      if (snap.originalAttr === null || snap.originalAttr === undefined) {
        snap.el.removeAttribute(snap.propName);
      } else {
        snap.el.setAttribute(snap.propName, snap.originalAttr);
      }
    }
  }
  snapshots.clear();
}

export interface DesignModeRootProps {
  active: boolean;
  onClose: () => void;
}

export const DesignModeRoot: React.FC<DesignModeRootProps> = ({ active, onClose }) => {
  const [mutations, setMutations] = useState<Map<string, DesignMutationItem>>(
    () => new Map()
  );
  const snapshotsRef = useRef<Map<string, DomSnapshot>>(new Map());
  const [status, setStatus] = useState<DesignStatusResponse | null>(null);
  const [isGridOpen, setIsGridOpen] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isReverting, setIsReverting] = useState(false);
  const [diffText, setDiffText] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastMessage | null>(null);

  const notify = useCallback(
    (kind: ToastMessage["kind"], message: string) => {
      setToast({ kind, message });
    },
    []
  );

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 5000);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const fetchStatus = useCallback(async () => {
    try {
      const res = await AXIOS_INSTANCE.get<DesignStatusResponse>(
        "/api/v1/design-mode/status"
      );
      setStatus(res.data);
    } catch {
      setStatus(null);
    }
  }, []);

  useEffect(() => {
    if (active) {
      fetchStatus();
    } else {
      setIsGridOpen(false);
      setDiffText(null);
    }
  }, [active, fetchStatus]);

  const queueMutation = useCallback(
    (item: DesignMutationItem, targetDom?: HTMLElement | null) => {
      applyLivePreview(item, targetDom, snapshotsRef.current);
      setMutations((prev) => {
        const next = new Map(prev);
        next.set(item.id, item);
        return next;
      });
    },
    []
  );

  const clearMutations = useCallback(() => {
    restoreLivePreviews(snapshotsRef.current);
    setMutations(new Map());
    setDiffText(null);
  }, []);

  const buildPayload = useCallback(() => {
    const list = Array.from(mutations.values()).map((m) => ({
      loc: m.loc,
      kind: m.kind,
      propName: m.propName ?? null,
      expectedOriginal: m.expectedOriginal ?? null,
      newValue: m.value,
    }));
    return {
      mutations: list,
      summary: `ajuste visual em ${list.length} elemento(s)`,
    };
  }, [mutations]);

  const handlePreviewDiff = useCallback(async () => {
    if (mutations.size === 0) return;
    try {
      const res = await AXIOS_INSTANCE.post<DesignPreviewResponse>(
        "/api/v1/design-mode/preview-diff",
        buildPayload()
      );
      setDiffText(res.data.diff || "(nenhuma alteração textual detectada)");
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : "Erro ao gerar diff.");
      notify("error", detail);
    }
  }, [mutations.size, buildPayload, notify]);

  const handleSaveBatch = useCallback(async () => {
    if (mutations.size === 0 || isSaving) return;
    setIsSaving(true);
    try {
      const res = await AXIOS_INSTANCE.post<DesignApplyResponse>(
        "/api/v1/design-mode/apply-batch",
        buildPayload()
      );
      snapshotsRef.current.clear();
      setMutations(new Map());
      setDiffText(null);
      const sha = res.data.commit_sha ? res.data.commit_sha.slice(0, 7) : "";
      notify(
        "success",
        `Salvo no dev${sha ? ` (${sha})` : ""}. Bundle atualizando em segundo plano.`
      );
      await fetchStatus();
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : "Erro ao comunicar com a ponte de design.");
      notify("error", detail);
    } finally {
      setIsSaving(false);
    }
  }, [mutations.size, isSaving, buildPayload, notify, fetchStatus]);

  const handleRevertLast = useCallback(async () => {
    if (isReverting) return;
    setIsReverting(true);
    try {
      await AXIOS_INSTANCE.post<DesignRevertResponse>(
        "/api/v1/design-mode/revert-last"
      );
      notify("success", "Último ajuste visual revertido. Recarregando...");
      window.setTimeout(() => {
        window.location.reload();
      }, 600);
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : "Erro ao reverter.");
      notify("error", detail);
    } finally {
      setIsReverting(false);
    }
  }, [isReverting, notify]);

  const ctxValue = useMemo(
    () => ({ active, mutations, queueMutation, clearMutations }),
    [active, mutations, queueMutation, clearMutations]
  );

  if (!active || typeof document === "undefined") {
    return null;
  }

  const pendingCount = mutations.size;
  const canRevert = Boolean(status?.can_revert);

  return (
    <DesignModeContext.Provider value={ctxValue}>
      <DesignModeOverlay
        active={active}
        mutations={mutations}
        onQueueMutation={queueMutation}
        onNotify={notify}
      />

      <ScreenTextGridDrawer
        open={isGridOpen}
        mutations={mutations}
        onQueueMutation={queueMutation}
        onClose={() => setIsGridOpen(false)}
      />

      {diffText !== null &&
        createPortal(
          <div
            data-sf-design-ui="true"
            data-testid="design-mode-diff-modal"
            className="fixed inset-0 z-[80] bg-black/50 backdrop-blur-[1px] flex items-center justify-center p-4"
            onClick={() => setDiffText(null)}
          >
            <div
              className="w-full max-w-3xl max-h-[80vh] rounded-lg border border-border bg-card text-card-foreground shadow-2xl flex flex-col"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="h-11 px-4 border-b border-border flex items-center justify-between">
                <span className="text-xs font-bold">Diff AST Pendente</span>
                <button
                  type="button"
                  onClick={() => setDiffText(null)}
                  aria-label="Fechar diff"
                  className="h-7 w-7 rounded flex items-center justify-center text-muted-foreground hover:bg-muted"
                >
                  <IconX size={15} />
                </button>
              </div>
              <pre className="flex-1 overflow-auto p-4 text-[11px] font-mono leading-relaxed bg-muted/30">
                {diffText}
              </pre>
            </div>
          </div>,
          document.body
        )}

      {toast &&
        createPortal(
          <div
            data-sf-design-ui="true"
            role="status"
            data-testid="design-mode-toast"
            className={`fixed bottom-20 left-1/2 -translate-x-1/2 z-[82] flex items-center gap-2 rounded-lg border px-3.5 py-2 text-xs font-medium shadow-lg ${
              toast.kind === "warning"
                ? "border-amber-400 bg-amber-50 text-amber-950 dark:bg-amber-950 dark:text-amber-100"
                : toast.kind === "error"
                  ? "border-destructive/50 bg-destructive text-destructive-foreground"
                  : toast.kind === "success"
                    ? "border-emerald-500/40 bg-emerald-600 text-white"
                    : "border-border bg-card text-card-foreground"
            }`}
          >
            {toast.kind === "warning" && <IconLock size={14} className="shrink-0" />}
            {toast.kind === "success" && <IconCheck size={14} className="shrink-0" />}
            <span>{toast.message}</span>
          </div>,
          document.body
        )}

      {createPortal(
        <div
          data-sf-design-ui="true"
          data-testid="design-mode-floating-bar"
          className="fixed bottom-4 left-1/2 -translate-x-1/2 z-[70] flex items-center gap-2 rounded-xl border border-primary/40 bg-card/95 backdrop-blur px-3 py-2 shadow-2xl"
        >
          <div className="flex items-center gap-1.5 pr-2 border-r border-border">
            <IconBrush size={15} className="text-primary shrink-0" />
            <span className="text-xs font-bold whitespace-nowrap">Modo Design</span>
            <span
              data-testid="design-mode-pending-count"
              className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-primary/15 px-1.5 text-[11px] font-bold text-primary tabular-nums"
            >
              {pendingCount}
            </span>
          </div>

          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2.5 text-xs gap-1"
            title="Abrir Grade de Textos da Tela"
            onClick={() => setIsGridOpen((prev) => !prev)}
          >
            <IconTable size={14} />
            <span>Textos</span>
          </Button>

          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2.5 text-xs gap-1"
            disabled={pendingCount === 0}
            title="Visualizar Diff AST antes de aplicar"
            onClick={handlePreviewDiff}
          >
            <IconCode size={14} />
            <span>Diff</span>
          </Button>

          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-7 px-2.5 text-xs gap-1"
            disabled={pendingCount === 0 || isSaving}
            title="Descartar alterações pendentes"
            onClick={clearMutations}
          >
            <IconTrash size={14} />
            <span>Descartar</span>
          </Button>

          {canRevert && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-7 px-2.5 text-xs gap-1"
              disabled={isReverting || isSaving}
              title="Reverter último commit de design"
              onClick={handleRevertLast}
            >
              {isReverting ? (
                <IconLoader2 size={14} className="animate-spin" />
              ) : (
                <IconArrowBackUp size={14} />
              )}
              <span>Reverter</span>
            </Button>
          )}

          <Button
            type="button"
            size="sm"
            data-sf-save-button="true"
            data-testid="design-mode-save-btn"
            className="h-7 px-3 text-xs gap-1"
            disabled={pendingCount === 0 || isSaving}
            title="Salvar lote no dev (Ctrl + S)"
            onClick={handleSaveBatch}
          >
            {isSaving ? (
              <IconLoader2 size={14} className="animate-spin" />
            ) : (
              <IconCheck size={14} />
            )}
            <span>{isSaving ? "Salvando..." : "Salvar"}</span>
          </Button>

          <button
            type="button"
            onClick={() => {
              clearMutations();
              onClose();
            }}
            title="Sair do Modo Design (Alt + D)"
            aria-label="Sair do Modo Design"
            className="h-7 w-7 rounded-md flex items-center justify-center text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <IconX size={15} />
          </button>
        </div>,
        document.body
      )}
    </DesignModeContext.Provider>
  );
};
