import React, { useSyncExternalStore } from "react";
import { IconChevronRight, IconKey } from "@tabler/icons-react";
import type {
  SliceSettingsContribution,
  SliceSettingsRenderContext,
} from "@/features/settings-registry";

export const AI_CHAT_OPEN_CONFIG_EVENT = "softforge:ai-chat-open-config";

export interface AiChatConnectionSnapshot {
  isConfigured: boolean;
  statusText: string;
}

const DEFAULT_SNAPSHOT: AiChatConnectionSnapshot = {
  isConfigured: false,
  statusText: "Configurar provedor, modelo e API Key do Chat IA",
};

let aiChatSnapshot: AiChatConnectionSnapshot = DEFAULT_SNAPSHOT;
const snapshotListeners = new Set<() => void>();

export function setAiChatConnectionSnapshot(next: AiChatConnectionSnapshot): void {
  if (
    aiChatSnapshot.isConfigured === next.isConfigured &&
    aiChatSnapshot.statusText === next.statusText
  ) {
    return;
  }
  aiChatSnapshot = next;
  snapshotListeners.forEach((listener) => listener());
}

function subscribeAiChatSnapshot(listener: () => void): () => void {
  snapshotListeners.add(listener);
  return () => {
    snapshotListeners.delete(listener);
  };
}

function getAiChatSnapshot(): AiChatConnectionSnapshot {
  return aiChatSnapshot;
}

const AiChatApiKeyAuxCard: React.FC<{ ctx: SliceSettingsRenderContext }> = ({ ctx }) => {
  const snapshot = useSyncExternalStore(
    subscribeAiChatSnapshot,
    getAiChatSnapshot,
    getAiChatSnapshot
  );

  return (
    <button
      type="button"
      data-testid="ai-chat-drawer-connect-key-card"
      onClick={() => {
        ctx.closeDrawer();
        if (typeof window !== "undefined") {
          window.dispatchEvent(new CustomEvent(AI_CHAT_OPEN_CONFIG_EVENT));
        }
      }}
      className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
    >
      <div className="flex items-start gap-2.5 min-w-0">
        <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
          <IconKey size={16} />
        </div>
        <div className="min-w-0">
          <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
            Conectar Chave de API
          </div>
          <p className="text-[11px] text-muted-foreground truncate">
            {snapshot.statusText}
          </p>
        </div>
      </div>
      <IconChevronRight
        size={15}
        className="text-muted-foreground group-hover:text-primary shrink-0"
      />
    </button>
  );
};

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["ai_chat"],
  paramPresets: [
    {
      key: "allow_personal_api_key_override",
      label: "Permitir Chave de API Individual por Usuário",
      description: "Autoriza membros a configurarem chave própria sobrescrevendo a global.",
      type: "boolean",
      defaultValue: true,
    },
    {
      key: "default_rag_enabled",
      label: "Ativar Consulta RAG por Padrão",
      description: "Inicia o seletor de Base de Conhecimento ativo em novas conversas.",
      type: "boolean",
      defaultValue: true,
    },
  ],
  relatedLinks: [
    {
      title: "Base de Conhecimento",
      description: "Documentos do Workspace consultados via RAG no chat.",
      href: "/conhecimento",
    },
  ],
  renderAuxCards: (ctx) => <AiChatApiKeyAuxCard ctx={ctx} />,
};
