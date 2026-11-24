import React, { useSyncExternalStore } from "react";
import { IconChevronRight, IconCpu } from "@tabler/icons-react";
import { ChatFontAccessibilityControl } from "@/components/ui/chat-feed";
import type {
  SliceSettingsContribution,
  SliceSettingsRenderContext,
} from "@/features/settings-registry";

export interface AiChatConnectionSnapshot {
  isConfigured: boolean;
  statusText: string;
}

const DEFAULT_SNAPSHOT: AiChatConnectionSnapshot = {
  isConfigured: false,
  statusText: "Gerenciar provedores e rotas no Agêntico",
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

const AiChatProvidersAuxCard: React.FC<{ ctx: SliceSettingsRenderContext }> = ({ ctx }) => {
  const snapshot = useSyncExternalStore(
    subscribeAiChatSnapshot,
    getAiChatSnapshot,
    getAiChatSnapshot
  );

  return (
    <button
      type="button"
      data-testid="ai-chat-drawer-providers-card"
      onClick={() => {
        ctx.closeDrawer();
        ctx.navigate("/ia/provedores");
      }}
      className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
    >
      <div className="flex items-start gap-2.5 min-w-0">
        <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
          <IconCpu size={16} />
        </div>
        <div className="min-w-0">
          <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
            Provedores de IA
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
  renderTopBlocks: () => (
    <ChatFontAccessibilityControl description="Preferência pessoal compartilhada entre Chat IA, Inbox e Grupos." />
  ),
  paramPresets: [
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
      title: "Provedores de IA",
      description: "Catálogo centralizado de chaves API, modelos e fallback.",
      href: "/ia/provedores",
    },
    {
      title: "Assistentes IA",
      description: "Personas, system prompts e parâmetros padrão no Agêntico.",
      href: "/ia/assistentes",
    },
    {
      title: "Biblioteca de Prompts",
      description: "Templates reutilizáveis com variáveis para o chat.",
      href: "/ia/prompts",
    },
    {
      title: "Base de Conhecimento (RAG)",
      description: "Documentos do Workspace consultados via RAG no chat.",
      href: "/ia/rag",
    },
  ],
  renderAuxCards: (ctx) => <AiChatProvidersAuxCard ctx={ctx} />,
};
