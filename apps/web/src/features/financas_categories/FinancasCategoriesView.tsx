import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconChevronDown,
  IconChevronRight,
  IconChevronsDown,
  IconChevronsUp,
  IconCirclePlus,
  IconEdit,
  IconFolders,
  IconPlus,
  IconRefresh,
  IconTrash,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { Modal } from "@/components/ui/modal";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import { Switch } from "@/components/ui/switch";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { CategoryFormModal, type FinancasCategoryItem } from "./CategoryFormModal";

export { FEATURE_META } from "./meta";

function formatBrl(val: number | undefined | null): string {
  const n = typeof val === "number" && !Number.isNaN(val) ? val : 0;
  return n.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export const FinancasCategoriesView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();

  const [rows, setRows] = useState<FinancasCategoryItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [activeTab, setActiveTab] = useState<"income" | "expense">("expense");
  const [searchQuery, setSearchQuery] = useState("");
  const [showInactive, setShowInactive] = useState(false);
  const [collapsedIds, setCollapsedIds] = useState<Set<string>>(() => new Set());
  const [feedback, setFeedback] = useState<{ kind: "info" | "error"; text: string } | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editingCategory, setEditingCategory] = useState<FinancasCategoryItem | null>(null);
  const [initialParentId, setInitialParentId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<FinancasCategoryItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  const fetchCategories = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (searchQuery.trim()) params.set("q", searchQuery.trim());
      const query = params.toString();
      const res = await AXIOS_INSTANCE.get(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/categories${query ? `?${query}` : ""}`
      );
      setRows(res.data || []);
    } catch (err) {
      console.error("Erro ao carregar categorias financeiras:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, searchQuery]);

  useEffect(() => {
    fetchCategories();
  }, [fetchCategories]);

  const byId = useMemo(() => {
    const map = new Map<string, FinancasCategoryItem>();
    for (const item of rows) {
      map.set(item.id, item);
    }
    return map;
  }, [rows]);

  const tabCounts = useMemo(() => {
    let income = 0;
    let expense = 0;
    for (const item of rows) {
      if (!showInactive && !item.status) continue;
      if (item.category_type === "income") income += 1;
      else expense += 1;
    }
    return { income, expense };
  }, [rows, showInactive]);

  const tabRows = useMemo(() => {
    const filteredByTab = rows.filter((item) => item.category_type === activeTab);
    if (showInactive) return filteredByTab;

    // Mantém ancestrais de qualquer nó ativo para preservar integridade visual da árvore
    const activeBranchIds = new Set<string>();
    for (const item of filteredByTab) {
      if (item.status) {
        let curr: FinancasCategoryItem | undefined = item;
        const visited = new Set<string>();
        while (curr && !visited.has(curr.id)) {
          visited.add(curr.id);
          activeBranchIds.add(curr.id);
          curr = curr.parent_id ? byId.get(curr.parent_id) : undefined;
        }
      }
    }
    return filteredByTab.filter((item) => activeBranchIds.has(item.id));
  }, [rows, activeTab, showInactive, byId]);

  const childrenInTabMap = useMemo(() => {
    const map = new Map<string, number>();
    for (const item of tabRows) {
      if (item.parent_id) {
        map.set(item.parent_id, (map.get(item.parent_id) || 0) + 1);
      }
    }
    return map;
  }, [tabRows]);

  const visibleRows = useMemo(() => {
    const hasSearch = Boolean(searchQuery.trim());
    if (hasSearch || collapsedIds.size === 0) return tabRows;

    return tabRows.filter((item) => {
      let pid = item.parent_id;
      const visited = new Set<string>();
      while (pid && !visited.has(pid)) {
        visited.add(pid);
        if (collapsedIds.has(pid)) return false;
        pid = byId.get(pid)?.parent_id || null;
      }
      return true;
    });
  }, [tabRows, collapsedIds, searchQuery, byId]);

  const expandableIdsInTab = useMemo(
    () => tabRows.filter((item) => (childrenInTabMap.get(item.id) || 0) > 0).map((item) => item.id),
    [tabRows, childrenInTabMap]
  );

  const toggleExpand = (id: string) => {
    setCollapsedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleExpandAll = () => {
    setCollapsedIds((prev) => {
      const next = new Set(prev);
      for (const id of expandableIdsInTab) next.delete(id);
      return next;
    });
  };

  const handleCollapseAll = () => {
    setCollapsedIds((prev) => {
      const next = new Set(prev);
      for (const id of expandableIdsInTab) next.add(id);
      return next;
    });
  };

  const handleOpenCreateRoot = () => {
    setEditingCategory(null);
    setInitialParentId(null);
    setModalOpen(true);
  };

  const handleOpenCreateChild = (parent: FinancasCategoryItem) => {
    setEditingCategory(null);
    setInitialParentId(parent.id);
    setCollapsedIds((prev) => {
      const next = new Set(prev);
      next.delete(parent.id);
      return next;
    });
    setModalOpen(true);
  };

  const handleOpenEdit = (cat: FinancasCategoryItem) => {
    setEditingCategory(cat);
    setInitialParentId(cat.parent_id);
    setModalOpen(true);
  };

  const handleConfirmDelete = async () => {
    if (!activeWorkspace || !deleteTarget) return;
    setDeleting(true);
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/categories/${deleteTarget.id}`
      );
      setFeedback({
        kind: "info",
        text: res.data?.message || `Categoria "${deleteTarget.name}" removida.`,
      });
      setDeleteTarget(null);
      await fetchCategories();
    } catch (err: any) {
      setFeedback({
        kind: "error",
        text: err?.response?.data?.detail || "Não foi possível excluir a categoria.",
      });
      setDeleteTarget(null);
    } finally {
      setDeleting(false);
    }
  };

  const isSearching = Boolean(searchQuery.trim());

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Categorias Financeiras"
        subtitle="Plano de contas em 3 níveis: Grupo, Subgrupo e Categoria."
        primaryActionLabel="Nova Categoria"
        primaryActionIcon={<IconPlus className="h-4 w-4" />}
        onPrimaryAction={handleOpenCreateRoot}
        actions={
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={handleExpandAll}
              disabled={expandableIdsInTab.length === 0}
            >
              <IconChevronsDown className="mr-1.5 h-4 w-4" />
              Expandir tudo
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={handleCollapseAll}
              disabled={expandableIdsInTab.length === 0}
            >
              <IconChevronsUp className="mr-1.5 h-4 w-4" />
              Recolher tudo
            </Button>
            <Button variant="outline" size="sm" onClick={fetchCategories} disabled={loading}>
              <IconRefresh className="mr-1.5 h-4 w-4" />
              Atualizar
            </Button>
          </div>
        }
      />

      {feedback && (
        <div
          className={`rounded-md border px-4 py-2.5 text-xs font-medium ${
            feedback.kind === "error"
              ? "border-destructive/40 bg-destructive/10 text-destructive"
              : "border-primary/30 bg-primary/5 text-foreground"
          }`}
        >
          {feedback.text}
        </div>
      )}

      <ListingFilters
        searchValue={searchQuery}
        onSearchChange={setSearchQuery}
        searchPlaceholder="Pesquisar por código (2.2), nome ou descrição..."
        showColumnSelector={false}
        rightSlot={
          <Switch
            size="sm"
            checked={showInactive}
            onCheckedChange={setShowInactive}
            label="Mostrar inativas"
          />
        }
      />

      <DataTableCard className="overflow-hidden">
        <div
          role="tablist"
          aria-label="Natureza das categorias financeiras"
          className="grid grid-cols-2 border-b border-border/60 bg-muted/20"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "income"}
            onClick={() => setActiveTab("income")}
            className={`px-4 py-3 text-center text-xs font-semibold transition-colors border-b-2 ${
              activeTab === "income"
                ? "border-primary bg-card text-foreground"
                : "border-transparent text-muted-foreground hover:text-foreground hover:bg-muted/30"
            }`}
          >
            Categorias de receita ({tabCounts.income})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "expense"}
            onClick={() => setActiveTab("expense")}
            className={`px-4 py-3 text-center text-xs font-semibold transition-colors border-b-2 border-l border-l-border/50 ${
              activeTab === "expense"
                ? "border-b-primary bg-card text-foreground"
                : "border-b-transparent text-muted-foreground hover:text-foreground hover:bg-muted/30"
            }`}
          >
            Categorias de despesa ({tabCounts.expense})
          </button>
        </div>

        {visibleRows.length === 0 ? (
          <EmptyState
            icon={<IconFolders className="h-5 w-5" />}
            title="Nenhuma categoria encontrada"
            description="Crie grupos, subgrupos e categorias folha para classificar suas receitas e despesas."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="w-full px-4 py-3 font-semibold">Nome da categoria</th>
                  <th className="whitespace-nowrap w-px px-4 py-3 text-right font-semibold">
                    Títulos
                  </th>
                  <th className="whitespace-nowrap w-px px-4 py-3 text-right font-semibold">
                    Total Movimentado
                  </th>
                  <th className="whitespace-nowrap w-px px-4 py-3 text-right font-semibold">
                    Ações
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {visibleRows.map((cat) => {
                  const hasChildren = (childrenInTabMap.get(cat.id) || 0) > 0;
                  const isCollapsed = !isSearching && collapsedIds.has(cat.id);
                  const canAddChild = cat.level < 3 && cat.entries_count === 0;
                  const canShowDelete = cat.subcategories_count === 0;
                  const deleteBlockedByEntries = cat.entries_count > 0;

                  const indentClass =
                    cat.level === 1 ? "pl-4" : cat.level === 2 ? "pl-10" : "pl-16";
                  const rowBgClass =
                    cat.level === 1
                      ? "bg-card hover:bg-muted/30"
                      : cat.level === 2
                        ? "bg-muted/10 hover:bg-muted/30"
                        : "bg-card hover:bg-muted/20";
                  const labelClass =
                    cat.level === 1
                      ? "font-semibold text-foreground"
                      : cat.level === 2
                        ? "font-medium text-foreground/90"
                        : "font-normal text-foreground";
                  const amountClass =
                    cat.category_type === "income" ? "text-emerald-600" : "text-rose-600";

                  return (
                    <tr
                      key={cat.id}
                      data-level={cat.level}
                      className={`${rowBgClass} ${!cat.status ? "opacity-60" : ""}`}
                    >
                      <td className={`py-2.5 pr-4 ${indentClass}`}>
                        <div className="flex items-center gap-1.5 min-w-0">
                          {hasChildren ? (
                            <button
                              type="button"
                              onClick={() => toggleExpand(cat.id)}
                              aria-label={
                                isCollapsed
                                  ? `Expandir ${cat.name}`
                                  : `Recolher ${cat.name}`
                              }
                              aria-expanded={!isCollapsed}
                              className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-muted-foreground hover:bg-muted hover:text-foreground"
                            >
                              {isCollapsed ? (
                                <IconChevronRight className="h-3.5 w-3.5" />
                              ) : (
                                <IconChevronDown className="h-3.5 w-3.5" />
                              )}
                            </button>
                          ) : (
                            <span className="inline-block w-5 shrink-0" />
                          )}

                          <span
                            className={`truncate ${labelClass}`}
                            title={cat.description ? `${cat.full_path} — ${cat.description}` : cat.full_path}
                          >
                            <span className="font-mono text-muted-foreground mr-2">
                              {cat.code}
                            </span>
                            {cat.name}
                            {!cat.status && (
                              <span className="ml-2 text-[11px] font-normal text-muted-foreground">
                                (Inativa)
                              </span>
                            )}
                          </span>
                        </div>
                      </td>

                      <td className="whitespace-nowrap w-px px-4 py-2.5 text-right font-mono text-muted-foreground">
                        {cat.consolidated_entries_count}
                      </td>

                      <td
                        className={`whitespace-nowrap w-px px-4 py-2.5 text-right font-mono font-medium ${
                          cat.consolidated_total_amount > 0
                            ? amountClass
                            : "text-muted-foreground"
                        }`}
                      >
                        R$ {formatBrl(cat.consolidated_total_amount)}
                      </td>

                      <td className="whitespace-nowrap w-px px-4 py-2.5 text-right">
                        <div className="inline-flex items-center justify-end gap-1">
                          {canAddChild && (
                            <button
                              type="button"
                              onClick={() => handleOpenCreateChild(cat)}
                              title="Adicionar subcategoria"
                              aria-label={`Adicionar subcategoria em ${cat.name}`}
                              className="inline-flex h-7 w-7 items-center justify-center rounded text-primary hover:bg-primary/10 transition-colors"
                            >
                              <IconCirclePlus className="h-4 w-4" />
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleOpenEdit(cat)}
                            title="Editar categoria"
                            aria-label={`Editar ${cat.name}`}
                            className="inline-flex h-7 w-7 items-center justify-center rounded text-muted-foreground hover:bg-muted hover:text-foreground transition-colors"
                          >
                            <IconEdit className="h-4 w-4" />
                          </button>
                          {canShowDelete && (
                            <button
                              type="button"
                              disabled={deleteBlockedByEntries}
                              onClick={() => setDeleteTarget(cat)}
                              title={
                                deleteBlockedByEntries
                                  ? "Categoria possui lançamentos vinculados — inative-a em Editar"
                                  : "Excluir categoria"
                              }
                              aria-label={`Excluir ${cat.name}`}
                              className={`inline-flex h-7 w-7 items-center justify-center rounded transition-colors ${
                                deleteBlockedByEntries
                                  ? "cursor-not-allowed text-muted-foreground/40"
                                  : "text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                              }`}
                            >
                              <IconTrash className="h-4 w-4" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>

      {activeWorkspace && (
        <CategoryFormModal
          open={modalOpen}
          workspaceId={activeWorkspace.id}
          categories={rows}
          editingCategory={editingCategory}
          initialParentId={initialParentId}
          initialType={activeTab}
          onClose={() => setModalOpen(false)}
          onSaved={async (keepOpen, msg) => {
            setFeedback({ kind: "info", text: msg });
            if (!keepOpen) {
              setModalOpen(false);
            }
            await fetchCategories();
          }}
        />
      )}

      <Modal
        open={Boolean(deleteTarget)}
        onClose={() => !deleting && setDeleteTarget(null)}
        size="sm"
        title="Excluir categoria financeira"
        subtitle={deleteTarget ? `${deleteTarget.code} · ${deleteTarget.name}` : undefined}
        footer={
          <>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={deleting}
              onClick={() => setDeleteTarget(null)}
            >
              Cancelar
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              disabled={deleting}
              onClick={handleConfirmDelete}
            >
              {deleting ? "Excluindo..." : "Excluir"}
            </Button>
          </>
        }
      >
        <p className="text-xs text-muted-foreground">
          Tem certeza que deseja excluir esta categoria folha? Esta ação não poderá ser desfeita.
        </p>
      </Modal>
    </div>
  );
};

export default FinancasCategoriesView;
