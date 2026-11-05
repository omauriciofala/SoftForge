import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconChartPie,
  IconEdit,
  IconPlus,
  IconRefresh,
  IconTrash,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import type { FeatureMetadata } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_cost_centers",
  appId: "financas",
  slug: "centros-de-custo",
  aliases: ["costcenters", "cost_centers", "centro-de-custos"],
  label: "Centro de Custos",
  icon: IconChartPie,
  category: "addon",
  order: 60,
  showInSidebar: false,
};

function formatBrl(val: number | undefined | null): string {
  const n = typeof val === "number" && !Number.isNaN(val) ? val : 0;
  return n.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export const FinancasCostCentersView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();

  const [rows, setRows] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);

  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const fetchCostCenters = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (searchQuery.trim()) params.set("q", searchQuery.trim());
      const res = await AXIOS_INSTANCE.get(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/cost-centers?${params.toString()}`
      );
      setRows(res.data || []);
    } catch (err) {
      console.error("Erro ao carregar centros de custo:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, searchQuery]);

  useEffect(() => {
    fetchCostCenters();
  }, [fetchCostCenters]);

  const handleOpenCreate = () => {
    setEditingId(null);
    const nextNum = String(rows.length + 1).padStart(2, "0");
    setCode(`CC-${nextNum}`);
    setName("");
    setDescription("");
    setShowForm(true);
  };

  const handleOpenEdit = (cc: any) => {
    setEditingId(cc.id);
    setCode(cc.code || "");
    setName(cc.name || "");
    setDescription(cc.description || "");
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
        description: description.trim() || undefined,
      };
      if (editingId) {
        await AXIOS_INSTANCE.patch(
          `/api/v1/workspaces/${activeWorkspace.id}/financas/cost-centers/${editingId}`,
          body
        );
        setFeedback("Centro de custo atualizado com sucesso.");
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/financas/cost-centers`,
          body
        );
        setFeedback("Novo centro de custo criado com sucesso.");
      }
      setShowForm(false);
      await fetchCostCenters();
    } catch (err: any) {
      setFeedback(err?.response?.data?.detail || "Erro ao salvar centro de custo.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (id: string) => {
    if (!activeWorkspace) return;
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/financas/cost-centers/${id}`
      );
      setFeedback(res.data?.message || "Centro de custo excluído.");
      await fetchCostCenters();
    } catch (err: any) {
      setFeedback(err?.response?.data?.detail || "Não foi possível excluir o centro de custo.");
    }
  };

  const totals = useMemo(() => {
    const totalExpenses = rows.reduce((acc, r) => acc + (r.total_expenses || 0), 0);
    const totalIncomes = rows.reduce((acc, r) => acc + (r.total_incomes || 0), 0);
    const totalEntries = rows.reduce((acc, r) => acc + (r.entries_count || 0), 0);
    return { totalExpenses, totalIncomes, totalEntries };
  }, [rows]);

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Centro de Custos"
        subtitle="Segmentação orçamentária por departamentos e unidades."
        primaryActionLabel="Novo Centro de Custo"
        primaryActionIcon={<IconPlus className="h-4 w-4" />}
        onPrimaryAction={handleOpenCreate}
        actions={
          <Button variant="outline" size="sm" onClick={fetchCostCenters} disabled={loading}>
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

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase">
              Centros Cadastrados
            </CardDescription>
            <CardTitle className="text-base font-mono">
              {rows.length} centro(s) • {totals.totalEntries} lançamentos
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase text-emerald-600">
              Receitas Alocadas
            </CardDescription>
            <CardTitle className="text-base font-mono text-emerald-600">
              R$ {formatBrl(totals.totalIncomes)}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-1.5">
            <CardDescription className="text-[11px] uppercase text-rose-600">
              Despesas Alocadas
            </CardDescription>
            <CardTitle className="text-base font-mono text-rose-600">
              R$ {formatBrl(totals.totalExpenses)}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>

      {showForm && (
        <Card className="border-primary/40">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">
              {editingId ? "Editar Centro de Custo" : "Novo Centro de Custo"}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSave} className="grid grid-cols-1 gap-3 md:grid-cols-5">
              <div>
                <ClearableInput
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  onClear={() => setCode("")}
                  placeholder="Código (ex: CC-07)"
                  required
                />
              </div>
              <div className="md:col-span-2">
                <ClearableInput
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                  placeholder="Nome do Centro de Custo"
                  required
                />
              </div>
              <div>
                <ClearableInput
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  onClear={() => setDescription("")}
                  placeholder="Descrição / escopo"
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
        searchPlaceholder="Buscar por código, nome ou descrição..."
      />

      <DataTableCard>
        {rows.length === 0 ? (
          <EmptyState
            icon={<IconChartPie className="h-5 w-5" />}
            title="Nenhum centro de custo encontrado"
            description="Cadastre centros de custo para ratear despesas e receitas."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold">Código</th>
                  <th className="px-4 py-3 font-semibold">Centro de Custo</th>
                  <th className="px-4 py-3 font-semibold">Descrição</th>
                  <th className="px-4 py-3 text-right font-semibold">Títulos</th>
                  <th className="px-4 py-3 text-right font-semibold">Receitas</th>
                  <th className="px-4 py-3 text-right font-semibold">Despesas</th>
                  <th className="px-4 py-3 text-right font-semibold">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {rows.map((cc) => (
                  <tr key={cc.id} className="hover:bg-muted/30">
                    <td className="px-4 py-3 font-mono font-semibold text-primary">
                      {cc.code}
                    </td>
                    <td className="px-4 py-3 font-semibold text-foreground">{cc.name}</td>
                    <td className="px-4 py-3 text-muted-foreground">
                      {cc.description || "--"}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-muted-foreground">
                      {cc.entries_count || 0}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-emerald-600">
                      R$ {formatBrl(cc.total_incomes)}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-rose-600">
                      R$ {formatBrl(cc.total_expenses)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <ActionMenu align="right" title={`Ações de ${cc.name}`}>
                        <ActionMenuItem
                          icon={<IconEdit className="h-4 w-4" />}
                          onClick={() => handleOpenEdit(cc)}
                        >
                          Editar Centro de Custo
                        </ActionMenuItem>
                        <ActionMenuSeparator />
                        <ActionMenuItem
                          icon={<IconTrash className="h-4 w-4" />}
                          variant="danger"
                          onClick={() => handleDelete(cc.id)}
                        >
                          Excluir Centro de Custo
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>
    </div>
  );
};

export default FinancasCostCentersView;
