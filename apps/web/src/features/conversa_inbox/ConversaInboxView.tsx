import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconAlertTriangle,
  IconBrandFacebook,
  IconBrandInstagram,
  IconBrandWhatsapp,
  IconCheck,
  IconClock,
  IconInbox,
  IconMessagePlus,
  IconPlus,
  IconRefresh,
  IconRobot,
  IconSend,
  IconTemplate,
  IconTrash,
  IconUser,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { EmptyState } from "@/components/ui/data-table-card";
import { PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import type { FeatureMetadata } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_inbox",
  appId: "conversa",
  slug: "caixa-de-entrada",
  aliases: ["inbox", "atendimento", "mensagens"],
  label: "Caixa de Entrada",
  icon: IconInbox,
  category: "addon",
  order: 10,
  showInSidebar: true,
};

interface ConversaContactItem {
  id: string;
  name: string;
  name_source: string;
  phone?: string | null;
  wa_identity: string;
  channel: string;
  ficha: Record<string, string>;
}

interface ConversaThreadItem {
  id: string;
  workspace_id: string;
  contact_id: string;
  contact_name: string;
  contact_wa_identity: string;
  contact_phone?: string | null;
  channel: string;
  status: string;
  unread_count: number;
  is_test: boolean;
  ai_paused: boolean;
  window_open: boolean;
  last_inbound_at?: string | null;
  last_message_at?: string | null;
  last_message_preview?: string | null;
}

interface ConversaThreadMessageItem {
  id: string;
  thread_id: string;
  direction: "inbound" | "outbound";
  sender_type: string;
  sender_name?: string | null;
  message_type: string;
  body: string;
  media_url?: string | null;
  media_mime_type?: string | null;
  template_name?: string | null;
  status: string;
  created_at: string;
}

interface ConversaTemplateItem {
  id: string;
  name: string;
  category: string;
  language: string;
  body_text: string;
  status: string;
}

const CHANNEL_FILTER_OPTIONS: SearchableOption[] = [
  { value: "all", label: "Todos os canais" },
  { value: "evolution", label: "WhatsApp (Evolution GO)" },
  { value: "whatsapp", label: "WhatsApp Cloud API (Meta)" },
  { value: "instagram", label: "Instagram Direct" },
  { value: "messenger", label: "Facebook Messenger" },
];

const CHANNEL_CREATE_OPTIONS: SearchableOption[] = [
  { value: "evolution", label: "WhatsApp (Evolution GO)" },
  { value: "whatsapp", label: "WhatsApp Cloud API (Meta)" },
  { value: "instagram", label: "Instagram Direct" },
  { value: "messenger", label: "Facebook Messenger" },
];

function renderChannelIcon(channel: string) {
  if (channel === "instagram") {
    return <IconBrandInstagram className="h-4 w-4 text-pink-600 shrink-0" />;
  }
  if (channel === "messenger") {
    return <IconBrandFacebook className="h-4 w-4 text-blue-600 shrink-0" />;
  }
  return <IconBrandWhatsapp className="h-4 w-4 text-emerald-600 shrink-0" />;
}

function formatChannelLabel(channel: string): string {
  switch (channel) {
    case "whatsapp":
    case "whatsapp_cloud":
      return "WhatsApp Cloud";
    case "evolution":
      return "WhatsApp Evolution";
    case "instagram":
      return "Instagram Direct";
    case "messenger":
      return "Messenger";
    default:
      return channel;
  }
}

export const ConversaInboxView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();

  const [threads, setThreads] = useState<ConversaThreadItem[]>([]);
  const [contacts, setContacts] = useState<ConversaContactItem[]>([]);
  const [templates, setTemplates] = useState<ConversaTemplateItem[]>([]);
  const [selectedThreadId, setSelectedThreadId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ConversaThreadMessageItem[]>([]);
  const [loadingThreads, setLoadingThreads] = useState(false);
  const [loadingMessages, setLoadingMessages] = useState(false);

  // Filters
  const [searchQuery, setSearchQuery] = useState("");
  const [channelFilter, setChannelFilter] = useState("all");
  const [includeTests, setIncludeTests] = useState(false);

  // Message composer
  const [draftText, setDraftText] = useState("");
  const [selectedTemplateId, setSelectedTemplateId] = useState("");
  const [sendingMsg, setSendingMsg] = useState(false);
  const [composerError, setComposerError] = useState<string | null>(null);

  // Simulate inbound modal / drawer inline
  const [showInboundForm, setShowInboundForm] = useState(false);
  const [inboundChannel, setInboundChannel] = useState("evolution");
  const [inboundPhone, setInboundPhone] = useState("");
  const [inboundPushName, setInboundPushName] = useState("");
  const [inboundContent, setInboundContent] = useState("");

  // New Ficha field
  const [newFichaKey, setNewFichaKey] = useState("");
  const [newFichaValue, setNewFichaValue] = useState("");
  const [savingFicha, setSavingFicha] = useState(false);

  const fetchInboxData = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoadingThreads(true);
    try {
      const params = new URLSearchParams();
      if (channelFilter !== "all") params.set("channel", channelFilter);
      if (includeTests) params.set("include_tests", "true");

      const [threadsRes, contactsRes, templatesRes] = await Promise.all([
        AXIOS_INSTANCE.get<ConversaThreadItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads?${params.toString()}`
        ),
        AXIOS_INSTANCE.get<ConversaContactItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/contacts`
        ),
        AXIOS_INSTANCE.get<ConversaTemplateItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/templates`
        ),
      ]);
      setThreads(threadsRes.data);
      setContacts(contactsRes.data);
      setTemplates(templatesRes.data);

      if (!selectedThreadId && threadsRes.data.length > 0) {
        setSelectedThreadId(threadsRes.data[0].id);
      }
    } catch (err) {
      console.error("Erro ao carregar Caixa de Entrada:", err);
    } finally {
      setLoadingThreads(false);
    }
  }, [activeWorkspace, channelFilter, includeTests, selectedThreadId]);

  useEffect(() => {
    fetchInboxData();
  }, [fetchInboxData]);

  const fetchThreadMessages = useCallback(
    async (threadId: string) => {
      if (!activeWorkspace) return;
      setLoadingMessages(true);
      try {
        const res = await AXIOS_INSTANCE.get<ConversaThreadMessageItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${threadId}/messages`
        );
        setMessages(res.data);
      } catch (err) {
        console.error("Erro ao carregar mensagens da conversa:", err);
      } finally {
        setLoadingMessages(false);
      }
    },
    [activeWorkspace]
  );

  useEffect(() => {
    if (selectedThreadId) {
      fetchThreadMessages(selectedThreadId);
    } else {
      setMessages([]);
    }
  }, [selectedThreadId, fetchThreadMessages]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      fetchInboxData();
      if (selectedThreadId) {
        fetchThreadMessages(selectedThreadId);
      }
    }, 5000);
    return () => window.clearInterval(timer);
  }, [fetchInboxData, fetchThreadMessages, selectedThreadId]);

  const filteredThreads = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return threads;
    return threads.filter(
      (t) =>
        t.contact_name.toLowerCase().includes(q) ||
        (t.contact_phone && t.contact_phone.toLowerCase().includes(q)) ||
        (t.last_message_preview && t.last_message_preview.toLowerCase().includes(q))
    );
  }, [threads, searchQuery]);

  const activeThread = useMemo(
    () => threads.find((t) => t.id === selectedThreadId) || null,
    [threads, selectedThreadId]
  );

  const activeContact = useMemo(
    () =>
      activeThread
        ? contacts.find((c) => c.id === activeThread.contact_id) || null
        : null,
    [activeThread, contacts]
  );

  const templateOptions: SearchableOption[] = useMemo(
    () =>
      templates.map((tpl) => ({
        value: tpl.id,
        label: `${tpl.name} (${tpl.language})`,
      })),
    [templates]
  );

  const handleSendTextMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !activeThread || !draftText.trim()) return;
    setSendingMsg(true);
    setComposerError(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${activeThread.id}/messages`,
        {
          body: draftText.trim(),
          message_type: "text",
        }
      );
      setDraftText("");
      await fetchThreadMessages(activeThread.id);
      await fetchInboxData();
    } catch (err: any) {
      const apiMsg =
        err?.response?.data?.message ||
        err?.response?.data?.error?.message ||
        "Não foi possível enviar a mensagem.";
      setComposerError(apiMsg);
    } finally {
      setSendingMsg(false);
    }
  };

  const handleSendTemplateMessage = async () => {
    if (!activeWorkspace || !activeThread || !selectedTemplateId) return;
    const tpl = templates.find((t) => t.id === selectedTemplateId);
    if (!tpl) return;
    setSendingMsg(true);
    setComposerError(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${activeThread.id}/messages`,
        {
          body: tpl.body_text,
          message_type: "template",
          template_name: tpl.name,
        }
      );
      setSelectedTemplateId("");
      await fetchThreadMessages(activeThread.id);
      await fetchInboxData();
    } catch (err: any) {
      setComposerError(
        err?.response?.data?.error?.message || "Falha ao disparar modelo HSM."
      );
    } finally {
      setSendingMsg(false);
    }
  };

  const handleSimulateInbound = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !inboundPhone.trim() || !inboundContent.trim()) return;
    setSendingMsg(true);
    try {
      const res = await AXIOS_INSTANCE.post<ConversaThreadMessageItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/inbound`,
        {
          channel: inboundChannel,
          wa_identity: inboundPhone.trim(),
          phone: inboundPhone.trim(),
          profile_name: inboundPushName.trim() || undefined,
          body: inboundContent.trim(),
        }
      );
      setShowInboundForm(false);
      setInboundPhone("");
      setInboundPushName("");
      setInboundContent("");
      await fetchInboxData();
      setSelectedThreadId(res.data.thread_id);
      await fetchThreadMessages(res.data.thread_id);
    } catch (err) {
      console.error("Erro ao ingerir mensagem inbound:", err);
    } finally {
      setSendingMsg(false);
    }
  };

  const handleToggleAiPaused = async (checked: boolean) => {
    if (!activeWorkspace || !activeThread) return;
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${activeThread.id}`,
        { ai_paused: checked }
      );
      await fetchInboxData();
    } catch (err) {
      console.error("Erro ao alternar pausa da IA:", err);
    }
  };

  const handleMarkResolved = async () => {
    if (!activeWorkspace || !activeThread) return;
    const nextStatus = activeThread.status === "resolved" ? "open" : "resolved";
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads/${activeThread.id}`,
        { status: nextStatus, mark_as_read: true }
      );
      await fetchInboxData();
    } catch (err) {
      console.error("Erro ao atualizar status da conversa:", err);
    }
  };

  const handleAddFichaField = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !activeContact || !newFichaKey.trim()) return;
    setSavingFicha(true);
    try {
      await AXIOS_INSTANCE.put(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/contacts/${activeContact.id}/ficha`,
        {
          ficha: {
            [newFichaKey.trim()]: newFichaValue.trim(),
          },
        }
      );
      setNewFichaKey("");
      setNewFichaValue("");
      await fetchInboxData();
    } catch (err) {
      console.error("Erro ao atualizar ficha:", err);
    } finally {
      setSavingFicha(false);
    }
  };

  const handleRemoveFichaField = async (key: string) => {
    if (!activeWorkspace || !activeContact) return;
    setSavingFicha(true);
    try {
      await AXIOS_INSTANCE.put(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/contacts/${activeContact.id}/ficha`,
        {
          ficha: {
            [key]: null,
          },
        }
      );
      await fetchInboxData();
    } catch (err) {
      console.error("Erro ao remover campo da ficha:", err);
    } finally {
      setSavingFicha(false);
    }
  };

  if (!activeWorkspace) {
    return (
      <div className="p-8 text-center text-sm text-muted-foreground">
        Selecione um workspace para acessar a Caixa de Entrada.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Caixa de Entrada"
        subtitle="Atendimento omnichannel 1:1 com janela de 24h e ficha."
        actions={
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setShowInboundForm((prev) => !prev)}
            >
              <IconMessagePlus className="mr-1.5 h-4 w-4" />
              Receber / Simular Inbound
            </Button>
            <Button variant="outline" size="sm" onClick={fetchInboxData}>
              <IconRefresh className="mr-1.5 h-4 w-4" />
              Atualizar
            </Button>
          </div>
        }
      />

      {showInboundForm && (
        <Card className="border-primary/30 bg-primary/5">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">
              Ingerir Mensagem Inbound (Abre Janela de 24h)
            </CardTitle>
            <CardDescription className="text-xs">
              Simule ou registre uma mensagem recebida de um cliente para testar a janela de 24h e a proteção de nome do contato.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={handleSimulateInbound}
              className="grid grid-cols-1 gap-3 md:grid-cols-5"
            >
              <div>
                <SearchableSelect
                  options={CHANNEL_CREATE_OPTIONS}
                  value={inboundChannel}
                  onChange={setInboundChannel}
                  placeholder="Canal"
                />
              </div>
              <div>
                <ClearableInput
                  placeholder="Telefone / WA Identity (ex: 5511999998888)"
                  value={inboundPhone}
                  onChange={(e) => setInboundPhone(e.target.value)}
                  onClear={() => setInboundPhone("")}
                />
              </div>
              <div>
                <ClearableInput
                  placeholder="Push Name (opcional)"
                  value={inboundPushName}
                  onChange={(e) => setInboundPushName(e.target.value)}
                  onClear={() => setInboundPushName("")}
                />
              </div>
              <div>
                <ClearableInput
                  placeholder="Mensagem do cliente..."
                  value={inboundContent}
                  onChange={(e) => setInboundContent(e.target.value)}
                  onClear={() => setInboundContent("")}
                />
              </div>
              <div className="flex items-center gap-2">
                <Button type="submit" size="sm" disabled={sendingMsg}>
                  <IconSend className="mr-1.5 h-4 w-4" />
                  Registrar Inbound
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Coluna 1: Lista de Conversas */}
        <Card className="lg:col-span-4 flex flex-col">
          <CardHeader className="space-y-3 pb-3 border-b border-border/60">
            <div className="flex items-center justify-between">
              <CardTitle className="text-sm font-semibold">
                Conversas ({filteredThreads.length})
              </CardTitle>
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <span>Incluir testes</span>
                <Switch
                  checked={includeTests}
                  onCheckedChange={setIncludeTests}
                  aria-label="Incluir conversas de teste"
                />
              </div>
            </div>

            <ClearableInput
              placeholder="Buscar por nome, telefone ou trecho..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onClear={() => setSearchQuery("")}
            />

            <SearchableSelect
              options={CHANNEL_FILTER_OPTIONS}
              value={channelFilter}
              onChange={setChannelFilter}
              placeholder="Filtrar canal"
            />
          </CardHeader>

          <CardContent className="p-0 flex-1 overflow-y-auto max-h-[560px] divide-y divide-border/60">
            {loadingThreads && filteredThreads.length === 0 ? (
              <div className="p-6 text-center text-xs text-muted-foreground">
                Carregando conversas...
              </div>
            ) : filteredThreads.length === 0 ? (
              <EmptyState
                icon={<IconInbox className="h-5 w-5" />}
                title="Nenhuma conversa encontrada"
                description="Use o botão 'Receber / Simular Inbound' acima para iniciar um atendimento."
              />
            ) : (
              filteredThreads.map((t) => {
                const isSelected = t.id === selectedThreadId;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setSelectedThreadId(t.id)}
                    className={`w-full text-left p-3.5 transition-colors flex items-start gap-3 ${
                      isSelected
                        ? "bg-primary/8 border-l-2 border-l-primary"
                        : "hover:bg-muted/40"
                    }`}
                  >
                    <div className="mt-0.5">{renderChannelIcon(t.channel)}</div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-sm text-foreground truncate">
                          {t.contact_name}
                        </span>
                        <span
                          className={`text-[11px] font-medium ${
                            t.window_open
                              ? "text-emerald-600 dark:text-emerald-400"
                              : "text-amber-600 dark:text-amber-400"
                          }`}
                        >
                          {t.window_open ? "24h aberta" : "24h fechada"}
                        </span>
                      </div>
                      <p className="text-xs text-muted-foreground truncate mt-0.5">
                        {t.last_message_preview || "Sem mensagens ainda"}
                      </p>
                      <div className="flex items-center justify-between mt-1.5 text-[11px] text-muted-foreground">
                        <span>{formatChannelLabel(t.channel)}</span>
                        {t.unread_count > 0 && (
                          <span className="font-semibold text-primary">
                            {t.unread_count} não lida(s)
                          </span>
                        )}
                      </div>
                    </div>
                  </button>
                );
              })
            )}
          </CardContent>
        </Card>

        {/* Coluna 2: Timeline de Mensagens & Composer */}
        <Card className="lg:col-span-5 flex flex-col">
          {!activeThread ? (
            <CardContent className="p-12 text-center text-sm text-muted-foreground">
              Selecione uma conversa à esquerda para visualizar o histórico e responder.
            </CardContent>
          ) : (
            <>
              <CardHeader className="pb-3 border-b border-border/60 flex flex-row items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    {renderChannelIcon(activeThread.channel)}
                    <CardTitle className="text-sm font-semibold truncate">
                      {activeThread.contact_name}
                    </CardTitle>
                  </div>
                  <CardDescription className="text-xs mt-0.5">
                    {activeThread.contact_phone || activeThread.contact_wa_identity} ·{" "}
                    {activeThread.window_open
                      ? "Janela 24h ativa"
                      : "Fora da janela de 24h (exige HSM)"}
                  </CardDescription>
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                    <IconRobot className="h-3.5 w-3.5" />
                    <span>Pausar IA</span>
                    <Switch
                      checked={activeThread.ai_paused}
                      onCheckedChange={handleToggleAiPaused}
                      aria-label="Pausar Agente IA nesta conversa"
                    />
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={handleMarkResolved}
                  >
                    <IconCheck className="mr-1 h-3.5 w-3.5" />
                    {activeThread.status === "resolved" ? "Reabrir" : "Resolver"}
                  </Button>
                </div>
              </CardHeader>

              <CardContent className="flex-1 overflow-y-auto max-h-[420px] p-4 space-y-3 bg-muted/15">
                {loadingMessages ? (
                  <div className="text-center text-xs text-muted-foreground py-8">
                    Carregando mensagens...
                  </div>
                ) : messages.length === 0 ? (
                  <div className="text-center text-xs text-muted-foreground py-8">
                    Nenhuma mensagem registrada nesta conversa.
                  </div>
                ) : (
                  messages.map((m) => {
                    const isOutbound = m.direction === "outbound";
                    return (
                      <div
                        key={m.id}
                        className={`flex ${
                          isOutbound ? "justify-end" : "justify-start"
                        }`}
                      >
                        <div
                          className={`max-w-[82%] rounded-xl px-3.5 py-2.5 text-xs space-y-1 ${
                            isOutbound
                              ? "bg-primary text-primary-foreground"
                              : "bg-card border border-border text-foreground"
                          }`}
                        >
                          {m.message_type === "template" && (
                            <div className="flex items-center gap-1 text-[10px] opacity-85 font-semibold">
                              <IconTemplate className="h-3 w-3" />
                              <span>HSM: {m.template_name || "template"}</span>
                            </div>
                          )}
                          {m.media_url && m.message_type === "audio" && (
                            <audio controls src={m.media_url} className="max-w-full h-8 my-1" />
                          )}
                          {m.media_url && m.message_type === "image" && (
                            <img
                              src={m.media_url}
                              alt={m.body}
                              className="max-h-56 rounded-lg object-cover my-1"
                            />
                          )}
                          {m.media_url && m.message_type === "video" && (
                            <video controls src={m.media_url} className="max-h-56 rounded-lg my-1" />
                          )}
                          {m.media_url && m.message_type === "document" && (
                            <a
                              href={m.media_url}
                              target="_blank"
                              rel="noreferrer"
                              className="underline font-medium block my-1"
                            >
                              Baixar anexo ({m.body})
                            </a>
                          )}
                          <p className="whitespace-pre-wrap leading-relaxed">
                            {m.body}
                          </p>
                          <div className="text-[10px] opacity-70 text-right">
                            {new Date(m.created_at).toLocaleTimeString("pt-BR", {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}
                          </div>
                        </div>
                      </div>
                    );
                  })
                )}
              </CardContent>

              <div className="p-3.5 border-t border-border/60 space-y-3">
                {composerError && (
                  <div className="flex items-center gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                    <IconAlertTriangle className="h-4 w-4 shrink-0" />
                    <span>{composerError}</span>
                  </div>
                )}

                {!activeThread.window_open ? (
                  <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 space-y-2.5">
                    <div className="flex items-center gap-2 text-xs font-medium text-amber-700 dark:text-amber-300">
                      <IconClock className="h-4 w-4 shrink-0" />
                      <span>
                        Janela de 24h fechada. Envie um Modelo HSM aprovado para retomar o contato.
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="flex-1">
                        <SearchableSelect
                          options={templateOptions}
                          value={selectedTemplateId}
                          onChange={setSelectedTemplateId}
                          placeholder="Selecionar modelo HSM aprovado..."
                        />
                      </div>
                      <Button
                        size="sm"
                        disabled={!selectedTemplateId || sendingMsg}
                        onClick={handleSendTemplateMessage}
                      >
                        <IconTemplate className="mr-1.5 h-4 w-4" />
                        Disparar HSM
                      </Button>
                    </div>
                  </div>
                ) : (
                  <form
                    onSubmit={handleSendTextMessage}
                    className="flex items-center gap-2"
                  >
                    <div className="flex-1">
                      <ClearableInput
                        placeholder="Digite sua mensagem (Janela de 24h ativa)..."
                        value={draftText}
                        onChange={(e) => setDraftText(e.target.value)}
                        onClear={() => setDraftText("")}
                      />
                    </div>
                    <Button
                      type="submit"
                      size="sm"
                      disabled={!draftText.trim() || sendingMsg}
                    >
                      <IconSend className="mr-1.5 h-4 w-4" />
                      Enviar
                    </Button>
                  </form>
                )}
              </div>
            </>
          )}
        </Card>

        {/* Coluna 3: Ficha de Qualificação & Identidade do Contato */}
        <Card className="lg:col-span-3">
          <CardHeader className="pb-3 border-b border-border/60">
            <div className="flex items-center gap-2">
              <IconUser className="h-4 w-4 text-primary" />
              <CardTitle className="text-sm font-semibold">
                Ficha de Qualificação
              </CardTitle>
            </div>
            <CardDescription className="text-xs">
              Dados estruturados extraídos pelo operador ou Agente IA (merge JSONB).
            </CardDescription>
          </CardHeader>

          <CardContent className="p-4 space-y-4">
            {!activeContact ? (
              <div className="text-xs text-muted-foreground text-center py-6">
                Selecione uma conversa para inspecionar a ficha do contato.
              </div>
            ) : (
              <>
                <div className="rounded-lg border border-border/60 bg-muted/20 p-3 space-y-1 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground">Nome:</span>
                    <span className="font-medium text-foreground">
                      {activeContact.name}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-muted-foreground">Origem do nome:</span>
                    <span className="font-mono text-[11px] text-foreground">
                      {activeContact.name_source}
                    </span>
                  </div>
                  {activeContact.wa_identity && (
                    <div className="flex items-center justify-between">
                      <span className="text-muted-foreground">WA Identity:</span>
                      <span className="font-mono text-[11px] text-foreground truncate max-w-[140px]">
                        {activeContact.wa_identity}
                      </span>
                    </div>
                  )}
                </div>

                <div className="space-y-2">
                  <div className="text-xs font-semibold text-foreground">
                    Campos Qualificados ({Object.keys(activeContact.ficha || {}).length})
                  </div>
                  {Object.keys(activeContact.ficha || {}).length === 0 ? (
                    <p className="text-xs text-muted-foreground">
                      Nenhum atributo registrado na ficha ainda.
                    </p>
                  ) : (
                    <div className="divide-y divide-border/60 rounded-lg border border-border/60">
                      {Object.entries(activeContact.ficha).map(([k, v]) => (
                        <div
                          key={k}
                          className="flex items-center justify-between px-3 py-2 text-xs gap-2"
                        >
                          <div className="min-w-0">
                            <span className="font-semibold text-foreground">
                              {k}:
                            </span>{" "}
                            <span className="text-muted-foreground">{String(v)}</span>
                          </div>
                          <button
                            type="button"
                            onClick={() => handleRemoveFichaField(k)}
                            disabled={savingFicha}
                            className="text-muted-foreground hover:text-destructive transition-colors p-1"
                            title="Remover atributo"
                          >
                            <IconTrash className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <form onSubmit={handleAddFichaField} className="space-y-2 pt-2 border-t border-border/60">
                  <div className="text-xs font-semibold text-foreground">
                    Adicionar / Atualizar Atributo
                  </div>
                  <ClearableInput
                    placeholder="Chave (ex: interesse)"
                    value={newFichaKey}
                    onChange={(e) => setNewFichaKey(e.target.value)}
                    onClear={() => setNewFichaKey("")}
                  />
                  <ClearableInput
                    placeholder="Valor (ex: Implante)"
                    value={newFichaValue}
                    onChange={(e) => setNewFichaValue(e.target.value)}
                    onClear={() => setNewFichaValue("")}
                  />
                  <Button
                    type="submit"
                    size="sm"
                    className="w-full"
                    disabled={!newFichaKey.trim() || savingFicha}
                  >
                    <IconPlus className="mr-1.5 h-3.5 w-3.5" />
                    Salvar na Ficha
                  </Button>
                </form>
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
};
export default ConversaInboxView;
