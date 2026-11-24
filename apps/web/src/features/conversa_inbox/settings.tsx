import React, { useEffect, useState } from "react";
import {
  IconAccessible,
  IconMinus,
  IconPlus,
  IconRobot,
  IconRotateClockwise,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import type {
  SliceSettingsContribution,
  SliceSettingsRenderContext,
} from "@/features/settings-registry";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import {
  DEFAULT_CHAT_FONT_SIZE,
  decreaseChatFontSize,
  emitConversaAgentConfigUpdated,
  increaseChatFontSize,
  MAX_CHAT_FONT_SIZE,
  MIN_CHAT_FONT_SIZE,
  resetChatFontSize,
  subscribeConversaAgentConfigUpdated,
  useChatFontSize,
} from "./chatAccessibility";

const ChatAccessibilitySection: React.FC = () => {
  const fontSize = useChatFontSize();
  const isDefault = fontSize === DEFAULT_CHAT_FONT_SIZE;

  return (
    <div className="space-y-2" data-testid="drawer-accessibility-section">
      <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
        <IconAccessible size={13} className="text-primary" />
        <span>Acessibilidade</span>
      </div>

      <div className="rounded-lg border border-border bg-background p-3 space-y-2.5 shadow-2xs">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="font-semibold text-foreground">Tamanho da fonte do chat</div>
            <p className="text-[11px] text-muted-foreground">
              Preferência pessoal para mensagens em Inbox e Grupos.
            </p>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            data-testid="chat-font-reset-btn"
            disabled={isDefault}
            onClick={() => resetChatFontSize()}
            title="Restaurar tamanho padrão (13px)"
            className="h-6 px-2 text-[11px] gap-1 shrink-0 text-muted-foreground hover:text-foreground"
          >
            <IconRotateClockwise size={12} />
            <span>Restaurar</span>
          </Button>
        </div>

        <div className="flex items-center justify-between gap-2">
          <div className="inline-flex items-center rounded-md border border-border bg-muted/20 p-0.5">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              data-testid="chat-font-decrease-btn"
              aria-label="Diminuir tamanho da fonte do chat"
              disabled={fontSize <= MIN_CHAT_FONT_SIZE}
              onClick={() => decreaseChatFontSize()}
              className="h-7 px-2 text-xs gap-0.5"
            >
              <span className="font-semibold">A</span>
              <IconMinus size={11} />
            </Button>

            <span
              data-testid="chat-font-size-value"
              className="min-w-[52px] text-center font-mono text-xs font-semibold tabular-nums text-foreground px-1.5"
            >
              {fontSize}px
            </span>

            <Button
              type="button"
              variant="ghost"
              size="sm"
              data-testid="chat-font-increase-btn"
              aria-label="Aumentar tamanho da fonte do chat"
              disabled={fontSize >= MAX_CHAT_FONT_SIZE}
              onClick={() => increaseChatFontSize()}
              className="h-7 px-2 text-xs gap-0.5"
            >
              <span className="font-semibold">A</span>
              <IconPlus size={11} />
            </Button>
          </div>

          <span className="font-mono text-[10px] text-muted-foreground">
            {MIN_CHAT_FONT_SIZE}px – {MAX_CHAT_FONT_SIZE}px
          </span>
        </div>

        <div
          className="rounded-md border border-border/70 bg-muted/30 px-2.5 py-1.5 text-foreground leading-relaxed"
          style={{ fontSize: `${fontSize}px` }}
        >
          Exemplo de mensagem no chat.
        </div>
      </div>
    </div>
  );
};

const ConversaGlobalAiSection: React.FC<{ ctx: SliceSettingsRenderContext }> = ({ ctx }) => {
  const [isEnabled, setIsEnabled] = useState(true);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [errorText, setErrorText] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setErrorText(null);
    AXIOS_INSTANCE.get<{ is_enabled?: boolean }>(
      `/api/v1/workspaces/${ctx.workspaceId}/conversa/agent/config`
    )
      .then((res) => {
        if (cancelled) return;
        if (typeof res?.data?.is_enabled === "boolean") {
          setIsEnabled(res.data.is_enabled);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setErrorText("Não foi possível carregar a configuração de IA Geral.");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });

    const unsubscribe = subscribeConversaAgentConfigUpdated((next) => {
      if (!cancelled) setIsEnabled(next);
    });

    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, [ctx.workspaceId]);

  const handleToggleGlobalAi = async (nextVal: boolean) => {
    if (saving) return;
    const prevVal = isEnabled;
    setErrorText(null);
    setIsEnabled(nextVal);
    emitConversaAgentConfigUpdated(nextVal);
    setSaving(true);
    try {
      const res = await AXIOS_INSTANCE.put<{ is_enabled?: boolean }>(
        `/api/v1/workspaces/${ctx.workspaceId}/conversa/agent/config`,
        { is_enabled: nextVal }
      );
      const confirmed =
        typeof res?.data?.is_enabled === "boolean" ? res.data.is_enabled : nextVal;
      setIsEnabled(confirmed);
      emitConversaAgentConfigUpdated(confirmed);
    } catch {
      setIsEnabled(prevVal);
      emitConversaAgentConfigUpdated(prevVal);
      setErrorText("Não foi possível atualizar a configuração de IA Geral.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-2" data-testid="drawer-global-ai-section">
      <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
        <IconRobot size={13} className="text-primary" />
        <span>Atendimento com IA</span>
      </div>

      <div className="rounded-lg border border-border bg-background p-3 space-y-2 shadow-2xs">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 space-y-0.5">
            <div className="font-semibold text-foreground">IA Geral</div>
            <p className="text-[11px] text-muted-foreground leading-relaxed">
              Chave mestre do agente em todas as conversas da Caixa de Entrada (sincronizada com
              /crm/agente).
            </p>
          </div>
          <Switch
            checked={isEnabled}
            disabled={loading || saving}
            onCheckedChange={handleToggleGlobalAi}
            aria-label="Alternar IA Geral na Caixa de Entrada"
          />
        </div>

        {errorText && (
          <p className="text-[11px] text-destructive" role="alert">
            {errorText}
          </p>
        )}
      </div>
    </div>
  );
};

export const SLICE_SETTINGS: SliceSettingsContribution[] = [
  {
    sliceIds: ["conversa_inbox", "conversa_groups"],
    renderTopBlocks: () => <ChatAccessibilitySection />,
  },
  {
    sliceIds: ["conversa_inbox"],
    renderTopBlocks: (ctx) => {
      if (ctx.userRole !== "owner" && ctx.userRole !== "admin") {
        return null;
      }
      return <ConversaGlobalAiSection ctx={ctx} />;
    },
  },
];
