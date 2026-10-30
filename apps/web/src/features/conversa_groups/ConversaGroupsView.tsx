import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBrandWhatsapp,
  IconPlus,
  IconRefresh,
  IconSend,
  IconUsersGroup,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { EmptyState } from "@/components/ui/data-table-card";
import { PageHeader } from "@/components/ui/page-header";
import { Switch } from "@/components/ui/switch";
import type { FeatureMetadata } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_groups",
  appId: "conversa",
  slug: "grupos",
  aliases: ["groups", "grupos-whatsapp"],
  label: "Grupos",
  icon: IconUsersGroup,
  category: "addon",
  order: 20,
  showInSidebar: true,
};

interface ConversaGroupItem {
  id: string;
  workspace_id: string;
  group_jid: string;
  instance_name: string;
  subject: string;
  description?: string | null;
  participant_count: number;
  is_monitored: boolean;
  unread_count: number;
  last_message_at?: string | null;
  last_message_preview?: string | null;
}

interface ConversaGroupMessageItem {
  id: string;
  group_id: string;
  sender_jid: string;
  sender_name: string;
  sender_phone?: string | null;
  direction: "inbound" | "outbound";
  message_type: string;
  body: string;
  media_url?: string | null;
  created_at: string;
}

export const ConversaGroupsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();

  const [groups, setGroups] = useState<ConversaGroupItem[]>([]);
  const [selectedGroupId, setSelectedGroupId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ConversaGroupMessageItem[]>([]);
  const [loadingGroups, setLoadingGroups] = useState(false);
  const [loadingMessages, setLoadingMessages] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [monitoredOnly, setMonitoredOnly] = useState(false);

  // Create group form
  const [showCreateGroup, setShowCreateGroup] = useState(false);
  const [newGroupJid, setNewGroupJid] = useState("");
  const [newInstanceName, setNewInstanceName] = useState("principal");
  const [newSubject, setNewSubject] = useState("");
  const [newParticipantsCount, setNewParticipantsCount] = useState("12");

  // Send message form
  const [senderName, setSenderName] = useState("Operador");
  const [draftContent, setDraftContent] = useState("");
  const [isFromMe, setIsFromMe] = useState(true);
  const [sending, setSending] = useState(false);

  const fetchGroups = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoadingGroups(true);
    try {
      const params = new URLSearchParams();
      if (monitoredOnly) params.set("monitored_only", "true");
      const res = await AXIOS_INSTANCE.get<ConversaGroupItem[]>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups?${params.toString()}`
      );
      setGroups(res.data);
      if (!selectedGroupId && res.data.length > 0) {
        setSelectedGroupId(res.data[0].id);
      }
    } catch (err) {
      console.error("Erro ao carregar grupos de WhatsApp:", err);
    } finally {
      setLoadingGroups(false);
    }
  }, [activeWorkspace, monitoredOnly, selectedGroupId]);

  useEffect(() => {
    fetchGroups();
  }, [fetchGroups]);

  const fetchGroupMessages = useCallback(
    async (groupId: string) => {
      if (!activeWorkspace) return;
      setLoadingMessages(true);
      try {
        const res = await AXIOS_INSTANCE.get<ConversaGroupMessageItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${groupId}/messages`
        );
        setMessages(res.data);
      } catch (err) {
        console.error("Erro ao carregar mensagens do grupo:", err);
      } finally {
        setLoadingMessages(false);
      }
    },
    [activeWorkspace]
  );

  useEffect(() => {
    if (selectedGroupId) {
      fetchGroupMessages(selectedGroupId);
    } else {
      setMessages([]);
    }
  }, [selectedGroupId, fetchGroupMessages]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      fetchGroups();
      if (selectedGroupId) {
        fetchGroupMessages(selectedGroupId);
      }
    }, 5000);
    return () => window.clearInterval(timer);
  }, [fetchGroups, fetchGroupMessages, selectedGroupId]);

  const filteredGroups = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return groups;
    return groups.filter(
      (g) =>
        g.subject.toLowerCase().includes(q) ||
        g.group_jid.toLowerCase().includes(q) ||
        g.instance_name.toLowerCase().includes(q)
    );
  }, [groups, searchQuery]);

  const activeGroup = useMemo(
    () => groups.find((g) => g.id === selectedGroupId) || null,
    [groups, selectedGroupId]
  );

  const handleCreateGroup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !newGroupJid.trim() || !newSubject.trim()) return;
    setSending(true);
    try {
      const jid = newGroupJid.includes("@g.us")
        ? newGroupJid.trim()
        : `${newGroupJid.trim()}@g.us`;
      const res = await AXIOS_INSTANCE.post<ConversaGroupItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups`,
        {
          group_jid: jid,
          instance_name: newInstanceName.trim() || "principal",
          subject: newSubject.trim(),
          participant_count: Number(newParticipantsCount) || 1,
          is_monitored: true,
        }
      );
      setShowCreateGroup(false);
      setNewGroupJid("");
      setNewSubject("");
      await fetchGroups();
      setSelectedGroupId(res.data.id);
    } catch (err) {
      console.error("Erro ao cadastrar grupo:", err);
    } finally {
      setSending(false);
    }
  };

  const handleToggleMonitored = async (group: ConversaGroupItem, checked: boolean) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${group.id}`,
        { is_monitored: checked }
      );
      await fetchGroups();
    } catch (err) {
      console.error("Erro ao atualizar monitoramento do grupo:", err);
    }
  };

  const handleSendGroupMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !activeGroup || !draftContent.trim()) return;
    setSending(true);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/groups/${activeGroup.id}/messages`,
        {
          sender_name: senderName.trim() || "Operador",
          body: draftContent.trim(),
          direction: isFromMe ? "outbound" : "inbound",
        }
      );
      setDraftContent("");
      await fetchGroupMessages(activeGroup.id);
      await fetchGroups();
    } catch (err) {
      console.error("Erro ao registrar mensagem no grupo:", err);
    } finally {
      setSending(false);
    }
  };

  if (!activeWorkspace) {
    return (
      <div className="p-8 text-center text-sm text-muted-foreground">
        Selecione um workspace para gerenciar os Grupos de WhatsApp.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Grupos de WhatsApp"
        subtitle="Monitoramento e histórico de grupos (@g.us) por instância."
        actions={
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setShowCreateGroup((prev) => !prev)}
            >
              <IconPlus className="mr-1.5 h-4 w-4" />
              Cadastrar Grupo
            </Button>
            <Button variant="outline" size="sm" onClick={fetchGroups}>
              <IconRefresh className="mr-1.5 h-4 w-4" />
              Atualizar
            </Button>
          </div>
        }
      />

      {showCreateGroup && (
        <Card className="border-primary/30 bg-primary/5">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">Vincular Grupo de WhatsApp (@g.us)</CardTitle>
            <CardDescription className="text-xs">
              Adicione um grupo da instância Evolution GO para acompanhar mensagens separadamente da Caixa de Entrada 1:1.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={handleCreateGroup}
              className="grid grid-cols-1 gap-3 md:grid-cols-5"
            >
              <ClearableInput
                placeholder="Assunto do grupo (ex: VIP Clientes)"
                value={newSubject}
                onChange={(e) => setNewSubject(e.target.value)}
                onClear={() => setNewSubject("")}
              />
              <ClearableInput
                placeholder="JID (ex: 12036304958@g.us)"
                value={newGroupJid}
                onChange={(e) => setNewGroupJid(e.target.value)}
                onClear={() => setNewGroupJid("")}
              />
              <ClearableInput
                placeholder="Instância (ex: comercial)"
                value={newInstanceName}
                onChange={(e) => setNewInstanceName(e.target.value)}
                onClear={() => setNewInstanceName("")}
              />
              <ClearableInput
                placeholder="Participantes"
                value={newParticipantsCount}
                onChange={(e) => setNewParticipantsCount(e.target.value)}
                onClear={() => setNewParticipantsCount("")}
              />
              <Button type="submit" size="sm" disabled={sending}>
                <IconPlus className="mr-1.5 h-4 w-4" />
                Salvar Grupo
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Lista de Grupos */}
        <Card className="lg:col-span-5 flex flex-col">
          <CardHeader className="space-y-3 pb-3 border-b border-border/60">
            <div className="flex items-center justify-between">
              <CardTitle className="text-sm font-semibold">
                Grupos ({filteredGroups.length})
              </CardTitle>
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <span>Apenas monitorados</span>
                <Switch
                  checked={monitoredOnly}
                  onCheckedChange={setMonitoredOnly}
                  aria-label="Filtrar apenas grupos monitorados"
                />
              </div>
            </div>

            <ClearableInput
              placeholder="Buscar por assunto, JID ou instância..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onClear={() => setSearchQuery("")}
            />
          </CardHeader>

          <CardContent className="p-0 flex-1 overflow-y-auto max-h-[540px] divide-y divide-border/60">
            {loadingGroups && filteredGroups.length === 0 ? (
              <div className="p-6 text-center text-xs text-muted-foreground">
                Carregando grupos...
              </div>
            ) : filteredGroups.length === 0 ? (
              <EmptyState
                icon={<IconUsersGroup className="h-5 w-5" />}
                title="Nenhum grupo registrado"
                description="Clique em 'Cadastrar Grupo' para vincular um grupo de WhatsApp."
              />
            ) : (
              filteredGroups.map((g) => {
                const isSelected = g.id === selectedGroupId;
                return (
                  <div
                    key={g.id}
                    onClick={() => setSelectedGroupId(g.id)}
                    className={`p-3.5 transition-colors cursor-pointer flex items-start justify-between gap-3 ${
                      isSelected
                        ? "bg-primary/8 border-l-2 border-l-primary"
                        : "hover:bg-muted/40"
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <IconBrandWhatsapp className="h-4 w-4 text-emerald-600 shrink-0" />
                        <span className="font-medium text-sm text-foreground truncate">
                          {g.subject}
                        </span>
                      </div>
                      <p className="text-xs text-muted-foreground truncate mt-0.5">
                        {g.last_message_preview || g.group_jid}
                      </p>
                      <div className="flex items-center gap-3 mt-1.5 text-[11px] text-muted-foreground">
                        <span>Instância: {g.instance_name}</span>
                        <span>{g.participant_count} membros</span>
                      </div>
                    </div>

                    <div
                      className="flex items-center gap-1.5 text-xs text-muted-foreground shrink-0"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <span className="text-[11px]">Ativo</span>
                      <Switch
                        checked={g.is_monitored}
                        onCheckedChange={(checked) =>
                          handleToggleMonitored(g, checked)
                        }
                        aria-label={`Monitorar grupo ${g.subject}`}
                      />
                    </div>
                  </div>
                );
              })
            )}
          </CardContent>
        </Card>

        {/* Mensagens do Grupo */}
        <Card className="lg:col-span-7 flex flex-col">
          {!activeGroup ? (
            <CardContent className="p-12 text-center text-sm text-muted-foreground">
              Selecione um grupo à esquerda para acompanhar os participantes e mensagens.
            </CardContent>
          ) : (
            <>
              <CardHeader className="pb-3 border-b border-border/60">
                <CardTitle className="text-sm font-semibold">
                  {activeGroup.subject}
                </CardTitle>
                <CardDescription className="text-xs">
                  JID: {activeGroup.group_jid} · Instância: {activeGroup.instance_name} ·{" "}
                  {activeGroup.participant_count} participantes
                </CardDescription>
              </CardHeader>

              <CardContent className="flex-1 overflow-y-auto max-h-[420px] p-4 space-y-3 bg-muted/15">
                {loadingMessages ? (
                  <div className="text-center text-xs text-muted-foreground py-8">
                    Carregando mensagens do grupo...
                  </div>
                ) : messages.length === 0 ? (
                  <div className="text-center text-xs text-muted-foreground py-8">
                    Nenhuma mensagem neste grupo ainda.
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
                          <div className="font-semibold text-[11px] opacity-85">
                            {m.sender_name}
                          </div>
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

              <div className="p-3.5 border-t border-border/60">
                <form
                  onSubmit={handleSendGroupMessage}
                  className="grid grid-cols-1 gap-2 md:grid-cols-12 items-center"
                >
                  <div className="md:col-span-3">
                    <ClearableInput
                      placeholder="Autor"
                      value={senderName}
                      onChange={(e) => setSenderName(e.target.value)}
                      onClear={() => setSenderName("")}
                    />
                  </div>
                  <div className="md:col-span-5">
                    <ClearableInput
                      placeholder="Mensagem no grupo..."
                      value={draftContent}
                      onChange={(e) => setDraftContent(e.target.value)}
                      onClear={() => setDraftContent("")}
                    />
                  </div>
                  <div className="md:col-span-2 flex items-center gap-1.5 text-xs text-muted-foreground">
                    <Switch
                      checked={isFromMe}
                      onCheckedChange={setIsFromMe}
                      aria-label="Enviado pela equipe"
                    />
                    <span>Equipe</span>
                  </div>
                  <div className="md:col-span-2">
                    <Button
                      type="submit"
                      size="sm"
                      className="w-full"
                      disabled={!draftContent.trim() || sending}
                    >
                      <IconSend className="mr-1.5 h-4 w-4" />
                      Enviar
                    </Button>
                  </div>
                </form>
              </div>
            </>
          )}
        </Card>
      </div>
    </div>
  );
};
export default ConversaGroupsView;
