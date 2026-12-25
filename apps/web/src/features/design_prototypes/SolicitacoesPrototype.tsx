import React, { useMemo, useState } from "react";
import {
  IconArrowLeft,
  IconBolt,
  IconCheck,
  IconCircleCheck,
  IconCircleDot,
  IconFolder,
  IconGitPullRequest,
  IconMessages,
  IconPaperclip,
  IconRefresh,
  IconRobot,
  IconSend,
  IconTag,
  IconUser,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard } from "@/components/ui/data-table-card";
import { EmptyState } from "@/components/ui/empty-state";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { Modal } from "@/components/ui/modal";
import { ListingFilters, ListingHeader, PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { StatusBadge, type StatusBadgeVariant } from "@/components/ui/status-badge";
import {
  PROTO_LABELS,
  PROTO_PROJECTS,
  buildInitialMockSolicitations,
  type ProtoLinkedTask,
  type ProtoSolicitation,
  type ProtoStatus,
} from "./mockSolicitacoes";

const STATUS_META: Record<ProtoStatus, { label: string; variant: StatusBadgeVariant }> = {
  aberta: { label: "Aberta", variant: "primary" },
  em_discussao: { label: "Discussão", variant: "warning" },
  convertida: { label: "Convertida", variant: "purple" },
  fechada: { label: "Fechada", variant: "success" },
};

const STATUS_TABS: Array<{ id: "todas" | ProtoStatus; label: string }> = [
  { id: "todas", label: "Todas" },
  { id: "aberta", label: "Abertas" },
  { id: "em_discussao", label: "Discussão" },
  { id: "convertida", label: "Convertidas" },
  { id: "fechada", label: "Fechadas" },
];

function generateMockTaskCode(seq: number): string {
  const prefixes = ["PRX", "DSG", "FLW", "LAB", "STD"];
  const prefix = prefixes[seq % prefixes.length];
  const suffix = String(210 + seq * 17).slice(0, 3);
  return `${prefix}-${suffix}`;
}

export const SolicitacoesPrototype: React.FC = () => {
  const [items, setItems] = useState<ProtoSolicitation[]>(() =>
    buildInitialMockSolicitations()
  );
  const [selectedCode, setSelectedCode] = useState<string | null>(null);

  const [statusFilter, setStatusFilter] = useState<"todas" | ProtoStatus>("todas");
  const [projectFilter, setProjectFilter] = useState<string>("");
  const [labelFilter, setLabelFilter] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");

  const [createOpen, setCreateOpen] = useState(false);
  const [newProjectId, setNewProjectId] = useState(PROTO_PROJECTS[0].id);
  const [newTitle, setNewTitle] = useState("");
  const [newBody, setNewBody] = useState("");
  const [newLabelIds, setNewLabelIds] = useState<string[]>(["lbl-melhoria"]);

  const [commentText, setCommentText] = useState("");
  const [commentAuthorType, setCommentAuthorType] = useState<"human" | "agent">("human");
  const [taskSeq, setTaskSeq] = useState(1);

  const projectsById = useMemo(
    () => new Map(PROTO_PROJECTS.map((p) => [p.id, p])),
    []
  );
  const labelsById = useMemo(
    () => new Map(PROTO_LABELS.map((l) => [l.id, l])),
    []
  );

  const projectOptions: SearchableOption[] = useMemo(
    () => PROTO_PROJECTS.map((p) => ({ value: p.id, label: `${p.name} (${p.domain})` })),
    []
  );

  const labelOptions: SearchableOption[] = useMemo(
    () => PROTO_LABELS.map((l) => ({ value: l.id, label: l.name })),
    []
  );

  const statusCounts = useMemo(() => {
    const counts: Record<"todas" | ProtoStatus, number> = {
      todas: items.length,
      aberta: 0,
      em_discussao: 0,
      convertida: 0,
      fechada: 0,
    };
    for (const item of items) {
      counts[item.status] += 1;
    }
    return counts;
  }, [items]);

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return items.filter((item) => {
      if (statusFilter !== "todas" && item.status !== statusFilter) return false;
      if (projectFilter && item.projectId !== projectFilter) return false;
      if (labelFilter && !item.labelIds.includes(labelFilter)) return false;
      if (q) {
        const hay = `${item.code} ${item.title} ${item.body} ${item.authorName}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [items, statusFilter, projectFilter, labelFilter, searchQuery]);

  const selectedItem = useMemo(
    () => items.find((i) => i.code === selectedCode) ?? null,
    [items, selectedCode]
  );

  const hasActiveFilters = Boolean(
    statusFilter !== "todas" || projectFilter || labelFilter || searchQuery.trim()
  );

  const handleResetMocks = () => {
    setItems(buildInitialMockSolicitations());
    setSelectedCode(null);
    setStatusFilter("todas");
    setProjectFilter("");
    setLabelFilter("");
    setSearchQuery("");
  };

  const handleOpenCreate = () => {
    setNewProjectId(projectFilter || PROTO_PROJECTS[0].id);
    setNewTitle("");
    setNewBody("");
    setNewLabelIds(["lbl-melhoria"]);
    setCreateOpen(true);
  };

  const handleCreateSolicitation = () => {
    if (!newTitle.trim() || !newProjectId) return;
    const nextNum = items.length + 1;
    const code = `SOL-${String(nextNum).padStart(4, "0")}`;
    const proj = projectsById.get(newProjectId);
    const created: ProtoSolicitation = {
      code,
      title: newTitle.trim(),
      body:
        newBody.trim() ||
        "Contexto inicial registrado no protótipo interativo de Solicitações.",
      status: "aberta",
      projectId: newProjectId,
      labelIds: newLabelIds,
      authorName: "Maurício de Lima",
      createdAtLabel: "Agora",
      attachments: [],
      thread: [
        {
          id: `sys-create-${Date.now()}`,
          authorType: "system",
          authorName: "Sistema",
          content: `Solicitação aberta no projeto ${proj?.name || "SoftForge"}.`,
          timestampLabel: "Agora",
        },
      ],
      linkedTasks: [],
    };
    setItems((prev) => [created, ...prev]);
    setCreateOpen(false);
    setSelectedCode(code);
  };

  const updateSelected = (updater: (cur: ProtoSolicitation) => ProtoSolicitation) => {
    if (!selectedCode) return;
    setItems((prev) =>
      prev.map((item) => (item.code === selectedCode ? updater(item) : item))
    );
  };

  const handlePostComment = () => {
    const clean = commentText.trim();
    if (!clean || !selectedItem) return;
    updateSelected((cur) => ({
      ...cur,
      status: cur.status === "aberta" ? "em_discussao" : cur.status,
      thread: [
        ...cur.thread,
        {
          id: `msg-${Date.now()}`,
          authorType: commentAuthorType,
          authorName: commentAuthorType === "agent" ? "Antigravity" : "Maurício de Lima",
          agentBadge: commentAuthorType === "agent" ? "Agente IA" : undefined,
          content: clean,
          timestampLabel: "Agora",
        },
      ],
    }));
    setCommentText("");
  };

  const handleGenerateTask = (mode: "express" | "full") => {
    if (!selectedItem) return;
    const nextCode = generateMockTaskCode(taskSeq);
    setTaskSeq((n) => n + 1);
    const modeLabel = mode === "express" ? "Via Expressa" : "Via Completa";
    const newTask: ProtoLinkedTask = {
      code: nextCode,
      title: selectedItem.title,
      mode,
      stage: mode === "express" ? "4. Em Execução" : "3. Plano",
    };
    updateSelected((cur) => ({
      ...cur,
      status: "convertida",
      linkedTasks: [...cur.linkedTasks, newTask],
      thread: [
        ...cur.thread,
        {
          id: `sys-task-${Date.now()}`,
          authorType: "system",
          authorName: "Sistema",
          content: `Tarefa ${nextCode} gerada pela ${modeLabel} e vinculada a ${cur.code}.`,
          timestampLabel: "Agora",
        },
      ],
    }));
  };

  const handleCompleteLinkedTask = (taskCode: string) => {
    updateSelected((cur) => {
      const updatedTasks = cur.linkedTasks.map((t) =>
        t.code === taskCode ? { ...t, stage: "6. Concluída" as const } : t
      );
      const allDone =
        updatedTasks.length > 0 &&
        updatedTasks.every((t) => t.stage === "6. Concluída");
      return {
        ...cur,
        status: allDone ? "fechada" : cur.status,
        linkedTasks: updatedTasks,
        thread: [
          ...cur.thread,
          {
            id: `sys-done-${Date.now()}`,
            authorType: "system",
            authorName: "Sistema",
            content: allDone
              ? `Tarefa ${taskCode} concluída. Como 100% das tarefas vinculadas finalizaram, ${cur.code} foi fechada automaticamente.`
              : `Tarefa ${taskCode} concluída em produção.`,
            timestampLabel: "Agora",
          },
        ],
      };
    });
  };

  const handleToggleSidebarLabel = (labelId: string) => {
    const lbl = labelsById.get(labelId);
    updateSelected((cur) => {
      const exists = cur.labelIds.includes(labelId);
      const nextLabels = exists
        ? cur.labelIds.filter((id) => id !== labelId)
        : [...cur.labelIds, labelId];
      return {
        ...cur,
        labelIds: nextLabels,
        thread: [
          ...cur.thread,
          {
            id: `sys-lbl-${Date.now()}`,
            authorType: "system",
            authorName: "Sistema",
            content: exists
              ? `Etiqueta "${lbl?.name || labelId}" removida.`
              : `Etiqueta "${lbl?.name || labelId}" adicionada.`,
            timestampLabel: "Agora",
          },
        ],
      };
    });
  };

  const handleChangeSidebarProject = (nextProjId: string) => {
    if (!nextProjId) return;
    const proj = projectsById.get(nextProjId);
    updateSelected((cur) => ({
      ...cur,
      projectId: nextProjId,
      thread: [
        ...cur.thread,
        {
          id: `sys-proj-${Date.now()}`,
          authorType: "system",
          authorName: "Sistema",
          content: `Projeto alterado para ${proj?.name || nextProjId}.`,
          timestampLabel: "Agora",
        },
      ],
    }));
  };

  if (selectedItem) {
    const proj = projectsById.get(selectedItem.projectId);
    const st = STATUS_META[selectedItem.status];

    return (
      <div className="space-y-4" data-testid="proto-sol-detail">
        <PageHeader
          title={`${selectedItem.code} · ${selectedItem.title}`}
          subtitle={`Projeto ${proj?.name || "SoftForge"} · aberta por ${selectedItem.authorName} (${selectedItem.createdAtLabel})`}
          actions={
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="gap-1.5"
                onClick={() => setSelectedCode(null)}
              >
                <IconArrowLeft size={14} />
                <span>Voltar</span>
              </Button>
              <Button
                type="button"
                variant={selectedItem.status === "fechada" ? "outline" : "secondary"}
                size="sm"
                onClick={() =>
                  updateSelected((cur) => {
                    const nextStatus: ProtoStatus =
                      cur.status === "fechada" ? "aberta" : "fechada";
                    return {
                      ...cur,
                      status: nextStatus,
                      thread: [
                        ...cur.thread,
                        {
                          id: `sys-st-${Date.now()}`,
                          authorType: "system",
                          authorName: "Sistema",
                          content:
                            nextStatus === "fechada"
                              ? "Solicitação fechada manualmente no protótipo."
                              : "Solicitação reaberta para discussão.",
                          timestampLabel: "Agora",
                        },
                      ],
                    };
                  })
                }
              >
                {selectedItem.status === "fechada" ? "Reabrir" : "Fechar"}
              </Button>
            </div>
          }
        />

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Coluna principal: descrição + conversa dedicada */}
          <div className="lg:col-span-8 space-y-4">
            <Card className="border-border shadow-2xs">
              <CardHeader className="py-3 px-4 border-b border-border flex flex-row items-center justify-between gap-3">
                <div className="flex items-center gap-2 text-xs text-muted-foreground min-w-0">
                  <IconUser size={14} className="shrink-0 text-primary" />
                  <span className="font-semibold text-foreground">
                    {selectedItem.authorName}
                  </span>
                  <span>abriu em {selectedItem.createdAtLabel}</span>
                </div>
                <StatusBadge variant={st.variant} dot>
                  {st.label}
                </StatusBadge>
              </CardHeader>
              <CardContent className="p-4 space-y-3">
                <MarkdownRenderer content={selectedItem.body} variant="default" />
                {selectedItem.attachments.length > 0 && (
                  <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-border">
                    {selectedItem.attachments.map((att) => (
                      <span
                        key={att}
                        className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2 py-0.5 font-mono text-[11px] text-foreground"
                      >
                        <IconPaperclip size={12} className="text-muted-foreground" />
                        {att}
                      </span>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Conversa dedicada (humano + agentes + eventos de sistema) */}
            <div className="space-y-3" data-testid="proto-sol-thread">
              {selectedItem.thread.map((entry) => {
                if (entry.authorType === "system") {
                  return (
                    <div
                      key={entry.id}
                      className="flex items-center gap-2 px-3 py-1.5 text-xs text-muted-foreground"
                    >
                      <span className="h-2 w-2 rounded-full bg-primary/60 shrink-0" />
                      <span>{entry.content}</span>
                      <span className="ml-auto text-[11px] shrink-0">
                        {entry.timestampLabel}
                      </span>
                    </div>
                  );
                }

                const isAgent = entry.authorType === "agent";
                return (
                  <Card
                    key={entry.id}
                    className={
                      isAgent
                        ? "border-primary/30 bg-primary/[0.03] shadow-2xs"
                        : "border-border shadow-2xs"
                    }
                  >
                    <CardHeader className="py-2.5 px-4 border-b border-border flex flex-row items-center justify-between gap-2">
                      <div className="flex items-center gap-2 text-xs">
                        {isAgent ? (
                          <IconRobot size={15} className="text-primary shrink-0" />
                        ) : (
                          <IconUser size={15} className="text-muted-foreground shrink-0" />
                        )}
                        <span className="font-semibold text-foreground">
                          {entry.authorName}
                        </span>
                        {entry.agentBadge && (
                          <span className="rounded bg-primary/15 px-1.5 py-0.5 text-[10px] font-semibold text-primary">
                            {entry.agentBadge}
                          </span>
                        )}
                      </div>
                      <span className="text-[11px] text-muted-foreground">
                        {entry.timestampLabel}
                      </span>
                    </CardHeader>
                    <CardContent className="p-4 text-sm">
                      <MarkdownRenderer content={entry.content} variant="default" />
                    </CardContent>
                  </Card>
                );
              })}
            </div>

            {/* Composer da conversa */}
            <Card className="border-border shadow-2xs">
              <CardHeader className="py-2.5 px-4 border-b border-border flex flex-row items-center justify-between gap-2">
                <span className="text-xs font-semibold text-foreground">
                  Responder na conversa
                </span>
                <div className="flex items-center gap-1">
                  <Button
                    type="button"
                    size="sm"
                    variant={commentAuthorType === "human" ? "default" : "outline"}
                    className="h-6 px-2 text-[11px]"
                    onClick={() => setCommentAuthorType("human")}
                  >
                    Humano
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant={commentAuthorType === "agent" ? "default" : "outline"}
                    className="h-6 px-2 text-[11px]"
                    onClick={() => setCommentAuthorType("agent")}
                  >
                    Agente
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="p-4 space-y-3">
                <textarea
                  value={commentText}
                  onChange={(e) => setCommentText(e.target.value)}
                  rows={3}
                  placeholder="Escreva um comentário ou simule uma análise técnica do agente..."
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                />
                <div className="flex justify-end">
                  <Button
                    type="button"
                    size="sm"
                    className="gap-1.5"
                    disabled={!commentText.trim()}
                    onClick={handlePostComment}
                  >
                    <IconSend size={14} />
                    <span>Comentar</span>
                  </Button>
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Coluna lateral: Projeto, Etiquetas e Tarefas vinculadas */}
          <div className="lg:col-span-4 space-y-4">
            <Card className="border-border shadow-2xs">
              <CardHeader className="py-3 px-4 border-b border-border">
                <CardTitle className="text-xs font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                  <IconFolder size={14} />
                  <span>Projeto</span>
                </CardTitle>
              </CardHeader>
              <CardContent className="p-4">
                <SearchableSelect
                  value={selectedItem.projectId}
                  onChange={handleChangeSidebarProject}
                  options={projectOptions}
                  clearable={false}
                />
              </CardContent>
            </Card>

            <Card className="border-border shadow-2xs">
              <CardHeader className="py-3 px-4 border-b border-border">
                <CardTitle className="text-xs font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                  <IconTag size={14} />
                  <span>Etiquetas</span>
                </CardTitle>
              </CardHeader>
              <CardContent className="p-4">
                <div className="flex flex-wrap gap-1.5">
                  {PROTO_LABELS.map((lbl) => {
                    const active = selectedItem.labelIds.includes(lbl.id);
                    return (
                      <button
                        key={lbl.id}
                        type="button"
                        onClick={() => handleToggleSidebarLabel(lbl.id)}
                        className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs font-medium transition-colors ${
                          active
                            ? "border-primary bg-primary/10 text-primary"
                            : "border-border bg-background text-muted-foreground hover:bg-muted/50"
                        }`}
                      >
                        <span
                          className="w-2 h-2 rounded-full shrink-0"
                          style={{ backgroundColor: lbl.color }}
                        />
                        <span>{lbl.name}</span>
                      </button>
                    );
                  })}
                </div>
              </CardContent>
            </Card>

            <Card className="border-border shadow-2xs" data-testid="proto-linked-tasks">
              <CardHeader className="py-3 px-4 border-b border-border">
                <CardTitle className="text-xs font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                  <IconGitPullRequest size={14} />
                  <span>Tarefas Vinculadas</span>
                </CardTitle>
              </CardHeader>
              <CardContent className="p-4 space-y-3">
                {selectedItem.linkedTasks.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    Nenhuma tarefa gerada ainda. Escolha abaixo a via proporcional ao risco.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {selectedItem.linkedTasks.map((task) => {
                      const isDone = task.stage === "6. Concluída";
                      return (
                        <div
                          key={task.code}
                          className="rounded-md border border-border bg-muted/20 p-2.5 space-y-1.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono text-xs font-bold text-foreground">
                              {task.code}
                            </span>
                            <StatusBadge
                              variant={task.mode === "express" ? "warning" : "primary"}
                            >
                              {task.mode === "express" ? "Expressa" : "Completa"}
                            </StatusBadge>
                          </div>
                          <div className="text-xs text-foreground truncate" title={task.title}>
                            {task.title}
                          </div>
                          <div className="flex items-center justify-between gap-2 pt-1">
                            <span className="text-[11px] text-muted-foreground">
                              {task.stage}
                            </span>
                            {!isDone && (
                              <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                className="h-6 px-2 text-[11px] gap-1"
                                onClick={() => handleCompleteLinkedTask(task.code)}
                              >
                                <IconCheck size={12} />
                                <span>Concluir</span>
                              </Button>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}

                <div className="grid grid-cols-2 gap-2 pt-2 border-t border-border">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    data-testid="proto-generate-express-btn"
                    title="Gerar Tarefa pela Via Expressa"
                    className="gap-1"
                    onClick={() => handleGenerateTask("express")}
                  >
                    <IconBolt size={14} />
                    <span>Expressa</span>
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    data-testid="proto-generate-full-btn"
                    title="Gerar Tarefa pela Via Completa"
                    className="gap-1"
                    onClick={() => handleGenerateTask("full")}
                  >
                    <IconGitPullRequest size={14} />
                    <span>Completa</span>
                  </Button>
                </div>
              </CardContent>
            </Card>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4" data-testid="proto-sol-list">
      <ListingHeader
        title="Protótipo · Solicitações"
        subtitle="Simulação visual estilo GitHub Issues com dados mockados."
        primaryActionLabel="Nova Solicitação"
        onPrimaryAction={handleOpenCreate}
        actions={
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="gap-1.5"
            onClick={handleResetMocks}
          >
            <IconRefresh size={14} />
            <span>Restaurar</span>
          </Button>
        }
      />

      <div className="flex flex-wrap items-center gap-1.5">
        {STATUS_TABS.map((tab) => {
          const active = statusFilter === tab.id;
          return (
            <Button
              key={tab.id}
              type="button"
              size="sm"
              variant={active ? "default" : "outline"}
              className="h-8 gap-1.5 text-xs"
              onClick={() => setStatusFilter(tab.id)}
            >
              <span>{tab.label}</span>
              <span className="font-mono text-[11px] opacity-80">
                {statusCounts[tab.id]}
              </span>
            </Button>
          );
        })}
      </div>

      <ListingFilters
        searchValue={searchQuery}
        onSearchChange={setSearchQuery}
        searchPlaceholder="Buscar código SOL-XXXX, título ou contexto..."
        onReset={
          hasActiveFilters
            ? () => {
                setStatusFilter("todas");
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
        {filteredItems.length === 0 ? (
          <EmptyState
            icon={<IconCircleDot className="w-8 h-8 text-muted-foreground" />}
            title="Nenhuma solicitação encontrada"
            description="Ajuste os filtros ou abra uma Nova Solicitação mockada para testar o fluxo."
            actionLabel="Nova Solicitação"
            onAction={handleOpenCreate}
          />
        ) : (
          <div className="divide-y divide-border">
            {filteredItems.map((item) => {
              const st = STATUS_META[item.status];
              const proj = projectsById.get(item.projectId);
              const msgCount = item.thread.filter((m) => m.authorType !== "system").length;
              return (
                <button
                  key={item.code}
                  type="button"
                  data-testid={`proto-sol-row-${item.code}`}
                  onClick={() => setSelectedCode(item.code)}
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
                      {item.labelIds.map((lblId) => {
                        const lbl = labelsById.get(lblId);
                        if (!lbl) return null;
                        return (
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
                        );
                      })}
                    </div>
                    <div className="flex items-center gap-3 text-xs text-muted-foreground shrink-0">
                      <span className="inline-flex items-center gap-1" title="Comentários">
                        <IconMessages className="w-3.5 h-3.5" />
                        {msgCount}
                      </span>
                      <span className="inline-flex items-center gap-1" title="Tarefas vinculadas">
                        <IconGitPullRequest className="w-3.5 h-3.5" />
                        {item.linkedTasks.length}
                      </span>
                    </div>
                  </div>
                  <div className="flex items-center gap-3 text-xs text-muted-foreground">
                    <span className="inline-flex items-center gap-1 font-medium text-foreground/80">
                      <IconFolder className="w-3.5 h-3.5" />
                      {proj?.name || "SoftForge"}
                    </span>
                    <span>por {item.authorName}</span>
                    <span>{item.createdAtLabel}</span>
                    {item.status === "fechada" && (
                      <span className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400">
                        <IconCircleCheck className="w-3.5 h-3.5" />
                        Concluída
                      </span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </DataTableCard>

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Nova Solicitação"
        subtitle="Preencha os dados mockados para validar a abertura e a conversa."
        size="lg"
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
              Cancelar
            </Button>
            <Button
              type="button"
              data-testid="proto-create-submit-btn"
              disabled={!newTitle.trim() || !newProjectId}
              onClick={handleCreateSolicitation}
            >
              Abrir
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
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
              placeholder="Ex.: Melhorar visualização das fotos do RDO"
            />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-foreground">
              Contexto e objetivo (Markdown)
            </label>
            <textarea
              value={newBody}
              onChange={(e) => setNewBody(e.target.value)}
              rows={4}
              placeholder="Descreva o cenário e o comportamento esperado..."
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
            />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-foreground">Etiquetas</label>
            <div className="flex flex-wrap gap-2">
              {PROTO_LABELS.map((lbl) => {
                const active = newLabelIds.includes(lbl.id);
                return (
                  <button
                    key={lbl.id}
                    type="button"
                    onClick={() =>
                      setNewLabelIds((prev) =>
                        prev.includes(lbl.id)
                          ? prev.filter((id) => id !== lbl.id)
                          : [...prev, lbl.id]
                      )
                    }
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
        </div>
      </Modal>
    </div>
  );
};
