import React, { useState } from "react";
import { createPortal } from "react-dom";
import { IconCode, IconWand, IconX } from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";

export interface SwapComponentActionProps {
  targetEl: HTMLElement;
  onClose: () => void;
  onNotify: (kind: "info" | "warning" | "error" | "success", message: string) => void;
}

const LEGACY_TAG_SUGGESTIONS: Record<string, "Button" | "ClearableInput" | "SearchableSelect" | "DataTableCard"> = {
  button: "Button",
  input: "ClearableInput",
  select: "SearchableSelect",
  table: "DataTableCard",
};

export const SwapComponentAction: React.FC<SwapComponentActionProps> = ({
  targetEl,
  onClose,
  onNotify,
}) => {
  const loc = targetEl.getAttribute("data-sf-loc") || "";
  const tag = targetEl.tagName.toLowerCase();
  const suggested = LEGACY_TAG_SUGGESTIONS[tag] || "Button";
  const isDirectEligible = suggested !== "DataTableCard";

  const [diffText, setDiffText] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (!loc || typeof document === "undefined") return null;

  const rect = targetEl.getBoundingClientRect();
  const width = 320;
  const vw = typeof window !== "undefined" ? window.innerWidth : 1280;
  const vh = typeof window !== "undefined" ? window.innerHeight : 720;
  const left = Math.min(Math.max(12, rect.left), Math.max(12, vw - width - 16));
  const top = rect.bottom + 220 < vh ? rect.bottom + 8 : Math.max(12, rect.top - 220);

  const runSwap = async (dryRun: boolean) => {
    setBusy(true);
    try {
      const res = await AXIOS_INSTANCE.post<{
        ok: boolean;
        diff: string;
        commit_sha?: string;
      }>("/api/v1/design-mode/codemod-swap", {
        items: [{ loc, targetComponent: suggested }],
        dry_run: dryRun,
        summary: `substituir ${tag} por ${suggested}`,
      });
      if (dryRun) {
        setDiffText(res.data.diff || "(sem alterações)");
      } else {
        onNotify(
          "success",
          `Elemento <${tag}> substituído por ${suggested}${res.data.commit_sha ? ` (${res.data.commit_sha})` : ""}.`
        );
        onClose();
      }
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Falha ao executar substituição AST.";
      onNotify("warning", detail);
    } finally {
      setBusy(false);
    }
  };

  return createPortal(
    <div
      data-sf-design-ui="true"
      data-testid="design-mode-swap-popover"
      style={{ top, left, width }}
      className="fixed z-[73] rounded-lg border border-amber-500/50 bg-card text-card-foreground shadow-xl p-3 space-y-2.5"
      onClick={(e) => e.stopPropagation()}
    >
      <div className="flex items-center justify-between gap-2 border-b border-border pb-2">
        <div className="min-w-0">
          <div className="text-xs font-bold text-amber-600 dark:text-amber-400">
            Elemento legado &lt;{tag}&gt;
          </div>
          <div className="text-[10px] font-mono text-muted-foreground truncate">{loc}</div>
        </div>
        <Button
          type="button"
          size="icon"
          variant="ghost"
          className="h-6 w-6"
          onClick={onClose}
          aria-label="Fechar"
        >
          <IconX size={14} />
        </Button>
      </div>

      <p className="text-xs text-muted-foreground">
        Componente oficial sugerido:{" "}
        <strong className="text-foreground">{suggested}</strong>
      </p>

      {diffText && (
        <pre className="max-h-36 overflow-auto rounded bg-zinc-950 p-2 font-mono text-[10px] text-zinc-100 whitespace-pre-wrap break-words">
          {diffText}
        </pre>
      )}

      {isDirectEligible ? (
        <div className="flex items-center justify-end gap-2 pt-1">
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() => runSwap(true)}
            className="h-7 text-xs gap-1"
          >
            <IconCode size={13} />
            <span>Diff</span>
          </Button>
          <Button
            type="button"
            size="sm"
            disabled={busy}
            onClick={() => runSwap(false)}
            className="h-7 text-xs gap-1"
            data-testid="design-mode-swap-confirm-btn"
          >
            <IconWand size={13} />
            <span>Substituir</span>
          </Button>
        </div>
      ) : (
        <p className="text-[11px] text-amber-600 dark:text-amber-400">
          Troca complexa: abra uma Tarefa pelo Raio-X em /d/sf-design/raio-x.
        </p>
      )}
    </div>,
    document.body
  );
};
