import React, { useCallback, useEffect, useState } from "react";
import {
  IconArrowDownLeft,
  IconArrowUpRight,
  IconEdit,
  IconFolders,
  IconPlus,
  IconRefresh,
  IconTrash,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import type { FeatureMetadata } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_categories",
  appId: "financas",
  slug: "categorias",
  aliases: ["categories", "financial_categories", "categorias-financeiras", "naturezas"],
  label: "Categorias Financeiras",
  icon: IconFolders,
  category: "addon",
  order: 70,
  showInSidebar: false,
};

const TYPE_OPTIONS: SearchableOption[] = [
  { value: "expense", label: "Natureza de Despesa (Saídas — 2.x)" },
  { value: "income", label: "Natureza de Receita (Entradas — 1.x)" },
];

function formatBrl(val: number | undefined | null): string {
  const n = typeof val === "number" && !Number.isNaN(val) ? val : 0;
  return n.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export const FinancasCategoriesView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();

  const [rows, setRows] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [activeTab, setActiveTab] = useState<"all" | "expense" | "income">("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);

  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [categoryType, setCategoryType] = useState("expense");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const fetchCategories = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (activeTab !== "all") params.set("category_type", activeTab);
      if (searchQuery.trim()) params.set("q", searchQuery.trim());
      const res = await AXIOS_INSTANCE.get(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/categories?${params.toString()}`
      );
      setRows(res.data || []);
    } catch (err) {
      console.error("Erro ao carregar categorias financeiras:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, activeTab, searchQuery]);

  useEffect(() => {
    fetchCategories();
  }, [fetchCategories]);

  const handleOpenCreate = () => {
    setEditingId(null);
    const defaultType = activeTab === "income" ? "income" : "expense";
    setCategoryType(defaultType);
    setCode(defaultType === "income" ? "1.06" : "2.09");
    setName("");
    setDescription("");
    setShowForm(true);
  };

  const handleOpenEdit = (cat: any) => {
    setEditingId(cat.id);
    setCode(cat.code || "");
    setName(cat.name || "");
    setCategoryType(cat.category_type || "expense");
    setDescription(cat.description || "");
    setShowForm(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !code.trim() || !name.trim()) return;
    setSubmitting(true);
    setFeedback(null);
    try {
      const body = {
        code: code.trim(),
        name: name.trim(),
        category_type: categoryType,
        description: description.trim() || undefined,
      };
      if (editingId) {
        await AXIOS_INSTANCE.patch(
          `/api/v1/workspaces/${activeWorkspace.id}/financas/categories/${editingId}`,
          body
        );
        setFeedback("Categoria financeira atualizada com sucesso.");
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/financas/categories`,
          body
        );
        setFeedback("Nova categoria financeira criada com sucesso.");
      }
      setShowForm(false);
      await fetchCategories();
    } catch (err: any) {
      setFeedback(err?.response?.data?.detail || "Erro ao salvar categoria.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (id: string) => {
    if (!activeWorkspace) return;
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/categories/${id}`
      );
      setFeedback(res.data?.message || "Categoria removida.");
      await fetchCategories();
    } catch (err: any) {
      setFeedback(err?.response?.data?.detail || "Não foi possível excluir a categoria.");
    }
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Categorias Financeiras"
        subtitle="Plano de contas hierárquico de receitas (1.x) e despesas (2.x)."
        primaryActionLabel="Nova Categoria"
        primaryActionIcon={<IconPlus className="h-4 w-4" />}
        onPrimaryAction={handleOpenCreate}
        actions={
          <Button variant="outline" size="sm" onClick={fetchCategories} disabled={loading}>
            <IconRefresh className="mr-1.5 h-4 w-4" />
            Atualizar
          </Button>
        }
      />

      {feedback && (
        <div className="rounded-md border border-primary/30 bg-primary/5 px-4 py-2.5 text-xs font-medium text-foreground">
          {feedback}
        </div>
      )}

      {showForm && (
        <Card className="border-primary/40">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">
              {editingId ? "Editar Categoria Financeira" : "Nova Categoria no Plano de Contas"}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSave} className="grid grid-cols-1 gap-3 md:grid-cols-6">
              <div>
                <ClearableInput
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  onClear={() => setCode("")}
                  placeholder="Código (ex: 2.09)"
                  required
                />
              </div>
              <div className="md:col-span-2">
                <ClearableInput
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                  placeholder="Nome da Categoria Financeira"
                  required
                />
              </div>
              <div>
                <SearchableSelect
                  options={TYPE_OPTIONS}
                  value={categoryType}
                  onChange={setCategoryType}
                  placeholder="Natureza"
                />
              </div>
              <div>
                <ClearableInput
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  onClear={() => setDescription("")}
                  placeholder="Descrição opcional"
                />
              </div>
              <div className="flex items-center justify-end gap-2">
                <Button type="button" variant="ghost" size="sm" onClick={() => setShowForm(false)}>
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={submitting}>
                  Salvar
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <ListingFilters
        searchValue={searchQuery}
        onSearchChange={setSearchQuery}
        searchPlaceholder="Buscar por código (1.01, 2.01) ou descrição..."
        leftSlot={
          <div className="flex items-center gap-1.5">
            <Button
              size="sm"
              variant={activeTab === "all" ? "default" : "outline"}
              onClick={() => setActiveTab("all")}
            >
              Todas
            </Button>
            <Button
              size="sm"
              variant={activeTab === "income" ? "default" : "outline"}
              onClick={() => setActiveTab("income")}
            >
              <IconArrowDownLeft className="mr-1 h-3.5 w-3.5 text-emerald-600" />
              Receitas (1.x)
            </Button>
            <Button
              size="sm"
              variant={activeTab === "expense" ? "default" : "outline"}
              onClick={() => setActiveTab("expense")}
            >
              <IconArrowUpRight className="mr-1 h-3.5 w-3.5 text-rose-600" />
              Despesas (2.x)
            </Button>
          </div>
        }
      />

      <DataTableCard>
        {rows.length === 0 ? (
          <EmptyState
            icon={<IconFolders className="h-5 w-5" />}
            title="Nenhuma categoria financeira encontrada"
            description="Crie categorias de receitas (1.x) e despesas (2.x) para classificar seus lançamentos."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold">Código</th>
                  <th className="px-4 py-3 font-semibold">Categoria Financeira</th>
                  <th className="px-4 py-3 font-semibold">Natureza</th>
                  <th className="px-4 py-3 font-semibold">Descrição</th>
                  <th className="px-4 py-3 text-right font-semibold">Títulos</th>
                  <th className="px-4 py-3 text-right font-semibold">Total Movimentado</th>
                  <th className="px-4 py-3 text-right font-semibold">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {rows.map((cat) => {
                  const isInc = cat.category_type === "income";
                  return (
                    <tr key={cat.id} className="hover:bg-muted/30">
                      <td className="px-4 py-3 font-mono font-semibold text-primary">
                        {cat.code}
                      </td>
                      <td className="px-4 py-3 font-semibold text-foreground">{cat.name}</td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex items-center gap-1 font-medium ${
                            isInc ? "text-emerald-600" : "text-rose-600"
                          }`}
                        >
                          {isInc ? (
                            <IconArrowDownLeft className="h-3.5 w-3.5" />
                          ) : (
                            <IconArrowUpRight className="h-3.5 w-3.5" />
                          )}
                          {isInc ? "Receita (1.x)" : "Despesa (2.x)"}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        {cat.description || "--"}
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-muted-foreground">
                        {cat.entries_count || 0}
                      </td>
                      <td
                        className={`px-4 py-3 text-right font-mono font-semibold ${
                          isInc ? "text-emerald-600" : "text-rose-600"
                        }`}
                      >
                        R$ {formatBrl(cat.total_amount)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <ActionMenu align="right" title={`Ações de ${cat.name}`}>
                          <ActionMenuItem
                            icon={<IconEdit className="h-4 w-4" />}
                            onClick={() => handleOpenEdit(cat)}
                          >
                            Editar Categoria
                          </ActionMenuItem>
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconTrash className="h-4 w-4" />}
                            variant="danger"
                            onClick={() => handleDelete(cat.id)}
                          >
                            Excluir Categoria
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>
    </div>
  );
};

export default FinancasCategoriesView;
