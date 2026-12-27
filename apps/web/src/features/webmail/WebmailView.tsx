import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconArrowLeft,
  IconMail,
  IconMailPlus,
  IconPaperclip,
  IconRefresh,
  IconStarFilled,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import {
  useOptionalShellDrawerTrigger,
  useRegisterShellDrawer,
} from "@/components/ui/shell-drawer-context";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import { useRouter } from "@/core/router";
import { useAuth } from "@/features/auth/AuthContext";
import { useMobileViewport } from "@/features/dashboard/MobileShell";
import { PersonFormModal } from "@/features/pessoas_todas/components/PersonFormModal";
import { parseAppRouteSegments } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { cn } from "@/lib/utils";
import {
  type ComposerDraftState,
  WebmailComposerDock,
} from "./components/WebmailComposerDock";
import {
  WebmailConfigSection,
  type WebmailConfigTab,
} from "./components/WebmailConfigSection";
import { WebmailContactHistorySection } from "./components/WebmailContactHistorySection";
import { WebmailContactsSection } from "./components/WebmailContactsSection";
import {
  type ComposeIntentMode,
  WebmailReadingPane,
} from "./components/WebmailReadingPane";
import { useWebmailThreadNavigation } from "./hooks/useWebmailThreadNavigation";
import { FEATURE_META } from "./meta";
import {
  getAccountRouteRef,
  getMailboxRouteRef,
  matchesWebmailAccountRef,
  matchesWebmailMailboxRef,
  safeDecodeUriSegment,
  type WebmailActionType,
  type WebmailAttachmentItem,
  type WebmailMailboxItem,
  type WebmailMessageDetail,
  type WebmailThreadScope,
  type WebmailThreadSummary,
  webmailApi,
  webmailKeys,
} from "./webmailApi";

export { FEATURE_META };

const SLUG_TO_FOLDER_KEY: Record<string, string> = {
  inbox: "inbox",
  favoritos: "starred",
  enviados: "sent",
  rascunhos: "drafts",
  arquivo: "archive",
  spam: "spam",
  lixeira: "trash",
};

const SLUG_TO_TITLE: Record<string, string> = {
  inbox: "Entrada",
  compartilhado: "Compartilhado",
  favoritos: "Favoritos",
  enviados: "Enviados",
  rascunhos: "Rascunhos",
  arquivo: "Arquivo",
  spam: "Spam",
  lixeira: "Lixeira",
  pasta: "Pasta",
};

const SHARED_QUICK_FOLDERS = [
  { key: "inbox", label: "Entrada" },
  { key: "sent", label: "Enviados" },
  { key: "drafts", label: "Rascunhos" },
  { key: "archive", label: "Arquivo" },
  { key: "trash", label: "Lixeira" },
] as const;

const STORAGE_WEBMAIL_LIST_COLLAPSED_KEY = "softforge_webmail_list_collapsed";
const WEBMAIL_UNREAD_CHANGED_EVENT = "softforge:webmail-unread-changed";

function formatShortTime(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const now = new Date();
  if (d.toDateString() === now.toDateString()) {
    return d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  }
  return d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
}

export const WebmailView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { user } = useAuth();
  const { segments, navigate } = useRouter();
  const queryClient = useQueryClient();
  const isMobile = useIsMobile();
  const { setMobileFullscreen } = useMobileViewport();

  const workspaceId = activeWorkspace?.id || "";
  const isWorkspaceAdmin =
    activeWorkspace?.role === "owner" || activeWorkspace?.role === "admin";

  const parsedRoute = useMemo(() => parseAppRouteSegments(segments), [segments]);
  const currentSlug = (parsedRoute.sliceSegment || "inbox").toLowerCase();
  const restSegs = parsedRoute.restSegments || [];

  const isConfigRoute = currentSlug === "config";
  const isContactsRoute = currentSlug === "contatos";
  const isSharedRoute = currentSlug === "compartilhado";
  const isFolderRoute = currentSlug === "pasta";
  const contactSlugRef = useMemo(() => {
    if (isContactsRoute && restSegs[0]) {
      return safeDecodeUriSegment(restSegs[0]) || null;
    }
    return null;
  }, [isContactsRoute, restSegs]);

  const configSubSlug = (parsedRoute.subSegment || "").toLowerCase();
  const activeConfigTab: WebmailConfigTab =
    configSubSlug === "smtp" ||
    configSubSlug === "dominios" ||
    configSubSlug === "assinaturas" ||
    configSubSlug === "ferias" ||
    (configSubSlug === "contas" && isWorkspaceAdmin)
      ? (configSubSlug as WebmailConfigTab)
      : isWorkspaceAdmin
        ? "contas"
        : "smtp";

  const routeAccountRef = useMemo(() => {
    if ((currentSlug === "inbox" || isSharedRoute || isFolderRoute) && restSegs[0]) {
      return safeDecodeUriSegment(restSegs[0]) || "all";
    }
    return "all";
  }, [currentSlug, isFolderRoute, isSharedRoute, restSegs]);

  const routeCustomFolderRef = useMemo(() => {
    if (isFolderRoute && restSegs[1]) {
      return safeDecodeUriSegment(restSegs[1]) || null;
    }
    return null;
  }, [isFolderRoute, restSegs]);

  const [sharedFolderTab, setSharedFolderTab] = useState<string>("inbox");
  const [searchQuery, setSearchQuery] = useState("");
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [hasAttachment, setHasAttachment] = useState(false);
  const [threadLimit, setThreadLimit] = useState(35);

  const [selectedThreadRef, setSelectedThreadRef] = useState<{
    accountId: string;
    threadId: string;
  } | null>(null);
  const [checkedEmails, setCheckedEmails] = useState<Record<string, WebmailThreadSummary>>(
    {}
  );
  const [isListCollapsed, setIsListCollapsed] = useState<boolean>(() => {
    if (typeof window !== "undefined") {
      try {
        return window.localStorage.getItem(STORAGE_WEBMAIL_LIST_COLLAPSED_KEY) === "1";
      } catch {
        return false;
      }
    }
    return false;
  });

  const toggleListCollapsed = useCallback(() => {
    setIsListCollapsed((prev) => {
      const next = !prev;
      if (typeof window !== "undefined") {
        try {
          window.localStorage.setItem(STORAGE_WEBMAIL_LIST_COLLAPSED_KEY, next ? "1" : "0");
        } catch {
          // Fallback silencioso caso localStorage esteja bloqueado
        }
      }
      return next;
    });
  }, []);

  // Composer dock persistente
  const [composerOpen, setComposerOpen] = useState(false);
  const [composerDraft, setComposerDraft] = useState<ComposerDraftState | null>(null);
  const shellDrawer = useOptionalShellDrawerTrigger();

  useRegisterShellDrawer(
    isConfigRoute || isContactsRoute
      ? null
      : {
          sliceId: "webmail",
          sliceLabel: "E-mail Corporativo",
          sliceSlug: "inbox",
          allowedRoles: ["owner", "admin"],
          title: "Configurações de E-mail",
          ariaLabel: "Configurações de E-mail",
        }
  );

  // Modal Criar/Renomear Pasta
  const [folderModalOpen, setFolderModalOpen] = useState(false);
  const [editingFolder, setEditingFolder] = useState<WebmailMailboxItem | null>(null);
  const [folderNameInput, setFolderNameInput] = useState("");

  // Modal Pessoa vinculado ao remetente
  const [personModalState, setPersonModalState] = useState<{
    open: boolean;
    personId?: string | null;
    email: string;
    name: string;
  }>({ open: false, email: "", name: "" });

  const [toast, setToast] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  const notify = useCallback((feedback: { type: "success" | "error"; text: string }) => {
    setToast(feedback);
    window.setTimeout(() => {
      setToast((curr) => (curr?.text === feedback.text ? null : curr));
    }, 4500);
  }, []);

  const stateQuery = useQuery({
    queryKey: webmailKeys.state(workspaceId),
    queryFn: () => webmailApi.getState(workspaceId),
    enabled: Boolean(workspaceId),
    refetchInterval: 12000,
  });

  const accounts = useMemo(() => stateQuery.data?.accounts || [], [stateQuery.data?.accounts]);
  const personalAccounts = useMemo(
    () =>
      stateQuery.data?.personal_accounts ??
      accounts.filter((a) => a.account_type === "personal"),
    [accounts, stateQuery.data?.personal_accounts]
  );
  const sharedAccounts = useMemo(
    () =>
      stateQuery.data?.shared_accounts ??
      accounts.filter((a) => a.account_type === "shared"),
    [accounts, stateQuery.data?.shared_accounts]
  );
  const customMailboxes = useMemo(
    () => stateQuery.data?.custom_mailboxes || [],
    [stateQuery.data?.custom_mailboxes]
  );

  const scopedAccounts = isSharedRoute ? sharedAccounts : personalAccounts;
  const resolvedRouteAccount = useMemo(() => {
    if (routeAccountRef === "all") return null;
    return (
      scopedAccounts.find((a) => matchesWebmailAccountRef(a, routeAccountRef)) ||
      accounts.find((a) => matchesWebmailAccountRef(a, routeAccountRef)) ||
      null
    );
  }, [accounts, routeAccountRef, scopedAccounts]);

  const resolvedCustomMailbox = useMemo(() => {
    if (!isFolderRoute || !routeCustomFolderRef) return null;
    return (
      customMailboxes.find(
        (m) =>
          matchesWebmailMailboxRef(m, routeCustomFolderRef) &&
          (routeAccountRef === "all" ||
            (resolvedRouteAccount ? m.account_id === resolvedRouteAccount.id : false) ||
            (m.account_id || "").toLowerCase() === routeAccountRef.toLowerCase() ||
            (m.account_slug || "").toLowerCase() === routeAccountRef.toLowerCase())
      ) || null
    );
  }, [customMailboxes, isFolderRoute, resolvedRouteAccount, routeAccountRef, routeCustomFolderRef]);

  const effectiveAccountId =
    routeAccountRef === "all" ? "all" : resolvedRouteAccount?.id || routeAccountRef;
  const effectiveCustomFolderId =
    isFolderRoute && routeCustomFolderRef
      ? resolvedCustomMailbox?.id || routeCustomFolderRef
      : null;

  const activeScope: WebmailThreadScope = isSharedRoute ? "shared" : "personal";
  const effectiveFolder = useMemo(() => {
    if (isSharedRoute) return sharedFolderTab;
    if (effectiveCustomFolderId) return `custom:${effectiveCustomFolderId}`;
    return SLUG_TO_FOLDER_KEY[currentSlug] || "inbox";
  }, [currentSlug, effectiveCustomFolderId, isSharedRoute, sharedFolderTab]);

  useEffect(() => {
    setSelectedThreadRef(null);
    setCheckedEmails({});
  }, [currentSlug, effectiveAccountId, effectiveCustomFolderId, workspaceId]);

  useEffect(() => {
    setThreadLimit(35);
  }, [
    currentSlug,
    effectiveAccountId,
    effectiveCustomFolderId,
    workspaceId,
    sharedFolderTab,
    searchQuery,
    unreadOnly,
    hasAttachment,
  ]);

  useEffect(() => {
    if (isSharedRoute) {
      setSharedFolderTab("inbox");
    }
  }, [isSharedRoute, effectiveAccountId]);

  useEffect(() => {
    if (isConfigRoute || !stateQuery.data) return;
    if (currentSlug === "inbox" || isSharedRoute) {
      if (routeAccountRef === "all" || !resolvedRouteAccount?.slug) return;
      const canonicalAccSlug = resolvedRouteAccount.slug.trim();
      if (!canonicalAccSlug) return;
      if (routeAccountRef.toLowerCase() !== canonicalAccSlug.toLowerCase()) {
        const baseSeg = isSharedRoute ? "compartilhado" : "inbox";
        navigate(`/mail/${baseSeg}/${encodeURIComponent(canonicalAccSlug)}`, {
          replace: true,
        });
      }
      return;
    }
    if (isFolderRoute && routeAccountRef !== "all" && routeCustomFolderRef) {
      if (!resolvedCustomMailbox) return;
      const canonicalAccSlug = (
        resolvedCustomMailbox.account_slug ||
        resolvedRouteAccount?.slug ||
        ""
      ).trim();
      const canonicalFolderSlug = (resolvedCustomMailbox.slug || "").trim();
      if (!canonicalAccSlug || !canonicalFolderSlug) return;
      if (
        routeAccountRef.toLowerCase() !== canonicalAccSlug.toLowerCase() ||
        routeCustomFolderRef.toLowerCase() !== canonicalFolderSlug.toLowerCase()
      ) {
        navigate(
          `/mail/pasta/${encodeURIComponent(canonicalAccSlug)}/${encodeURIComponent(canonicalFolderSlug)}`,
          { replace: true }
        );
      }
    }
  }, [
    currentSlug,
    isConfigRoute,
    isFolderRoute,
    isSharedRoute,
    navigate,
    resolvedCustomMailbox,
    resolvedRouteAccount,
    routeAccountRef,
    routeCustomFolderRef,
    stateQuery.data,
  ]);

  const shouldFetchThreads =
    Boolean(workspaceId) &&
    !isConfigRoute &&
    !isContactsRoute &&
    (routeAccountRef === "all"
      ? scopedAccounts.length > 0
      : Boolean(stateQuery.data) || !stateQuery.isLoading);

  const threadsQuery = useQuery({
    queryKey: webmailKeys.threads(workspaceId, {
      accountId: effectiveAccountId,
      scope: activeScope,
      folder: effectiveFolder,
      q: searchQuery.trim(),
      unreadOnly,
      hasAttachment,
      limit: threadLimit,
    }),
    queryFn: () =>
      webmailApi.listThreads(workspaceId, {
        accountId: effectiveAccountId,
        scope: activeScope,
        folder: effectiveFolder,
        q: searchQuery.trim() || undefined,
        unreadOnly,
        hasAttachment,
        limit: threadLimit,
      }),
    enabled: shouldFetchThreads,
    placeholderData: keepPreviousData,
  });

  const threadDetailQuery = useQuery({
    queryKey: webmailKeys.thread(
      workspaceId,
      selectedThreadRef?.accountId || "",
      selectedThreadRef?.threadId || ""
    ),
    queryFn: () =>
      webmailApi.getThread(
        workspaceId,
        selectedThreadRef!.accountId,
        selectedThreadRef!.threadId
      ),
    enabled:
      Boolean(workspaceId) &&
      !isConfigRoute &&
      !isContactsRoute &&
      Boolean(selectedThreadRef?.accountId && selectedThreadRef?.threadId),
  });

  const threads = useMemo(() => threadsQuery.data?.items || [], [threadsQuery.data?.items]);

  const invalidateAllWebmail = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: webmailKeys.all(workspaceId) });
    if (workspaceId && typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent(WEBMAIL_UNREAD_CHANGED_EVENT, {
          detail: { workspaceId },
        })
      );
    }
  }, [queryClient, workspaceId]);

  const handleDeleteFolderRef = useRef<(mb: WebmailMailboxItem) => Promise<void>>(async () => {});
  const handleDeleteFolder = useCallback(
    async (mb: WebmailMailboxItem) => {
      if (!mb.account_id) return;
      try {
        await webmailApi.deleteMailbox(workspaceId, mb.account_id, mb.id);
        if (
          isFolderRoute &&
          (resolvedCustomMailbox?.id === mb.id ||
            matchesWebmailMailboxRef(mb, routeCustomFolderRef))
        ) {
          navigate("/mail/inbox");
        }
        invalidateAllWebmail();
        notify({ type: "success", text: `Pasta "${mb.name}" removida.` });
      } catch {
        notify({ type: "error", text: "Não foi possível excluir a pasta." });
      }
    },
    [
      invalidateAllWebmail,
      isFolderRoute,
      navigate,
      notify,
      resolvedCustomMailbox?.id,
      routeCustomFolderRef,
      workspaceId,
    ]
  );
  handleDeleteFolderRef.current = handleDeleteFolder;

  useEffect(() => {
    const onCreate = () => {
      setEditingFolder(null);
      setFolderNameInput("");
      setFolderModalOpen(true);
    };
    const onRename = (e: Event) => {
      const mb = (e as CustomEvent<WebmailMailboxItem>).detail;
      if (!mb) return;
      setEditingFolder(mb);
      setFolderNameInput(mb.name);
      setFolderModalOpen(true);
    };
    const onDelete = (e: Event) => {
      const mb = (e as CustomEvent<WebmailMailboxItem>).detail;
      if (!mb) return;
      void handleDeleteFolderRef.current(mb);
    };
    window.addEventListener("softforge:webmail-create-folder", onCreate);
    window.addEventListener("softforge:webmail-rename-folder", onRename);
    window.addEventListener("softforge:webmail-delete-folder", onDelete);
    return () => {
      window.removeEventListener("softforge:webmail-create-folder", onCreate);
      window.removeEventListener("softforge:webmail-rename-folder", onRename);
      window.removeEventListener("softforge:webmail-delete-folder", onDelete);
    };
  }, []);

  const headerTitle = useMemo(() => {
    if (isFolderRoute && (resolvedCustomMailbox || effectiveCustomFolderId)) {
      const matched =
        resolvedCustomMailbox ||
        customMailboxes.find(
          (m) =>
            m.id === effectiveCustomFolderId ||
            matchesWebmailMailboxRef(m, routeCustomFolderRef)
        );
      if (matched) return matched.name;
    }
    if (routeAccountRef !== "all") {
      const acc =
        resolvedRouteAccount ||
        accounts.find((a) => matchesWebmailAccountRef(a, routeAccountRef));
      if (acc) return acc.display_name || acc.email_address;
    }
    return SLUG_TO_TITLE[currentSlug] || "Entrada";
  }, [
    accounts,
    currentSlug,
    customMailboxes,
    effectiveCustomFolderId,
    isFolderRoute,
    resolvedCustomMailbox,
    resolvedRouteAccount,
    routeAccountRef,
    routeCustomFolderRef,
  ]);

  const openBlankComposer = () => {
    const pool = isSharedRoute ? sharedAccounts : personalAccounts;
    const defaultAcc =
      pool.find((a) => a.id === effectiveAccountId && a.can_send) ||
      pool.find((a) => a.can_send) ||
      pool[0] ||
      accounts[0];
    setComposerDraft({
      accountId: defaultAcc?.id || "",
      sendMode: isSharedRoute ? "shared_account" : "personal_smtp",
      to: [],
      cc: [],
      bcc: [],
      subject: "",
      htmlBody: "",
      textBody: "",
      inReplyTo: [],
      references: [],
      attachments: [],
    });
    setComposerOpen(true);
  };

  const handleComposeToRecipient = (recipient: {
    name?: string | null;
    email: string;
  }) => {
    const defaultAcc =
      personalAccounts.find((a) => a.can_send) ||
      accounts.find((a) => a.can_send) ||
      accounts[0];
    setComposerDraft({
      accountId: defaultAcc?.id || "",
      sendMode: defaultAcc?.account_type === "shared" ? "shared_account" : "personal_smtp",
      to: [{ name: recipient.name || undefined, email: recipient.email }],
      cc: [],
      bcc: [],
      subject: "",
      htmlBody: "",
      textBody: "",
      inReplyTo: [],
      references: [],
      attachments: [],
    });
    setComposerOpen(true);
  };

  const handleReplyAction = (mode: ComposeIntentMode, msg: WebmailMessageDetail) => {
    const fromFirst = msg.from_addresses[0];
    const cleanReplySubject = msg.subject?.toLowerCase().startsWith("re:")
      ? msg.subject
      : `Re: ${msg.subject || ""}`;
    const cleanFwdSubject = msg.subject?.toLowerCase().startsWith("enc:")
      ? msg.subject
      : `Enc: ${msg.subject || ""}`;

    const quotedHtml = `<br/><br/><blockquote><strong>Em ${
      msg.received_at || msg.sent_at || ""
    }, ${fromFirst?.name || fromFirst?.email || ""} escreveu:</strong><br/>${
      msg.html_body || msg.text_body || ""
    }</blockquote>`;

    const isMsgShared = sharedAccounts.some((a) => a.id === msg.account_id) || isSharedRoute;
    const targetSendMode = isMsgShared ? "shared_account" : "personal_smtp";

    if (mode === "forward") {
      setComposerDraft({
        accountId: msg.account_id,
        sendMode: targetSendMode,
        to: [],
        cc: [],
        bcc: [],
        subject: cleanFwdSubject,
        htmlBody: quotedHtml,
        textBody: msg.text_body || "",
        inReplyTo: [],
        references: [],
        attachments: [],
      });
    } else if (mode === "reply_all") {
      const replyTargets = fromFirst ? [fromFirst] : [];
      const selfAddr = msg.account_email.toLowerCase();
      const extraCc = [...msg.to_addresses, ...msg.cc_addresses].filter(
        (addr) =>
          addr.email.toLowerCase() !== selfAddr &&
          addr.email.toLowerCase() !== (fromFirst?.email || "").toLowerCase()
      );
      setComposerDraft({
        accountId: msg.account_id,
        sendMode: targetSendMode,
        to: replyTargets,
        cc: extraCc,
        bcc: [],
        subject: cleanReplySubject,
        htmlBody: quotedHtml,
        textBody: "",
        inReplyTo: msg.message_id_header || [],
        references: [...(msg.references || []), ...(msg.message_id_header || [])],
        attachments: [],
      });
    } else {
      setComposerDraft({
        accountId: msg.account_id,
        sendMode: targetSendMode,
        to: msg.reply_to_addresses.length > 0 ? msg.reply_to_addresses : fromFirst ? [fromFirst] : [],
        cc: [],
        bcc: [],
        subject: cleanReplySubject,
        htmlBody: quotedHtml,
        textBody: "",
        inReplyTo: msg.message_id_header || [],
        references: [...(msg.references || []), ...(msg.message_id_header || [])],
        attachments: [],
      });
    }
    setComposerOpen(true);
  };

  const handleSelectThread = useCallback(
    (item: WebmailThreadSummary) => {
      setSelectedThreadRef({ accountId: item.account_id, threadId: item.thread_id });
      if (item.is_unread) {
        void webmailApi
          .applyActions(workspaceId, {
            action: "mark_read",
            targets: [{ account_id: item.account_id, email_ids: [item.latest_email_id] }],
          })
          .then(() => invalidateAllWebmail())
          .catch(() => undefined);
      }
    },
    [invalidateAllWebmail, workspaceId]
  );

  const handleLoadMoreThreads = useCallback(() => {
    setThreadLimit((n) => n + 35);
  }, []);

  const handleClearThreadSelection = useCallback(() => {
    setSelectedThreadRef(null);
  }, []);

  const threadNavigation = useWebmailThreadNavigation({
    threads,
    selectedThreadRef,
    hasMore: Boolean(threadsQuery.data?.has_more),
    isLoadingMore: threadsQuery.isFetching,
    onLoadMore: handleLoadMoreThreads,
    onSelectThread: handleSelectThread,
    onClearSelection: handleClearThreadSelection,
  });

  const handleApplyAction = async (
    action: WebmailActionType,
    accountId: string,
    emailIds: string[],
    senderEmails?: string[]
  ) => {
    try {
      await webmailApi.applyActions(workspaceId, {
        action,
        targets: [
          {
            account_id: accountId,
            email_ids: emailIds,
            ...(senderEmails && senderEmails.length
              ? { sender_emails: senderEmails }
              : {}),
          },
        ],
      });
      if (
        action === "archive" ||
        action === "spam" ||
        action === "not_spam" ||
        action === "trash"
      ) {
        if (selectedThreadRef && selectedThreadRef.accountId === accountId) {
          threadNavigation.advanceAfterRemoval(
            selectedThreadRef.accountId,
            selectedThreadRef.threadId
          );
        } else {
          setSelectedThreadRef(null);
        }
      }
      setCheckedEmails({});
      invalidateAllWebmail();
    } catch {
      notify({ type: "error", text: "Não foi possível executar a ação na mensagem." });
    }
  };

  const handleBatchAction = async (action: WebmailActionType) => {
    const items = Object.values(checkedEmails);
    if (items.length === 0) return;
    const grouped: Record<string, string[]> = {};
    for (const item of items) {
      if (!grouped[item.account_id]) grouped[item.account_id] = [];
      grouped[item.account_id].push(item.latest_email_id);
    }
    try {
      await webmailApi.applyActions(workspaceId, {
        action,
        targets: Object.entries(grouped).map(([account_id, email_ids]) => ({
          account_id,
          email_ids,
        })),
      });
      setCheckedEmails({});
      invalidateAllWebmail();
    } catch {
      notify({ type: "error", text: "Falha ao executar ação em lote." });
    }
  };

  const handleDownloadAttachmentForAccount = async (
    accountId: string,
    messageId: string,
    att: WebmailAttachmentItem
  ) => {
    try {
      const blob = await webmailApi.downloadAttachment(
        workspaceId,
        accountId,
        messageId,
        att.blob_id,
        att.name,
        att.content_type
      );
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = att.name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch {
      notify({ type: "error", text: "Erro ao baixar o anexo do Stalwart." });
    }
  };

  const handleDownloadAttachment = async (messageId: string, att: WebmailAttachmentItem) => {
    if (!selectedThreadRef) return;
    await handleDownloadAttachmentForAccount(selectedThreadRef.accountId, messageId, att);
  };

  const handleSaveAttachmentToStorage = async (
    msg: WebmailMessageDetail,
    att: WebmailAttachmentItem
  ) => {
    try {
      const res = await webmailApi.saveAttachmentToStorage(
        workspaceId,
        msg.account_id,
        msg.id,
        att.blob_id,
        {
          name: att.name,
          content_type: att.content_type,
          sender_email: msg.from_addresses[0]?.email,
          subject: msg.subject,
        }
      );
      notify({
        type: "success",
        text: `Anexo guardado no Hub Arquivos (${res.code || res.filename}).`,
      });
      return res;
    } catch {
      notify({ type: "error", text: "Falha ao guardar anexo em Arquivos." });
      return null;
    }
  };

  const handleSaveFolder = async () => {
    if (!folderNameInput.trim()) return;
    const targetAccId =
      effectiveAccountId !== "all"
        ? resolvedRouteAccount?.id || effectiveAccountId
        : personalAccounts[0]?.id || accounts[0]?.id || "";
    if (!targetAccId) {
      notify({
        type: "error",
        text: "Nenhuma conta pessoal vinculada para criar pasta personalizada no Stalwart.",
      });
      return;
    }
    try {
      if (editingFolder) {
        const editAccountId = editingFolder.account_id || targetAccId;
        const wasViewingEditingFolder =
          isFolderRoute &&
          (resolvedCustomMailbox?.id === editingFolder.id ||
            matchesWebmailMailboxRef(editingFolder, routeCustomFolderRef));
        await webmailApi.renameMailbox(
          workspaceId,
          editAccountId,
          editingFolder.id,
          folderNameInput.trim()
        );
        if (wasViewingEditingFolder) {
          const freshState = await webmailApi.getState(workspaceId);
          queryClient.setQueryData(webmailKeys.state(workspaceId), freshState);
          const updatedMb = (freshState.custom_mailboxes || []).find(
            (m) =>
              m.id === editingFolder.id &&
              (!editingFolder.account_id || m.account_id === editingFolder.account_id)
          );
          if (updatedMb) {
            const matchedAcc = (freshState.accounts || []).find(
              (a) => a.id === (updatedMb.account_id || editAccountId)
            );
            const nextAccRef =
              (updatedMb.account_slug || "").trim() ||
              (matchedAcc ? getAccountRouteRef(matchedAcc) : editAccountId);
            const nextFolderRef = getMailboxRouteRef(updatedMb);
            navigate(
              `/mail/pasta/${encodeURIComponent(nextAccRef)}/${encodeURIComponent(nextFolderRef)}`,
              { replace: true }
            );
          }
        }
        notify({ type: "success", text: "Pasta renomeada." });
      } else {
        await webmailApi.createMailbox(workspaceId, {
          account_id: targetAccId,
          name: folderNameInput.trim(),
        });
        notify({ type: "success", text: "Pasta criada no Stalwart." });
      }
      setFolderModalOpen(false);
      setEditingFolder(null);
      setFolderNameInput("");
      invalidateAllWebmail();
    } catch {
      notify({ type: "error", text: "Erro ao atualizar pasta personalizada." });
    }
  };

  const selectedCount = Object.keys(checkedEmails).length;
  const hideListOnDesktop = isListCollapsed && Boolean(selectedThreadRef);
  const keyboardNavigationDisabled =
    composerOpen || Boolean(shellDrawer?.isDrawerOpen) || folderModalOpen || personModalState.open;

  useEffect(() => {
    const active = Boolean(isMobile && (selectedThreadRef || composerOpen || isConfigRoute));
    setMobileFullscreen(active);
    return () => setMobileFullscreen(false);
  }, [isMobile, selectedThreadRef, composerOpen, isConfigRoute, setMobileFullscreen]);

  const mobileFolderSelectValue = useMemo(() => {
    if (isConfigRoute) return "__config__";
    if (isFolderRoute && routeCustomFolderRef) {
      return `folder:${routeAccountRef}:${routeCustomFolderRef}`;
    }
    return currentSlug;
  }, [currentSlug, isConfigRoute, isFolderRoute, routeAccountRef, routeCustomFolderRef]);

  const handleMobileFolderChange = (nextVal: string) => {
    if (nextVal === "__config__") {
      navigate(isWorkspaceAdmin ? "/mail/config/contas" : "/mail/config/smtp");
      return;
    }
    if (nextVal.startsWith("folder:")) {
      const [, accRef, folderRef] = nextVal.split(":");
      if (accRef && folderRef) {
        navigate(`/mail/pasta/${encodeURIComponent(accRef)}/${encodeURIComponent(folderRef)}`);
      }
      return;
    }
    navigate(`/mail/${nextVal}`);
  };

  return (
    <div
      data-testid="webmail-root"
      className="flex flex-col flex-1 w-full min-w-0 h-full min-h-0 bg-background relative"
    >
      {toast && (
        <div
          className={cn(
            "fixed top-12 right-5 z-50 rounded-md border px-3.5 py-2 text-xs font-medium shadow-lg",
            toast.type === "error"
              ? "border-destructive/40 bg-destructive/10 text-destructive bg-card"
              : "border-emerald-500/40 bg-card text-emerald-700"
          )}
        >
          {toast.text}
        </div>
      )}

      {isConfigRoute ? (
        <div className="flex-1 min-h-0 flex flex-col overflow-hidden">
          <div className="md:hidden pt-safe border-b border-border bg-card shrink-0">
            <div className="min-h-14 px-3 flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => navigate("/mail/inbox")}
                className="inline-flex h-10 items-center gap-1.5 rounded-md px-2 text-xs font-semibold text-primary hover:bg-muted"
              >
                <IconArrowLeft size={18} />
                <span>Voltar para Entrada</span>
              </button>
              <span className="text-xs font-semibold text-muted-foreground truncate">
                Configurações
              </span>
            </div>
          </div>
          <WebmailConfigSection
            workspaceId={workspaceId}
            isWorkspaceAdmin={isWorkspaceAdmin}
            activeTab={activeConfigTab}
            accounts={accounts}
            onTabChange={(tab) => navigate(`/mail/config/${tab}`)}
            onBackToInbox={() => navigate("/mail/inbox")}
            onDataChanged={invalidateAllWebmail}
            onNotify={notify}
          />
        </div>
      ) : isContactsRoute ? (
        contactSlugRef ? (
          <WebmailContactHistorySection
            workspaceId={workspaceId}
            contactRef={contactSlugRef}
            accounts={accounts}
            isListCollapsed={isListCollapsed}
            keyboardNavigationDisabled={keyboardNavigationDisabled}
            onToggleListCollapsed={toggleListCollapsed}
            onNavigate={navigate}
            onComposeTo={handleComposeToRecipient}
            onReplyAction={handleReplyAction}
            onMessageAction={(action, accountId, emailIds, senderEmails) =>
              void handleApplyAction(action, accountId, emailIds, senderEmails)
            }
            onDownloadAttachment={(accountId, messageId, att) =>
              void handleDownloadAttachmentForAccount(accountId, messageId, att)
            }
            onSaveAttachmentToStorage={handleSaveAttachmentToStorage}
            onOpenPersonModal={(opts) =>
              setPersonModalState({
                open: true,
                personId: opts.personId,
                email: opts.email,
                name: opts.name,
              })
            }
            onMarkThreadRead={(item) => {
              void webmailApi
                .applyActions(workspaceId, {
                  action: "mark_read",
                  targets: [{ account_id: item.account_id, email_ids: [item.latest_email_id] }],
                })
                .then(() => invalidateAllWebmail())
                .catch(() => undefined);
            }}
          />
        ) : (
          <WebmailContactsSection
            workspaceId={workspaceId}
            onNavigate={navigate}
            onComposeTo={handleComposeToRecipient}
            onOpenPersonModal={(opts) =>
              setPersonModalState({
                open: true,
                personId: opts.personId,
                email: opts.email,
                name: opts.name,
              })
            }
          />
        )
      ) : (
        <div className="flex-1 min-h-0 flex overflow-hidden">
          {/* COLUNA 1 (Split-Pane): Lista de Conversas */}
          <section
            data-testid="webmail-thread-list"
            className={cn(
              "w-full md:w-80 lg:w-[340px] shrink-0 border-r border-border flex flex-col min-h-0 bg-background",
              selectedThreadRef ? (hideListOnDesktop ? "hidden" : "hidden md:flex") : "flex"
            )}
          >
            {/* Cabeçalho da Lista: Título Contextual + Escrever + Sync + Engrenagem */}
            <div className="shrink-0 border-b border-border p-3 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div className="min-w-0 flex items-center gap-2">
                  <h1 className="text-sm font-semibold text-foreground truncate">{headerTitle}</h1>
                </div>

                <div className="flex items-center gap-1.5 shrink-0">
                  <Button
                    size="sm"
                    onClick={openBlankComposer}
                    className="h-8 max-md:h-10 gap-1.5 text-xs font-semibold"
                  >
                    <IconMailPlus size={14} />
                    <span>Escrever</span>
                  </Button>
                  <button
                    type="button"
                    onClick={invalidateAllWebmail}
                    title="Sincronizar caixa agora"
                    aria-label="Sincronizar caixa agora"
                    className="h-8 w-8 max-md:h-10 max-md:w-10 shrink-0 inline-flex items-center justify-center rounded-md border border-border hover:bg-muted text-muted-foreground hover:text-foreground"
                  >
                    <IconRefresh
                      size={14}
                      className={threadsQuery.isFetching ? "animate-spin" : ""}
                    />
                  </button>
                </div>
              </div>

              {/* Barra móvel para pastas extras (Favoritos, Arquivo, Spam, Lixeira, Custom, Config) e troca de conta */}
              <div
                data-testid="webmail-mobile-folders-bar"
                className="flex md:hidden items-center gap-2"
              >
                <select
                  aria-label="Selecionar pasta de e-mail"
                  value={mobileFolderSelectValue}
                  onChange={(e) => handleMobileFolderChange(e.target.value)}
                  className="flex-1 min-w-0 h-10 rounded-lg border border-input bg-background px-2.5 text-sm font-medium text-foreground focus:outline-none focus:border-primary"
                >
                  <option value="inbox">Caixa de Entrada</option>
                  <option value="compartilhado">Compartilhado</option>
                  <option value="enviados">Enviados</option>
                  <option value="rascunhos">Rascunhos</option>
                  <option value="favoritos">Favoritos</option>
                  <option value="arquivo">Arquivo</option>
                  <option value="spam">Spam</option>
                  <option value="lixeira">Lixeira</option>
                  {customMailboxes.map((mb) => {
                    const accRef = mb.account_slug || mb.account_id || "all";
                    const folderRef = getMailboxRouteRef(mb);
                    return (
                      <option key={mb.id} value={`folder:${accRef}:${folderRef}`}>
                        Pasta: {mb.name}
                      </option>
                    );
                  })}
                  <option value="__config__">Configurações</option>
                </select>

                {scopedAccounts.length > 1 && (
                  <select
                    aria-label="Selecionar conta de e-mail"
                    value={routeAccountRef}
                    onChange={(e) => {
                      const nextRef = e.target.value;
                      const base = isSharedRoute ? "compartilhado" : "inbox";
                      navigate(
                        nextRef === "all"
                          ? `/mail/${base}`
                          : `/mail/${base}/${encodeURIComponent(nextRef)}`
                      );
                    }}
                    className="max-w-[44%] h-10 rounded-lg border border-input bg-background px-2 text-xs font-medium text-foreground focus:outline-none focus:border-primary"
                  >
                    <option value="all">Todas as contas</option>
                    {scopedAccounts.map((acc) => {
                      const ref = getAccountRouteRef(acc);
                      return (
                        <option key={acc.id} value={ref}>
                          {acc.display_name || acc.email_address}
                        </option>
                      );
                    })}
                  </select>
                )}
              </div>

              {/* Abas rápidas de pasta exclusivamente em Compartilhado */}
              {isSharedRoute && (
                <div
                  role="tablist"
                  aria-label="Pastas da caixa compartilhada"
                  className="flex flex-wrap items-center gap-1"
                >
                  {SHARED_QUICK_FOLDERS.map((tab) => {
                    const active = sharedFolderTab === tab.key;
                    return (
                      <button
                        key={tab.key}
                        type="button"
                        role="tab"
                        aria-selected={active}
                        onClick={() => {
                          setSharedFolderTab(tab.key);
                          setSelectedThreadRef(null);
                        }}
                        className={cn(
                          "rounded-md px-2 py-1 text-[11px] font-medium transition-colors",
                          active
                            ? "bg-primary/10 text-primary font-semibold"
                            : "text-muted-foreground hover:bg-muted hover:text-foreground"
                        )}
                      >
                        {tab.label}
                      </button>
                    );
                  })}
                </div>
              )}

              <ClearableInput
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                onClear={() => setSearchQuery("")}
                placeholder="Buscar assunto, remetente ou texto..."
                className="h-8 max-md:h-10 text-xs max-md:text-base"
              />

              <div className="flex items-center justify-between gap-2 text-[11px]">
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setUnreadOnly((v) => !v)}
                    className={cn(
                      "rounded px-2 py-0.5 font-medium border transition-colors",
                      unreadOnly
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border text-muted-foreground hover:text-foreground"
                    )}
                  >
                    Não lidos
                  </button>
                  <button
                    type="button"
                    onClick={() => setHasAttachment((v) => !v)}
                    className={cn(
                      "rounded px-2 py-0.5 font-medium border transition-colors",
                      hasAttachment
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border text-muted-foreground hover:text-foreground"
                    )}
                  >
                    Com anexo
                  </button>
                </div>

                {selectedCount > 0 && (
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => void handleBatchAction("archive")}
                      className="rounded border border-border px-1.5 py-0.5 hover:bg-muted"
                      title="Arquivar selecionados"
                    >
                      Arquivar ({selectedCount})
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleBatchAction("trash")}
                      className="rounded border border-destructive/40 px-1.5 py-0.5 text-destructive hover:bg-destructive/10"
                      title="Mover para Lixeira"
                    >
                      Lixeira
                    </button>
                  </div>
                )}
              </div>
            </div>

            {/* Lista de threads */}
            <div className="flex-1 overflow-y-auto divide-y divide-border">
              {threadsQuery.isLoading ? (
                <div className="p-6 text-center text-xs text-muted-foreground">
                  Carregando conversas...
                </div>
              ) : threads.length === 0 ? (
                <div className="p-8 text-center space-y-2.5">
                  <IconMail size={26} className="mx-auto text-muted-foreground" stroke={1.5} />
                  <p className="text-xs font-medium text-foreground">
                    {isSharedRoute && sharedAccounts.length === 0
                      ? "Nenhuma caixa compartilhada disponível"
                      : !isSharedRoute && personalAccounts.length === 0
                        ? "Nenhuma caixa de entrada pessoal vinculada"
                        : "Nenhuma conversa encontrada"}
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    {!isSharedRoute && !stateQuery.data?.personal_smtp?.is_configured
                      ? "Configure seu SMTP Pessoal para enviar e-mails como seu usuário ou peça acesso a uma caixa."
                      : "Ajuste os filtros ou aguarde novas mensagens no Stalwart."}
                  </p>
                  {!stateQuery.data?.personal_smtp?.is_configured && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => navigate("/mail/config/smtp")}
                      className="h-7 text-xs"
                    >
                      Configurar Saída (SMTP)
                    </Button>
                  )}
                </div>
              ) : (
                threads.map((item) => {
                  const key = `${item.account_id}:${item.thread_id}`;
                  const isSelected =
                    selectedThreadRef?.accountId === item.account_id &&
                    selectedThreadRef?.threadId === item.thread_id;
                  const firstFrom = item.from_addresses[0];
                  const senderLabel =
                    item.sender_person_name ||
                    firstFrom?.name ||
                    firstFrom?.email ||
                    item.account_email;
                  const isChecked = Boolean(checkedEmails[key]);

                  return (
                    <div
                      key={key}
                      data-webmail-thread-key={key}
                      onClick={() => threadNavigation.selectThreadFromList(item)}
                      className={cn(
                        "flex items-start gap-2.5 px-3 py-2.5 cursor-pointer transition-colors",
                        isSelected
                          ? "bg-primary/10 border-l-2 border-l-primary"
                          : item.is_unread
                            ? "bg-card hover:bg-muted/40"
                            : "bg-background hover:bg-muted/30"
                      )}
                    >
                      <input
                        type="checkbox"
                        checked={isChecked}
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) => {
                          setCheckedEmails((prev) => {
                            const next = { ...prev };
                            if (e.target.checked) next[key] = item;
                            else delete next[key];
                            return next;
                          });
                        }}
                        className="mt-1 shrink-0"
                        aria-label={`Selecionar ${item.subject}`}
                      />

                      <div className="flex-1 min-w-0 space-y-0.5">
                        <div className="flex items-center justify-between gap-2">
                          <span
                            className={cn(
                              "text-xs truncate",
                              item.is_unread
                                ? "font-bold text-foreground"
                                : "font-medium text-foreground"
                            )}
                          >
                            {senderLabel}
                          </span>
                          <div className="flex items-center gap-1 shrink-0 text-[11px] text-muted-foreground">
                            {item.has_attachment && <IconPaperclip size={12} />}
                            <span>{formatShortTime(item.received_at || item.sent_at)}</span>
                          </div>
                        </div>

                        <div
                          className={cn(
                            "text-xs truncate",
                            item.is_unread
                              ? "font-semibold text-foreground"
                              : "text-foreground/90"
                          )}
                        >
                          {item.subject || "(Sem assunto)"}
                        </div>

                        <div className="flex items-center justify-between gap-2">
                          <p className="text-[11px] text-muted-foreground truncate">
                            {item.preview || "—"}
                          </p>
                          <div className="flex items-center gap-1 shrink-0">
                            {routeAccountRef === "all" && (
                              <span className="rounded bg-muted px-1 py-0.2 text-[10px] text-muted-foreground max-w-[110px] truncate">
                                {item.account_email.split("@")[0]}
                              </span>
                            )}
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                void handleApplyAction(
                                  item.is_starred ? "unstar" : "star",
                                  item.account_id,
                                  [item.latest_email_id]
                                );
                              }}
                              title={item.is_starred ? "Remover estrela" : "Favoritar"}
                              className="text-muted-foreground hover:text-amber-500"
                            >
                              {item.is_starred ? (
                                <IconStarFilled size={13} className="text-amber-500" />
                              ) : (
                                <IconStarFilled size={13} className="opacity-35" />
                              )}
                            </button>
                          </div>
                        </div>
                      </div>
                    </div>
                  );
                })
              )}

              {threadsQuery.data?.has_more && (
                <div className="p-3 text-center">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setThreadLimit((n) => n + 35)}
                    className="h-7 text-xs"
                  >
                    Carregar mais mensagens
                  </Button>
                </div>
              )}
            </div>
          </section>

          {/* COLUNA 2 (Split-Pane): Painel de Leitura */}
          <div
            className={cn(
              "flex-1 min-w-0 flex flex-col min-h-0",
              !selectedThreadRef ? "hidden md:flex" : "flex"
            )}
          >
            {selectedThreadRef && (
              <div className="md:hidden pt-safe border-b border-border bg-card shrink-0">
                <div className="min-h-14 px-3 flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => setSelectedThreadRef(null)}
                    className="inline-flex h-10 items-center gap-1.5 rounded-md px-2 text-xs font-semibold text-primary hover:bg-muted"
                    aria-label="Voltar para lista de e-mails"
                  >
                    <IconArrowLeft size={18} />
                    <span>Voltar para lista</span>
                  </button>
                </div>
              </div>
            )}
            <WebmailReadingPane
              thread={threadDetailQuery.data || null}
              loading={threadDetailQuery.isFetching}
              workspaceId={workspaceId}
              contextScope={isSharedRoute ? "shared" : "personal"}
              personalSmtp={stateQuery.data?.personal_smtp}
              accounts={accounts}
              sharedAccounts={sharedAccounts}
              currentUserEmail={user?.email || null}
              isListCollapsed={isListCollapsed}
              isSpamFolder={effectiveFolder === "spam"}
              canGoPrevThread={threadNavigation.canGoPrevThread}
              canGoNextThread={threadNavigation.canGoNextThread}
              loadingNextThread={threadNavigation.loadingNextBatch}
              entryMessage={threadNavigation.entryMessage}
              keyboardNavigationDisabled={keyboardNavigationDisabled}
              onGoPrevThread={threadNavigation.goPrevThread}
              onGoNextThread={threadNavigation.goNextThread}
              onToggleListCollapsed={toggleListCollapsed}
              onReplyAction={handleReplyAction}
              onMessageAction={(action, emailIds, senderEmails) => {
                if (selectedThreadRef) {
                  void handleApplyAction(
                    action,
                    selectedThreadRef.accountId,
                    emailIds,
                    senderEmails
                  );
                }
              }}
              onDownloadAttachment={(msgId, att) => void handleDownloadAttachment(msgId, att)}
              onSaveAttachmentToStorage={handleSaveAttachmentToStorage}
              onOpenPersonModal={(opts) =>
                setPersonModalState({
                  open: true,
                  personId: opts.personId,
                  email: opts.email,
                  name: opts.name,
                })
              }
              onNavigate={navigate}
              onInlineSendReply={async (payload) => {
                const res = await webmailApi.sendEmail(workspaceId, payload);
                notify({
                  type: "success",
                  text: `Resposta enviada no tópico via ${res.from_email || "SMTP"}.`,
                });
                invalidateAllWebmail();
              }}
              onUploadAttachment={(accId, file) =>
                webmailApi.uploadAttachment(workspaceId, accId, file)
              }
              onAttachFromStorage={(accId, fileId) =>
                webmailApi.attachFromStorage(workspaceId, accId, fileId)
              }
              onExpandDraftToComposer={(draft) => {
                setComposerDraft(draft);
                setComposerOpen(true);
              }}
              onOpenSmtpConfig={() => navigate("/mail/config/smtp")}
              onNotify={notify}
            />
          </div>
        </div>
      )}

      {/* Dock flutuante persistente do compositor */}
      <WebmailComposerDock
        open={composerOpen}
        workspaceId={workspaceId}
        accounts={accounts}
        sharedAccounts={sharedAccounts}
        contextScope={isSharedRoute ? "shared" : "personal"}
        personalSmtp={stateQuery.data?.personal_smtp}
        initialDraft={composerDraft}
        onClose={() => setComposerOpen(false)}
        onOpenSmtpConfig={() => navigate("/mail/config/smtp")}
        onSent={invalidateAllWebmail}
        onDraftSaved={invalidateAllWebmail}
        onNotify={notify}
      />

      {/* Modal Criar/Renomear Pasta Personalizada */}
      <Modal
        open={folderModalOpen}
        onClose={() => setFolderModalOpen(false)}
        title={editingFolder ? "Renomear Pasta" : "Nova Pasta de E-mail"}
        size="sm"
        footer={
          <div className="flex justify-end gap-2">
            <Button
              size="sm"
              variant="outline"
              onClick={() => setFolderModalOpen(false)}
              className="h-8 text-xs"
            >
              Cancelar
            </Button>
            <Button size="sm" onClick={() => void handleSaveFolder()} className="h-8 text-xs">
              Salvar
            </Button>
          </div>
        }
      >
        <div className="space-y-2 text-xs">
          <label className="font-medium text-foreground">Nome da Pasta</label>
          <ClearableInput
            value={folderNameInput}
            onChange={(e) => setFolderNameInput(e.target.value)}
            onClear={() => setFolderNameInput("")}
            placeholder="Ex.: Financeiro, Contratos"
          />
        </div>
      </Modal>

      {/* Modal Cadastro Único de Pessoa vinculado ao Remetente */}
      <PersonFormModal
        open={personModalState.open}
        workspaceId={workspaceId}
        currentUserRole={activeWorkspace?.role}
        personId={personModalState.personId || null}
        presetRole="contact"
        initialEmail={personModalState.email}
        initialName={personModalState.name}
        onClose={() => setPersonModalState({ open: false, email: "", name: "" })}
        onSaved={() => {
          invalidateAllWebmail();
          notify({
            type: "success",
            text: `Cadastro de Pessoa vinculado para ${user?.full_name || "o Workspace"}.`,
          });
        }}
      />
    </div>
  );
};
export default WebmailView;
