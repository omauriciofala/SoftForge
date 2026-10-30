import React, { useCallback, useEffect, useState } from "react";
import {
  IconAdjustmentsHorizontal,
  IconArrowDown,
  IconArrowRight,
  IconArrowUp,
  IconCheck,
  IconExternalLink,
  IconLayoutKanban,
  IconListDetails,
  IconLock,
  IconPlus,
  IconRefresh,
  IconSettings,
  IconShieldCheck,
  IconTrash,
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

export interface PipelineStageConfigItem {
  id: string;
  label: string;
  dotClass: string;
  kind?: "open" | "won" | "lost";
}

export interface SimpleCatalogOption {
  value: string;
  label: string;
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

export const DEFAULT_PIPELINE_STAGES: PipelineStageConfigItem[] = [
  { id: "novo", label: "Novo Lead", dotClass: "bg-sky-500", kind: "open" },
  { id: "qualificado", label: "Qualificado", dotClass: "bg-indigo-500", kind: "open" },
  { id: "agendado", label: "Agendado", dotClass: "bg-violet-500", kind: "open" },
  { id: "proposta", label: "Proposta", dotClass: "bg-amber-500", kind: "open" },
  { id: "ganho", label: "Ganho", dotClass: "bg-emerald-500", kind: "won" },
  { id: "perdido", label: "Perdido", dotClass: "bg-rose-500", kind: "lost" },
];

export const DEFAULT_PIPELINE_SOURCES: SimpleCatalogOption[] = [
  { value: "anuncio", label: "Anúncio (Meta CTWA)" },
  { value: "organico", label: "Orgânico" },
  { value: "referido", label: "Indicação / Referido" },
  { value: "conocido", label: "Relacionamento" },
  { value: "otro", label: "Outro" },
];

export const DEFAULT_LOSS_REASONS: string[] = [
  "Preço / Orçamento",
  "Sem retorno do contato",
  "Fechou com concorrente",
  "Fora de perfil / Sem interesse",
  "Adiado para outro momento",
];

const STAGE_DOT_PALETTE: { label: string; dotClass: string }[] = [
  { label: "Azul", dotClass: "bg-sky-500" },
  { label: "Índigo", dotClass: "bg-indigo-500" },
  { label: "Violeta", dotClass: "bg-violet-500" },
  { label: "Âmbar", dotClass: "bg-amber-500" },
  { label: "Verde", dotClass: "bg-emerald-500" },
  { label: "Rosa", dotClass: "bg-rose-500" },
];

interface AuxiliaryStringListDefinition {
  paramKey: string;
  title: string;
  description: string;
  placeholder: string;
  defaultItems: string[];
}

const SLICE_AUXILIARY_LISTS: Record<string, AuxiliaryStringListDefinition[]> = {
  conversa_pipeline: [
    {
      paramKey: "loss_reasons",
      title: "Motivos de Perda Padronizados",
      description: "Opções sugeridas ao mover uma oportunidade para a etapa Perdido.",
      placeholder: "Novo motivo de perda (ex: Sem orçamento)...",
      defaultItems: DEFAULT_LOSS_REASONS,
    },
  ],
  conversa_bookings: [
    {
      paramKey: "specialists",
      title: "Especialistas / Profissionais da Agenda",
      description: "Profissionais disponíveis para alocação de compromissos e validação anti-conflito.",
      placeholder: "Nome do especialista (ex: Dra. Ana Ribeiro)...",
      defaultItems: ["Especialista Principal", "Consultor Comercial"],
    },
    {
      paramKey: "service_types",
      title: "Tipos de Serviço / Atendimento",
      description: "Modelos rápidos de títulos de compromissos para agendamento.",
      placeholder: "Novo tipo de serviço (ex: Avaliação Inicial)...",
      defaultItems: ["Avaliação Inicial", "Reunião de Diagnóstico", "Retorno / Follow-up"],
    },
  ],
  conversa_contacts: [
    {
      paramKey: "ficha_fields",
      title: "Campos Sugeridos da Ficha de Qualificação",
      description: "Atributos padrão para preenchimento pelo operador ou Agente de IA na Ficha JSONB.",
      placeholder: "Nova chave da ficha (ex: interesse, cidade)...",
      defaultItems: ["interesse", "orcamento", "prazo", "cidade"],
    },
  ],
  projects: [
    {
      paramKey: "task_categories",
      title: "Categorias & Etiquetas de Projetos",
      description: "Classificações auxiliares para organização de tarefas no Workspace.",
      placeholder: "Nova categoria (ex: Infraestrutura, Comercial)...",
      defaultItems: ["Produto", "Operações", "Comercial", "Infraestrutura"],
    },
  ],
};

interface RelatedModuleCardLink {
  title: string;
  description: string;
  href: string;
}

const SLICE_RELATED_LINKS: Record<string, RelatedModuleCardLink[]> = {
  conversa_pipeline: [
    {
      title: "Contatos Omnichannel",
      description: "Gerenciar base de contatos e Fichas de Qualificação vinculadas aos Leads.",
      href: "/app/conversa/contatos",
    },
    {
      title: "Caixa de Entrada (Atendimento)",
      description: "Abrir conversas ativas 1:1 com os clientes do funil.",
      href: "/app/conversa/caixa-de-entrada",
    },
    {
      title: "Resultados & Funil Meta CAPI",
      description: "Inspecionar taxa de conversão por etapa e eventos ctwa_clid.",
      href: "/app/conversa/resultados",
    },
  ],
  conversa_bookings: [
    {
      title: "Pipeline de Vendas (Kanban)",
      description: "Acompanhar oportunidades agendadas no funil comercial.",
      href: "/app/conversa/pipeline",
    },
    {
      title: "Agente de IA & Qualificação",
      description: "Configurar instruções de agendamento automático do assistente.",
      href: "/app/conversa/agente",
    },
  ],
  conversa_contacts: [
    {
      title: "Pipeline de Vendas (Kanban)",
      description: "Visualizar oportunidades abertas para os contatos cadastrados.",
      href: "/app/conversa/pipeline",
    },
    {
      title: "Canais & Modelos HSM",
      description: "Gerenciar instâncias de WhatsApp e templates de retomada 24h.",
      href: "/app/conversa/canais",
    },
  ],
};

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

function slugifyIdentifier(raw: string): string {
  return raw
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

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

  // Modal Central de Permissões RBAC (separado do Drawer lateral)
  const [isPermissionsModalOpen, setIsPermissionsModalOpen] = useState(false);

  const [isEnabled, setIsEnabled] = useState(true);
  const [auditMutations, setAuditMutations] = useState(true);
  const [emitWebhooks, setEmitWebhooks] = useState(true);
  const [customParams, setCustomParams] = useState<Record<string, any>>({});
  const [rolePermissions, setRolePermissions] = useState<SliceRolePermissionEntry[]>([]);

  // Estados locais para criação rápida nos Cadastros Auxiliares
  const [newStageLabel, setNewStageLabel] = useState("");
  const [newStageColor, setNewStageColor] = useState("bg-sky-500");
  const [newStageKind, setNewStageKind] = useState<"open" | "won" | "lost">("open");
  const [newSourceLabel, setNewSourceLabel] = useState("");
  const [auxInputs, setAuxInputs] = useState<Record<string, string>>({});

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
      if (sliceId === "conversa_pipeline") {
        if (!Array.isArray(mergedParams.pipeline_stages) || mergedParams.pipeline_stages.length === 0) {
          mergedParams.pipeline_stages = DEFAULT_PIPELINE_STAGES;
        }
        if (!Array.isArray(mergedParams.lead_sources) || mergedParams.lead_sources.length === 0) {
          mergedParams.lead_sources = DEFAULT_PIPELINE_SOURCES;
        }
      }
      const auxDefs = SLICE_AUXILIARY_LISTS[sliceId] || [];
      for (const def of auxDefs) {
        if (!Array.isArray(mergedParams[def.paramKey])) {
          mergedParams[def.paramKey] = def.defaultItems;
        }
      }

      setCustomParams(mergedParams);
      setRolePermissions(data.role_permissions || []);
    } catch (err) {
      console.error("Erro ao carregar configurações do slice:", err);
      setFeedback({
        type: "error",
        text: "Não foi possível carregar as configurações deste módulo.",
      });
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, sliceId]);

  useEffect(() => {
    if (open) {
      loadSettings();
    } else {
      setIsPermissionsModalOpen(false);
    }
  }, [open, loadSettings]);

  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (isPermissionsModalOpen) {
          setIsPermissionsModalOpen(false);
        } else {
          onClose();
        }
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, isPermissionsModalOpen, onClose]);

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
        if (nextVal && permKey !== "view") {
          nextPerms.view = true;
        }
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

  // Manipuladores das Etapas do Pipeline (conversa_pipeline)
  const pipelineStages: PipelineStageConfigItem[] = Array.isArray(customParams.pipeline_stages)
    ? customParams.pipeline_stages
    : DEFAULT_PIPELINE_STAGES;

  const leadSources: SimpleCatalogOption[] = Array.isArray(customParams.lead_sources)
    ? customParams.lead_sources
    : DEFAULT_PIPELINE_SOURCES;

  const handleAddPipelineStage = () => {
    const label = newStageLabel.trim();
    if (!label) return;
    const idBase = slugifyIdentifier(label) || `etapa_${Date.now()}`;
    const uniqueId = pipelineStages.some((s) => s.id === idBase)
      ? `${idBase}_${pipelineStages.length + 1}`
      : idBase;
    const nextStages: PipelineStageConfigItem[] = [
      ...pipelineStages,
      {
        id: uniqueId,
        label,
        dotClass: newStageColor,
        kind: newStageKind,
      },
    ];
    setCustomParams((prev) => ({ ...prev, pipeline_stages: nextStages }));
    setNewStageLabel("");
  };

  const handleRenamePipelineStage = (stageId: string, nextLabel: string) => {
    const nextStages = pipelineStages.map((s) =>
      s.id === stageId ? { ...s, label: nextLabel } : s
    );
    setCustomParams((prev) => ({ ...prev, pipeline_stages: nextStages }));
  };

  const handleMovePipelineStage = (index: number, direction: -1 | 1) => {
    const targetIndex = index + direction;
    if (targetIndex < 0 || targetIndex >= pipelineStages.length) return;
    const nextStages = [...pipelineStages];
    const temp = nextStages[index];
    nextStages[index] = nextStages[targetIndex];
    nextStages[targetIndex] = temp;
    setCustomParams((prev) => ({ ...prev, pipeline_stages: nextStages }));
  };

  const handleDeletePipelineStage = (stageId: string) => {
    if (pipelineStages.length <= 1) return;
    const nextStages = pipelineStages.filter((s) => s.id !== stageId);
    setCustomParams((prev) => ({ ...prev, pipeline_stages: nextStages }));
  };

  const handleAddLeadSource = () => {
    const label = newSourceLabel.trim();
    if (!label) return;
    const val = slugifyIdentifier(label) || `origem_${Date.now()}`;
    if (leadSources.some((s) => s.value === val)) return;
    const nextSources = [...leadSources, { value: val, label }];
    setCustomParams((prev) => ({ ...prev, lead_sources: nextSources }));
    setNewSourceLabel("");
  };

  const handleDeleteLeadSource = (val: string) => {
    if (leadSources.length <= 1) return;
    const nextSources = leadSources.filter((s) => s.value !== val);
    setCustomParams((prev) => ({ ...prev, lead_sources: nextSources }));
  };

  const handleAddAuxItem = (paramKey: string, currentList: string[]) => {
    const raw = (auxInputs[paramKey] || "").trim();
    if (!raw || currentList.includes(raw)) return;
    setCustomParams((prev) => ({
      ...prev,
      [paramKey]: [...currentList, raw],
    }));
    setAuxInputs((prev) => ({ ...prev, [paramKey]: "" }));
  };

  const handleRemoveAuxItem = (paramKey: string, currentList: string[], item: string) => {
    setCustomParams((prev) => ({
      ...prev,
      [paramKey]: currentList.filter((x) => x !== item),
    }));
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
        text: "Cadastros auxiliares e configurações do módulo salvos com sucesso!",
      });

      if (typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent("softforge:slice-settings-updated", {
            detail: {
              sliceId,
              isEnabled: res.data.is_enabled,
              customParams: res.data.custom_params,
            },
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
          "Erro ao salvar configurações do módulo.",
      });
    } finally {
      setSaving(false);
    }
  };

  const presetFields = SLICE_PARAM_PRESETS[sliceId] || [];
  const auxDefinitions = SLICE_AUXILIARY_LISTS[sliceId] || [];
  const relatedLinks: RelatedModuleCardLink[] = [
    ...(SLICE_RELATED_LINKS[sliceId] || []),
    {
      title: "Trilha de Auditoria do Workspace",
      description: `Inspecionar eventos registrados por ações no módulo ${sliceLabel}.`,
      href: "/auditoria",
    },
  ];
  const activeRolesCount = rolePermissions.filter((r) => r.permissions.view).length;

  return (
    <>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Cadastros Auxiliares e Configurações de ${sliceLabel}`}
        className="fixed inset-0 z-50 flex justify-end"
      >
        {/* Backdrop suave — fecha ao clicar fora */}
        <div
          className="fixed inset-0 bg-black/50 backdrop-blur-xs transition-opacity animate-in fade-in-0 duration-150"
          onClick={onClose}
        />

        {/* Painel do Drawer Lateral Direito (Focado em Cadastros Auxiliares, Links e Parâmetros) */}
        <aside className="relative z-10 w-full max-w-xl h-full bg-card text-card-foreground border-l border-border shadow-2xl flex flex-col animate-in slide-in-from-right duration-200">
          {/* Cabeçalho Fixo do Drawer */}
          <div className="p-4 border-b border-border bg-muted/20 shrink-0 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs">
                <span className="inline-flex h-6 w-6 items-center justify-center rounded-md bg-primary/10 text-primary border border-primary/20">
                  <IconSettings size={14} stroke={2} />
                </span>
                <span className="font-mono font-bold uppercase tracking-wider text-primary">
                  Cadastros Auxiliares & Configurações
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
              Gerencie os cadastros auxiliares (etapas, categorias, opções), links rápidos e
              parâmetros operacionais deste módulo em{" "}
              <strong className="text-foreground">{activeWorkspace.name}</strong>.
            </p>
          </div>

          {/* Corpo Rolável do Drawer */}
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

            {/* ===============================================================
                SEÇÃO 1: CADASTROS AUXILIARES DO MÓDULO (Ex.: Etapas do Pipeline)
               =============================================================== */}
            {(sliceId === "conversa_pipeline" ||
              auxDefinitions.length > 0 ||
              Boolean(customSlot)) && (
              <div className="space-y-4">
                <div className="font-bold uppercase tracking-wider text-[11px] text-muted-foreground flex items-center gap-1.5">
                  <IconListDetails size={14} className="text-primary" />
                  <span>1. Cadastros Auxiliares do Módulo ({sliceLabel})</span>
                </div>

                {customSlot && (
                  <div className="rounded-lg border border-border bg-muted/20 p-3.5 space-y-3">
                    {customSlot}
                  </div>
                )}

                {/* Especial Pipeline: Gerenciador de Etapas do Funil (Colunas do Kanban) + Origens */}
                {sliceId === "conversa_pipeline" && (
                  <>
                    <div className="rounded-lg border border-border bg-card p-3.5 space-y-3">
                      <div className="flex items-center justify-between">
                        <div>
                          <div className="font-semibold text-foreground flex items-center gap-1.5">
                            <IconLayoutKanban size={14} className="text-primary" />
                            <span>Etapas do Funil (Colunas do Kanban)</span>
                          </div>
                          <p className="text-[11px] text-muted-foreground mt-0.5">
                            Adicione, renomeie ou reordene as etapas exibidas nas colunas do Pipeline.
                          </p>
                        </div>
                        <span className="font-mono text-[11px] text-muted-foreground">
                          {pipelineStages.length} etapas
                        </span>
                      </div>

                      <div className="space-y-2">
                        {pipelineStages.map((stg, idx) => (
                          <div
                            key={stg.id}
                            className="flex items-center gap-2 rounded-md border border-border/80 bg-muted/20 px-2.5 py-1.5"
                          >
                            <span
                              className={`h-2.5 w-2.5 rounded-full shrink-0 ${stg.dotClass || "bg-sky-500"}`}
                            />
                            <input
                              type="text"
                              value={stg.label}
                              onChange={(e) => handleRenamePipelineStage(stg.id, e.target.value)}
                              className="flex-1 min-w-0 bg-transparent text-xs font-medium text-foreground focus:outline-none focus:ring-1 focus:ring-primary rounded px-1.5 py-0.5"
                              aria-label={`Nome da etapa ${stg.label}`}
                            />
                            <span className="font-mono text-[10px] text-muted-foreground shrink-0">
                              {stg.kind === "won"
                                ? "ganho"
                                : stg.kind === "lost"
                                  ? "perdido"
                                  : "aberto"}
                            </span>
                            <div className="flex items-center gap-0.5 shrink-0">
                              <button
                                type="button"
                                onClick={() => handleMovePipelineStage(idx, -1)}
                                disabled={idx === 0}
                                title="Mover etapa para cima"
                                className="p-1 rounded text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-30"
                              >
                                <IconArrowUp size={13} />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleMovePipelineStage(idx, 1)}
                                disabled={idx === pipelineStages.length - 1}
                                title="Mover etapa para baixo"
                                className="p-1 rounded text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-30"
                              >
                                <IconArrowDown size={13} />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeletePipelineStage(stg.id)}
                                disabled={pipelineStages.length <= 1}
                                title="Remover etapa"
                                className="p-1 rounded text-muted-foreground hover:text-destructive disabled:opacity-30"
                              >
                                <IconTrash size={13} />
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>

                      {/* Adicionar Nova Etapa */}
                      <div className="pt-2 border-t border-border/60 space-y-2">
                        <div className="text-[11px] font-semibold text-foreground">
                          Adicionar Nova Etapa ao Kanban
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center">
                          <div className="sm:col-span-6">
                            <ClearableInput
                              placeholder="Nome da etapa (ex: Negociação)..."
                              value={newStageLabel}
                              onChange={(e) => setNewStageLabel(e.target.value)}
                              onClear={() => setNewStageLabel("")}
                              className="h-8 text-xs"
                            />
                          </div>
                          <div className="sm:col-span-3">
                            <select
                              value={newStageColor}
                              onChange={(e) => setNewStageColor(e.target.value)}
                              className="w-full h-8 rounded-md border border-border bg-background px-2 text-xs"
                              aria-label="Cor da etapa"
                            >
                              {STAGE_DOT_PALETTE.map((c) => (
                                <option key={c.dotClass} value={c.dotClass}>
                                  Cor: {c.label}
                                </option>
                              ))}
                            </select>
                          </div>
                          <div className="sm:col-span-3">
                            <select
                              value={newStageKind}
                              onChange={(e) =>
                                setNewStageKind(e.target.value as "open" | "won" | "lost")
                              }
                              className="w-full h-8 rounded-md border border-border bg-background px-2 text-xs"
                              aria-label="Tipo da etapa"
                            >
                              <option value="open">Em aberto</option>
                              <option value="won">Ganho</option>
                              <option value="lost">Perdido</option>
                            </select>
                          </div>
                        </div>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={handleAddPipelineStage}
                          disabled={!newStageLabel.trim()}
                          className="w-full h-8 text-xs gap-1.5"
                        >
                          <IconPlus size={14} />
                          <span>Adicionar Etapa na Lista</span>
                        </Button>
                      </div>
                    </div>

                    {/* Cadastro Auxiliar: Origens de Lead */}
                    <div className="rounded-lg border border-border bg-card p-3.5 space-y-3">
                      <div className="flex items-center justify-between">
                        <div>
                          <div className="font-semibold text-foreground">
                            Origens de Captação de Lead
                          </div>
                          <p className="text-[11px] text-muted-foreground">
                            Canais de aquisição listados no cadastro de novas oportunidades.
                          </p>
                        </div>
                        <span className="font-mono text-[11px] text-muted-foreground">
                          {leadSources.length} origens
                        </span>
                      </div>

                      <div className="divide-y divide-border/60 rounded-md border border-border/70 bg-muted/15">
                        {leadSources.map((src) => (
                          <div
                            key={src.value}
                            className="flex items-center justify-between px-3 py-1.5 text-xs"
                          >
                            <div>
                              <span className="font-medium text-foreground">{src.label}</span>{" "}
                              <span className="font-mono text-[10px] text-muted-foreground">
                                ({src.value})
                              </span>
                            </div>
                            <button
                              type="button"
                              onClick={() => handleDeleteLeadSource(src.value)}
                              disabled={leadSources.length <= 1}
                              className="text-muted-foreground hover:text-destructive p-1 disabled:opacity-30"
                              title="Remover origem"
                            >
                              <IconTrash size={13} />
                            </button>
                          </div>
                        ))}
                      </div>

                      <div className="flex items-center gap-2">
                        <div className="flex-1">
                          <ClearableInput
                            placeholder="Nova origem (ex: Google Meu Negócio)..."
                            value={newSourceLabel}
                            onChange={(e) => setNewSourceLabel(e.target.value)}
                            onClear={() => setNewSourceLabel("")}
                            className="h-8 text-xs"
                          />
                        </div>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={handleAddLeadSource}
                          disabled={!newSourceLabel.trim()}
                          className="h-8 text-xs gap-1"
                        >
                          <IconPlus size={14} />
                          <span>Adicionar</span>
                        </Button>
                      </div>
                    </div>
                  </>
                )}

                {/* Listas Auxiliares Genéricas do Módulo (Motivos de Perda, Especialistas, Serviços, Campos da Ficha, etc.) */}
                {auxDefinitions.map((def) => {
                  const list: string[] = Array.isArray(customParams[def.paramKey])
                    ? customParams[def.paramKey]
                    : def.defaultItems;
                  const inputVal = auxInputs[def.paramKey] || "";

                  return (
                    <div
                      key={def.paramKey}
                      className="rounded-lg border border-border bg-card p-3.5 space-y-3"
                    >
                      <div className="flex items-center justify-between">
                        <div>
                          <div className="font-semibold text-foreground">{def.title}</div>
                          <p className="text-[11px] text-muted-foreground">{def.description}</p>
                        </div>
                        <span className="font-mono text-[11px] text-muted-foreground">
                          {list.length} itens
                        </span>
                      </div>

                      <div className="divide-y divide-border/60 rounded-md border border-border/70 bg-muted/15">
                        {list.map((item) => (
                          <div
                            key={item}
                            className="flex items-center justify-between px-3 py-1.5 text-xs"
                          >
                            <span className="font-medium text-foreground">{item}</span>
                            <button
                              type="button"
                              onClick={() => handleRemoveAuxItem(def.paramKey, list, item)}
                              className="text-muted-foreground hover:text-destructive p-1"
                              title="Remover item"
                            >
                              <IconTrash size={13} />
                            </button>
                          </div>
                        ))}
                      </div>

                      <div className="flex items-center gap-2">
                        <div className="flex-1">
                          <ClearableInput
                            placeholder={def.placeholder}
                            value={inputVal}
                            onChange={(e) =>
                              setAuxInputs((prev) => ({
                                ...prev,
                                [def.paramKey]: e.target.value,
                              }))
                            }
                            onClear={() =>
                              setAuxInputs((prev) => ({ ...prev, [def.paramKey]: "" }))
                            }
                            className="h-8 text-xs"
                          />
                        </div>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => handleAddAuxItem(def.paramKey, list)}
                          disabled={!inputVal.trim()}
                          className="h-8 text-xs gap-1"
                        >
                          <IconPlus size={14} />
                          <span>Adicionar</span>
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {/* ===============================================================
                SEÇÃO 2: ATALHOS & CARDS RELACIONADOS DO MÓDULO
               =============================================================== */}
            <div className="space-y-2.5 pt-2 border-t border-border">
              <div className="font-bold uppercase tracking-wider text-[11px] text-muted-foreground flex items-center gap-1.5">
                <IconExternalLink size={14} className="text-primary" />
                <span>Atalhos & Módulos Relacionados</span>
              </div>

              <div className="grid grid-cols-1 gap-2">
                {relatedLinks.map((lnk) => (
                  <button
                    key={lnk.href + lnk.title}
                    type="button"
                    onClick={() => {
                      onClose();
                      navigate(lnk.href);
                    }}
                    className="w-full text-left rounded-lg border border-border bg-card hover:bg-muted/40 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group"
                  >
                    <div className="min-w-0">
                      <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                        {lnk.title}
                      </div>
                      <div className="text-[11px] text-muted-foreground truncate">
                        {lnk.description}
                      </div>
                    </div>
                    <IconArrowRight
                      size={15}
                      className="text-muted-foreground group-hover:text-primary shrink-0"
                    />
                  </button>
                ))}
              </div>
            </div>

            {/* ===============================================================
                SEÇÃO 3: PARÂMETROS OPERACIONAIS & GOVERNANÇA DO MÓDULO
               =============================================================== */}
            <div className="space-y-3 pt-2 border-t border-border">
              <div className="font-bold uppercase tracking-wider text-[11px] text-muted-foreground flex items-center gap-1.5">
                <IconAdjustmentsHorizontal size={14} className="text-primary" />
                <span>Parâmetros Operacionais & Governança</span>
              </div>

              {presetFields.length > 0 && (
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
              )}

              <div className="rounded-lg border border-border bg-card p-3.5 space-y-3">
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

                <div className="border-t border-border pt-2.5 flex items-start justify-between gap-3">
                  <div className="space-y-0.5">
                    <div className="font-semibold text-foreground">
                      Auditoria Estrita de Mutações
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Registra eventos de escrita deste módulo em /auditoria.
                    </div>
                  </div>
                  <Switch checked={auditMutations} onCheckedChange={setAuditMutations} />
                </div>

                <div className="border-t border-border pt-2.5 flex items-start justify-between gap-3">
                  <div className="space-y-0.5">
                    <div className="font-semibold text-foreground">
                      Emissão de Eventos para Webhooks
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Notifica integrações configuradas em /webhooks sobre ações neste módulo.
                    </div>
                  </div>
                  <Switch checked={emitWebhooks} onCheckedChange={setEmitWebhooks} />
                </div>
              </div>
            </div>

            {/* ===============================================================
                SEÇÃO 4: ATALHO PARA O MODAL CENTRAL DE PERMISSÕES (RBAC)
               =============================================================== */}
            <div className="space-y-2.5 pt-2 border-t border-border">
              <div className="font-bold uppercase tracking-wider text-[11px] text-muted-foreground flex items-center gap-1.5">
                <IconShieldCheck size={14} className="text-primary" />
                <span>Controle de Acesso & Permissões (RBAC)</span>
              </div>

              <div className="rounded-lg border border-primary/30 bg-primary/5 p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="space-y-0.5">
                  <div className="font-semibold text-foreground flex items-center gap-1.5">
                    <IconUsers size={14} className="text-primary shrink-0" />
                    <span>Permissões por Papel neste Módulo</span>
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    {activeRolesCount} de {rolePermissions.length} papéis possuem acesso de
                    visualização ou escrita em <strong>{sliceLabel}</strong>.
                  </p>
                </div>

                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setIsPermissionsModalOpen(true)}
                  className="h-8 text-xs gap-1.5 shrink-0 border-primary/40 hover:border-primary"
                >
                  <IconShieldCheck size={14} className="text-primary" />
                  <span>Gerenciar Permissões</span>
                </Button>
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
                <span>{saving ? "Salvando..." : "Salvar Alterações"}</span>
              </Button>
            </div>
          </div>
        </aside>
      </div>

      {/* =====================================================================
          MODAL CENTRAL DE PERMISSÕES DO MÓDULO (ABERTO PELO ATALHO DO DRAWER)
         ===================================================================== */}
      {isPermissionsModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Permissões RBAC do módulo ${sliceLabel}`}
          className="fixed inset-0 z-[60] flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setIsPermissionsModalOpen(false)}
          />

          <div className="relative z-10 w-full max-w-2xl rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-1.5 text-xs font-mono uppercase tracking-wider text-primary font-bold">
                  <IconUsers size={14} />
                  <span>Matriz de Permissões do Módulo (RBAC)</span>
                </div>
                <h3 className="text-base font-bold text-foreground mt-0.5">
                  {sliceLabel}{" "}
                  <span className="font-mono text-xs font-normal text-muted-foreground">
                    (/{sliceSlug})
                  </span>
                </h3>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setIsPermissionsModalOpen(false);
                    onClose();
                    navigate("/equipe/permissoes");
                  }}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                >
                  <span>Abrir Matriz Global</span>
                  <IconExternalLink size={13} />
                </button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setIsPermissionsModalOpen(false)}
                  className="h-7 w-7 p-0"
                >
                  <IconX size={15} />
                </Button>
              </div>
            </div>

            <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto">
              <p className="text-xs text-muted-foreground">
                Defina quais cargos do Workspace{" "}
                <strong className="text-foreground">{activeWorkspace.name}</strong> podem
                visualizar, criar, editar, excluir ou administrar registros em{" "}
                <strong className="text-foreground">{sliceLabel}</strong>.
              </p>

              <div className="rounded-lg border border-border bg-card overflow-hidden">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-border bg-muted/40 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                      <th className="py-2.5 px-3">Papel / Cargo</th>
                      <th className="py-2.5 px-2 text-center">Ver</th>
                      <th className="py-2.5 px-2 text-center">Criar</th>
                      <th className="py-2.5 px-2 text-center">Editar</th>
                      <th className="py-2.5 px-2 text-center">Excluir</th>
                      <th className="py-2.5 px-2 text-center">Gerir</th>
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
                          <td className="py-2.5 px-3">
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
                              <td key={permKey} className="py-2.5 px-2 text-center">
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

            <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-between gap-2">
              <span className="text-[11px] text-muted-foreground">
                As alterações serão gravadas ao confirmar abaixo.
              </span>
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setIsPermissionsModalOpen(false)}
                  className="h-8 text-xs"
                >
                  Fechar
                </Button>
                <Button
                  type="button"
                  size="sm"
                  disabled={saving}
                  onClick={async () => {
                    await handleSave();
                    setIsPermissionsModalOpen(false);
                  }}
                  className="h-8 text-xs gap-1.5"
                >
                  <IconCheck size={14} />
                  <span>{saving ? "Salvando..." : "Salvar Permissões"}</span>
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
};
