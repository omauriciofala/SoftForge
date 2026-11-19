import React, { useState } from "react";
import {
  IconArrowDown,
  IconArrowUp,
  IconCheck,
  IconChevronRight,
  IconLayoutKanban,
  IconListDetails,
  IconPlugConnected,
  IconPlus,
  IconRobot,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import {
  slugifyIdentifier,
  type AuxiliaryPageRouteLink,
  type SliceSettingsContribution,
  type SliceSettingsRenderContext,
} from "@/features/settings-registry";

const CONVERSA_AUXILIARY_ROUTES: AuxiliaryPageRouteLink[] = [
  {
    id: "whatsapp",
    title: "Canais & Conexões",
    description:
      "Instâncias de WhatsApp, Instagram, Messenger, Google Meu Negócio e modelos HSM",
    href: "/crm/wpp",
    icon: IconPlugConnected,
  },
  {
    id: "conversa_agent",
    title: "Agente de IA & Lab",
    description:
      "Perfil, prompts de qualificação, cérebros externos (Webhook) e laboratório",
    href: "/crm/agente",
    icon: IconRobot,
  },
];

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

const PipelineStagesModal: React.FC<{ ctx: SliceSettingsRenderContext }> = ({ ctx }) => {
  const [newStageLabel, setNewStageLabel] = useState("");
  const [newStageColor, setNewStageColor] = useState("bg-sky-500");
  const [newStageKind, setNewStageKind] = useState<"open" | "won" | "lost">("open");

  const pipelineStages: PipelineStageConfigItem[] = Array.isArray(
    ctx.customParams.pipeline_stages
  )
    ? ctx.customParams.pipeline_stages
    : DEFAULT_PIPELINE_STAGES;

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
    ctx.setCustomParams((prev) => ({ ...prev, pipeline_stages: nextStages }));
    setNewStageLabel("");
  };

  const handleRenamePipelineStage = (stageId: string, nextLabel: string) => {
    const nextStages = pipelineStages.map((s) =>
      s.id === stageId ? { ...s, label: nextLabel } : s
    );
    ctx.setCustomParams((prev) => ({ ...prev, pipeline_stages: nextStages }));
  };

  const handleMovePipelineStage = (index: number, direction: -1 | 1) => {
    const targetIndex = index + direction;
    if (targetIndex < 0 || targetIndex >= pipelineStages.length) return;
    const nextStages = [...pipelineStages];
    const temp = nextStages[index];
    nextStages[index] = nextStages[targetIndex];
    nextStages[targetIndex] = temp;
    ctx.setCustomParams((prev) => ({ ...prev, pipeline_stages: nextStages }));
  };

  const handleDeletePipelineStage = (stageId: string) => {
    if (pipelineStages.length <= 1) return;
    const nextStages = pipelineStages.filter((s) => s.id !== stageId);
    ctx.setCustomParams((prev) => ({ ...prev, pipeline_stages: nextStages }));
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Gerenciar Etapas do Funil"
      className="fixed inset-0 m-0 z-[60] flex items-center justify-center p-4"
    >
      <div
        className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
        onClick={ctx.closeModal}
      />
      <div className="relative z-10 w-full max-w-lg rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
        <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-primary font-bold">
              <IconLayoutKanban size={14} />
              <span>Cadastro Auxiliar · Pipeline</span>
            </div>
            <h3 className="text-base font-bold text-foreground mt-0.5">
              Etapas do Funil (Colunas do Kanban)
            </h3>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={ctx.closeModal}
            className="h-7 w-7 p-0"
          >
            <IconX size={15} />
          </Button>
        </div>

        <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto text-xs">
          <p className="text-muted-foreground">
            Adicione, renomeie ou reordene as etapas comerciais exibidas nas colunas do Kanban.
          </p>

          <div className="space-y-2">
            {pipelineStages.map((stg, idx) => (
              <div
                key={stg.id}
                className="flex items-center gap-2 rounded-md border border-border bg-muted/20 px-2.5 py-1.5"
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
                    title="Subir etapa"
                    className="p-1 rounded text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-30"
                  >
                    <IconArrowUp size={13} />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleMovePipelineStage(idx, 1)}
                    disabled={idx === pipelineStages.length - 1}
                    title="Descer etapa"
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

          <div className="pt-3 border-t border-border space-y-2">
            <div className="text-[11px] font-semibold text-foreground">Nova Etapa do Funil</div>
            <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center">
              <div className="sm:col-span-6">
                <ClearableInput
                  placeholder="Nome (ex: Negociação)..."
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
                      {c.label}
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
              <span>Adicionar Etapa</span>
            </Button>
          </div>
        </div>

        <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-end gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={ctx.closeModal}
            className="h-8 text-xs"
          >
            Cancelar
          </Button>
          <Button
            type="button"
            size="sm"
            disabled={ctx.saving}
            onClick={() =>
              ctx.persistSettingsAndCloseModal("Etapas do funil atualizadas com sucesso!")
            }
            className="h-8 text-xs gap-1.5"
          >
            <IconCheck size={14} />
            <span>{ctx.saving ? "Salvando..." : "Salvar"}</span>
          </Button>
        </div>
      </div>
    </div>
  );
};

const LeadSourcesModal: React.FC<{ ctx: SliceSettingsRenderContext }> = ({ ctx }) => {
  const [newSourceLabel, setNewSourceLabel] = useState("");

  const leadSources: SimpleCatalogOption[] = Array.isArray(ctx.customParams.lead_sources)
    ? ctx.customParams.lead_sources
    : DEFAULT_PIPELINE_SOURCES;

  const handleAddLeadSource = () => {
    const label = newSourceLabel.trim();
    if (!label) return;
    const val = slugifyIdentifier(label) || `origem_${Date.now()}`;
    if (leadSources.some((s) => s.value === val)) return;
    const nextSources = [...leadSources, { value: val, label }];
    ctx.setCustomParams((prev) => ({ ...prev, lead_sources: nextSources }));
    setNewSourceLabel("");
  };

  const handleDeleteLeadSource = (val: string) => {
    if (leadSources.length <= 1) return;
    const nextSources = leadSources.filter((s) => s.value !== val);
    ctx.setCustomParams((prev) => ({ ...prev, lead_sources: nextSources }));
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Gerenciar Origens de Captação"
      className="fixed inset-0 m-0 z-[60] flex items-center justify-center p-4"
    >
      <div
        className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
        onClick={ctx.closeModal}
      />
      <div className="relative z-10 w-full max-w-md rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
        <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-primary font-bold">
              <IconListDetails size={14} />
              <span>Cadastro Auxiliar · Pipeline</span>
            </div>
            <h3 className="text-base font-bold text-foreground mt-0.5">
              Origens de Captação de Lead
            </h3>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={ctx.closeModal}
            className="h-7 w-7 p-0"
          >
            <IconX size={15} />
          </Button>
        </div>

        <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto text-xs">
          <p className="text-muted-foreground">
            Gerencie os canais de aquisição disponíveis ao cadastrar oportunidades no Pipeline.
          </p>

          <div className="divide-y divide-border/60 rounded-md border border-border bg-muted/15">
            {leadSources.map((src) => (
              <div
                key={src.value}
                className="flex items-center justify-between px-3 py-2 text-xs"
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

          <div className="flex items-center gap-2 pt-2 border-t border-border">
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

        <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-end gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={ctx.closeModal}
            className="h-8 text-xs"
          >
            Cancelar
          </Button>
          <Button
            type="button"
            size="sm"
            disabled={ctx.saving}
            onClick={() =>
              ctx.persistSettingsAndCloseModal(
                "Origens de captação atualizadas com sucesso!"
              )
            }
            className="h-8 text-xs gap-1.5"
          >
            <IconCheck size={14} />
            <span>{ctx.saving ? "Salvando..." : "Salvar"}</span>
          </Button>
        </div>
      </div>
    </div>
  );
};

export const SLICE_SETTINGS: SliceSettingsContribution[] = [
  {
    matchSlice: (sliceId) =>
      sliceId.startsWith("conversa_") || sliceId === "whatsapp",
    auxiliaryRoutes: CONVERSA_AUXILIARY_ROUTES,
  },
  {
    sliceIds: ["whatsapp", "conversa_agent"],
    relatedLinks: [
      {
        title: "Caixa de Entrada (Atendimento 1:1)",
        description: "Voltar para as conversas ativas do Omnichannel.",
        href: "/crm/inbox",
      },
      {
        title: "Grupos de WhatsApp",
        description: "Abrir atendimento e monitoramento de grupos (@g.us).",
        href: "/crm/grupos",
      },
    ],
  },
  {
    sliceIds: ["conversa_pipeline"],
    auxiliaryLists: [
      {
        paramKey: "loss_reasons",
        title: "Motivos de Perda",
        description: "Justificativas padronizadas ao marcar um lead como Perdido.",
        placeholder: "Novo motivo de perda (ex: Sem orçamento)...",
        unitLabel: "motivos",
        defaultItems: DEFAULT_LOSS_REASONS,
      },
    ],
    relatedLinks: [
      {
        title: "Contatos Omnichannel",
        description: "Gerenciar base de clientes e Fichas vinculadas aos Leads.",
        href: "/crm/contatos",
      },
      {
        title: "Caixa de Entrada (Atendimento)",
        description: "Abrir conversas ativas 1:1 com os clientes do funil.",
        href: "/crm/inbox",
      },
      {
        title: "Resultados & Funil Meta CAPI",
        description: "Inspecionar conversão por etapa e eventos ctwa_clid.",
        href: "/crm/metas",
      },
    ],
    normalizeCustomParams: (params) => {
      const next = { ...params };
      if (!Array.isArray(next.pipeline_stages) || next.pipeline_stages.length === 0) {
        next.pipeline_stages = DEFAULT_PIPELINE_STAGES;
      }
      if (!Array.isArray(next.lead_sources) || next.lead_sources.length === 0) {
        next.lead_sources = DEFAULT_PIPELINE_SOURCES;
      }
      return next;
    },
    renderAuxCards: (ctx) => {
      const pipelineStages = Array.isArray(ctx.customParams.pipeline_stages)
        ? ctx.customParams.pipeline_stages
        : DEFAULT_PIPELINE_STAGES;
      const leadSources = Array.isArray(ctx.customParams.lead_sources)
        ? ctx.customParams.lead_sources
        : DEFAULT_PIPELINE_SOURCES;

      return (
        <>
          <button
            type="button"
            onClick={() => ctx.openCustomModal("pipeline_stages")}
            className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
          >
            <div className="flex items-start gap-2.5 min-w-0">
              <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                <IconLayoutKanban size={16} />
              </div>
              <div className="min-w-0">
                <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                  Etapas do Funil (Kanban)
                </div>
                <p className="text-[11px] text-muted-foreground truncate">
                  {pipelineStages.length} etapas configuradas no quadro
                </p>
              </div>
            </div>
            <IconChevronRight
              size={15}
              className="text-muted-foreground group-hover:text-primary shrink-0"
            />
          </button>

          <button
            type="button"
            onClick={() => ctx.openCustomModal("lead_sources")}
            className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
          >
            <div className="flex items-start gap-2.5 min-w-0">
              <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                <IconListDetails size={16} />
              </div>
              <div className="min-w-0">
                <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                  Origens de Captação
                </div>
                <p className="text-[11px] text-muted-foreground truncate">
                  {leadSources.length} canais de aquisição de leads
                </p>
              </div>
            </div>
            <IconChevronRight
              size={15}
              className="text-muted-foreground group-hover:text-primary shrink-0"
            />
          </button>
        </>
      );
    },
    renderCustomModal: (ctx) => {
      if (ctx.activeCustomModalKey === "pipeline_stages") {
        return <PipelineStagesModal ctx={ctx} />;
      }
      if (ctx.activeCustomModalKey === "lead_sources") {
        return <LeadSourcesModal ctx={ctx} />;
      }
      return null;
    },
  },
  {
    sliceIds: ["conversa_inbox"],
    auxiliaryLists: [
      {
        paramKey: "quick_replies",
        title: "Respostas Rápidas (Atalhos)",
        description: "Mensagens prontas de saudação e atendimento para a Caixa de Entrada.",
        placeholder: "Nova resposta rápida...",
        unitLabel: "atalhos",
        defaultItems: [
          "Olá! Como posso ajudar você hoje?",
          "Vou verificar essa informação e já retorno.",
          "Perfeito! Seu atendimento foi registrado.",
        ],
      },
    ],
    relatedLinks: [
      {
        title: "Acervo de Mídias (Arquivos)",
        description: "Repositório único deduplicado (ARQ-XXXX) e anexos de módulos.",
        href: "/arq/modulos",
      },
      {
        title: "Contatos Omnichannel",
        description: "Base unificada de contatos e Fichas de Qualificação.",
        href: "/crm/contatos",
      },
      {
        title: "Pipeline de Vendas (Kanban)",
        description: "Acompanhar oportunidades vinculadas aos atendimentos.",
        href: "/crm/funil",
      },
    ],
  },
  {
    sliceIds: ["conversa_groups"],
    relatedLinks: [
      {
        title: "Caixa de Entrada 1:1",
        description: "Ir para o atendimento individual omnichannel.",
        href: "/crm/inbox",
      },
    ],
  },
  {
    sliceIds: ["conversa_bookings"],
    auxiliaryLists: [
      {
        paramKey: "specialists",
        title: "Especialistas & Profissionais",
        description:
          "Profissionais disponíveis para alocação de agenda e validação anti-conflito.",
        placeholder: "Nome do especialista (ex: Dra. Ana Ribeiro)...",
        unitLabel: "especialistas",
        defaultItems: ["Especialista Principal", "Consultor Comercial"],
      },
      {
        paramKey: "service_types",
        title: "Tipos de Serviço / Atendimento",
        description: "Modelos rápidos de títulos de compromissos para agendamento.",
        placeholder: "Novo tipo de serviço (ex: Avaliação Inicial)...",
        unitLabel: "serviços",
        defaultItems: ["Avaliação Inicial", "Reunião de Diagnóstico", "Retorno / Follow-up"],
      },
    ],
    relatedLinks: [
      {
        title: "Pipeline de Vendas (Kanban)",
        description: "Acompanhar oportunidades agendadas no funil comercial.",
        href: "/crm/funil",
      },
    ],
  },
  {
    sliceIds: ["conversa_contacts"],
    auxiliaryLists: [
      {
        paramKey: "ficha_fields",
        title: "Campos Padrão da Ficha",
        description: "Atributos sugeridos para qualificação do contato na Ficha JSONB.",
        placeholder: "Nova chave da ficha (ex: interesse, cidade)...",
        unitLabel: "campos",
        defaultItems: ["interesse", "orcamento", "prazo", "cidade"],
      },
    ],
    relatedLinks: [
      {
        title: "Pipeline de Vendas (Kanban)",
        description: "Visualizar oportunidades abertas para os contatos.",
        href: "/crm/funil",
      },
      {
        title: "Caixa de Entrada",
        description: "Iniciar ou retomar conversas com contatos.",
        href: "/crm/inbox",
      },
    ],
  },
  {
    sliceIds: ["pessoas_clientes"],
    relatedLinks: [
      {
        title: "Contatos Omnichannel (Conversa)",
        description: "Atendimentos e fichas vinculadas no WhatsApp.",
        href: "/crm/contatos",
      },
    ],
  },
];
