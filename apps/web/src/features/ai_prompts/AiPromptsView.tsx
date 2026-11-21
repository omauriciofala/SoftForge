import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconCheck,
  IconCopy,
  IconEdit,
  IconEye,
  IconTag,
  IconTemplate,
  IconTrash,
  IconVariable,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { Modal } from "@/components/ui/modal";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  type AiPromptTemplateItem,
  aiPromptsKeys,
  createAiPrompt,
  deleteAiPrompt,
  listAiPrompts,
  updateAiPrompt,
} from "./aiPromptsApi";

export { FEATURE_META } from "./meta";

const CATEGORY_OPTIONS = [
  { value: "geral", label: "Geral" },
  { value: "engenharia", label: "Engenharia" },
  { value: "atendimento", label: "Atendimento" },
  { value: "negocio", label: "Negócio" },
  { value: "documentacao", label: "Documentação" },
];

function extractVarsLocal(content: string): string[] {
  const matches = content.match(/\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}/g) || [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of matches) {
    const clean = raw.replace(/^\{\{\s*|\s*\}\}$/g, "");
    if (!seen.has(clean)) {
      seen.add(clean);
      out.push(clean);
    }
  }
  return out;
}

export const AiPromptsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const wsId = activeWorkspace?.id || "";
  const queryClient = useQueryClient();

  const [categoryTab, setCategoryTab] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [previewPrompt, setPreviewPrompt] = useState<AiPromptTemplateItem | null>(null);
  const [editing, setEditing] = useState<AiPromptTemplateItem | null>(null);

  const [name, setName] = useState("");
  const [category, setCategory] = useState("geral");
  const [description, setDescription] = useState("");
  const [content, setContent] = useState("");
  const [tagsText, setTagsText] = useState("");
  const [isActive, setIsActive] = useState(true);

  const promptsQuery = useQuery({
    queryKey: aiPromptsKeys.all(wsId),
    queryFn: () => listAiPrompts(wsId),
    enabled: Boolean(wsId),
  });

  const prompts = promptsQuery.data || [];

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: aiPromptsKeys.all(wsId) });
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      const tags = tagsText
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      const payload = {
        name: name.trim(),
        category,
        description: description.trim() || null,
        content: content.trim(),
        tags_json: tags,
        is_active: isActive,
      };
      if (editing) {
        return updateAiPrompt(wsId, editing.id, payload);
      }
      return createAiPrompt(wsId, payload);
    },
    onSuccess: () => {
      setIsModalOpen(false);
      invalidate();
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteAiPrompt(wsId, id),
    onSuccess: invalidate,
  });

  const duplicateMutation = useMutation({
    mutationFn: (item: AiPromptTemplateItem) =>
      createAiPrompt(wsId, {
        name: `${item.name} (Cópia)`,
        category: item.category,
        description: item.description || null,
        content: item.content,
        tags_json: item.tags_json,
        is_active: item.is_active,
      }),
    onSuccess: invalidate,
  });

  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return prompts.filter((p) => {
      if (categoryTab !== "all" && p.category !== categoryTab) return false;
      if (!q) return true;
      return (
        p.name.toLowerCase().includes(q) ||
        (p.description || "").toLowerCase().includes(q) ||
        p.content.toLowerCase().includes(q)
      );
    });
  }, [prompts, categoryTab, searchQuery]);

  const detectedVars = useMemo(() => extractVarsLocal(content), [content]);

  const openCreateModal = () => {
    setEditing(null);
    setName("");
    setCategory("geral");
    setDescription("");
    setContent("Analise o contexto de {{assunto}} e entregue um plano objetivo para {{publico}}.");
    setTagsText("");
    setIsActive(true);
    setIsModalOpen(true);
  };

  const openEditModal = (item: AiPromptTemplateItem) => {
    setEditing(item);
    setName(item.name);
    setCategory(item.category);
    setDescription(item.description || "");
    setContent(item.content);
    setTagsText(item.tags_json.join(", "));
    setIsActive(item.is_active);
    setIsModalOpen(true);
  };

  const activeCount = prompts.filter((p) => p.is_active).length;
  const withVarsCount = prompts.filter((p) => p.variables_json.length > 0).length;
  const distinctCats = new Set(prompts.map((p) => p.category)).size;

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Biblioteca de Prompts"
        subtitle="Templates reutilizáveis com variáveis {{var}} do Workspace"
        primaryActionLabel="Novo Prompt"
        onPrimaryAction={openCreateModal}
      />

      <KpiGrid cols={4}>
        <KpiCard label="Templates" value={prompts.length} icon={<IconTemplate size={18} />} />
        <KpiCard
          label="Ativos"
          value={activeCount}
          icon={<IconCheck size={18} />}
          variant="success"
        />
        <KpiCard
          label="Parametrizados"
          value={withVarsCount}
          icon={<IconVariable size={18} />}
        />
        <KpiCard label="Categorias" value={distinctCats} icon={<IconTag size={18} />} />
      </KpiGrid>

      <ListingFilters
        tabs={[
          { id: "all", label: "Todos", count: prompts.length },
          { id: "geral", label: "Geral" },
          { id: "engenharia", label: "Engenharia" },
          { id: "atendimento", label: "Atendimento" },
          { id: "negocio", label: "Negócio" },
        ]}
        activeTab={categoryTab}
        onTabChange={setCategoryTab}
        searchValue={searchQuery}
        onSearchChange={setSearchQuery}
        searchPlaceholder="Buscar templates..."
        tableKey="ai_prompts_list"
      />

      <DataTableCard tableKey="ai_prompts_list">
        {filtered.length === 0 ? (
          <EmptyState
            icon={<IconTemplate size={24} />}
            title="Nenhum template encontrado"
            description="Crie templates com variáveis {{campo}} para usar nos Assistentes e no Chat IA."
            actionLabel="Novo Prompt"
            onAction={openCreateModal}
          />
        ) : (
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                <th className="w-12 py-2.5 px-3 text-center">Ações</th>
                <th className="py-2.5 px-3">Nome</th>
                <th className="py-2.5 px-3">Categoria</th>
                <th className="py-2.5 px-3">Variáveis</th>
                <th className="py-2.5 px-3">Versão</th>
                <th className="py-2.5 px-3">Estado</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border text-xs">
              {filtered.map((item) => (
                <tr key={item.id} className="hover:bg-muted/40 transition-colors">
                  <td className="py-2 px-3 text-center">
                    <ActionMenu>
                      <ActionMenuItem
                        icon={<IconEye size={14} />}
                        label="Visualizar"
                        onClick={() => setPreviewPrompt(item)}
                      />
                      <ActionMenuItem
                        icon={<IconEdit size={14} />}
                        label="Editar"
                        onClick={() => openEditModal(item)}
                      />
                      <ActionMenuItem
                        icon={<IconCopy size={14} />}
                        label="Duplicar"
                        onClick={() => duplicateMutation.mutate(item)}
                      />
                      <ActionMenuSeparator />
                      <ActionMenuItem
                        icon={<IconTrash size={14} />}
                        label="Excluir"
                        variant="danger"
                        onClick={() => deleteMutation.mutate(item.id)}
                      />
                    </ActionMenu>
                  </td>
                  <td className="py-2 px-3">
                    <div className="font-semibold text-foreground">{item.name}</div>
                    {item.description && (
                      <div className="text-[11px] text-muted-foreground truncate max-w-md">
                        {item.description}
                      </div>
                    )}
                  </td>
                  <td className="py-2 px-3">{item.category}</td>
                  <td className="py-2 px-3 font-mono text-muted-foreground">
                    {item.variables_json.length > 0
                      ? item.variables_json.map((v) => `{{${v}}}`).join(", ")
                      : "—"}
                  </td>
                  <td className="py-2 px-3 font-mono">v{item.version}</td>
                  <td className="py-2 px-3">{item.is_active ? "Ativo" : "Inativo"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </DataTableCard>

      <Modal
        open={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        title={editing ? "Editar Prompt" : "Novo Template de Prompt"}
        icon={<IconTemplate size={16} />}
        size="lg"
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <Button type="button" variant="outline" size="sm" onClick={() => setIsModalOpen(false)}>
              Cancelar
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={saveMutation.isPending || !name.trim() || !content.trim()}
              onClick={() => saveMutation.mutate()}
            >
              {saveMutation.isPending ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">Nome</label>
              <ClearableInput
                value={name}
                onChange={(e) => setName(e.target.value)}
                onClear={() => setName("")}
                placeholder="Ex: Resumo de Reunião"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">Categoria</label>
              <SearchableSelect
                options={CATEGORY_OPTIONS}
                value={category}
                onChange={(val) => setCategory(val || "geral")}
                clearable={false}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">Descrição</label>
              <ClearableInput
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                onClear={() => setDescription("")}
                placeholder="Quando usar este template"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">Tags (separadas por vírgula)</label>
              <ClearableInput
                value={tagsText}
                onChange={(e) => setTagsText(e.target.value)}
                onClear={() => setTagsText("")}
                placeholder="ex: vendas, resumo"
              />
            </div>
          </div>

          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Conteúdo do Prompt (use {"{{variavel}}"} para campos dinâmicos)
            </label>
            <textarea
              rows={6}
              value={content}
              onChange={(e) => setContent(e.target.value)}
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs font-mono text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
            />
            {detectedVars.length > 0 && (
              <p className="text-[11px] text-muted-foreground">
                Variáveis detectadas:{" "}
                <span className="font-mono text-foreground">
                  {detectedVars.map((v) => `{{${v}}}`).join(", ")}
                </span>
              </p>
            )}
          </div>

          <Switch checked={isActive} onCheckedChange={setIsActive} label="Template ativo" />
        </div>
      </Modal>

      <Modal
        open={Boolean(previewPrompt)}
        onClose={() => setPreviewPrompt(null)}
        title={previewPrompt?.name || "Pré-visualização"}
        subtitle={previewPrompt?.description || undefined}
        size="lg"
      >
        {previewPrompt && (
          <div className="space-y-3">
            <MarkdownRenderer content={previewPrompt.content} />
          </div>
        )}
      </Modal>
    </div>
  );
};
