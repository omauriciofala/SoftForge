import React from "react";
import {
  IconChevronRight,
  IconCopy,
  IconEdit,
  IconServer,
  IconSparkles,
} from "@tabler/icons-react";
import type {
  SliceParamPresetField,
  SliceSettingsContribution,
  SliceSettingsRenderContext,
} from "@/features/settings-registry";

export function getDefaultTerminalCwd(): string {
  if (typeof window !== "undefined" && window.location?.hostname) {
    const host = window.location.hostname.trim().toLowerCase();
    if (host && host !== "localhost" && host !== "127.0.0.1") {
      return `/var/www/${host}`;
    }
  }
  return "/var/www/dev-softforge.redepronta.com";
}

const TERMINAL_SLICE_PRESET_FIELDS: SliceParamPresetField[] = [
  {
    key: "default_cwd",
    label: "Diretório Padrão de Inicialização (cwd)",
    description:
      "Diretório físico no host (agy1) onde este terminal inicia por padrão ao abrir o menu.",
    type: "text",
    defaultValue: getDefaultTerminalCwd(),
  },
];

const AGY_SLICE_PRESET_FIELDS: SliceParamPresetField[] = [
  ...TERMINAL_SLICE_PRESET_FIELDS,
  {
    key: "skip_permissions",
    label: "Iniciar com 'agy --dangerously-skip-permissions'",
    description:
      "Aprova automaticamente execuções de ferramentas na sessão interativa do Antigravity CLI.",
    type: "boolean",
    defaultValue: true,
  },
];

const CLAUDE_SLICE_PRESET_FIELDS: SliceParamPresetField[] = [
  ...TERMINAL_SLICE_PRESET_FIELDS,
  {
    key: "skip_permissions",
    label: "Iniciar com 'claude --dangerously-skip-permissions'",
    description:
      "Aprova automaticamente execuções de ferramentas na sessão interativa do Claude Code CLI.",
    type: "boolean",
    defaultValue: true,
  },
];

const CODEX_SLICE_PRESET_FIELDS: SliceParamPresetField[] = [
  ...TERMINAL_SLICE_PRESET_FIELDS,
  {
    key: "skip_permissions",
    label: "Iniciar com 'codex --dangerously-bypass-approvals-and-sandbox'",
    description:
      "Executa comandos e ferramentas sem sandbox nem confirmações interativas na sessão do OpenAI Codex CLI (sob guarda do safety-gate.py).",
    type: "boolean",
    defaultValue: true,
  },
];

const OPENCODE_SLICE_PRESET_FIELDS: SliceParamPresetField[] = [
  ...TERMINAL_SLICE_PRESET_FIELDS,
  {
    key: "skip_permissions",
    label: "Iniciar com 'opencode --auto'",
    description:
      "Aprova automaticamente chamadas de ferramentas não negadas pelo plugin safety-gate.js / safety-gate.py na sessão do OpenCode CLI.",
    type: "boolean",
    defaultValue: true,
  },
];

function renderTerminalTopBlock(ctx: SliceSettingsRenderContext): React.ReactNode {
  const resolvedTerminalDefaultCwd = String(
    ctx.customParams.default_cwd || getDefaultTerminalCwd()
  )
    .trim()
    .replace(/\/+$/, "");

  return (
    <div className="space-y-2">
      <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
        <IconSparkles size={13} className="text-primary" />
        <span>Gestor & Curadoria de Prompts</span>
      </div>

      <button
        type="button"
        onClick={() => {
          ctx.closeDrawer();
          window.dispatchEvent(
            new CustomEvent("softforge:open-prompt-editor", {
              detail: { sliceId: ctx.sliceId },
            })
          );
        }}
        className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
      >
        <div className="flex items-start gap-2.5 min-w-0">
          <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
            <IconEdit size={16} />
          </div>
          <div className="min-w-0">
            <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
              Editor de Prompt
            </div>
            <p className="text-[11px] text-muted-foreground leading-snug">
              Redigir com conforto, curar estrutura, economizar tokens e usar prompts favoritos
              antes de inserir no terminal.
            </p>
          </div>
        </div>
        <IconChevronRight
          size={15}
          className="text-muted-foreground group-hover:text-primary shrink-0"
        />
      </button>

      <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5 pt-1">
        <IconServer size={13} className="text-primary" />
        <span>Diretório Padrão no Servidor (agy1)</span>
      </div>

      <div className="rounded-lg border border-border bg-background p-3 space-y-2.5 shadow-2xs">
        <div className="space-y-1">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-semibold text-foreground">
              Diretório de Inicialização (`default_cwd`)
            </span>
            <button
              type="button"
              onClick={() =>
                ctx.copyToClipboard(
                  resolvedTerminalDefaultCwd,
                  "Diretório padrão do terminal"
                )
              }
              className="inline-flex items-center gap-1 text-[10px] font-medium text-primary hover:underline"
              title="Copiar diretório padrão no servidor"
            >
              <IconCopy size={12} />
              <span>Copiar</span>
            </button>
          </div>
          <div className="rounded border border-border/80 bg-muted/30 px-2 py-1.5 font-mono text-[11px] text-foreground break-all select-all">
            {resolvedTerminalDefaultCwd}
          </div>
        </div>

        {ctx.sliceId === "terminal_agy" && (
          <div className="space-y-1 pt-1 border-t border-border/60">
            <span className="text-[11px] font-semibold text-foreground block">
              Comando de Inicialização do Agy
            </span>
            <div className="rounded border border-border/80 bg-muted/30 px-2 py-1.5 font-mono text-[11px] text-primary break-all select-all">
              {ctx.customParams.skip_permissions !== false
                ? "agy --dangerously-skip-permissions"
                : "agy"}
            </div>
          </div>
        )}

        {ctx.sliceId === "terminal_claude" && (
          <div className="space-y-1 pt-1 border-t border-border/60">
            <span className="text-[11px] font-semibold text-foreground block">
              Comando de Inicialização do Claude
            </span>
            <div className="rounded border border-border/80 bg-muted/30 px-2 py-1.5 font-mono text-[11px] text-primary break-all select-all">
              {ctx.customParams.skip_permissions !== false
                ? "claude --dangerously-skip-permissions"
                : "claude"}
            </div>
          </div>
        )}

        {ctx.sliceId === "terminal_codex" && (
          <div className="space-y-1 pt-1 border-t border-border/60">
            <span className="text-[11px] font-semibold text-foreground block">
              Comando de Inicialização do Codex
            </span>
            <div className="rounded border border-border/80 bg-muted/30 px-2 py-1.5 font-mono text-[11px] text-primary break-all select-all">
              {ctx.customParams.skip_permissions !== false
                ? "codex --no-daemon --dangerously-bypass-approvals-and-sandbox"
                : "codex --no-daemon"}
            </div>
          </div>
        )}

        {ctx.sliceId === "terminal_opencode" && (
          <div className="space-y-1 pt-1 border-t border-border/60">
            <span className="text-[11px] font-semibold text-foreground block">
              Comando de Inicialização do OpenCode
            </span>
            <div className="rounded border border-border/80 bg-muted/30 px-2 py-1.5 font-mono text-[11px] text-primary break-all select-all">
              {ctx.customParams.skip_permissions !== false ? "opencode --auto" : "opencode"}
            </div>
          </div>
        )}

        <div className="pt-1 flex items-center justify-between gap-2 border-t border-border/60">
          <span className="text-[10px] text-muted-foreground">Raiz do sistema SoftForge</span>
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

export const SLICE_SETTINGS: SliceSettingsContribution[] = [
  {
    sliceIds: ["terminal", "terminal_hermes", "terminal_comandos", "terminal_perfis"],
    paramPresets: TERMINAL_SLICE_PRESET_FIELDS,
    renderTopBlocks: renderTerminalTopBlock,
  },
  {
    sliceIds: ["terminal_agy"],
    paramPresets: AGY_SLICE_PRESET_FIELDS,
    renderTopBlocks: renderTerminalTopBlock,
  },
  {
    sliceIds: ["terminal_claude"],
    paramPresets: CLAUDE_SLICE_PRESET_FIELDS,
    renderTopBlocks: renderTerminalTopBlock,
  },
  {
    sliceIds: ["terminal_codex"],
    paramPresets: CODEX_SLICE_PRESET_FIELDS,
    renderTopBlocks: renderTerminalTopBlock,
  },
  {
    sliceIds: ["terminal_opencode"],
    paramPresets: OPENCODE_SLICE_PRESET_FIELDS,
    renderTopBlocks: renderTerminalTopBlock,
  },
];
