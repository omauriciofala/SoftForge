import React from "react";
import { IconChevronRight, IconCopy, IconServer } from "@tabler/icons-react";
import type {
  SliceParamPresetField,
  SliceSettingsContribution,
  SliceSettingsRenderContext,
} from "@/features/settings-registry";

export function getDefaultServerRepositoryPath(): string {
  if (typeof window !== "undefined" && window.location?.hostname) {
    const host = window.location.hostname.trim().toLowerCase();
    if (host && host !== "localhost" && host !== "127.0.0.1") {
      return `/var/repo/${host}/uploads`;
    }
  }
  return "/var/repo/dev-softforge.redepronta.com/uploads";
}

const STORAGE_SLICE_PRESET_FIELDS: SliceParamPresetField[] = [
  {
    key: "server_repository_path",
    label: "Caminho Absoluto do Repositório no Servidor",
    description:
      "Diretório físico no host (agy1) onde os arquivos e anexos deste módulo são persistidos.",
    type: "text",
    defaultValue: getDefaultServerRepositoryPath(),
  },
  {
    key: "max_upload_size_mb",
    label: "Limite Máximo por Arquivo (MB)",
    description: "Tamanho máximo permitido para upload de anexos neste Workspace.",
    type: "number",
    defaultValue: 50,
  },
];

function renderStorageTopBlock(ctx: SliceSettingsRenderContext): React.ReactNode {
  const resolvedServerRepoPath = String(
    ctx.customParams.server_repository_path || getDefaultServerRepositoryPath()
  )
    .trim()
    .replace(/\/+$/, "");
  const resolvedWorkspaceRepoPath = `${resolvedServerRepoPath}/ws/${ctx.workspaceSlug}`;

  return (
    <div className="space-y-2">
      <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
        <IconServer size={13} className="text-primary" />
        <span>Repositório no Servidor (agy1)</span>
      </div>

      <div className="rounded-lg border border-border bg-background p-3 space-y-2.5 shadow-2xs">
        <div className="space-y-1">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-semibold text-foreground">
              Caminho Absoluto do Repositório (Host)
            </span>
            <button
              type="button"
              onClick={() =>
                ctx.copyToClipboard(resolvedServerRepoPath, "Caminho do repositório")
              }
              className="inline-flex items-center gap-1 text-[10px] font-medium text-primary hover:underline"
              title="Copiar caminho absoluto no servidor"
            >
              <IconCopy size={12} />
              <span>Copiar</span>
            </button>
          </div>
          <div className="rounded border border-border/80 bg-muted/30 px-2 py-1.5 font-mono text-[11px] text-foreground break-all select-all">
            {resolvedServerRepoPath}
          </div>
        </div>

        <div className="space-y-1 pt-1 border-t border-border/60">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-semibold text-foreground">
              Diretório Físico deste Workspace
            </span>
            <button
              type="button"
              onClick={() =>
                ctx.copyToClipboard(resolvedWorkspaceRepoPath, "Diretório do Workspace")
              }
              className="inline-flex items-center gap-1 text-[10px] font-medium text-primary hover:underline"
              title="Copiar diretório físico do Workspace"
            >
              <IconCopy size={12} />
              <span>Copiar</span>
            </button>
          </div>
          <div className="rounded border border-border/80 bg-muted/30 px-2 py-1.5 font-mono text-[11px] text-muted-foreground break-all select-all">
            {resolvedWorkspaceRepoPath}
          </div>
        </div>

        <div className="pt-1 flex items-center justify-between gap-2">
          <span className="text-[10px] text-muted-foreground">Sincronizado em /var/repo/</span>
          <button
            type="button"
            onClick={ctx.openParametersModal}
            className="inline-flex items-center gap-1 text-[11px] font-semibold text-primary hover:underline"
          >
            <span>Alterar nos Parâmetros</span>
            <IconChevronRight size={12} />
          </button>
        </div>
      </div>
    </div>
  );
}

export const SLICE_SETTINGS: SliceSettingsContribution = {
  matchSlice: (sliceId) => sliceId === "storage" || sliceId.startsWith("arquivos_"),
  paramPresets: STORAGE_SLICE_PRESET_FIELDS,
  renderTopBlocks: renderStorageTopBlock,
};
