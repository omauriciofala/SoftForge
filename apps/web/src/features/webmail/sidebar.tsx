import { useEffect, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { IconEdit, IconFolder, IconPlus, IconTrash } from "@tabler/icons-react";
import type {
  AppSidebarHook,
  DynamicAppSidebarContribution,
  DynamicSidebarExtraItem,
  RegisteredAppSidebarPlugin,
} from "@/features/sidebar-registry";
import {
  getAccountRouteRef,
  getMailboxRouteRef,
  matchesWebmailAccountRef,
  matchesWebmailMailboxRef,
  safeDecodeUriSegment,
  webmailApi,
  webmailKeys,
} from "./webmailApi";

const CONFIG_TAB_LABELS: Record<string, string> = {
  smtp: "Saída (SMTP)",
  contas: "Contas & Equipe",
  dominios: "Domínios & DKIM",
  assinaturas: "Assinaturas",
  ferias: "Férias",
};

export const useWebmailSidebarContribution: AppSidebarHook = ({
  workspaceId,
  pathname,
  navigate,
}) => {
  const segments = useMemo(
    () =>
      pathname
        .split("/")
        .map((s) => s.trim())
        .filter(Boolean),
    [pathname]
  );
  const mailIdx = segments[0]?.toLowerCase() === "mail" ? 0 : -1;
  const sliceSeg = mailIdx >= 0 ? segments[mailIdx + 1]?.toLowerCase() : "";
  const arg1 = mailIdx >= 0 ? segments[mailIdx + 2] : undefined;
  const arg2 = mailIdx >= 0 ? segments[mailIdx + 3] : undefined;
  const decodedContactRef =
    sliceSeg === "contatos" && arg1 ? safeDecodeUriSegment(arg1) : "";

  const stateQuery = useQuery({
    queryKey: webmailKeys.state(workspaceId || ""),
    queryFn: () => webmailApi.getState(workspaceId!),
    enabled: Boolean(workspaceId),
    refetchInterval: 12000,
    staleTime: 5000,
  });

  const contactQuery = useQuery({
    queryKey: webmailKeys.contact(workspaceId || "", decodedContactRef),
    queryFn: () => webmailApi.getContact(workspaceId!, decodedContactRef),
    enabled: Boolean(workspaceId && decodedContactRef),
    staleTime: 30000,
  });

  useEffect(() => {
    const state = stateQuery.data;
    if (!workspaceId || !state || typeof window === "undefined") {
      return;
    }
    const allAccounts = state.accounts || [];
    const personalAccounts =
      state.personal_accounts ?? allAccounts.filter((a) => a.account_type === "personal");
    const sharedAccounts =
      state.shared_accounts ?? allAccounts.filter((a) => a.account_type === "shared");
    const personalUnread =
      state.personal_unread ??
      personalAccounts.reduce((acc, item) => acc + (item.unread_count || 0), 0);
    const sharedUnread =
      state.shared_unread ??
      sharedAccounts.reduce((acc, item) => acc + (item.unread_count || 0), 0);
    const totalUnread =
      typeof state.total_unread === "number" ? state.total_unread : personalUnread + sharedUnread;

    window.dispatchEvent(
      new CustomEvent("softforge:webmail-unread-changed", {
        detail: {
          workspaceId,
          personalUnread,
          sharedUnread,
          totalUnread,
        },
      })
    );
  }, [workspaceId, stateQuery.data]);

  return useMemo<DynamicAppSidebarContribution>(() => {
    const state = stateQuery.data;
    const allAccounts = state?.accounts || [];
    const personalAccounts =
      state?.personal_accounts ?? allAccounts.filter((a) => a.account_type === "personal");
    const sharedAccounts =
      state?.shared_accounts ?? allAccounts.filter((a) => a.account_type === "shared");

    const personalUnread =
      state?.personal_unread ?? personalAccounts.reduce((acc, item) => acc + (item.unread_count || 0), 0);
    const sharedUnread =
      state?.shared_unread ?? sharedAccounts.reduce((acc, item) => acc + (item.unread_count || 0), 0);

    const folderUnreads = state?.folder_unreads || {};
    const customMailboxes = state?.custom_mailboxes || [];

    const extraItems: DynamicSidebarExtraItem[] = customMailboxes.map((mb) => {
      const matchedAcc =
        allAccounts.find((a) => a.id === mb.account_id) || personalAccounts[0];
      const accountId = mb.account_id || matchedAcc?.id || "";
      const accountRef =
        (mb.account_slug || "").trim() ||
        (matchedAcc ? getAccountRouteRef(matchedAcc) : accountId);
      const folderRef = getMailboxRouteRef(mb);
      const href = `/mail/pasta/${encodeURIComponent(accountRef)}/${encodeURIComponent(folderRef)}`;
      return {
        id: `folder-${accountId}-${mb.id}`,
        label: mb.name,
        href,
        icon: IconFolder,
        count: mb.unread_emails > 0 ? mb.unread_emails : undefined,
        title: mb.account_email ? `${mb.name} (${mb.account_email})` : mb.name,
        actions: [
          {
            id: `rename-${mb.id}`,
            title: "Renomear pasta",
            ariaLabel: `Renomear ${mb.name}`,
            icon: IconEdit,
            onClick: () => {
              window.dispatchEvent(
                new CustomEvent("softforge:webmail-rename-folder", { detail: mb })
              );
            },
          },
          {
            id: `delete-${mb.id}`,
            title: "Excluir pasta",
            ariaLabel: `Excluir ${mb.name}`,
            icon: IconTrash,
            onClick: () => {
              window.dispatchEvent(
                new CustomEvent("softforge:webmail-delete-folder", { detail: mb })
              );
            },
          },
        ],
      };
    });

    let breadcrumbSuffix: string | null = null;
    if (sliceSeg === "inbox" && arg1) {
      const acc =
        personalAccounts.find((a) => matchesWebmailAccountRef(a, arg1)) ||
        allAccounts.find((a) => matchesWebmailAccountRef(a, arg1));
      if (acc) breadcrumbSuffix = acc.display_name || acc.email_address;
    } else if (sliceSeg === "compartilhado" && arg1) {
      const acc =
        sharedAccounts.find((a) => matchesWebmailAccountRef(a, arg1)) ||
        allAccounts.find((a) => matchesWebmailAccountRef(a, arg1));
      if (acc) breadcrumbSuffix = acc.display_name || acc.email_address;
    } else if (sliceSeg === "pasta" && arg2) {
      const decodedAccArg = safeDecodeUriSegment(arg1).toLowerCase();
      const matchedAcc = arg1
        ? allAccounts.find((a) => matchesWebmailAccountRef(a, arg1))
        : undefined;
      const mb = customMailboxes.find(
        (m) =>
          matchesWebmailMailboxRef(m, arg2) &&
          (!arg1 ||
            (matchedAcc ? m.account_id === matchedAcc.id : false) ||
            (m.account_id || "").toLowerCase() === decodedAccArg ||
            (m.account_slug || "").toLowerCase() === decodedAccArg)
      );
      if (mb) breadcrumbSuffix = mb.name;
    } else if (sliceSeg === "contatos" && arg1) {
      breadcrumbSuffix = contactQuery.data?.name || decodedContactRef;
    } else if (sliceSeg === "config" && arg1) {
      breadcrumbSuffix = CONFIG_TAB_LABELS[arg1.toLowerCase()] || arg1;
    }

    return {
      itemsByFeatureId: {
        webmail: {
          count: personalUnread > 0 ? personalUnread : undefined,
          defaultExpanded: true,
          subItems: personalAccounts.map((acc) => ({
            id: acc.id,
            label: acc.display_name || acc.email_address,
            href: `/mail/inbox/${encodeURIComponent(getAccountRouteRef(acc))}`,
            count: acc.unread_count > 0 ? acc.unread_count : undefined,
            title: acc.email_address,
          })),
        },
        webmail_shared: {
          count: sharedUnread > 0 ? sharedUnread : undefined,
          defaultExpanded: true,
          subItems: sharedAccounts.map((acc) => ({
            id: acc.id,
            label: acc.display_name || acc.email_address,
            href: `/mail/compartilhado/${encodeURIComponent(getAccountRouteRef(acc))}`,
            count: acc.unread_count > 0 ? acc.unread_count : undefined,
            title: acc.email_address,
          })),
        },
        webmail_drafts: {
          count: (folderUnreads.drafts || 0) > 0 ? folderUnreads.drafts : undefined,
        },
        webmail_spam: {
          count: (folderUnreads.spam || 0) > 0 ? folderUnreads.spam : undefined,
        },
      },
      extraSections: [
        {
          id: "webmail-custom-folders",
          label: "Pastas",
          headerAction: {
            id: "create-folder",
            title: "Criar Pasta",
            ariaLabel: "Criar Pasta",
            icon: IconPlus,
            onClick: () => {
              if (sliceSeg === "config") {
                navigate("/mail/inbox");
              }
              window.dispatchEvent(new CustomEvent("softforge:webmail-create-folder"));
            },
          },
          items: extraItems,
          emptyMessage: "Sem pastas personalizadas",
        },
      ],
      breadcrumbSuffix,
    };
  }, [
    arg1,
    arg2,
    contactQuery.data?.name,
    decodedContactRef,
    navigate,
    sliceSeg,
    stateQuery.data,
  ]);
};

export const APP_SIDEBAR_PLUGIN: RegisteredAppSidebarPlugin = {
  appId: "email",
  useAppSidebarContribution: useWebmailSidebarContribution,
};

export default APP_SIDEBAR_PLUGIN;
