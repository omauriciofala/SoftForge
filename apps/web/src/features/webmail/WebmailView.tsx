import React, { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconAlertOctagon,
  IconArchive,
  IconEdit,
  IconFilePencil,
  IconFolder,
  IconFolderPlus,
  IconInbox,
  IconMail,
  IconMailPlus,
  IconPaperclip,
  IconRefresh,
  IconSend,
  IconSettings,
  IconStar,
  IconStarFilled,
  IconTrash,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { useRouter } from "@/core/router";
import { useAuth } from "@/features/auth/AuthContext";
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
import {
  type ComposeIntentMode,
  WebmailReadingPane,
} from "./components/WebmailReadingPane";
import { FEATURE_META } from "./meta";
import {
  type WebmailActionType,
  type WebmailAttachmentItem,
  type WebmailMailboxItem,
  type WebmailMessageDetail,
  type WebmailThreadSummary,
  webmailApi,
  webmailKeys,
} from "./webmailApi";

export { FEATURE_META };

const SYSTEM_FOLDERS = [
  { key: "inbox", slug: "inbox", label: "Entrada", icon: IconInbox },
  { key: "starred", slug: "favoritos", label: "Favoritos", icon: IconStar },
  { key: "sent", slug: "enviados", label: "Enviados", icon: IconSend },
  { key: "drafts", slug: "rascunhos", label: "Rascunhos", icon: IconFilePencil },
  { key: "archive", slug: "arquivo", label: "Arquivo", icon: IconArchive },
  { key: "spam", slug: "spam", label: "Spam", icon: IconAlertOctagon },
  { key: "trash", slug: "lixeira", label: "Lixeira", icon: IconTrash },
] as const;

const SLUG_TO_FOLDER_KEY: Record<string, string> = {
  inbox: "inbox",
  favoritos: "starred",
  enviados: "sent",
  rascunhos: "drafts",
  arquivo: "archive",
  spam: "spam",
  lixeira: "trash",
};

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

  const workspaceId = activeWorkspace?.id || "";
  const isWorkspaceAdmin =
    activeWorkspace?.role === "owner" || activeWorkspace?.role === "admin";

  const parsedRoute = useMemo(() => parseAppRouteSegments(segments), [segments]);
  const currentSlug = (parsedRoute.sliceSegment || "inbox").toLowerCase();
  const isConfigRoute = currentSlug === "config";
  const configSubSlug = (parsedRoute.subSegment || "contas").toLowerCase();
  const activeConfigTab: WebmailConfigTab =
    configSubSlug === "dominios" ||
    configSubSlug === "assinaturas" ||
    configSubSlug === "ferias"
      ? configSubSlug
      : isWorkspaceAdmin
      ? "contas"
      : "assinaturas";

  const routeFolderKey = SLUG_TO_FOLDER_KEY[currentSlug] || "inbox";

  const [selectedAccountId, setSelectedAccountId] = useState<string>("all");
  const [customFolderId, setCustomFolderId] = useState<string | null>(null);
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

  // Composer dock persistente
  const [composerOpen, setComposerOpen] = useState(false);
  const [composerDraft, setComposerDraft] = useState<ComposerDraftState | null>(null);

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

  const notify = (feedback: { type: "success" | "error"; text: string }) => {
    setToast(feedback);
    window.setTimeout(() => {
      setToast((curr) => (curr?.text === feedback.text ? null : curr));
    }, 4500);
  };

  const effectiveFolder = customFolderId ? `custom:${customFolderId}` : routeFolderKey;

  useEffect(() => {
    setCustomFolderId(null);
    setSelectedThreadRef(null);
    setCheckedEmails({});
  }, [routeFolderKey, workspaceId]);

  const stateQuery = useQuery({
    queryKey: webmailKeys.state(workspaceId),
    queryFn: () => webmailApi.getState(workspaceId),
    enabled: Boolean(workspaceId),
    refetchInterval: 12000,
  });

  const accounts = stateQuery.data?.accounts || [];
  const totalUnread = stateQuery.data?.total_unread || 0;

  const mailboxesQuery = useQuery({
    queryKey: webmailKeys.mailboxes(workspaceId, selectedAccountId),
    queryFn: () => webmailApi.listMailboxes(workspaceId, selectedAccountId),
    enabled: Boolean(workspaceId) && !isConfigRoute && accounts.length > 0,
  });

  const threadsQuery = useQuery({
    queryKey: webmailKeys.threads(workspaceId, {
      accountId: selectedAccountId,
      folder: effectiveFolder,
      q: searchQuery.trim(),
      unreadOnly,
      hasAttachment,
    }),
    queryFn: () =>
      webmailApi.listThreads(workspaceId, {
        accountId: selectedAccountId,
        folder: effectiveFolder,
        q: searchQuery.trim() || undefined,
        unreadOnly,
        hasAttachment,
        limit: threadLimit,
      }),
    enabled: Boolean(workspaceId) && !isConfigRoute && accounts.length > 0,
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
      Boolean(selectedThreadRef?.accountId && selectedThreadRef?.threadId),
  });

  const mailboxes = mailboxesQuery.data || [];
  const customMailboxes = mailboxes.filter((m) => !m.is_system);
  const threads = threadsQuery.data?.items || [];

  const invalidateAllWebmail = () => {
    void queryClient.invalidateQueries({ queryKey: webmailKeys.all(workspaceId) });
  };

  const openBlankComposer = () => {
    const defaultAcc =
      accounts.find((a) => a.id === selectedAccountId && a.can_send) ||
      accounts.find((a) => a.can_send) ||
      accounts[0];
    if (!defaultAcc) {
      notify({
        type: "error",
        text: "Nenhuma conta habilitada para envio neste Workspace.",
      });
      return;
    }
    setComposerDraft({
      accountId: defaultAcc.id,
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

    if (mode === "forward") {
      setComposerDraft({
        accountId: msg.account_id,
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

  const handleSelectThread = (item: WebmailThreadSummary) => {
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
  };

  const handleApplyAction = async (
    action: WebmailActionType,
    accountId: string,
    emailIds: string[]
  ) => {
    try {
      await webmailApi.applyActions(workspaceId, {
        action,
        targets: [{ account_id: accountId, email_ids: emailIds }],
      });
      if (action === "archive" || action === "spam" || action === "trash") {
        setSelectedThreadRef(null);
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

  const handleDownloadAttachment = async (messageId: string, att: WebmailAttachmentItem) => {
    if (!selectedThreadRef) return;
    try {
      const blob = await webmailApi.downloadAttachment(
        workspaceId,
        selectedThreadRef.accountId,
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
      selectedAccountId !== "all" ? selectedAccountId : accounts[0]?.id || "";
    if (!targetAccId) return;
    try {
      if (editingFolder) {
        await webmailApi.renameMailbox(
          workspaceId,
          editingFolder.account_id || targetAccId,
          editingFolder.id,
          folderNameInput.trim()
        );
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

  const handleDeleteFolder = async (mb: WebmailMailboxItem) => {
    if (!mb.account_id) return;
    try {
      await webmailApi.deleteMailbox(workspaceId, mb.account_id, mb.id);
      if (customFolderId === mb.id) setCustomFolderId(null);
      invalidateAllWebmail();
      notify({ type: "success", text: `Pasta "${mb.name}" removida.` });
    } catch {
      notify({ type: "error", text: "Não foi possível excluir a pasta." });
    }
  };

  const selectedCount = Object.keys(checkedEmails).length;

  return (
    <div className="flex flex-col h-full min-h-0 bg-background relative">
      {toast && (
        <div
          className={cn(
            "fixed top-14 right-5 z-50 rounded-md border px-3.5 py-2 text-xs font-medium shadow-lg",
            toast.type === "error"
              ? "border-destructive/40 bg-destructive/10 text-destructive bg-card"
              : "border-emerald-500/40 bg-card text-emerald-700"
          )}
        >
          {toast.text}
        </div>
      )}

      {isConfigRoute ? (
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
      ) : accounts.length === 0 && !stateQuery.isLoading ? (
        <div className="flex-1 flex flex-col items-center justify-center p-8 text-center">
          <div className="h-14 w-14 rounded-full bg-primary/10 text-primary flex items-center justify-center mb-4">
            <IconMail size={28} stroke={1.6} />
          </div>
          <h2 className="text-base font-bold text-foreground">
            Nenhuma caixa de e-mail vinculada ao seu usuário
          </h2>
          <p className="mt-1.5 max-w-md text-xs text-muted-foreground">
            Sincronize os domínios e contas do Stalwart ou solicite a um administrador do
            Workspace acesso a uma caixa corporativa compartilhada ou pessoal.
          </p>
          {isWorkspaceAdmin && (
            <div className="mt-4 flex items-center gap-2">
              <Button
                size="sm"
                onClick={() => navigate("/mail/config/contas")}
                className="h-8 gap-1.5 text-xs"
              >
                <IconSettings size={14} />
                <span>Configurar Contas & Stalwart</span>
              </Button>
            </div>
          )}
        </div>
      ) : (
        <div className="flex-1 min-h-0 flex overflow-hidden">
          {/* COLUNA 1: Contas & Pastas Customizadas */}
          <aside className="hidden lg:flex w-60 shrink-0 flex-col border-r border-border bg-card/60 overflow-y-auto p-3 space-y-4">
            <Button
              size="sm"
              onClick={openBlankComposer}
              className="w-full h-9 gap-2 text-xs font-semibold justify-center"
            >
              <IconMailPlus size={15} />
              <span>Escrever E-mail</span>
            </Button>

            {/* Contas */}
            <div className="space-y-1">
              <div className="px-1.5 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                Caixas Corporativas
              </div>
              <button
                type="button"
                onClick={() => {
                  setSelectedAccountId("all");
                  setCustomFolderId(null);
                  setSelectedThreadRef(null);
                }}
                className={cn(
                  "flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-xs transition-colors",
                  selectedAccountId === "all"
                    ? "bg-primary/10 text-primary font-semibold"
                    : "text-foreground hover:bg-muted"
                )}
              >
                <span className="truncate">Todas as Caixas</span>
                {totalUnread > 0 && (
                  <span className="rounded bg-primary text-primary-foreground px-1.5 py-0.2 text-[10px] font-bold">
                    {totalUnread}
                  </span>
                )}
              </button>

              {accounts.map((acc) => (
                <button
                  key={acc.id}
                  type="button"
                  onClick={() => {
                    setSelectedAccountId(acc.id);
                    setCustomFolderId(null);
                    setSelectedThreadRef(null);
                  }}
                  className={cn(
                    "flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-xs transition-colors",
                    selectedAccountId === acc.id
                      ? "bg-primary/10 text-primary font-semibold"
                      : "text-foreground hover:bg-muted"
                  )}
                >
                  <div className="min-w-0">
                    <div className="truncate">{acc.display_name}</div>
                    <div className="truncate text-[10px] text-muted-foreground">
                      {acc.email_address}
                    </div>
                  </div>
                  {acc.unread_count > 0 && (
                    <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 text-[10px] font-bold text-foreground">
                      {acc.unread_count}
                    </span>
                  )}
                </button>
              ))}
            </div>

            {/* Pastas Padrão */}
            <div className="space-y-0.5">
              <div className="px-1.5 pb-1 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                Pastas
              </div>
              {SYSTEM_FOLDERS.map((folder) => {
                const Icon = folder.icon;
                const isActive = !customFolderId && routeFolderKey === folder.key;
                const unreadForRole = mailboxes
                  .filter(
                    (mb) =>
                      mb.role === (folder.key === "spam" ? "junk" : folder.key)
                  )
                  .reduce((sum, mb) => sum + (mb.unread_emails || 0), 0);

                return (
                  <button
                    key={folder.key}
                    type="button"
                    onClick={() => {
                      setCustomFolderId(null);
                      setSelectedThreadRef(null);
                      navigate(`/mail/${folder.slug}`);
                    }}
                    className={cn(
                      "flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-xs transition-colors",
                      isActive
                        ? "bg-muted font-semibold text-foreground"
                        : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                    )}
                  >
                    <span className="flex items-center gap-2 truncate">
                      <Icon size={15} />
                      <span>{folder.label}</span>
                    </span>
                    {unreadForRole > 0 && folder.key !== "sent" && (
                      <span className="text-[11px] font-semibold text-primary">
                        {unreadForRole}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>

            {/* Pastas Customizadas */}
            <div className="space-y-1">
              <div className="flex items-center justify-between px-1.5">
                <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                  Pastas Personalizadas
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setEditingFolder(null);
                    setFolderNameInput("");
                    setFolderModalOpen(true);
                  }}
                  title="Nova pasta"
                  className="text-muted-foreground hover:text-primary"
                >
                  <IconFolderPlus size={14} />
                </button>
              </div>
              {customMailboxes.length === 0 ? (
                <p className="px-2 text-[11px] text-muted-foreground">
                  {selectedAccountId === "all"
                    ? "Selecione uma conta para gerenciar pastas."
                    : "Nenhuma pasta personalizada."}
                </p>
              ) : (
                customMailboxes.map((mb) => (
                  <div
                    key={mb.id}
                    className={cn(
                      "group flex items-center justify-between gap-1 rounded-md px-2 py-1 text-xs",
                      customFolderId === mb.id
                        ? "bg-muted font-semibold text-foreground"
                        : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                    )}
                  >
                    <button
                      type="button"
                      onClick={() => {
                        setCustomFolderId(mb.id);
                        setSelectedThreadRef(null);
                      }}
                      className="flex flex-1 items-center gap-2 min-w-0 text-left"
                    >
                      <IconFolder size={14} />
                      <span className="truncate">{mb.name}</span>
                    </button>
                    <div className="hidden group-hover:flex items-center gap-0.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => {
                          setEditingFolder(mb);
                          setFolderNameInput(mb.name);
                          setFolderModalOpen(true);
                        }}
                        className="p-0.5 hover:text-primary"
                        title="Renomear"
                      >
                        <IconEdit size={12} />
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDeleteFolder(mb)}
                        className="p-0.5 hover:text-destructive"
                        title="Excluir"
                      >
                        <IconTrash size={12} />
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>

            <div className="mt-auto pt-2 border-t border-border">
              <button
                type="button"
                onClick={() =>
                  navigate(isWorkspaceAdmin ? "/mail/config/contas" : "/mail/config/assinaturas")
                }
                className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-xs text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <IconSettings size={15} />
                <span>Configurações & Equipe</span>
              </button>
            </div>
          </aside>

          {/* COLUNA 2: Lista de Conversas */}
          <section
            className={cn(
              "w-full md:w-[360px] xl:w-[390px] shrink-0 border-r border-border flex flex-col min-h-0 bg-background",
              selectedThreadRef ? "hidden md:flex" : "flex"
            )}
          >
            {/* Barra de Filtros */}
            <div className="shrink-0 border-b border-border p-3 space-y-2">
              <div className="flex items-center justify-between gap-2 lg:hidden">
                <SearchableSelect
                  value={selectedAccountId}
                  onChange={(val) => {
                    setSelectedAccountId(val || "all");
                    setCustomFolderId(null);
                  }}
                  options={[
                    { value: "all", label: `Todas as Caixas (${totalUnread})` },
                    ...accounts.map((a) => ({ value: a.id, label: a.email_address })),
                  ]}
                  className="h-8 text-xs flex-1"
                />
                <Button size="sm" onClick={openBlankComposer} className="h-8 gap-1 text-xs">
                  <IconMailPlus size={14} />
                  <span>Escrever</span>
                </Button>
              </div>

              <div className="flex items-center gap-1.5">
                <ClearableInput
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  onClear={() => setSearchQuery("")}
                  placeholder="Buscar assunto, remetente ou texto..."
                  className="h-8 text-xs"
                />
                <button
                  type="button"
                  onClick={invalidateAllWebmail}
                  title="Sincronizar caixa agora"
                  className="h-8 w-8 shrink-0 inline-flex items-center justify-center rounded-md border border-border hover:bg-muted text-muted-foreground"
                >
                  <IconRefresh
                    size={14}
                    className={threadsQuery.isFetching ? "animate-spin" : ""}
                  />
                </button>
              </div>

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

            {/* Lista */}
            <div className="flex-1 overflow-y-auto divide-y divide-border">
              {threadsQuery.isLoading ? (
                <div className="p-6 text-center text-xs text-muted-foreground">
                  Carregando conversas...
                </div>
              ) : threads.length === 0 ? (
                <div className="p-8 text-center space-y-2">
                  <IconMail size={26} className="mx-auto text-muted-foreground" stroke={1.5} />
                  <p className="text-xs font-medium text-foreground">
                    Nenhuma conversa encontrada
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    Ajuste os filtros ou aguarde novas mensagens no Stalwart.
                  </p>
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
                      onClick={() => handleSelectThread(item)}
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
                            {selectedAccountId === "all" && (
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
                                <IconStar size={13} />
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

          {/* COLUNA 3: Painel de Leitura */}
          <div
            className={cn(
              "flex-1 min-w-0 flex flex-col min-h-0",
              !selectedThreadRef ? "hidden md:flex" : "flex"
            )}
          >
            {selectedThreadRef && (
              <div className="md:hidden border-b border-border px-3 py-2 bg-card">
                <button
                  type="button"
                  onClick={() => setSelectedThreadRef(null)}
                  className="text-xs font-medium text-primary hover:underline"
                >
                  ← Voltar para lista
                </button>
              </div>
            )}
            <WebmailReadingPane
              thread={threadDetailQuery.data || null}
              loading={threadDetailQuery.isFetching}
              onReplyAction={handleReplyAction}
              onMessageAction={(action, emailIds) => {
                if (selectedThreadRef) {
                  void handleApplyAction(action, selectedThreadRef.accountId, emailIds);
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
            />
          </div>
        </div>
      )}

      {/* Dock flutuante persistente do compositor */}
      <WebmailComposerDock
        open={composerOpen}
        workspaceId={workspaceId}
        accounts={accounts}
        initialDraft={composerDraft}
        onClose={() => setComposerOpen(false)}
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
