import React, { useCallback, useEffect, useState } from "react";
import { IconHome, IconX } from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import type { SessionAppTab } from "@/core/router";
import { getAppMetadata } from "@/features/registry";
import {
  type DevTasksStageCounts,
  formatDevTasksAttentionTooltip,
  useDevTasksStageCounts,
} from "./devTasksCounts";

export const CONVERSA_UNREAD_CHANGED_EVENT = "softforge:conversa-unread-changed";

export interface ConversaUnreadChangedDetail {
  workspaceId: string;
  inboxUnread?: number;
  groupsUnread?: number;
}

interface ConversaUnreadThreadSummary {
  status?: string;
  closed_at?: string | null;
  unread_count?: number;
}

interface ConversaUnreadGroupSummary {
  is_monitored?: boolean;
  unread_count?: number;
}

function useConversaUnreadTabCount(opts: {
  workspaceId?: string;
  hasConversaTab: boolean;
  hasInboxFeature: boolean;
  hasGroupsFeature: boolean;
}): number {
  const { workspaceId, hasConversaTab, hasInboxFeature, hasGroupsFeature } = opts;
  const [counts, setCounts] = useState<{ inbox: number; groups: number }>({
    inbox: 0,
    groups: 0,
  });

  const fetchCounts = useCallback(async () => {
    if (!workspaceId || !hasConversaTab || (!hasInboxFeature && !hasGroupsFeature)) {
      return;
    }

    const [threadsResult, groupsResult] = await Promise.allSettled([
      hasInboxFeature
        ? AXIOS_INSTANCE.get<ConversaUnreadThreadSummary[]>(
            `/api/v1/workspaces/${workspaceId}/conversa/threads?status=open`
          )
        : Promise.resolve(null),
      hasGroupsFeature
        ? AXIOS_INSTANCE.get<ConversaUnreadGroupSummary[]>(
            `/api/v1/workspaces/${workspaceId}/conversa/groups`
          )
        : Promise.resolve(null),
    ]);

    setCounts((prev) => {
      let nextInbox = hasInboxFeature ? prev.inbox : 0;
      let nextGroups = hasGroupsFeature ? prev.groups : 0;

      if (threadsResult.status === "fulfilled" && threadsResult.value?.data) {
        const list = Array.isArray(threadsResult.value.data) ? threadsResult.value.data : [];
        nextInbox = list.filter(
          (t) => t.status === "open" && !t.closed_at && (t.unread_count ?? 0) > 0
        ).length;
      }

      if (groupsResult.status === "fulfilled" && groupsResult.value?.data) {
        const list = Array.isArray(groupsResult.value.data) ? groupsResult.value.data : [];
        nextGroups = list.filter(
          (g) => Boolean(g.is_monitored) && (g.unread_count ?? 0) > 0
        ).length;
      }

      if (prev.inbox === nextInbox && prev.groups === nextGroups) {
        return prev;
      }
      return { inbox: nextInbox, groups: nextGroups };
    });
  }, [workspaceId, hasConversaTab, hasInboxFeature, hasGroupsFeature]);

  useEffect(() => {
    if (!workspaceId || !hasConversaTab || (!hasInboxFeature && !hasGroupsFeature)) {
      setCounts({ inbox: 0, groups: 0 });
      return;
    }

    void fetchCounts();

    const timer = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        return;
      }
      void fetchCounts();
    }, 15000);

    return () => window.clearInterval(timer);
  }, [workspaceId, hasConversaTab, hasInboxFeature, hasGroupsFeature, fetchCounts]);

  useEffect(() => {
    if (!workspaceId) return;

    const handleUnreadUpdate = (event: Event) => {
      const detail = (event as CustomEvent<ConversaUnreadChangedDetail>).detail;
      if (!detail || detail.workspaceId !== workspaceId) return;

      setCounts((prev) => {
        const nextInbox =
          typeof detail.inboxUnread === "number" ? detail.inboxUnread : prev.inbox;
        const nextGroups =
          typeof detail.groupsUnread === "number" ? detail.groupsUnread : prev.groups;
        if (prev.inbox === nextInbox && prev.groups === nextGroups) {
          return prev;
        }
        return { inbox: nextInbox, groups: nextGroups };
      });
    };

    window.addEventListener(CONVERSA_UNREAD_CHANGED_EVENT, handleUnreadUpdate);
    return () => {
      window.removeEventListener(CONVERSA_UNREAD_CHANGED_EVENT, handleUnreadUpdate);
    };
  }, [workspaceId]);

  return counts.inbox + counts.groups;
}

export interface SessionAppTabBarProps {
  sessionTabs: SessionAppTab[];
  activeAppId: string;
  workspaceId?: string;
  hasConversaInboxFeature?: boolean;
  hasConversaGroupsFeature?: boolean;
  hasDevTasksFeature?: boolean;
  devTasksCounts?: DevTasksStageCounts;
  onNavigate: (path: string) => void;
  onCloseTab: (appId: string, e?: React.MouseEvent) => void;
}

/**
 * ZONA 2.2 — Barra horizontal de abas da sessão estilo menu dinâmico (altura total 38px):
 * - Aba inativa limpa (fundo transparente, ícone e texto suaves)
 * - Aba ativa em destaque (fundo bg-card, ícone text-primary, texto escuro em negrito e linha inferior 2px bg-primary)
 * - Botão X em posição fixa discreta exibido apenas no hover (opacity-0 -> group-hover:opacity-100)
 * - Contador discreto na aba Conversa para conversas 1:1 e grupos monitorados com mensagens não lidas
 * - Contador discreto na aba Agêntico para tarefas-raiz em atenção (Plano + Execução + Homologação)
 */
export const SessionAppTabBar: React.FC<SessionAppTabBarProps> = ({
  sessionTabs,
  activeAppId,
  workspaceId,
  hasConversaInboxFeature = false,
  hasConversaGroupsFeature = false,
  hasDevTasksFeature = false,
  devTasksCounts,
  onNavigate,
  onCloseTab,
}) => {
  const hasConversaTab = sessionTabs.some((t) => t.app_id === "conversa");
  const conversaUnreadCount = useConversaUnreadTabCount({
    workspaceId,
    hasConversaTab,
    hasInboxFeature: hasConversaInboxFeature,
    hasGroupsFeature: hasConversaGroupsFeature,
  });

  const hasAgenticoTab = sessionTabs.some((t) => t.app_id === "agentico");
  const fetchedDevTasksCounts = useDevTasksStageCounts({
    workspaceId,
    enabled: !devTasksCounts && hasAgenticoTab && hasDevTasksFeature,
  });
  const resolvedDevTasksCounts = devTasksCounts ?? fetchedDevTasksCounts;
  const agenticoAttentionCount = hasDevTasksFeature
    ? resolvedDevTasksCounts.attention_total
    : 0;
  const agenticoAttentionTooltip = formatDevTasksAttentionTooltip(
    resolvedDevTasksCounts
  );

  if (sessionTabs.length === 0) {
    return null;
  }

  return (
    <div
      role="tablist"
      aria-label="Aplicativos abertos na sessão"
      className="h-[38px] sticky top-14 z-20 border-b border-border bg-background px-3 flex items-stretch overflow-x-auto [scrollbar-width:none] [-ms-overflow-style:none] [&::-webkit-scrollbar]:hidden shrink-0"
    >
      <div
        role="tab"
        aria-selected={activeAppId === "home"}
        onClick={() => onNavigate("/home/inicio")}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            onNavigate("/home/inicio");
          }
        }}
        tabIndex={0}
        title="Home (/home/inicio)"
        className={`group relative inline-flex h-full items-center gap-2 px-4 text-[13px] transition-colors cursor-pointer select-none shrink-0 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-ring ${
          activeAppId === "home"
            ? "bg-card text-foreground font-semibold after:pointer-events-none after:absolute after:inset-x-0 after:bottom-0 after:h-[2px] after:bg-primary"
            : "bg-transparent text-muted-foreground hover:bg-muted/40 hover:text-foreground font-normal"
        }`}
      >
        <IconHome
          size={16}
          stroke={activeAppId === "home" ? 2 : 1.75}
          className={
            activeAppId === "home"
              ? "text-primary shrink-0"
              : "text-muted-foreground group-hover:text-foreground shrink-0"
          }
        />
        <span>Home</span>
      </div>

      {sessionTabs.map((tab) => {
        const appMeta = getAppMetadata(tab.app_id);
        const TabIcon = appMeta.icon;
        const isTabActive = activeAppId === tab.app_id;

        return (
          <div
            key={tab.app_id}
            role="tab"
            aria-selected={isTabActive}
            onClick={() => onNavigate(tab.last_path)}
            onAuxClick={(e) => {
              if (e.button === 1) {
                e.stopPropagation();
                onCloseTab(tab.app_id, e);
              }
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onNavigate(tab.last_path);
              }
            }}
            tabIndex={0}
            title={`${appMeta.label} (${tab.last_path})`}
            className={`group relative inline-flex h-full items-center gap-2 pl-4 pr-2 text-[13px] transition-colors cursor-pointer select-none shrink-0 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-ring ${
              isTabActive
                ? "bg-card text-foreground font-semibold after:pointer-events-none after:absolute after:inset-x-0 after:bottom-0 after:h-[2px] after:bg-primary"
                : "bg-transparent text-muted-foreground hover:bg-muted/40 hover:text-foreground font-normal"
            }`}
          >
            <TabIcon
              size={16}
              stroke={isTabActive ? 2 : 1.75}
              className={
                isTabActive
                  ? "text-primary shrink-0"
                  : "text-muted-foreground group-hover:text-foreground shrink-0"
              }
            />
            <span className="truncate max-w-[150px]">{appMeta.label}</span>
            {tab.app_id === "conversa" && conversaUnreadCount > 0 && (
              <span
                data-testid="session-tab-conversa-unread"
                title={`${conversaUnreadCount} conversa(s) ou grupo(s) com mensagens não lidas`}
                className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded bg-muted px-1.5 text-[11px] font-medium leading-none text-muted-foreground"
              >
                {conversaUnreadCount}
              </span>
            )}
            {tab.app_id === "agentico" && agenticoAttentionCount > 0 && (
              <span
                data-testid="session-tab-agentico-attention"
                title={
                  agenticoAttentionTooltip ||
                  `${agenticoAttentionCount} tarefa(s) em atenção`
                }
                className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded bg-muted px-1.5 text-[11px] font-medium leading-none text-muted-foreground tabular-nums"
              >
                {agenticoAttentionCount}
              </span>
            )}
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onCloseTab(tab.app_id, e);
              }}
              title={`Fechar aba ${appMeta.label}`}
              aria-label={`Fechar aba ${appMeta.label}`}
              className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded opacity-0 group-hover:opacity-100 focus-visible:opacity-100 transition-opacity text-muted-foreground/80 hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            >
              <IconX size={13} stroke={2} />
            </button>
          </div>
        );
      })}
    </div>
  );
};
