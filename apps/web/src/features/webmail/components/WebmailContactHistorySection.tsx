import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  IconArrowLeft,
  IconEdit,
  IconMail,
  IconMailPlus,
  IconPaperclip,
  IconSearch,
  IconStarFilled,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { cn } from "@/lib/utils";
import {
  type WebmailAccountSummary,
  type WebmailActionType,
  type WebmailAttachmentItem,
  type WebmailContactDirection,
  type WebmailMessageDetail,
  type WebmailSaveAttachmentResult,
  type WebmailThreadSummary,
  webmailApi,
  webmailKeys,
} from "../webmailApi";
import { type ComposeIntentMode, WebmailReadingPane } from "./WebmailReadingPane";
import { useWebmailThreadNavigation } from "../hooks/useWebmailThreadNavigation";

export interface WebmailContactHistorySectionProps {
  workspaceId: string;
  contactRef: string;
  accounts: WebmailAccountSummary[];
  isListCollapsed: boolean;
  keyboardNavigationDisabled?: boolean;
  onToggleListCollapsed: () => void;
  onNavigate: (href: string) => void;
  onComposeTo: (recipient: { name?: string | null; email: string }) => void;
  onReplyAction: (mode: ComposeIntentMode, message: WebmailMessageDetail) => void;
  onMessageAction: (
    action: WebmailActionType,
    accountId: string,
    emailIds: string[],
    senderEmails?: string[]
  ) => void;
  onDownloadAttachment: (
    accountId: string,
    messageId: string,
    att: WebmailAttachmentItem
  ) => void;
  onSaveAttachmentToStorage: (
    msg: WebmailMessageDetail,
    att: WebmailAttachmentItem
  ) => Promise<WebmailSaveAttachmentResult | null>;
  onOpenPersonModal: (opts: { personId?: string | null; email: string; name: string }) => void;
  onMarkThreadRead: (item: WebmailThreadSummary) => void;
}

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

function resolveFolderRoleLabel(roles?: string[]): string | null {
  if (!roles?.length) return null;
  if (roles.includes("junk")) return "Spam";
  if (roles.includes("trash")) return "Lixeira";
  if (roles.includes("sent")) return "Enviados";
  if (roles.includes("drafts")) return "Rascunho";
  if (roles.includes("archive")) return "Arquivo";
  return null;
}

const DIRECTION_TABS: { id: WebmailContactDirection; label: string }[] = [
  { id: "all", label: "Todos" },
  { id: "received", label: "Recebidos" },
  { id: "sent", label: "Enviados" },
];

export const WebmailContactHistorySection: React.FC<WebmailContactHistorySectionProps> = ({
  workspaceId,
  contactRef,
  accounts,
  isListCollapsed,
  keyboardNavigationDisabled = false,
  onToggleListCollapsed,
  onNavigate,
  onComposeTo,
  onReplyAction,
  onMessageAction,
  onDownloadAttachment,
  onSaveAttachmentToStorage,
  onOpenPersonModal,
  onMarkThreadRead,
}) => {
  const [direction, setDirection] = useState<WebmailContactDirection>("all");
  const [accountId, setAccountId] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [hasAttachment, setHasAttachment] = useState(false);
  const [limit, setLimit] = useState(35);
  const [selectedThreadRef, setSelectedThreadRef] = useState<{
    accountId: string;
    threadId: string;
  } | null>(null);

  useEffect(() => {
    setSelectedThreadRef(null);
    setDirection("all");
    setAccountId("all");
    setSearch("");
    setHasAttachment(false);
    setLimit(35);
  }, [contactRef]);

  const contactQuery = useQuery({
    queryKey: webmailKeys.contact(workspaceId, contactRef),
    queryFn: () => webmailApi.getContact(workspaceId, contactRef),
    enabled: Boolean(workspaceId && contactRef),
  });

  const threadsQuery = useQuery({
    queryKey: webmailKeys.contactThreads(workspaceId, contactRef, {
      direction,
      accountId,
      q: search.trim(),
      hasAttachment,
      limit,
    }),
    queryFn: () =>
      webmailApi.listContactThreads(workspaceId, contactRef, {
        direction,
        accountId,
        q: search.trim() || undefined,
        hasAttachment,
        limit,
      }),
    enabled: Boolean(workspaceId && contactRef && contactQuery.isSuccess),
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
    enabled: Boolean(
      workspaceId && selectedThreadRef?.accountId && selectedThreadRef?.threadId
    ),
  });

  const threads = useMemo(() => threadsQuery.data?.items || [], [threadsQuery.data?.items]);
  const selectedSummary = useMemo(
    () =>
      selectedThreadRef
        ? threads.find(
            (t) =>
              t.account_id === selectedThreadRef.accountId &&
              t.thread_id === selectedThreadRef.threadId
          ) || null
        : null,
    [selectedThreadRef, threads]
  );

  const onMarkThreadReadRef = useRef(onMarkThreadRead);
  onMarkThreadReadRef.current = onMarkThreadRead;

  const handleSelectContactThread = useCallback((item: WebmailThreadSummary) => {
    setSelectedThreadRef({
      accountId: item.account_id,
      threadId: item.thread_id,
    });
    if (item.is_unread) {
      onMarkThreadReadRef.current(item);
    }
  }, []);

  const handleLoadMoreContactThreads = useCallback(() => {
    setLimit((n) => n + 35);
  }, []);

  const handleClearContactSelection = useCallback(() => {
    setSelectedThreadRef(null);
  }, []);

  const threadNavigation = useWebmailThreadNavigation({
    threads,
    selectedThreadRef,
    hasMore: Boolean(threadsQuery.data?.has_more),
    isLoadingMore: threadsQuery.isFetching,
    onLoadMore: handleLoadMoreContactThreads,
    onSelectThread: handleSelectContactThread,
    onClearSelection: handleClearContactSelection,
  });

  const contact = contactQuery.data;
  const hideListOnDesktop = isListCollapsed && Boolean(selectedThreadRef);

  return (
    <div
      data-testid="webmail-contact-history-root"
      className="flex-1 min-h-0 flex overflow-hidden"
    >
      <section
        data-testid="webmail-contact-thread-list"
        className={cn(
          "w-full md:w-80 lg:w-[340px] shrink-0 border-r border-border flex flex-col min-h-0 bg-background",
          selectedThreadRef ? (hideListOnDesktop ? "hidden" : "hidden md:flex") : "flex"
        )}
      >
        <div className="p-3 border-b border-border bg-card space-y-2.5 shrink-0">
          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => onNavigate("/mail/contatos")}
              className="inline-flex h-7 items-center gap-1 rounded px-1.5 text-xs font-medium text-muted-foreground hover:bg-muted hover:text-foreground transition-colors"
            >
              <IconArrowLeft size={14} />
              <span>Contatos</span>
            </button>
            {contact && (
              <div className="flex items-center gap-1.5">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    onOpenPersonModal({
                      personId: contact.id,
                      email: contact.email,
                      name: contact.name,
                    })
                  }
                  className="h-7 px-2 text-xs gap-1"
                >
                  <IconEdit size={13} />
                  <span>Editar</span>
                </Button>
                <Button
                  size="sm"
                  onClick={() => onComposeTo({ name: contact.name, email: contact.email })}
                  className="h-7 px-2.5 text-xs gap-1"
                >
                  <IconMailPlus size={13} />
                  <span>Escrever</span>
                </Button>
              </div>
            )}
          </div>

          {contactQuery.isLoading ? (
            <div className="text-xs text-muted-foreground">Carregando contato...</div>
          ) : contactQuery.isError || !contact ? (
            <div className="space-y-1">
              <div className="text-xs font-semibold text-foreground">
                Contato de e-mail não encontrado
              </div>
              <p className="text-[11px] text-muted-foreground">
                Verifique se o cadastro existe e possui e-mail principal preenchido.
              </p>
            </div>
          ) : (
            <div className="min-w-0">
              <h2 className="text-sm font-semibold text-foreground truncate">{contact.name}</h2>
              <div className="text-xs font-mono text-muted-foreground truncate">
                {contact.email}
              </div>
              {(contact.mobile_phone || contact.city) && (
                <div className="text-[11px] text-muted-foreground truncate mt-0.5">
                  {[
                    contact.mobile_phone || contact.whatsapp_phone,
                    contact.city
                      ? `${contact.city}${contact.state ? `/${contact.state}` : ""}`
                      : null,
                  ]
                    .filter(Boolean)
                    .join(" • ")}
                </div>
              )}
            </div>
          )}

          <div className="inline-flex h-8 w-full items-center gap-0.5 rounded-md bg-muted/50 p-0.5 border border-border/60">
            {DIRECTION_TABS.map((tab) => {
              const active = direction === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  data-testid={`contact-history-tab-${tab.id}`}
                  onClick={() => {
                    setDirection(tab.id);
                    setLimit(35);
                  }}
                  className={cn(
                    "flex-1 h-full rounded px-2 text-xs font-semibold transition-all",
                    active
                      ? "bg-background text-primary shadow-2xs border border-border"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  {tab.label}
                </button>
              );
            })}
          </div>

          <div className="space-y-2">
            {accounts.length >= 2 && (
              <select
                aria-label="Filtrar por caixa postal"
                value={accountId}
                onChange={(e) => {
                  setAccountId(e.target.value);
                  setLimit(35);
                }}
                className="h-8 w-full rounded-md border border-border bg-background px-2.5 text-xs text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
              >
                <option value="all">Todas as caixas ({accounts.length})</option>
                {accounts.map((acc) => (
                  <option key={acc.id} value={acc.id}>
                    {acc.display_name || acc.email_address} ({acc.email_address})
                  </option>
                ))}
              </select>
            )}

            <div className="flex items-center gap-1.5">
              <ClearableInput
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onClear={() => setSearch("")}
                placeholder="Buscar assunto ou texto..."
                leftIcon={<IconSearch size={14} />}
                containerClassName="flex-1 min-w-0"
                className="h-8 text-xs"
              />
              <button
                type="button"
                aria-pressed={hasAttachment}
                title="Somente com anexo"
                onClick={() => setHasAttachment((prev) => !prev)}
                className={cn(
                  "inline-flex h-8 shrink-0 items-center gap-1 rounded-md border px-2 text-xs transition-colors",
                  hasAttachment
                    ? "border-primary bg-primary/10 text-primary font-medium"
                    : "border-border bg-background text-muted-foreground hover:text-foreground"
                )}
              >
                <IconPaperclip size={13} />
                <span>Anexos</span>
              </button>
            </div>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto divide-y divide-border/70">
          {threadsQuery.isLoading ? (
            <div className="p-6 text-center text-xs text-muted-foreground">
              Buscando histórico nas contas de e-mail...
            </div>
          ) : threads.length === 0 ? (
            <div className="p-8 text-center space-y-1.5">
              <div className="mx-auto flex h-9 w-9 items-center justify-center rounded-full bg-muted text-muted-foreground">
                <IconMail size={18} stroke={1.5} />
              </div>
              <div className="text-xs font-medium text-foreground">
                Nenhuma troca de e-mail encontrada
              </div>
              <p className="text-[11px] text-muted-foreground">
                Ajuste o filtro de direção ou caixa postal para ampliar a busca.
              </p>
            </div>
          ) : (
            threads.map((item) => {
              const isSelected =
                selectedThreadRef?.threadId === item.thread_id &&
                selectedThreadRef?.accountId === item.account_id;
              const fromEntry = item.from_addresses[0];
              const partyLabel =
                fromEntry?.name || fromEntry?.email || item.to_addresses[0]?.email || "(Sem remetente)";
              const roleLabel = resolveFolderRoleLabel(item.folder_roles);

              return (
                <div
                  key={`${item.account_id}:${item.thread_id}`}
                  data-webmail-thread-key={`${item.account_id}:${item.thread_id}`}
                  onClick={() => threadNavigation.selectThreadFromList(item)}
                  className={cn(
                    "px-3 py-2.5 cursor-pointer transition-colors space-y-1",
                    isSelected ? "bg-primary/10" : "hover:bg-muted/40",
                    item.is_unread && !isSelected && "bg-card"
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      {item.is_unread && (
                        <span className="h-2 w-2 rounded-full bg-primary shrink-0" />
                      )}
                      <span
                        className={cn(
                          "text-xs truncate",
                          item.is_unread
                            ? "font-bold text-foreground"
                            : "font-medium text-foreground"
                        )}
                      >
                        {partyLabel}
                      </span>
                    </div>
                    <div className="flex items-center gap-1 shrink-0 text-[11px] text-muted-foreground">
                      {item.has_attachment && <IconPaperclip size={12} />}
                      <span>{formatShortTime(item.received_at || item.sent_at)}</span>
                    </div>
                  </div>

                  <div
                    className={cn(
                      "text-xs truncate",
                      item.is_unread ? "font-semibold text-foreground" : "text-foreground/90"
                    )}
                  >
                    {item.subject || "(Sem assunto)"}
                  </div>

                  <div className="flex items-center justify-between gap-2">
                    <p className="text-[11px] text-muted-foreground truncate">
                      {item.preview || "—"}
                    </p>
                    <div className="flex items-center gap-1.5 shrink-0 text-[10px]">
                      {roleLabel && (
                        <span
                          className={cn(
                            "font-medium",
                            roleLabel === "Spam" || roleLabel === "Lixeira"
                              ? "text-amber-600 dark:text-amber-400"
                              : "text-muted-foreground"
                          )}
                        >
                          {roleLabel}
                        </span>
                      )}
                      <span className="rounded bg-muted px-1 py-0.2 text-muted-foreground max-w-[100px] truncate">
                        {item.account_email.split("@")[0]}
                      </span>
                      {item.is_starred && <IconStarFilled size={12} className="text-amber-500" />}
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
                onClick={() => setLimit((n) => n + 35)}
                className="h-7 text-xs"
              >
                Carregar mais mensagens
              </Button>
            </div>
          )}
        </div>
      </section>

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
                aria-label="Voltar para lista do contato"
              >
                <IconArrowLeft size={18} />
                <span>Voltar para histórico</span>
              </button>
            </div>
          </div>
        )}
        <WebmailReadingPane
          thread={threadDetailQuery.data || null}
          loading={threadDetailQuery.isFetching}
          isListCollapsed={isListCollapsed}
          isSpamFolder={Boolean(selectedSummary?.folder_roles?.includes("junk"))}
          canGoPrevThread={threadNavigation.canGoPrevThread}
          canGoNextThread={threadNavigation.canGoNextThread}
          loadingNextThread={threadNavigation.loadingNextBatch}
          entryMessage={threadNavigation.entryMessage}
          keyboardNavigationDisabled={keyboardNavigationDisabled}
          onGoPrevThread={threadNavigation.goPrevThread}
          onGoNextThread={threadNavigation.goNextThread}
          onToggleListCollapsed={onToggleListCollapsed}
          onReplyAction={onReplyAction}
          onMessageAction={(action, emailIds, senderEmails) => {
            if (selectedThreadRef) {
              onMessageAction(action, selectedThreadRef.accountId, emailIds, senderEmails);
              if (
                action === "archive" ||
                action === "spam" ||
                action === "not_spam" ||
                action === "trash"
              ) {
                threadNavigation.advanceAfterRemoval(
                  selectedThreadRef.accountId,
                  selectedThreadRef.threadId
                );
              }
            }
          }}
          onDownloadAttachment={(msgId, att) => {
            if (selectedThreadRef) {
              onDownloadAttachment(selectedThreadRef.accountId, msgId, att);
            }
          }}
          onSaveAttachmentToStorage={onSaveAttachmentToStorage}
          onOpenPersonModal={onOpenPersonModal}
          onNavigate={onNavigate}
        />
      </div>
    </div>
  );
};

export default WebmailContactHistorySection;
