import React, { useCallback, useEffect, useState } from "react";
import {
  IconAdjustmentsHorizontal,
  IconCheck,
  IconExternalLink,
  IconLock,
  IconRefresh,
  IconSettings,
  IconShieldCheck,
  IconUsers,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { Button } from "./button";
import { ClearableInput } from "./clearable-input";
import { Switch } from "./switch";

export interface SlicePermissionFlags {
  view: boolean;
  create: boolean;
  edit: boolean;
  delete: boolean;
  manage: boolean;
}

export interface SliceRolePermissionEntry {
  role_key: string;
  role_name: string;
  base_role: "owner" | "admin" | "member" | "viewer";
  is_system: boolean;
  permissions: SlicePermissionFlags;
}

export interface WorkspaceSliceSettingsData {
  workspace_id: string;
  slice_id: string;
  is_enabled: boolean;
  audit_mutations: boolean;
  emit_webhooks: boolean;
  custom_params: Record<string, any>;
  role_permissions: SliceRolePermissionEntry[];
}

interface SliceParamPresetField {
  key: string;
  label: string;
  description: string;
  type: "boolean" | "text" | "number";
  defaultValue: boolean | string | number;
}

const SLICE_PARAM_PRESETS: Record<string, SliceParamPresetField[]> = {
  ai_chat: [
    {
      key: "allow_personal_api_key_override",
      label: "Permitir Chave de API Individual por Usuário",
      description: "Autoriza membros a configurarem chave própria sobrescrevendo a global.",
      type: "boolean",
      defaultValue: true,
    },
    {
      key: "default_rag_enabled",
      label: "Ativar Consulta RAG por Padrão",
      description: "Inicia o seletor de Base de Conhecimento ativo em novas conversas.",
      type: "boolean",
      defaultValue: true,
    },
  ],
  projects: [
    {
      key: "default_task_priority",
      label: "Prioridade Padrão de Novas Tarefas",
      description: "Valor inicial ao criar tarefas rápidas (low, medium, high, urgent).",
      type: "text",
      defaultValue: "medium",
    },
    {
      key: "require_project_description",
      label: "Exigir Descrição na Criação de Projeto",
      description: "Torna obrigatório o preenchimento de escopo ao criar projetos.",
      type: "boolean",
      defaultValue: false,
    },
  ],
  dev_tasks: [
    {
      key: "require_verification_command",
      label: "Exigir Comando de Verificação (Guardrail)",
      description: "Exige comando verify.py/pytest antes de concluir tarefas de agentes.",
      type: "boolean",
      defaultValue: true,
    },
  ],
  knowledge: [
    {
      key: "chunk_size_tokens",
      label: "Tamanho Padrão de Chunk RAG (Tokens)",
      description: "Quantidade de tokens por fragmento indexado no pgvector.",
      type: "number",
      defaultValue: 512,
    },
  ],
  whatsapp: [
    {
      key: "auto_archive_media",
      label: "Arquivar Mídias Automaticamente em /var/repo",
      description: "Persiste anexos e áudios recebidos no repositório do Workspace.",
      type: "boolean",
      defaultValue: true,
    },
  ],
  billing: [
    {
      key: "pix_expiration_minutes",
      label: "Expiração do QR Code Pix (Minutos)",
      description: "Tempo de validade padrão para cobranças Pix geradas no Workspace.",
      type: "number",
      defaultValue: 60,
    },
  ],
  audit: [
    {
      key: "retention_days",
      label: "Período de Retenção de Logs (Dias)",
      description: "Tempo de preservação das trilhas de auditoria do tenant.",
      type: "number",
      defaultValue: 365,
    },
  ],
  webhooks: [
    {
      key: "max_retry_attempts",
      label: "Máximo de Tentativas de Reenvio (Retries)",
      description: "Número de retentativas automáticas em caso de falha HTTP 5xx.",
      type: "number",
      defaultValue: 3,
    },
  ],
  apikeys: [
    {
      key: "default_expiration_days",
      label: "Validade Padrão de Novas Chaves (Dias)",
      description: "Prazo sugerido para rotação de chaves M2M do Workspace.",
      type: "number",
      defaultValue: 90,
    },
  ],
  members: [
    {
      key: "invite_expiration_days",
      label: "Validade Padrão de Convites (Dias)",
      description: "Prazo de expiração dos links de convite enviados por e-mail.",
      type: "number",
      defaultValue: 7,
    },
    {
      key: "default_invite_role",
      label: "Papel Inicial Padrão em Novos Convites",
      description: "Cargo sugerido ao abrir o formulário de convite (member, viewer, admin).",
      type: "text",
      defaultValue: "member",
    },
  ],
  storage: [
    {
      key: "max_upload_size_mb",
      label: "Limite Máximo por Arquivo (MB)",
      description: "Tamanho máximo permitido para upload de anexos neste Workspace.",
      type: "number",
      defaultValue: 50,
    },
  ],
};

export interface SliceSettingsDrawerProps {
  open: boolean;
  onClose: () => void;
  sliceId: string;
  sliceLabel: string;
  sliceSlug: string;
  customSlot?: React.ReactNode;
}

export const SliceSettingsDrawer: React.FC<SliceSettingsDrawerProps> = ({
  open,
  onClose,
  sliceId,
  sliceLabel,
  sliceSlug,
  customSlot,
}) => {
  const { activeWorkspace } = useWorkspaces();
  const { navigate } = useRouter();

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  const [isEnabled, setIsEnabled] = useState(true);
  const [auditMutations, setAuditMutations] = useState(true);
  const [emitWebhooks, setEmitWebhooks] = useState(true);
  const [customParams, setCustomParams] = useState<Record<string, any>>({});
  const [rolePermissions, setRolePermissions] = useState<SliceRolePermissionEntry[]>([]);

  const loadSettings = useCallback(async () => {
    if (!activeWorkspace || !sliceId) return;
    setLoading(true);
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.get<WorkspaceSliceSettingsData>(
        `/api/v1/workspaces/${activeWorkspace.id}/slices/${sliceId}/settings`
      );
      const data = res.data;
      setIsEnabled(data.is_enabled);
      setAuditMutations(data.audit_mutations);
      setEmitWebhooks(data.emit_webhooks);

      const presets = SLICE_PARAM_PRESETS[sliceId] || [];
      const mergedParams: Record<string, any> = { ...(data.custom_params || {}) };
      for (const p of presets) {
        if (mergedParams[p.key] === undefined) {
          mergedParams[p.key] = p.defaultValue;
        }
      }
      setCustomParams(mergedParams);
      setRolePermissions(data.role_permissions || []);
    } catch (err) {
      console.error("Erro ao carregar configurações do slice:", err);
      setFeedback({
        type: "error",
        text: "Não foi possível carregar as configurações deste slice.",
      });
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, sliceId]);

  useEffect(() => {
    if (open) {
      loadSettings();
    }
  }, [open, loadSettings]);

  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, onClose]);

  if (!open || !activeWorkspace) return null;

  const handleTogglePermission = (
    roleKey: string,
    permKey: keyof SlicePermissionFlags
  ) => {
    if (roleKey === "owner") return;
    setRolePermissions((prev) =>
      prev.map((entry) => {
        if (entry.role_key !== roleKey) return entry;
        const nextVal = !entry.permissions[permKey];
        const nextPerms = { ...entry.permissions, [permKey]: nextVal };
        // Se ativar create/edit/delete/manage, garante view=true
        if (nextVal && permKey !== "view") {
          nextPerms.view = true;
        }
        // Se desativar view, desativa as demais ações daquele módulo
        if (!nextVal && permKey === "view") {
          nextPerms.create = false;
          nextPerms.edit = false;
          nextPerms.delete = false;
          nextPerms.manage = false;
        }
        return {
          ...entry,
          permissions: nextPerms,
        };
      })
    );
  };

  const handleSave = async () => {
    if (!activeWorkspace) return;
    setSaving(true);
    setFeedback(null);
    try {
      const permsPayload: Record<string, SlicePermissionFlags> = {};
      for (const entry of rolePermissions) {
        if (entry.role_key !== "owner") {
          permsPayload[entry.role_key] = entry.permissions;
        }
      }

      const res = await AXIOS_INSTANCE.put<WorkspaceSliceSettingsData>(
        `/api/v1/workspaces/${activeWorkspace.id}/slices/${sliceId}/settings`,
        {
          is_enabled: isEnabled,
          audit_mutations: auditMutations,
          emit_webhooks: emitWebhooks,
          custom_params: customParams,
          role_permissions: permsPayload,
        }
      );

      setRolePermissions(res.data.role_permissions || []);
      setFeedback({
        type: "success",
        text: "Configurações e permissões do módulo salvas com sucesso!",
      });

      if (typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent("softforge:slice-settings-updated", {
            detail: { sliceId, isEnabled: res.data.is_enabled },
          })
        );
      }
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Erro ao salvar configurações do slice.",
      });
    } finally {
      setSaving(false);
    }
  };

  const presetFields = SLICE_PARAM_PRESETS[sliceId] || [];

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Configurações do Slice ${sliceLabel}`}
      className="fixed inset-0 z-50 flex justify-end"
    >
      {/* Backdrop suave — fecha ao clicar fora */}
      <div
        className="fixed inset-0 bg-black/50 backdrop-blur-xs transition-opacity animate-in fade-in-0 duration-150"
        onClick={onClose}
      />

      {/* Painel do Drawer Lateral Direito Padronizado */}
      <aside className="relative z-10 w-full max-w-xl h-full bg-card text-card-foreground border-l border-border shadow-2xl flex flex-col animate-in slide-in-from-right duration-200">
        {/* Cabeçalho Fixo do Drawer */}
        <div className="p-4 border-b border-border bg-muted/20 shrink-0 space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs">
              <span className="inline-flex h-6 w-6 items-center justify-center rounded-md bg-primary/10 text-primary border border-primary/20">
                <IconSettings size={14} stroke={2} />
              </span>
              <span className="font-mono font-bold uppercase tracking-wider text-primary">
                Configurações do Slice · Owner
              </span>
              <span className="text-muted-foreground">•</span>
              <span className="font-mono text-muted-foreground">/{sliceSlug}</span>
            </div>

            <div className="flex items-center gap-1">
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={loadSettings}
                disabled={loading}
                className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground"
                title="Recarregar configurações"
              >
                <IconRefresh size={14} className={loading ? "animate-spin" : ""} />
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={onClose}
                className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground"
                title="Fechar Drawer (ESC)"
                aria-label="Fechar Drawer"
              >
                <IconX size={15} />
              </Button>
            </div>
          </div>

          <h2 className="text-base font-bold text-foreground leading-snug">
            {sliceLabel}{" "}
            <span className="font-mono text-xs font-normal text-muted-foreground">
              ({sliceId})
            </span>
          </h2>
          <p className="text-xs text-muted-foreground">
            Gerencie a visibilidade na Sidebar, as permissões por papel RBAC e os parâmetros
            operacionais deste módulo para o Workspace{" "}
            <strong className="text-foreground">{activeWorkspace.name}</strong>.
          </p>
        </div>

        {/* Corpo do Drawer */}
        <div className="flex-1 overflow-y-auto p-5 space-y-6 text-xs">
          {feedback && (
            <div
              className={`rounded-md border px-3.5 py-2.5 text-xs flex items-center justify-between gap-2 ${
                feedback.type === "success"
                  ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                  : "border-destructive/40 bg-destructive/10 text-destructive"
              }`}
            >
              <span>{feedback.text}</span>
              <button
                type="button"
                onClick={() => setFeedback(null)}
                className="opacity-70 hover:opacity-100"
              >
                <IconX size={13} />
              </button>
            </div>
          )}

          {/* Seção 1: Permissões Rápidas deste Slice por Papel RBAC */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <div className="font-bold uppercase tracking-wider text-[11px] text-muted-foreground flex items-center gap-1.5">
                <IconUsers size={14} className="text-primary" />
                <span>1. Permissões deste Módulo por Papel (RBAC)</span>
              </div>
              <button
                type="button"
                onClick={() => {
                  onClose();
                  navigate("/equipe/permissoes");
                }}
                className="inline-flex items-center gap-1 text-[11px] font-semibold text-primary hover:underline"
              >
                <span>Matriz Completa</span>
                <IconExternalLink size={12} />
              </button>
            </div>

            <div className="rounded-lg border border-border bg-card overflow-hidden">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border bg-muted/40 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                    <th className="py-2 px-3">Papel / Cargo</th>
                    <th className="py-2 px-2 text-center">Ver</th>
                    <th className="py-2 px-2 text-center">Criar</th>
                    <th className="py-2 px-2 text-center">Editar</th>
                    <th className="py-2 px-2 text-center">Excluir</th>
                    <th className="py-2 px-2 text-center">Gerir</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border text-xs">
                  {rolePermissions.map((entry) => {
                    const isOwnerRole = entry.role_key === "owner";
                    return (
                      <tr
                        key={entry.role_key}
                        className="hover:bg-muted/25 transition-colors"
                      >
                        <td className="py-2 px-3">
                          <div className="font-semibold text-foreground flex items-center gap-1.5">
                            <span>{entry.role_name}</span>
                            {isOwnerRole && (
                              <IconLock
                                size={12}
                                className="text-muted-foreground"
                                title="O papel Owner possui acesso total imutável"
                              />
                            )}
                          </div>
                          <div className="font-mono text-[10px] text-muted-foreground">
                            {entry.role_key} ·{" "}
                            {entry.is_system ? "Nativo" : `Base: ${entry.base_role}`}
                          </div>
                        </td>
                        {(
                          ["view", "create", "edit", "delete", "manage"] as Array<
                            keyof SlicePermissionFlags
                          >
                        ).map((permKey) => {
                          const checked = entry.permissions[permKey];
                          return (
                            <td key={permKey} className="py-2 px-2 text-center">
                              <input
                                type="checkbox"
                                checked={checked}
                                disabled={isOwnerRole}
                                onChange={() =>
                                  handleTogglePermission(entry.role_key, permKey)
                                }
                                aria-label={`${entry.role_name} - ${permKey}`}
                                className="h-4 w-4 rounded border-border text-primary focus:ring-primary cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed accent-primary"
                              />
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Seção 2: Parâmetros Específicos do Slice + Slot Customizável */}
          <div className="space-y-3 pt-2 border-t border-border">
            <div className="font-bold uppercase tracking-wider text-[11px] text-muted-foreground flex items-center gap-1.5">
              <IconAdjustmentsHorizontal size={14} className="text-primary" />
              <span>2. Parâmetros Operacionais do Slice ({sliceLabel})</span>
            </div>

            {customSlot && (
              <div className="rounded-lg border border-border bg-muted/20 p-3.5 space-y-3">
                {customSlot}
              </div>
            )}

            {presetFields.length > 0 ? (
              <div className="rounded-lg border border-border bg-card p-3.5 space-y-3.5">
                {presetFields.map((field) => {
                  const val =
                    customParams[field.key] !== undefined
                      ? customParams[field.key]
                      : field.defaultValue;

                  if (field.type === "boolean") {
                    return (
                      <div
                        key={field.key}
                        className="flex items-start justify-between gap-3"
                      >
                        <div className="space-y-0.5">
                          <div className="font-semibold text-foreground">{field.label}</div>
                          <div className="text-[11px] text-muted-foreground">
                            {field.description}
                          </div>
                        </div>
                        <Switch
                          checked={Boolean(val)}
                          onCheckedChange={(next) =>
                            setCustomParams((prev) => ({ ...prev, [field.key]: next }))
                          }
                        />
                      </div>
                    );
                  }

                  return (
                    <div key={field.key} className="space-y-1">
                      <label className="block font-semibold text-foreground">
                        {field.label}
                      </label>
                      <p className="text-[11px] text-muted-foreground">
                        {field.description}
                      </p>
                      <ClearableInput
                        value={String(val ?? "")}
                        onChange={(e) =>
                          setCustomParams((prev) => ({
                            ...prev,
                            [field.key]:
                              field.type === "number"
                                ? Number(e.target.value) || 0
                                : e.target.value,
                          }))
                        }
                        onClear={() =>
                          setCustomParams((prev) => ({
                            ...prev,
                            [field.key]: field.defaultValue,
                          }))
                        }
                        className="h-8 text-xs font-mono"
                      />
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="rounded-lg border border-border bg-muted/20 p-3 text-muted-foreground">
                Este módulo utiliza os parâmetros globais padrão do Workspace.
              </div>
            )}
          </div>

          {/* Seção 3: Visibilidade na Sidebar & Governança do Slice */}
          <div className="space-y-3 pt-2 border-t border-border">
            <div className="font-bold uppercase tracking-wider text-[11px] text-muted-foreground flex items-center gap-1.5">
              <IconShieldCheck size={14} className="text-primary" />
              <span>3. Visibilidade na Sidebar & Governança</span>
            </div>

            <div className="rounded-lg border border-border bg-card p-3.5 space-y-3.5">
              <div className="flex items-start justify-between gap-3">
                <div className="space-y-0.5">
                  <div className="font-semibold text-foreground">
                    Módulo Visível na Sidebar para a Equipe
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    Quando desativado, o módulo fica oculto na navegação para membros não-Owners.
                  </div>
                </div>
                <Switch checked={isEnabled} onCheckedChange={setIsEnabled} />
              </div>

              <div className="border-t border-border pt-3 flex items-start justify-between gap-3">
                <div className="space-y-0.5">
                  <div className="font-semibold text-foreground">
                    Auditoria Estrita de Mutações
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    Registra automaticamente eventos de escrita deste slice no módulo /auditoria.
                  </div>
                </div>
                <Switch checked={auditMutations} onCheckedChange={setAuditMutations} />
              </div>

              <div className="border-t border-border pt-3 flex items-start justify-between gap-3">
                <div className="space-y-0.5">
                  <div className="font-semibold text-foreground">
                    Emissão de Eventos para Webhooks
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    Notifica integrações externas configuradas em /webhooks sobre ações neste slice.
                  </div>
                </div>
                <Switch checked={emitWebhooks} onCheckedChange={setEmitWebhooks} />
              </div>
            </div>
          </div>
        </div>

        {/* Rodapé Fixo do Drawer */}
        <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-between gap-2 shrink-0">
          <span className="text-[11px] text-muted-foreground font-mono">
            ESC para fechar
          </span>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onClose}
              className="h-8 text-xs"
            >
              Cancelar
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={handleSave}
              disabled={saving || loading}
              className="h-8 text-xs gap-1.5"
            >
              <IconCheck size={15} stroke={2} />
              <span>{saving ? "Salvando..." : "Salvar Configurações"}</span>
            </Button>
          </div>
        </div>
      </aside>
    </div>
  );
};
