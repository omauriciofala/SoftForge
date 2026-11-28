import React, { useEffect, useState } from "react";
import { IconRobot } from "@tabler/icons-react";
import { ChatFontAccessibilityControl } from "@/components/ui/chat-feed";
import { Switch } from "@/components/ui/switch";
import type {
  SliceSettingsContribution,
  SliceSettingsRenderContext,
} from "@/features/settings-registry";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import {
  emitConversaAgentConfigUpdated,
  subscribeConversaAgentConfigUpdated,
} from "./chatAccessibility";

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

const ConversaGroupSenderStampSection: React.FC<{ ctx: SliceSettingsRenderContext }> = ({
  ctx,
}) => {
  const [stampEnabled, setStampEnabled] = useState(true);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [errorText, setErrorText] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setErrorText(null);
    AXIOS_INSTANCE.get<{ group_sender_stamp_enabled?: boolean }>(
      `/api/v1/workspaces/${ctx.workspaceId}/conversa/agent/config`
    )
      .then((res) => {
        if (cancelled) return;
        if (typeof res?.data?.group_sender_stamp_enabled === "boolean") {
          setStampEnabled(res.data.group_sender_stamp_enabled);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setErrorText("Não foi possível carregar a configuração de Carimbo do Nome.");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [ctx.workspaceId]);

  const handleToggleSenderStamp = async (nextVal: boolean) => {
    if (saving) return;
    const prevVal = stampEnabled;
    setErrorText(null);
    setStampEnabled(nextVal);
    setSaving(true);
    try {
      const res = await AXIOS_INSTANCE.put<{ group_sender_stamp_enabled?: boolean }>(
        `/api/v1/workspaces/${ctx.workspaceId}/conversa/agent/config`,
        { group_sender_stamp_enabled: nextVal }
      );
      const confirmed =
        typeof res?.data?.group_sender_stamp_enabled === "boolean"
          ? res.data.group_sender_stamp_enabled
          : nextVal;
      setStampEnabled(confirmed);
    } catch {
      setStampEnabled(prevVal);
      setErrorText("Não foi possível atualizar a configuração de Carimbo do Nome.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-2" data-testid="drawer-group-sender-stamp-section">
      <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
        <IconRobot size={13} className="text-primary" />
        <span>Identificação em Grupos</span>
      </div>

      <div className="rounded-lg border border-border bg-background p-3 space-y-2 shadow-2xs">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 space-y-0.5">
            <div className="font-semibold text-foreground">Carimbo do Nome</div>
            <p className="text-[11px] text-muted-foreground leading-relaxed">
              Identifica o remetente como *Nome do Perfil:* nas mensagens enviadas nos grupos.
            </p>
          </div>
          <Switch
            checked={stampEnabled}
            disabled={loading || saving}
            onCheckedChange={handleToggleSenderStamp}
            aria-label="Alternar Carimbo do Nome nos Grupos"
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
    renderTopBlocks: () => (
      <ChatFontAccessibilityControl description="Preferência pessoal para mensagens em Inbox e Grupos." />
    ),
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
  {
    sliceIds: ["conversa_groups"],
    renderTopBlocks: (ctx) => {
      if (ctx.userRole !== "owner" && ctx.userRole !== "admin") {
        return null;
      }
      return <ConversaGroupSenderStampSection ctx={ctx} />;
    },
  },
];
