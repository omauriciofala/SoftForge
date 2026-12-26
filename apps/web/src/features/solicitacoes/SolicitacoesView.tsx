import React, { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconBolt,
  IconCircleCheck,
  IconCircleDot,
  IconFolder,
  IconGitPullRequest,
  IconMessages,
  IconRobot,
  IconSend,
  IconTag,
  IconUser,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard } from "@/components/ui/data-table-card";
import { EmptyState } from "@/components/ui/empty-state";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { Modal } from "@/components/ui/modal";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { StatusBadge, type StatusBadgeVariant } from "@/components/ui/status-badge";
import { useRouter } from "@/core/router";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  type SolicitationItem,
  type SolicitationStatus,
  convertSolicitationToTask,
  createSolicitation,
  fetchDefaultProjectId,
  fetchSolicitationDetail,
  fetchSolicitationLabels,
  fetchSolicitations,
  fetchWorkspaceProjects,
  postSolicitationMessage,
  solicitacoesKeys,
  updateSolicitation,
} from "./solicitacoesApi";

export { FEATURE_META } from "./meta";

const STATUS_META: Record<SolicitationStatus, { label: string; variant: StatusBadgeVariant }> = {
  aberta: { label: "Aberta", variant: "primary" },
  em_discussao: { label: "Em discussão", variant: "warning" },
  convertida: { label: "Convertida", variant: "purple" },
  fechada: { label: "Fechada", variant: "success" },
};

const VALID_TABS = new Set(["todas", "aberta", "em_discussao", "convertida", "fechada"]);

export const SolicitacoesView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const wsId = activeWorkspace?.id ?? "";
  const { pathname, navigate } = useRouter();
  const queryClient = useQueryClient();

  const statusTab = useMemo(() => {
    const parts = pathname.split("/").filter(Boolean);
    const last = parts[parts.length - 1] ?? "todas";
    return VALID_TABS.has(last) ? last : "todas";
  }, [pathname]);

  const [projectFilter, setProjectFilter] = useState<string>("");
  const [labelFilter, setLabelFilter] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");

  const [createOpen, setCreateOpen] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newBody, setNewBody] = useState("");
  const [newProjectId, setNewProjectId] = useState("");
  const [newLabelIds, setNewLabelIds] = useState<string[]>([]);
  const [createError, setCreateError] = useState<string | null>(null);

  const [selectedCode, setSelectedCode] = useState<string | null>(null);
  const [commentText, setCommentText] = useState("");
  const [convertFeedback, setConvertFeedback] = useState<string | null>(null);

  const { data: projects = [] } = useQuery({
    queryKey: solicitacoesKeys.projects(wsId),
    queryFn: () => fetchWorkspaceProjects(wsId),
    enabled: Boolean(wsId),
  });

  const { data: defaultProjectId = null } = useQuery({
    queryKey: solicitacoesKeys.defaultProject(wsId),
    queryFn: () => fetchDefaultProjectId(wsId),
    enabled: Boolean(wsId),
  });

  useEffect(() => {
    const handler = (e: Event) => {
      if ((e as CustomEvent<{ sliceId?: string }>).detail?.sliceId === "solicitacoes") {
        queryClient.invalidateQueries({ queryKey: solicitacoesKeys.defaultProject(wsId) });
      }
    };
    window.addEventListener("softforge:slice-settings-updated", handler);
    return () => window.removeEventListener("softforge:slice-settings-updated", handler);
  }, [queryClient, wsId]);

  const { data: labels = [] } = useQuery({
    queryKey: solicitacoesKeys.labels(wsId),
    queryFn: () => fetchSolicitationLabels(wsId),
    enabled: Boolean(wsId),
  });

  const filtersObj = useMemo(
    () => ({
      status: statusTab !== "todas" ? statusTab : undefined,
      project_id: projectFilter || undefined,
      label: labelFilter || undefined,
      search: searchQuery.trim() || undefined,
      limit: 100,
    }),
    [statusTab, projectFilter, labelFilter, searchQuery]
  );

  const { data: listData, isLoading } = useQuery({
    queryKey: solicitacoesKeys.list(wsId, filtersObj),
    queryFn: () => fetchSolicitations(wsId, filtersObj),
    enabled: Boolean(wsId),
  });

  const { data: detailData, isLoading: detailLoading } = useQuery({
    queryKey: solicitacoesKeys.detail(wsId, selectedCode ?? ""),
    queryFn: () => fetchSolicitationDetail(wsId, selectedCode!),
    enabled: Boolean(wsId && selectedCode),
  });

  const createMut = useMutation({
    mutationFn: () =>
      createSolicitation(wsId, {
        title: newTitle.trim(),
        body: newBody.trim() || undefined,
        project_id: newProjectId,
        label_ids: newLabelIds,
      }),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: solicitacoesKeys.all(wsId) });
      setCreateOpen(false);
      setNewTitle("");
      setNewBody("");
      setNewLabelIds([]);
      setCreateError(null);
      setSelectedCode(created.code);
    },
    onError: (err: unknown) => {
      const msg = err instanceof Error ? err.message : "Erro ao criar solicitação.";
      setCreateError(msg);
    },
  });

  const commentMut = useMutation({
    mutationFn: () =>
      postSolicitationMessage(wsId, selectedCode!, { content: commentText.trim() }),
    onSuccess: () => {
      setCommentText("");
      queryClient.invalidateQueries({ queryKey: solicitacoesKeys.detail(wsId, selectedCode!) });
      queryClient.invalidateQueries({ queryKey: solicitacoesKeys.all(wsId) });
    },
  });

  const statusMut = useMutation({
    mutationFn: (nextStatus: SolicitationStatus) =>
      updateSolicitation(wsId, selectedCode!, { status: nextStatus }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: solicitacoesKeys.detail(wsId, selectedCode!) });
      queryClient.invalidateQueries({ queryKey: solicitacoesKeys.all(wsId) });
    },
  });

  const convertMut = useMutation({
    mutationFn: (mode: "express" | "full") =>
      convertSolicitationToTask(wsId, selectedCode!, {
        execution_mode: mode,
        slice_name: "core",
      }),
    onSuccess: (task) => {
      setConvertFeedback(
        `Tarefa ${task.code} criada (${task.execution_mode === "express" ? "Via Expressa" : "Via Completa"}).`
      );
      queryClient.invalidateQueries({ queryKey: solicitacoesKeys.detail(wsId, selectedCode!) });
      queryClient.invalidateQueries({ queryKey: solicitacoesKeys.all(wsId) });
    },
  });

  const projectOptions: SearchableOption[] = useMemo(
    () =>
      projects.map((p) => ({
        value: p.id,
        label: p.domain ? `${p.name} (${p.domain})` : p.name,
      })),
    [projects]
  );

  const labelOptions: SearchableOption[] = useMemo(
    () => labels.map((l) => ({ value: l.slug, label: l.name })),
    [labels]
  );

  const items: SolicitationItem[] = listData?.items ?? [];

  const handleOpenCreate = () => {
    setCreateError(null);
    if (!newProjectId && projects.length > 0) {
      const fallback = projects.some((p) => p.id === defaultProjectId)
        ? defaultProjectId!
        : projects[0].id;
      setNewProjectId(projectFilter || fallback);
    }
    setCreateOpen(true);
  };

  const toggleNewLabel = (id: string) => {
    setNewLabelIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const hasActiveFilters = Boolean(projectFilter || labelFilter || searchQuery.trim());

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Solicitações"
        subtitle="Diálogo de contexto e objetivo antes de gerar Tarefas."
        primaryActionLabel="Nova Solicitação"
        onPrimaryAction={handleOpenCreate}
      />

      <ListingFilters
        searchValue={searchQuery}
        onSearchChange={setSearchQuery}
        searchPlaceholder="Buscar por código SOL-XXXX, título ou descrição..."
        onReset={
          hasActiveFilters
            ? () => {
                setProjectFilter("");
                setLabelFilter("");
                setSearchQuery("");
              }
            : undefined
        }
        showColumnSelector={false}
      >
        <div className="min-w-[220px]">
          <SearchableSelect
            value={projectFilter}
            onChange={setProjectFilter}
            options={[{ value: "", label: "Todos os projetos" }, ...projectOptions]}
            placeholder="Todos os projetos"
          />
        </div>
        <div className="min-w-[180px]">
          <SearchableSelect
            value={labelFilter}
            onChange={setLabelFilter}
            options={[{ value: "", label: "Todas as etiquetas" }, ...labelOptions]}
            placeholder="Todas as etiquetas"
          />
        </div>
      </ListingFilters>

      <DataTableCard>
        {isLoading ? (
          <div className="p-8 text-center text-sm text-muted-foreground">
            Carregando solicitações...
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            icon={<IconCircleDot className="w-8 h-8 text-muted-foreground" />}
            title="Nenhuma solicitação encontrada"
            description="Abra uma Nova Solicitação vinculada a um projeto para iniciar o diálogo antes de criar tarefas."
            actionLabel="Nova Solicitação"
            onAction={handleOpenCreate}
          />
        ) : (
          <div className="divide-y divide-border">
            {items.map((item) => {
              const st = STATUS_META[item.status] ?? STATUS_META.aberta;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    setConvertFeedback(null);
                    setSelectedCode(item.code);
                  }}
                  className="w-full text-left px-4 py-3 hover:bg-muted/40 transition-colors flex flex-col gap-1.5"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-2 flex-wrap min-w-0">
                      <span className="font-mono text-xs font-semibold text-muted-foreground">
                        {item.code}
                      </span>
                      <span className="font-medium text-sm text-foreground truncate">
                        {item.title}
                      </span>
                      <StatusBadge variant={st.variant} dot>
                        {st.label}
                      </StatusBadge>
                      {item.labels.map((lbl) => (
                        <span
                          key={lbl.id}
                          className="inline-flex items-center gap-1 rounded-md border border-border px-1.5 py-0.5 text-[11px] font-medium text-foreground bg-muted/40"
                        >
                          <span
                            className="w-2 h-2 rounded-full shrink-0"
                            style={{ backgroundColor: lbl.color }}
                          />
                          {lbl.name}
                        </span>
                      ))}
                    </div>
                    <div className="flex items-center gap-3 text-xs text-muted-foreground shrink-0">
                      <span className="inline-flex items-center gap-1" title="Comentários">
                        <IconMessages className="w-3.5 h-3.5" />
                        {item.messages_count}
                      </span>
                      <span className="inline-flex items-center gap-1" title="Tarefas vinculadas">
                        <IconGitPullRequest className="w-3.5 h-3.5" />
                        {item.linked_tasks_count}
                      </span>
                    </div>
                  </div>
                  <div className="flex items-center gap-3 text-xs text-muted-foreground">
                    <span className="inline-flex items-center gap-1 font-medium text-foreground/80">
                      <IconFolder className="w-3.5 h-3.5" />
                      {item.project_name || "Projeto"}
                    </span>
                    {item.created_by_name && <span>por {item.created_by_name}</span>}
                    <span>{new Date(item.created_at).toLocaleDateString("pt-BR")}</span>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </DataTableCard>

      {/* Modal Nova Solicitação */}
      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Nova Solicitação"
        subtitle="Descreva o contexto e objetivo em linguagem natural."
        size="lg"
        allowFullscreenToggle
        bodyClassName="p-5 flex flex-col"
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <Button variant="outline" onClick={() => setCreateOpen(false)}>
              Cancelar
            </Button>
            <Button
              onClick={() => createMut.mutate()}
              disabled={createMut.isPending || !newTitle.trim() || !newProjectId}
            >
              {createMut.isPending ? "Abrindo..." : "Abrir Solicitação"}
            </Button>
          </div>
        }
      >
        <div className="flex flex-1 flex-col gap-4">
          {createError && (
            <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {createError}
            </div>
          )}
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-foreground">Projeto *</label>
            <SearchableSelect
              value={newProjectId}
              onChange={setNewProjectId}
              options={projectOptions}
              placeholder="Selecione o projeto alvo..."
            />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-foreground">Título *</label>
            <ClearableInput
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              onClear={() => setNewTitle("")}
              placeholder="Ex.: Miniaturas do RDO cortando fotos verticais"
            />
          </div>
          <div className="flex flex-1 flex-col gap-1.5">
            <label className="text-xs font-medium text-foreground">
              Contexto e objetivo (Markdown)
            </label>
            <textarea
              value={newBody}
              onChange={(e) => setNewBody(e.target.value)}
              rows={5}
              placeholder="Conte o que está acontecendo, qual tela ou comportamento chamou atenção e o que gostaria de melhorar..."
              className="w-full flex-1 min-h-32 resize-y rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
            />
          </div>
          {labels.length > 0 && (
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-foreground">Etiquetas</label>
              <div className="flex flex-wrap gap-2">
                {labels.map((lbl) => {
                  const active = newLabelIds.includes(lbl.id);
                  return (
                    <button
                      key={lbl.id}
                      type="button"
                      onClick={() => toggleNewLabel(lbl.id)}
                      className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
                        active
                          ? "border-primary bg-primary/10 text-primary"
                          : "border-border bg-background text-muted-foreground hover:bg-muted/50"
                      }`}
                    >
                      <span
                        className="w-2 h-2 rounded-full"
                        style={{ backgroundColor: lbl.color }}
                      />
                      {lbl.name}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </Modal>

      {/* Modal Detalhe da Solicitação (estilo GitHub Issue em 2 colunas) */}
      <Modal
        open={Boolean(selectedCode)}
        onClose={() => setSelectedCode(null)}
        title={
          detailData ? (
            <span className="flex items-center gap-2">
              <span className="font-mono text-sm text-muted-foreground">{detailData.code}</span>
              <span>{detailData.title}</span>
            </span>
          ) : (
            selectedCode || "Solicitação"
          )
        }
        subtitle={
          detailData
            ? `${detailData.project_name || "Projeto"} • Aberta por ${detailData.created_by_name || "Operador"}`
            : undefined
        }
        size="xl"
        allowFullscreenToggle
      >
        {detailLoading || !detailData ? (
          <div className="p-8 text-center text-sm text-muted-foreground">
            Carregando conversa da solicitação...
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Coluna Principal: Descrição + Thread + Composer */}
            <div className="lg:col-span-2 space-y-4">
              <div className="rounded-lg border border-border bg-card p-4 space-y-2">
                <div className="flex items-center justify-between text-xs text-muted-foreground border-b border-border pb-2">
                  <span className="font-medium text-foreground">
                    {detailData.created_by_name || "Operador"} abriu esta solicitação
                  </span>
                  <span>{new Date(detailData.created_at).toLocaleString("pt-BR")}</span>
                </div>
                {detailData.body ? (
                  <MarkdownRenderer content={detailData.body} size="sm" />
                ) : (
                  <p className="text-sm text-muted-foreground italic">Sem descrição detalhada.</p>
                )}
              </div>

              {/* Linha do tempo / Thread */}
              <div className="space-y-3">
                {detailData.messages.map((msg) => {
                  if (msg.author_type === "system") {
                    return (
                      <div
                        key={msg.id}
                        className="flex items-center gap-2 text-xs text-muted-foreground px-2 py-1"
                      >
                        <IconGitPullRequest className="w-3.5 h-3.5 shrink-0" />
                        <span className="font-medium text-foreground">{msg.author_name}</span>
                        <MarkdownRenderer content={msg.content} size="sm" className="inline" />
                        <span className="ml-auto shrink-0">
                          {new Date(msg.created_at).toLocaleString("pt-BR")}
                        </span>
                      </div>
                    );
                  }
                  const isAgent = msg.author_type === "agent";
                  return (
                    <div
                      key={msg.id}
                      className={`rounded-lg border p-3.5 space-y-2 ${
                        isAgent
                          ? "border-primary/25 bg-primary/5"
                          : "border-border bg-card"
                      }`}
                    >
                      <div className="flex items-center justify-between text-xs border-b border-border/60 pb-1.5">
                        <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
                          {isAgent ? (
                            <IconRobot className="w-3.5 h-3.5 text-primary" />
                          ) : (
                            <IconUser className="w-3.5 h-3.5 text-muted-foreground" />
                          )}
                          {msg.author_name}
                          {isAgent && (
                            <StatusBadge variant="primary">Agente</StatusBadge>
                          )}
                        </span>
                        <span className="text-muted-foreground">
                          {new Date(msg.created_at).toLocaleString("pt-BR")}
                        </span>
                      </div>
                      <MarkdownRenderer content={msg.content} size="sm" />
                    </div>
                  );
                })}
              </div>

              {/* Composer de comentário */}
              <div className="rounded-lg border border-border bg-card p-3 space-y-2">
                <textarea
                  value={commentText}
                  onChange={(e) => setCommentText(e.target.value)}
                  rows={3}
                  placeholder="Adicione contexto, responda a uma dúvida ou registre uma decisão..."
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                />
                <div className="flex items-center justify-between">
                  <span className="text-[11px] text-muted-foreground">
                    Agentes podem comentar nesta thread via CLI/MCP citando {detailData.code}.
                  </span>
                  <Button
                    size="sm"
                    onClick={() => commentMut.mutate()}
                    disabled={commentMut.isPending || !commentText.trim()}
                  >
                    <IconSend className="w-3.5 h-3.5 mr-1.5" />
                    Comentar
                  </Button>
                </div>
              </div>
            </div>

            {/* Coluna Lateral: Metadados + Ações + Tarefas vinculadas */}
            <div className="space-y-4">
              <div className="rounded-lg border border-border bg-card p-4 space-y-3">
                <div className="space-y-1">
                  <div className="text-[11px] uppercase tracking-wider font-semibold text-muted-foreground">
                    Situação
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <StatusBadge
                      variant={(STATUS_META[detailData.status] ?? STATUS_META.aberta).variant}
                      dot
                    >
                      {(STATUS_META[detailData.status] ?? STATUS_META.aberta).label}
                    </StatusBadge>
                    {detailData.status !== "fechada" ? (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => statusMut.mutate("fechada")}
                        disabled={statusMut.isPending}
                      >
                        <IconCircleCheck className="w-3.5 h-3.5 mr-1" />
                        Fechar
                      </Button>
                    ) : (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => statusMut.mutate("aberta")}
                        disabled={statusMut.isPending}
                      >
                        Reabrir
                      </Button>
                    )}
                  </div>
                </div>

                <div className="border-t border-border pt-3 space-y-1">
                  <div className="text-[11px] uppercase tracking-wider font-semibold text-muted-foreground">
                    Projeto
                  </div>
                  <div className="text-sm font-medium text-foreground flex items-center gap-1.5">
                    <IconFolder className="w-4 h-4 text-muted-foreground" />
                    {detailData.project_name || "Projeto"}
                  </div>
                  {detailData.project_domain && (
                    <div className="text-xs text-muted-foreground font-mono">
                      {detailData.project_domain}
                    </div>
                  )}
                </div>

                <div className="border-t border-border pt-3 space-y-1.5">
                  <div className="text-[11px] uppercase tracking-wider font-semibold text-muted-foreground flex items-center gap-1">
                    <IconTag className="w-3.5 h-3.5" />
                    Etiquetas
                  </div>
                  {detailData.labels.length === 0 ? (
                    <p className="text-xs text-muted-foreground">Sem etiquetas.</p>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {detailData.labels.map((lbl) => (
                        <span
                          key={lbl.id}
                          className="inline-flex items-center gap-1 rounded-md border border-border px-2 py-0.5 text-xs bg-muted/40"
                        >
                          <span
                            className="w-2 h-2 rounded-full"
                            style={{ backgroundColor: lbl.color }}
                          />
                          {lbl.name}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              {/* Bloco Tarefas vinculadas (Issue -> PR) */}
              <div className="rounded-lg border border-border bg-card p-4 space-y-3">
                <div className="text-[11px] uppercase tracking-wider font-semibold text-muted-foreground flex items-center gap-1.5">
                  <IconGitPullRequest className="w-3.5 h-3.5" />
                  Tarefas vinculadas ({detailData.linked_tasks_count})
                </div>

                {convertFeedback && (
                  <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1.5 text-xs text-emerald-700 dark:text-emerald-400">
                    {convertFeedback}
                  </div>
                )}

                <div className="flex flex-col gap-2">
                  <Button
                    size="sm"
                    onClick={() => convertMut.mutate("express")}
                    disabled={convertMut.isPending}
                  >
                    <IconBolt className="w-3.5 h-3.5 mr-1.5" />
                    Gerar Tarefa Expressa
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => convertMut.mutate("full")}
                    disabled={convertMut.isPending}
                  >
                    <IconGitPullRequest className="w-3.5 h-3.5 mr-1.5" />
                    Gerar Tarefa Completa
                  </Button>
                </div>

                {detailData.linked_tasks.length > 0 && (
                  <div className="border-t border-border pt-2.5 space-y-2">
                    {detailData.linked_tasks.map((t) => (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() => navigate("/ia/tarefas")}
                        className="w-full text-left rounded-md border border-border p-2 hover:bg-muted/40 transition-colors space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-xs font-semibold text-foreground">
                            {t.code}
                          </span>
                          <StatusBadge
                            variant={t.execution_mode === "express" ? "info" : "neutral"}
                          >
                            {t.execution_mode === "express" ? "Expressa" : "Completa"}
                          </StatusBadge>
                        </div>
                        <div className="text-xs text-muted-foreground line-clamp-2">
                          {t.title}
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
};

export default SolicitacoesView;
