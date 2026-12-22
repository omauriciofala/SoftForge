import React, { useCallback, useEffect, useState } from "react";
import { IconHome, IconMenu2, IconX } from "@tabler/icons-react";
import { useOptionalShellDrawerTrigger } from "@/components/ui/shell-drawer-context";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import type { SessionAppTab } from "@/core/router";
import { getAppMetadata } from "@/features/registry";
import {
  type DevTasksStageCounts,
  formatDevTasksAttentionTooltip,
  useDevTasksStageCounts,
} from "./devTasksCounts";

export const CONVERSA_UNREAD_CHANGED_EVENT = "softforge:conversa-unread-changed";
export const WEBMAIL_UNREAD_CHANGED_EVENT = "softforge:webmail-unread-changed";

export interface ConversaUnreadChangedDetail {
  workspaceId: string;
  inboxUnread?: number;
  groupsUnread?: number;
}

export interface WebmailUnreadChangedDetail {
  workspaceId: string;
  personalUnread?: number;
  sharedUnread?: number;
  totalUnread?: number;
}

interface WebmailUnreadCounts {
  personal: number;
  shared: number;
  total: number;
}

const EMPTY_WEBMAIL_UNREAD_COUNTS: WebmailUnreadCounts = {
  personal: 0,
  shared: 0,
  total: 0,
};

function toNonNegativeInt(value: unknown): number {
  if (typeof value === "number" && Number.isFinite(value) && value >= 0) {
    return Math.trunc(value);
  }
  return 0;
}

function normalizeWebmailUnreadCounts(raw: unknown): WebmailUnreadCounts {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    return EMPTY_WEBMAIL_UNREAD_COUNTS;
  }
  const obj = raw as Record<string, unknown>;
  const personalAccounts = Array.isArray(obj.personal_accounts) ? obj.personal_accounts : [];
  const sharedAccounts = Array.isArray(obj.shared_accounts) ? obj.shared_accounts : [];

  const personal =
    typeof obj.personal_unread === "number"
      ? toNonNegativeInt(obj.personal_unread)
      : personalAccounts.reduce<number>(
          (acc, item) =>
            acc +
            (item && typeof item === "object"
              ? toNonNegativeInt((item as Record<string, unknown>).unread_count)
              : 0),
          0
        );
  const shared =
    typeof obj.shared_unread === "number"
      ? toNonNegativeInt(obj.shared_unread)
      : sharedAccounts.reduce<number>(
          (acc, item) =>
            acc +
            (item && typeof item === "object"
              ? toNonNegativeInt((item as Record<string, unknown>).unread_count)
              : 0),
          0
        );
  const total =
    typeof obj.total_unread === "number"
      ? toNonNegativeInt(obj.total_unread)
      : personal + shared;

  return { personal, shared, total };
}

export function formatWebmailUnreadTooltip(counts: WebmailUnreadCounts): string {
  if (counts.total <= 0) {
    return "";
  }
  const parts: string[] = [];
  if (counts.personal > 0) parts.push(`${counts.personal} em Entrada`);
  if (counts.shared > 0) parts.push(`${counts.shared} em Compartilhado`);
  const prefix = `${counts.total} ${
    counts.total === 1 ? "e-mail não lido" : "e-mails não lidos"
  }`;
  return parts.length > 0 ? `${prefix}: ${parts.join(", ")}` : prefix;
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

function useWebmailUnreadTabCount(opts: {
  workspaceId?: string;
  hasEmailTab: boolean;
  hasWebmailFeature: boolean;
}): WebmailUnreadCounts {
  const { workspaceId, hasEmailTab, hasWebmailFeature } = opts;
  const [counts, setCounts] = useState<WebmailUnreadCounts>(EMPTY_WEBMAIL_UNREAD_COUNTS);

  const fetchCounts = useCallback(async () => {
    if (!workspaceId || !hasEmailTab || !hasWebmailFeature) {
      return;
    }
    try {
      const res = await AXIOS_INSTANCE.get<unknown>(
        `/api/v1/workspaces/${workspaceId}/webmail/state`
      );
      const next = normalizeWebmailUnreadCounts(res.data);
      setCounts((prev) => {
        if (
          prev.personal === next.personal &&
          prev.shared === next.shared &&
          prev.total === next.total
        ) {
          return prev;
        }
        return next;
      });
    } catch {
      // Fallback silencioso para falhas transitórias de rede
    }
  }, [workspaceId, hasEmailTab, hasWebmailFeature]);

  useEffect(() => {
    if (!workspaceId || !hasEmailTab || !hasWebmailFeature) {
      setCounts(EMPTY_WEBMAIL_UNREAD_COUNTS);
      return;
    }

    void fetchCounts();

    const timer = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        return;
      }
      void fetchCounts();
    }, 15000);

    const handleFocus = () => {
      void fetchCounts();
    };

    const handleVisibilityChange = () => {
      if (typeof document !== "undefined" && document.visibilityState === "visible") {
        void fetchCounts();
      }
    };

    window.addEventListener("focus", handleFocus);
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", handleVisibilityChange);
    }

    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", handleFocus);
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", handleVisibilityChange);
      }
    };
  }, [workspaceId, hasEmailTab, hasWebmailFeature, fetchCounts]);

  useEffect(() => {
    if (!workspaceId || !hasEmailTab || !hasWebmailFeature) {
      return;
    }

    const handleUnreadUpdate = (event: Event) => {
      const detail = (event as CustomEvent<WebmailUnreadChangedDetail>).detail;
      if (!detail || detail.workspaceId !== workspaceId) return;

      const hasNumeric =
        typeof detail.personalUnread === "number" ||
        typeof detail.sharedUnread === "number" ||
        typeof detail.totalUnread === "number";

      if (!hasNumeric) {
        void fetchCounts();
        return;
      }

      setCounts((prev) => {
        const nextPersonal =
          typeof detail.personalUnread === "number"
            ? toNonNegativeInt(detail.personalUnread)
            : prev.personal;
        const nextShared =
          typeof detail.sharedUnread === "number"
            ? toNonNegativeInt(detail.sharedUnread)
            : prev.shared;
        const nextTotal =
          typeof detail.totalUnread === "number"
            ? toNonNegativeInt(detail.totalUnread)
            : nextPersonal + nextShared;
        if (
          prev.personal === nextPersonal &&
          prev.shared === nextShared &&
          prev.total === nextTotal
        ) {
          return prev;
        }
        return { personal: nextPersonal, shared: nextShared, total: nextTotal };
      });
    };

    window.addEventListener(WEBMAIL_UNREAD_CHANGED_EVENT, handleUnreadUpdate);
    return () => {
      window.removeEventListener(WEBMAIL_UNREAD_CHANGED_EVENT, handleUnreadUpdate);
    };
  }, [workspaceId, hasEmailTab, hasWebmailFeature, fetchCounts]);

  return counts;
}

export interface SessionAppTabBarProps {
  sessionTabs: SessionAppTab[];
  activeAppId: string;
  workspaceId?: string;
  hasConversaInboxFeature?: boolean;
  hasConversaGroupsFeature?: boolean;
  hasDevTasksFeature?: boolean;
  hasWebmailFeature?: boolean;
  devTasksCounts?: DevTasksStageCounts;
  onNavigate: (path: string) => void;
  onCloseTab: (appId: string, e?: React.MouseEvent) => void;
  showDrawerButton?: boolean;
  isDrawerOpen?: boolean;
  drawerTitle?: string;
  drawerAriaLabel?: string;
  onToggleDrawer?: () => void;
}

/**
 * ZONA 2.2 — Barra horizontal de abas da sessão estilo menu dinâmico compacto (altura total 38px):
 * - Respiro inicial enxuto (px-2), texto/elementos alinhados à esquerda (justify-start text-left)
 * - Divisores verticais sutis entre as abas (border-r border-border/50) para leitura contínua e harmônica
 * - Aba inativa limpa (fundo transparente, ícone e texto suaves)
 * - Aba ativa em destaque (fundo bg-card, ícone text-primary, texto escuro em negrito e linha inferior 2px bg-primary)
 * - Botão X micro (h-4 w-4) em posição fixa discreta exibido apenas no hover/foco sem deslocar vizinhas
 * - Contador discreto na aba Conversa para conversas 1:1 e grupos monitorados com mensagens não lidas
 * - Contador discreto na aba Agêntico para tarefas-raiz em atenção (Plano + Execução + Homologação)
 * - Contador discreto na aba E-mail para mensagens não lidas em Entrada Pessoal + Compartilhada
 */
export const SessionAppTabBar: React.FC<SessionAppTabBarProps> = ({
  sessionTabs,
  activeAppId,
  workspaceId,
  hasConversaInboxFeature = false,
  hasConversaGroupsFeature = false,
  hasDevTasksFeature = false,
  hasWebmailFeature = false,
  devTasksCounts,
  onNavigate,
  onCloseTab,
  showDrawerButton,
  isDrawerOpen,
  drawerTitle,
  drawerAriaLabel,
  onToggleDrawer,
}) => {
  const shellDrawer = useOptionalShellDrawerTrigger();
  const resolvedShowDrawer = showDrawerButton ?? shellDrawer?.showDrawerButton ?? false;
  const resolvedIsDrawerOpen = isDrawerOpen ?? shellDrawer?.isDrawerOpen ?? false;
  const resolvedDrawerTitle = drawerTitle ?? shellDrawer?.title ?? "Abrir painel de configurações";
  const resolvedDrawerAriaLabel =
    drawerAriaLabel ?? shellDrawer?.ariaLabel ?? "Abrir painel de configurações";
  const resolvedOnToggleDrawer = onToggleDrawer ?? shellDrawer?.onToggleDrawer;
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

  const hasEmailTab = sessionTabs.some((t) => t.app_id === "email");
  const webmailUnreadCounts = useWebmailUnreadTabCount({
    workspaceId,
    hasEmailTab,
    hasWebmailFeature,
  });
  const webmailUnreadTooltip = formatWebmailUnreadTooltip(webmailUnreadCounts);

  return (
    <div
      data-testid="session-app-tab-bar"
      className="h-[38px] sticky top-12 z-20 border-b border-border bg-background flex items-stretch shrink-0"
    >
      <div
        role="tablist"
        aria-label="Aplicativos abertos na sessão"
        className="h-[38px] flex-1 min-w-0 px-2 flex items-stretch overflow-x-auto [scrollbar-width:none] [-ms-overflow-style:none] [&::-webkit-scrollbar]:hidden"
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
        className={`group relative inline-flex h-full items-center justify-start gap-1.5 px-2.5 text-left text-[13px] border-r border-border/50 transition-colors cursor-pointer select-none shrink-0 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-ring ${
          activeAppId === "home"
            ? "bg-card text-foreground font-semibold after:pointer-events-none after:absolute after:inset-x-0 after:bottom-0 after:h-[2px] after:bg-primary"
            : "bg-transparent text-muted-foreground hover:bg-muted/40 hover:text-foreground font-normal"
        }`}
      >
        <IconHome
          size={15}
          stroke={activeAppId === "home" ? 2 : 1.75}
          className={
            activeAppId === "home"
              ? "text-primary shrink-0"
              : "text-muted-foreground group-hover:text-foreground shrink-0"
          }
        />
        <span className="text-left">Home</span>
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
            className={`group relative inline-flex h-full items-center justify-start gap-1.5 pl-2.5 pr-1.5 text-left text-[13px] border-r border-border/50 transition-colors cursor-pointer select-none shrink-0 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-ring ${
              isTabActive
                ? "bg-card text-foreground font-semibold after:pointer-events-none after:absolute after:inset-x-0 after:bottom-0 after:h-[2px] after:bg-primary"
                : "bg-transparent text-muted-foreground hover:bg-muted/40 hover:text-foreground font-normal"
            }`}
          >
            <TabIcon
              size={15}
              stroke={isTabActive ? 2 : 1.75}
              className={
                isTabActive
                  ? "text-primary shrink-0"
                  : "text-muted-foreground group-hover:text-foreground shrink-0"
              }
            />
            <span className="truncate max-w-[140px] text-left">{appMeta.label}</span>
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
            {tab.app_id === "email" && webmailUnreadCounts.total > 0 && (
              <span
                data-testid="session-tab-email-unread"
                title={
                  webmailUnreadTooltip ||
                  `${webmailUnreadCounts.total} e-mail(s) não lido(s)`
                }
                className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded bg-muted px-1.5 text-[11px] font-medium leading-none text-muted-foreground tabular-nums"
              >
                {webmailUnreadCounts.total}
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
              className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded opacity-0 group-hover:opacity-100 focus-visible:opacity-100 transition-opacity text-muted-foreground/80 hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            >
              <IconX size={12} stroke={2} />
            </button>
          </div>
        );
      })}
      </div>

      {resolvedShowDrawer && resolvedOnToggleDrawer && (
        <button
          type="button"
          data-testid="tabbar-drawer-trigger"
          onClick={resolvedOnToggleDrawer}
          aria-expanded={resolvedIsDrawerOpen}
          aria-label={resolvedDrawerAriaLabel}
          title={resolvedDrawerTitle}
          className={`inline-flex h-full w-10 shrink-0 items-center justify-center border-l border-border/50 transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-ring ${
            resolvedIsDrawerOpen
              ? "bg-card text-primary"
              : "bg-transparent text-muted-foreground hover:bg-muted/40 hover:text-foreground"
          }`}
        >
          <IconMenu2 size={16} stroke={1.8} />
        </button>
      )}
    </div>
  );
};
