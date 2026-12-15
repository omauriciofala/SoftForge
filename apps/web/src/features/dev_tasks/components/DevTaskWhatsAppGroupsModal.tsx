import React, { useEffect, useMemo, useState } from "react";
import {
  IconAlertTriangle,
  IconBrandWhatsapp,
  IconCheck,
  IconEdit,
  IconPlus,
  IconRefresh,
  IconRobot,
  IconSend,
  IconTrash,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import {
  DEV_TASK_WA_DEFAULT_EVENTS,
  DEV_TASK_WA_EVENT_OPTIONS,
  type DevTaskWhatsAppGroup,
  useAiAssistantsForAgentic,
  useAvailableWhatsAppGroups,
  useCreateDevTaskWhatsAppGroup,
  useDeleteDevTaskWhatsAppGroup,
  useDevTaskWhatsAppGroups,
  useTestDevTaskWhatsAppGroup,
  useUpdateDevTaskWhatsAppGroup,
  useWhatsAppInstancesForAgentic,
} from "@/features/dev_tasks/whatsappGroupsApi";
import { cn } from "@/lib/utils";

export interface DevTaskWhatsAppGroupsModalProps {
  open: boolean;
  onClose: () => void;
  workspaceId: string;
  workspaceName?: string;
}

function extractApiError(err: unknown, fallback: string): string {
  if (typeof err === "object" && err !== null) {
    const resp = (
      err as {
        response?: {
          data?: {
            message?: unknown;
            detail?: unknown;
            error?: { message?: unknown };
          };
        };
      }
    ).response;
    const raw = resp?.data?.message ?? resp?.data?.detail ?? resp?.data?.error?.message;
    if (typeof raw === "string" && raw.trim()) return raw.trim();
  }
  return fallback;
}

export const DevTaskWhatsAppGroupsModal: React.FC<DevTaskWhatsAppGroupsModalProps> = ({
  open,
  onClose,
  workspaceId,
  workspaceName,
}) => {
  const groupsQuery = useDevTaskWhatsAppGroups(workspaceId, open);
  const instancesQuery = useWhatsAppInstancesForAgentic(workspaceId, open);
  const assistantsQuery = useAiAssistantsForAgentic(workspaceId, open);

  const createMutation = useCreateDevTaskWhatsAppGroup(workspaceId);
  const updateMutation = useUpdateDevTaskWhatsAppGroup(workspaceId);
  const deleteMutation = useDeleteDevTaskWhatsAppGroup(workspaceId);
  const testMutation = useTestDevTaskWhatsAppGroup(workspaceId);

  const [editingGroupId, setEditingGroupId] = useState<string | null>(null);
  const [isFormOpen, setIsFormOpen] = useState(false);

  const [instanceId, setInstanceId] = useState("");
  const [groupJid, setGroupJid] = useState("");
  const [groupName, setGroupName] = useState("");
  const [assistantId, setAssistantId] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [notifyEvents, setNotifyEvents] = useState<string[]>([...DEV_TASK_WA_DEFAULT_EVENTS]);
  const [allowedPhonesText, setAllowedPhonesText] = useState("");
  const [memoryWindowSize, setMemoryWindowSize] = useState("12");

  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [testingGroupId, setTestingGroupId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  const availableGroupsQuery = useAvailableWhatsAppGroups(
    workspaceId,
    instanceId,
    open && isFormOpen && Boolean(instanceId)
  );

  const instances = useMemo(() => instancesQuery.data ?? [], [instancesQuery.data]);
  const assistants = useMemo(() => assistantsQuery.data ?? [], [assistantsQuery.data]);
  const groups = useMemo(() => groupsQuery.data ?? [], [groupsQuery.data]);
  const availableGroups = useMemo(
    () => availableGroupsQuery.data ?? [],
    [availableGroupsQuery.data]
  );

  const hasAgenticInstance = useMemo(
    () => instances.some((inst) => Boolean(inst.enable_agentic)),
    [instances]
  );

  const instanceOptions = useMemo<SearchableOption[]>(
    () =>
      instances.map((inst) => ({
        value: inst.id,
        label: inst.name,
        subtitle: `${inst.enable_agentic ? "Agêntico ativo" : "Agêntico desligado"} · ${inst.status}`,
      })),
    [instances]
  );

  const assistantOptions = useMemo<SearchableOption[]>(
    () => [
      {
        value: "",
        label: "Assistente padrão do workspace",
        subtitle: "Usa o assistente padrão ou orquestrador nativo",
      },
      ...assistants.map((asst) => ({
        value: asst.id,
        label: asst.name,
        subtitle: asst.is_default ? "Padrão" : asst.slug,
      })),
    ],
    [assistants]
  );

  const availableGroupOptions = useMemo<SearchableOption[]>(
    () =>
      availableGroups.map((g) => ({
        value: g.jid,
        label: g.name || g.jid,
        subtitle: g.already_registered ? `${g.jid} (já cadastrado)` : g.jid,
      })),
    [availableGroups]
  );

  useEffect(() => {
    if (!open) {
      setIsFormOpen(false);
      setEditingGroupId(null);
      setConfirmDeleteId(null);
      setFeedback(null);
    }
  }, [open]);

  const resetFormForCreate = () => {
    const preferredInst = instances.find((i) => i.enable_agentic) || instances[0];
    setEditingGroupId(null);
    setInstanceId(preferredInst?.id || "");
    setGroupJid("");
    setGroupName("");
    setAssistantId("");
    setIsActive(true);
    setNotifyEvents([...DEV_TASK_WA_DEFAULT_EVENTS]);
    setAllowedPhonesText("");
    setMemoryWindowSize("12");
    setFeedback(null);
    setIsFormOpen(true);
  };

  const openEditForm = (grp: DevTaskWhatsAppGroup) => {
    setEditingGroupId(grp.id);
    setInstanceId(grp.instance_id);
    setGroupJid(grp.group_jid);
    setGroupName(grp.group_name);
    setAssistantId(grp.assistant_id || "");
    setIsActive(grp.is_active);
    setNotifyEvents(
      Array.isArray(grp.notify_events) && grp.notify_events.length > 0
        ? grp.notify_events
        : [...DEV_TASK_WA_DEFAULT_EVENTS]
    );
    setAllowedPhonesText((grp.allowed_sender_phones || []).join(", "));
    setMemoryWindowSize(String(grp.memory_window_size || 12));
    setFeedback(null);
    setIsFormOpen(true);
  };

  const handleToggleEvent = (eventKey: string, enabled: boolean) => {
    setNotifyEvents((prev) => {
      if (enabled) {
        return prev.includes(eventKey) ? prev : [...prev, eventKey];
      }
      return prev.filter((item) => item !== eventKey);
    });
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedback(null);

    const cleanJid = groupJid.trim().toLowerCase();
    if (!instanceId) {
      setFeedback({ type: "error", text: "Selecione uma instância WhatsApp." });
      return;
    }
    if (!cleanJid.endsWith("@g.us")) {
      setFeedback({
        type: "error",
        text: "Informe um JID de grupo WhatsApp válido terminado em @g.us.",
      });
      return;
    }

    const phones = allowedPhonesText
      .split(/[,\n;]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    const parsedWindow = Math.max(4, Math.min(30, Number(memoryWindowSize) || 12));

    try {
      if (editingGroupId) {
        await updateMutation.mutateAsync({
          groupId: editingGroupId,
          payload: {
            instance_id: instanceId,
            group_jid: cleanJid,
            group_name: groupName.trim() || cleanJid,
            assistant_id: assistantId || null,
            clear_assistant: !assistantId,
            is_active: isActive,
            notify_events: notifyEvents,
            allowed_sender_phones: phones,
            memory_window_size: parsedWindow,
          },
        });
        setFeedback({ type: "success", text: "Grupo WhatsApp atualizado com sucesso." });
      } else {
        await createMutation.mutateAsync({
          instance_id: instanceId,
          group_jid: cleanJid,
          group_name: groupName.trim() || cleanJid,
          assistant_id: assistantId || null,
          is_active: isActive,
          notify_events: notifyEvents,
          allowed_sender_phones: phones,
          memory_window_size: parsedWindow,
        });
        setFeedback({ type: "success", text: "Grupo WhatsApp cadastrado com sucesso." });
      }
      setIsFormOpen(false);
      setEditingGroupId(null);
    } catch (err) {
      setFeedback({
        type: "error",
        text: extractApiError(err, "Não foi possível salvar o grupo WhatsApp."),
      });
    }
  };

  const handleQuickToggleActive = async (grp: DevTaskWhatsAppGroup, nextActive: boolean) => {
    setFeedback(null);
    try {
      await updateMutation.mutateAsync({
        groupId: grp.id,
        payload: { is_active: nextActive },
      });
    } catch (err) {
      setFeedback({
        type: "error",
        text: extractApiError(err, "Não foi possível alterar o status do grupo."),
      });
    }
  };

  const handleTestSend = async (grp: DevTaskWhatsAppGroup) => {
    setFeedback(null);
    setTestingGroupId(grp.id);
    try {
      const res = await testMutation.mutateAsync({ groupId: grp.id });
      setFeedback({
        type: res.ok ? "success" : "error",
        text: res.detail,
      });
    } catch (err) {
      setFeedback({
        type: "error",
        text: extractApiError(err, "Falha ao enviar mensagem de teste para o grupo."),
      });
    } finally {
      setTestingGroupId(null);
    }
  };

  const handleDelete = async (groupId: string) => {
    setFeedback(null);
    try {
      await deleteMutation.mutateAsync(groupId);
      setConfirmDeleteId(null);
      setFeedback({ type: "success", text: "Grupo removido das notificações agênticas." });
    } catch (err) {
      setFeedback({
        type: "error",
        text: extractApiError(err, "Não foi possível remover o grupo."),
      });
    }
  };

  const isSaving = createMutation.isPending || updateMutation.isPending;

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="xl"
      icon={<IconBrandWhatsapp size={18} />}
      title="Grupos WhatsApp do Agêntico"
      subtitle={
        workspaceName
          ? `Notificações proativas e comandos em linguagem natural em ${workspaceName}`
          : "Notificações proativas e comandos em linguagem natural para Tarefas de IA"
      }
      headerActions={
        !isFormOpen ? (
          <Button
            size="sm"
            onClick={resetFormForCreate}
            data-testid="wa-groups-new-btn"
            className="gap-1.5"
          >
            <IconPlus size={14} />
            <span>Adicionar Grupo</span>
          </Button>
        ) : undefined
      }
      footer={
        isFormOpen ? (
          <div className="flex items-center justify-end gap-2 w-full">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                setIsFormOpen(false);
                setEditingGroupId(null);
              }}
              disabled={isSaving}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="dev-task-wa-group-form"
              size="sm"
              disabled={isSaving}
              data-testid="wa-groups-save-btn"
              className="gap-1.5"
            >
              <IconCheck size={14} />
              <span>{isSaving ? "Salvando..." : "Salvar"}</span>
            </Button>
          </div>
        ) : (
          <div className="flex items-center justify-between w-full text-xs text-muted-foreground">
            <span>{groups.length} grupo(s) configurado(s)</span>
            <Button type="button" variant="outline" size="sm" onClick={onClose}>
              Fechar
            </Button>
          </div>
        )
      }
    >
      <div className="space-y-4" data-testid="dev-task-whatsapp-groups-modal">
        {!instancesQuery.isLoading && !hasAgenticInstance && (
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-foreground flex items-start gap-2.5">
            <IconAlertTriangle size={16} className="text-amber-600 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <div className="font-semibold">
                Nenhuma instância WhatsApp com objetivo Agêntico ativado
              </div>
              <p className="text-muted-foreground">
                Ative a opção <strong>3. Agêntico</strong> na sua instância em{" "}
                <a
                  href="/crm/wpp/whatsapp"
                  className="text-primary underline font-medium"
                >
                  CRM → WhatsApp
                </a>{" "}
                para que o motor receba mensagens e envie notificações automáticas.
              </p>
            </div>
          </div>
        )}

        {feedback && (
          <div
            role="status"
            className={cn(
              "rounded-lg border px-3 py-2 text-xs font-medium",
              feedback.type === "success"
                ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                : "border-destructive/40 bg-destructive/10 text-destructive"
            )}
          >
            {feedback.text}
          </div>
        )}

        {isFormOpen ? (
          <form
            id="dev-task-wa-group-form"
            onSubmit={handleSave}
            className="space-y-4"
            data-testid="wa-groups-form"
          >
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-foreground block">
                  Instância WhatsApp
                </label>
                <SearchableSelect
                  options={instanceOptions}
                  value={instanceId}
                  onChange={(val) => setInstanceId(val)}
                  placeholder="Selecione a instância..."
                  searchPlaceholder="Filtrar instância..."
                  clearable={false}
                />
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-foreground block">
                  Assistente de IA
                </label>
                <SearchableSelect
                  options={assistantOptions}
                  value={assistantId}
                  onChange={(val) => setAssistantId(val)}
                  placeholder="Assistente padrão do workspace"
                  searchPlaceholder="Filtrar assistente..."
                  clearable={false}
                />
              </div>
            </div>

            {instanceId && (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <label className="text-xs font-semibold text-foreground">
                    Descobrir Grupo da Instância (opcional)
                  </label>
                  <button
                    type="button"
                    onClick={() => availableGroupsQuery.refetch()}
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-primary hover:underline"
                  >
                    <IconRefresh size={12} />
                    <span>Atualizar lista</span>
                  </button>
                </div>
                <SearchableSelect
                  options={availableGroupOptions}
                  value={groupJid}
                  onChange={(val) => {
                    if (!val) return;
                    setGroupJid(val);
                    const found = availableGroups.find((g) => g.jid === val);
                    if (found && (!groupName.trim() || groupName === groupJid)) {
                      setGroupName(found.name);
                    }
                  }}
                  placeholder={
                    availableGroupsQuery.isLoading
                      ? "Carregando grupos da instância..."
                      : "Selecione um grupo conhecido ou digite o JID abaixo"
                  }
                  searchPlaceholder="Pesquisar por nome ou JID (@g.us)..."
                  emptyMessage="Nenhum grupo encontrado no gateway; informe o JID manualmente abaixo."
                />
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <label
                  htmlFor="wa-group-jid-input"
                  className="text-xs font-semibold text-foreground block"
                >
                  JID do Grupo (@g.us)
                </label>
                <ClearableInput
                  id="wa-group-jid-input"
                  value={groupJid}
                  onChange={(e) => setGroupJid(e.target.value)}
                  onClear={() => setGroupJid("")}
                  placeholder="120363433607041146@g.us"
                  data-testid="wa-group-jid-input"
                />
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="wa-group-name-input"
                  className="text-xs font-semibold text-foreground block"
                >
                  Nome de Identificação
                </label>
                <ClearableInput
                  id="wa-group-name-input"
                  value={groupName}
                  onChange={(e) => setGroupName(e.target.value)}
                  onClear={() => setGroupName("")}
                  placeholder="Ex.: Operação Agêntico SoftForge"
                  data-testid="wa-group-name-input"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="space-y-1.5">
                <label
                  htmlFor="wa-group-whitelist-input"
                  className="text-xs font-semibold text-foreground block"
                >
                  Whitelist de Telefones Autorizados (opcional)
                </label>
                <ClearableInput
                  id="wa-group-whitelist-input"
                  value={allowedPhonesText}
                  onChange={(e) => setAllowedPhonesText(e.target.value)}
                  onClear={() => setAllowedPhonesText("")}
                  placeholder="Vazio = qualquer participante do grupo (ex.: 5511999999999)"
                />
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="wa-group-memory-input"
                  className="text-xs font-semibold text-foreground block"
                >
                  Janela de Memória (4 a 30 mensagens)
                </label>
                <ClearableInput
                  id="wa-group-memory-input"
                  type="number"
                  min={4}
                  max={30}
                  value={memoryWindowSize}
                  onChange={(e) => setMemoryWindowSize(e.target.value)}
                  onClear={() => setMemoryWindowSize("12")}
                />
              </div>
            </div>

            <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-2.5">
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-xs font-semibold text-foreground">
                    Notificações Proativas por Estágio
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    Marcos de decisão ficam ativos por padrão; personalize abaixo para este grupo.
                  </p>
                </div>
                <Switch
                  checked={isActive}
                  onCheckedChange={setIsActive}
                  label="Grupo ativo"
                  size="sm"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
                {DEV_TASK_WA_EVENT_OPTIONS.map((ev) => (
                  <div
                    key={ev.key}
                    className="rounded-md border border-border bg-background px-2.5 py-2"
                  >
                    <Switch
                      size="sm"
                      checked={notifyEvents.includes(ev.key)}
                      onCheckedChange={(checked) => handleToggleEvent(ev.key, checked)}
                      label={ev.label}
                      description={ev.description}
                    />
                  </div>
                ))}
              </div>
            </div>
          </form>
        ) : groupsQuery.isLoading ? (
          <div className="py-10 text-center text-xs text-muted-foreground">
            Carregando grupos WhatsApp configurados...
          </div>
        ) : groups.length === 0 ? (
          <div className="rounded-lg border border-dashed border-border p-8 text-center space-y-3">
            <div className="h-10 w-10 rounded-full bg-primary/10 text-primary flex items-center justify-center mx-auto">
              <IconBrandWhatsapp size={20} />
            </div>
            <div className="space-y-1">
              <div className="text-sm font-semibold text-foreground">
                Nenhum grupo WhatsApp cadastrado
              </div>
              <p className="text-xs text-muted-foreground max-w-md mx-auto">
                Cadastre um grupo dedicado (`@g.us`) para receber notificações automáticas de
                planos, homologações e bloqueios, além de controlar tarefas por texto ou áudio.
              </p>
            </div>
            <Button size="sm" onClick={resetFormForCreate} className="gap-1.5">
              <IconPlus size={14} />
              <span>Adicionar Primeiro Grupo</span>
            </Button>
          </div>
        ) : (
          <div className="space-y-2.5">
            {groups.map((grp) => (
              <div
                key={grp.id}
                data-testid={`wa-group-card-${grp.group_jid}`}
                className="rounded-lg border border-border bg-background p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-sm font-semibold text-foreground truncate">
                      {grp.group_name}
                    </span>
                    <span className="font-mono text-[11px] text-muted-foreground">
                      {grp.group_jid}
                    </span>
                  </div>
                  <div className="flex items-center gap-3 flex-wrap text-[11px] text-muted-foreground">
                    <span>
                      Instância:{" "}
                      <strong className="text-foreground font-medium">
                        {grp.instance_name || grp.instance_id}
                      </strong>
                      {grp.instance_enable_agentic === false ? " (Agêntico desligado)" : ""}
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <IconRobot size={12} />
                      {grp.assistant_name || "Assistente padrão"}
                    </span>
                    <span>{(grp.notify_events || []).length} evento(s) ativo(s)</span>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <Switch
                    size="sm"
                    checked={grp.is_active}
                    onCheckedChange={(val) => handleQuickToggleActive(grp, val)}
                    aria-label={`Ativar grupo ${grp.group_name}`}
                  />
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => handleTestSend(grp)}
                    disabled={testingGroupId === grp.id}
                    data-testid={`wa-group-test-btn-${grp.id}`}
                    className="gap-1"
                  >
                    <IconSend size={13} />
                    <span>{testingGroupId === grp.id ? "Enviando..." : "Testar envio"}</span>
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => openEditForm(grp)}
                    aria-label={`Editar grupo ${grp.group_name}`}
                  >
                    <IconEdit size={13} />
                  </Button>
                  {confirmDeleteId === grp.id ? (
                    <Button
                      type="button"
                      size="sm"
                      variant="destructive"
                      onClick={() => handleDelete(grp.id)}
                      disabled={deleteMutation.isPending}
                    >
                      Confirmar
                    </Button>
                  ) : (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => setConfirmDeleteId(grp.id)}
                      aria-label={`Excluir grupo ${grp.group_name}`}
                    >
                      <IconTrash size={13} />
                    </Button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </Modal>
  );
};
