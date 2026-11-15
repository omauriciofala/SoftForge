import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowRight,
  IconHistory,
  IconLayoutKanban,
  IconPlus,
  IconRefresh,
  IconTrash,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import type { WorkspaceSliceSettingsData } from "@/components/ui/slice-settings-drawer";
import type { FeatureMetadata } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  DEFAULT_LOSS_REASONS,
  DEFAULT_PIPELINE_SOURCES,
  DEFAULT_PIPELINE_STAGES,
  type PipelineStageConfigItem,
  type SimpleCatalogOption,
} from "./settings";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_pipeline",
  appId: "conversa",
  slug: "pipeline",
  aliases: ["kanban", "funil"],
  label: "Pipeline",
  icon: IconLayoutKanban,
  category: "addon",
  order: 40,
  showInSidebar: true,
};

interface StageEventItem {
  id: string;
  lead_id: string;
  from_stage?: string | null;
  to_stage: string;
  actor_type: string;
  actor_name: string;
  reason?: string | null;
  created_at: string;
}

interface ConversaLeadItem {
  id: string;
  workspace_id: string;
  contact_id: string;
  contact_name: string;
  contact_phone?: string | null;
  title: string;
  stage: string;
  estimated_value_cents: number;
  source: string;
  ctwa_clid?: string | null;
  campaign_name?: string | null;
  assigned_to_name?: string | null;
  is_test: boolean;
  notes?: string | null;
  closed_at?: string | null;
  stage_events: StageEventItem[];
  created_at: string;
}

interface SimpleContactOption {
  id: string;
  name: string;
  phone?: string | null;
}

function formatCurrencyBRL(cents: number): string {
  return (cents / 100).toLocaleString("pt-BR", {
    style: "currency",
    currency: "BRL",
  });
}

export const ConversaPipelineView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();

  const [leads, setLeads] = useState<ConversaLeadItem[]>([]);
  const [contacts, setContacts] = useState<SimpleContactOption[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");

  // Cadastros Auxiliares dinâmicos gerenciados pelo Drawer da Engrenagem
  const [kanbanStages, setKanbanStages] =
    useState<PipelineStageConfigItem[]>(DEFAULT_PIPELINE_STAGES);
  const [leadSources, setLeadSources] =
    useState<SimpleCatalogOption[]>(DEFAULT_PIPELINE_SOURCES);
  const [lossReasons, setLossReasons] = useState<string[]>(DEFAULT_LOSS_REASONS);

  // Create lead form
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newContactId, setNewContactId] = useState("");
  const [newStage, setNewStage] = useState("novo");
  const [newValueReais, setNewValueReais] = useState("0");
  const [newSource, setNewSource] = useState("organico");
  const [submitting, setSubmitting] = useState(false);

  // Move lead / stage history modal
  const [selectedLead, setSelectedLead] = useState<ConversaLeadItem | null>(null);
  const [targetStage, setTargetStage] = useState("qualificado");
  const [moveReason, setMoveReason] = useState("");

  const fetchAuxiliaryCatalogs = useCallback(async () => {
    if (!activeWorkspace) return;
    try {
      const res = await AXIOS_INSTANCE.get<WorkspaceSliceSettingsData>(
        `/api/v1/workspaces/${activeWorkspace.id}/slices/conversa_pipeline/settings`
      );
      const cp = res.data?.custom_params || {};
      if (Array.isArray(cp.pipeline_stages) && cp.pipeline_stages.length > 0) {
        setKanbanStages(cp.pipeline_stages);
      } else {
        setKanbanStages(DEFAULT_PIPELINE_STAGES);
      }
      if (Array.isArray(cp.lead_sources) && cp.lead_sources.length > 0) {
        setLeadSources(cp.lead_sources);
      } else {
        setLeadSources(DEFAULT_PIPELINE_SOURCES);
      }
      if (Array.isArray(cp.loss_reasons) && cp.loss_reasons.length > 0) {
        setLossReasons(cp.loss_reasons);
      } else {
        setLossReasons(DEFAULT_LOSS_REASONS);
      }
    } catch {
      // Fallback aos cadastros auxiliares padrão
    }
  }, [activeWorkspace]);

  const fetchPipeline = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const [leadsRes, contactsRes] = await Promise.all([
        AXIOS_INSTANCE.get<ConversaLeadItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/leads`
        ),
        AXIOS_INSTANCE.get<SimpleContactOption[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/conversa/contacts`
        ),
      ]);
      setLeads(leadsRes.data);
      setContacts(contactsRes.data);
      if (contactsRes.data.length > 0 && !newContactId) {
        setNewContactId(contactsRes.data[0].id);
      }
    } catch (err) {
      console.error("Erro ao carregar pipeline:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, newContactId]);

  useEffect(() => {
    fetchAuxiliaryCatalogs();
    fetchPipeline();
  }, [fetchAuxiliaryCatalogs, fetchPipeline]);

  useEffect(() => {
    const handler = (ev: Event) => {
      const customEv = ev as CustomEvent<{ sliceId?: string }>;
      if (!customEv.detail?.sliceId || customEv.detail.sliceId === "conversa_pipeline") {
        fetchAuxiliaryCatalogs();
      }
    };
    window.addEventListener("softforge:slice-settings-updated", handler);
    return () => window.removeEventListener("softforge:slice-settings-updated", handler);
  }, [fetchAuxiliaryCatalogs]);

  const stageOptions: SearchableOption[] = useMemo(
    () =>
      kanbanStages.map((s) => ({
        value: s.id,
        label: s.label,
      })),
    [kanbanStages]
  );

  const sourceOptions: SearchableOption[] = useMemo(
    () =>
      leadSources.map((s) => ({
        value: s.value,
        label: s.label,
      })),
    [leadSources]
  );

  const handleCreateLead = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !newTitle.trim() || !newContactId) return;
    setSubmitting(true);
    try {
      const numericReais = Number.parseFloat(newValueReais.replace(",", ".")) || 0;
      const estimatedValueCents = Math.max(0, Math.round(numericReais * 100));
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/leads`,
        {
          title: newTitle.trim(),
          contact_id: newContactId,
          stage: newStage,
          estimated_value_cents: estimatedValueCents,
          source: newSource,
        }
      );
      setNewTitle("");
      setNewValueReais("0");
      setShowCreateForm(false);
      await fetchPipeline();
    } catch (err) {
      console.error("Erro ao criar lead:", err);
    } finally {
      setSubmitting(false);
    }
  };

  const handleMoveStage = async (
    leadId: string,
    toStage: string,
    reason?: string
  ) => {
    if (!activeWorkspace) return;
    try {
      const res = await AXIOS_INSTANCE.post<ConversaLeadItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/leads/${leadId}/move`,
        {
          to_stage: toStage,
          actor_type: "operator",
          reason: reason?.trim() || `Movido para ${toStage}`,
        }
      );
      setLeads((prev) => prev.map((l) => (l.id === leadId ? res.data : l)));
      if (selectedLead?.id === leadId) {
        setSelectedLead(res.data);
      }
      setMoveReason("");
    } catch (err) {
      console.error("Erro ao mover estágio do lead:", err);
    }
  };

  const handleDeleteLead = async (leadId: string) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/leads/${leadId}`
      );
      if (selectedLead?.id === leadId) {
        setSelectedLead(null);
      }
      await fetchPipeline();
    } catch (err) {
      console.error("Erro ao excluir lead:", err);
    }
  };

  const filteredLeads = leads.filter((l) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase();
    return (
      l.title.toLowerCase().includes(q) ||
      (l.contact_name || "").toLowerCase().includes(q) ||
      (l.contact_phone || "").toLowerCase().includes(q)
    );
  });

  const contactOptions: SearchableOption[] = contacts.map((c) => ({
    value: c.id,
    label: c.phone ? `${c.name} (${c.phone})` : c.name,
  }));

  const totalPipelineCents = filteredLeads.reduce(
    (acc, l) => acc + (l.estimated_value_cents || 0),
    0
  );

  const selectedTargetStageConfig = kanbanStages.find((s) => s.id === targetStage);
  const isTargetStageLost =
    selectedTargetStageConfig?.kind === "lost" || targetStage === "perdido";

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Pipeline de Vendas (Kanban)"
        subtitle="Funil de oportunidades com etapas configuráveis e auditoria."
        primaryActionLabel="Novo Lead"
        primaryActionIcon={<IconPlus className="h-4 w-4" />}
        onPrimaryAction={() => setShowCreateForm((v) => !v)}
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={fetchPipeline}
            disabled={loading}
          >
            <IconRefresh className="mr-1.5 h-4 w-4" />
            Atualizar
          </Button>
        }
      />

      <ListingFilters
        searchValue={searchQuery}
        onSearchChange={setSearchQuery}
        searchPlaceholder="Filtrar por título, cliente ou telefone..."
        rightSlot={
          <div className="text-xs text-muted-foreground">
            Total no funil:{" "}
            <span className="font-semibold text-foreground">
              {formatCurrencyBRL(totalPipelineCents)}
            </span>{" "}
            ({filteredLeads.length} leads · {kanbanStages.length} etapas)
          </div>
        }
      />

      {showCreateForm && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Cadastrar Oportunidade no Pipeline</CardTitle>
            <CardDescription>
              Crie um novo card no Kanban vinculado a um contato omnichannel.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreateLead} className="grid gap-4 md:grid-cols-5">
              <div className="space-y-1.5 md:col-span-2">
                <label className="text-xs font-normal text-muted-foreground">
                  Título da Oportunidade
                </label>
                <ClearableInput
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  onClear={() => setNewTitle("")}
                  placeholder="Ex.: Tratamento Ortodôntico"
                  required
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-normal text-muted-foreground">
                  Contato Vinculado
                </label>
                <SearchableSelect
                  value={newContactId}
                  onChange={setNewContactId}
                  options={contactOptions}
                  placeholder="Selecionar contato"
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-normal text-muted-foreground">
                  Estágio Inicial
                </label>
                <SearchableSelect
                  value={newStage}
                  onChange={setNewStage}
                  options={stageOptions}
                  placeholder="Estágio"
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-normal text-muted-foreground">
                  Valor Estimado (R$)
                </label>
                <ClearableInput
                  value={newValueReais}
                  onChange={(e) => setNewValueReais(e.target.value)}
                  onClear={() => setNewValueReais("0")}
                  placeholder="Ex.: 2500"
                />
              </div>
              <div className="space-y-1.5">
                <label className="text-xs font-normal text-muted-foreground">
                  Origem do Lead
                </label>
                <SearchableSelect
                  value={newSource}
                  onChange={setNewSource}
                  options={sourceOptions}
                  placeholder="Origem"
                />
              </div>
              <div className="md:col-span-4 flex items-end justify-end gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setShowCreateForm(false)}
                >
                  Cancelar
                </Button>
                <Button
                  type="submit"
                  size="sm"
                  disabled={submitting || !newContactId}
                >
                  {submitting ? "Salvando..." : "Adicionar ao Kanban"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {selectedLead && (
        <Card className="border-primary/40">
          <CardHeader className="pb-3 flex flex-row items-center justify-between">
            <div>
              <CardTitle className="text-base flex items-center gap-2">
                <IconHistory className="h-4 w-4 text-primary" />
                Histórico Auditado de Estágios — {selectedLead.title}
              </CardTitle>
              <CardDescription>
                Cliente: {selectedLead.contact_name} · Valor:{" "}
                {formatCurrencyBRL(selectedLead.estimated_value_cents)}
              </CardDescription>
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setSelectedLead(null)}
            >
              Fechar
            </Button>
          </CardHeader>
          <CardContent className="grid gap-6 md:grid-cols-2">
            <div className="space-y-3">
              <div className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Transicionar Estágio com Justificativa
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <SearchableSelect
                  value={targetStage}
                  onChange={setTargetStage}
                  options={stageOptions}
                  placeholder="Novo estágio"
                />
                <ClearableInput
                  value={moveReason}
                  onChange={(e) => setMoveReason(e.target.value)}
                  onClear={() => setMoveReason("")}
                  placeholder="Motivo ou observação da transição..."
                />
              </div>

              {isTargetStageLost && lossReasons.length > 0 && (
                <div className="space-y-1.5">
                  <span className="text-[11px] text-muted-foreground">
                    Motivos de perda cadastrados (clique para preencher):
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {lossReasons.map((reason) => (
                      <button
                        key={reason}
                        type="button"
                        onClick={() => setMoveReason(reason)}
                        className="rounded-md border border-border bg-muted/40 hover:bg-muted px-2 py-1 text-[11px] text-foreground transition-colors"
                      >
                        {reason}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <Button
                size="sm"
                onClick={() =>
                  handleMoveStage(selectedLead.id, targetStage, moveReason)
                }
              >
                <IconArrowRight className="mr-1.5 h-4 w-4" />
                Registrar Mudança de Estágio
              </Button>
            </div>

            <div className="space-y-2">
              <div className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Linha do Tempo ({selectedLead.stage_events.length} eventos)
              </div>
              <div className="max-h-48 overflow-y-auto space-y-2 pr-1">
                {selectedLead.stage_events.map((ev) => (
                  <div
                    key={ev.id}
                    className="rounded-md border border-border bg-muted/20 p-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between font-medium">
                      <span>
                        {ev.from_stage ? `${ev.from_stage} → ` : ""}
                        <strong className="text-foreground">{ev.to_stage}</strong>
                      </span>
                      <span className="text-muted-foreground">
                        {ev.actor_name} ({ev.actor_type})
                      </span>
                    </div>
                    {ev.reason && (
                      <p className="mt-1 text-muted-foreground">{ev.reason}</p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {filteredLeads.length === 0 ? (
        <Card>
          <CardContent className="py-10">
            <EmptyState
              icon={<IconLayoutKanban className="h-6 w-6 text-muted-foreground" />}
              title="Nenhuma oportunidade no Pipeline"
              description="Cadastre o primeiro Lead ou clique na engrenagem acima para personalizar as etapas do Kanban."
            />
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-3 xl:grid-cols-6">
          {kanbanStages.map((stageCol) => {
            const stageLeads = filteredLeads.filter(
              (l) => l.stage === stageCol.id
            );
            const stageSum = stageLeads.reduce(
              (acc, l) => acc + (l.estimated_value_cents || 0),
              0
            );
            return (
              <div
                key={stageCol.id}
                className="flex flex-col rounded-lg border border-border bg-card/50 p-3 min-h-[420px]"
              >
                <div className="flex items-center justify-between border-b border-border pb-2.5 mb-3">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className={`h-2 w-2 rounded-full shrink-0 ${stageCol.dotClass}`} />
                    <span className="text-xs font-semibold text-foreground truncate">
                      {stageCol.label}
                    </span>
                  </div>
                  <span className="text-xs font-medium text-muted-foreground shrink-0">
                    {stageLeads.length}
                  </span>
                </div>
                <div className="text-[11px] text-muted-foreground mb-3">
                  Volume:{" "}
                  <span className="font-medium text-foreground">
                    {formatCurrencyBRL(stageSum)}
                  </span>
                </div>

                <div className="space-y-2.5 flex-1">
                  {stageLeads.map((lead) => (
                    <div
                      key={lead.id}
                      className="rounded-md border border-border bg-background p-3 shadow-xs hover:border-primary/40 transition-colors"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedLead(lead);
                            setTargetStage(lead.stage);
                          }}
                          className="text-left text-xs font-semibold text-foreground hover:text-primary line-clamp-2"
                        >
                          {lead.title}
                        </button>
                        <ActionMenu>
                          <ActionMenuItem
                            icon={<IconHistory className="h-4 w-4" />}
                            label="Histórico e Mover"
                            onClick={() => {
                              setSelectedLead(lead);
                              setTargetStage(lead.stage);
                            }}
                          />
                          {kanbanStages
                            .filter((s) => s.id !== lead.stage)
                            .map((s) => (
                              <ActionMenuItem
                                key={s.id}
                                icon={<IconArrowRight className="h-4 w-4" />}
                                label={`Mover para ${s.label}`}
                                onClick={() => handleMoveStage(lead.id, s.id)}
                              />
                            ))}
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconTrash className="h-4 w-4" />}
                            label="Excluir Lead"
                            variant="danger"
                            onClick={() => handleDeleteLead(lead.id)}
                          />
                        </ActionMenu>
                      </div>

                      <div className="mt-1.5 text-[11px] text-muted-foreground truncate">
                        {lead.contact_name}
                      </div>

                      <div className="mt-2.5 flex items-center justify-between text-[11px]">
                        <span className="font-semibold text-foreground">
                          {formatCurrencyBRL(lead.estimated_value_cents)}
                        </span>
                        <span className="text-muted-foreground capitalize">
                          {leadSources.find((src) => src.value === lead.source)?.label ||
                            lead.source}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default ConversaPipelineView;
