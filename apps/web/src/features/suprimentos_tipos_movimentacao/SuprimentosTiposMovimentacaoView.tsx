import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowsExchange,
  IconCheck,
  IconEdit,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard } from "@/components/ui/data-table-card";
import { EmptyState } from "@/components/ui/empty-state";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import {
  SuprimentosBootstrapResponse,
  SuprimentosOperationType,
  fetchSuprimentosBootstrap,
} from "../suprimentos_saldos/suprimentosApi";

export const FEATURE_META = {
  id: "suprimentos_tipos_movimentacao",
  appId: "suprimentos",
  slug: "tipos-movimentacao",
  aliases: ["stock_operation_types", "naturezas-estoque"],
  label: "Tipos de Movimentação",
  icon: IconArrowsExchange,
  category: "addon" as const,
  order: 100,
  showInSidebar: false,
};

const NATURE_LABELS: Record<string, string> = {
  ENTRY: "Entrada (+)",
  EXIT: "Saída (-)",
  TRANSFER: "Transferência (↔)",
  ADJUSTMENT: "Ajuste / Inventário (=)",
};

export function SuprimentosTiposMovimentacaoView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [natureFilter, setNatureFilter] = useState("ALL");

  const [modalOpen, setModalOpen] = useState(false);
  const [editingType, setEditingType] = useState<SuprimentosOperationType | null>(null);
  const [name, setName] = useState("");
  const [nature, setNature] = useState<"ENTRY" | "EXIT" | "TRANSFER" | "ADJUSTMENT">("ENTRY");
  const [requiresSerialValidation, setRequiresSerialValidation] = useState(true);
  const [requiresDocument, setRequiresDocument] = useState(false);
  const [isActive, setIsActive] = useState(true);
  const [description, setDescription] = useState("");
  const [saving, setSaving] = useState(false);

  const loadData = useCallback(async () => {
    if (!activeWorkspace?.id) return;
    setLoading(true);
    try {
      const res = await fetchSuprimentosBootstrap(activeWorkspace.id);
      setData(res);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace?.id]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const operationTypes = data?.operation_types || [];

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return operationTypes.filter((ot) => {
      if (natureFilter !== "ALL" && ot.nature !== natureFilter) return false;
      if (!q) return true;
      return (
        ot.name.toLowerCase().includes(q) ||
        (ot.description || "").toLowerCase().includes(q) ||
        ot.nature.toLowerCase().includes(q)
      );
    });
  }, [operationTypes, search, natureFilter]);

  const openModal = (ot?: SuprimentosOperationType) => {
    if (ot) {
      setEditingType(ot);
      setName(ot.name);
      setNature(ot.nature);
      setRequiresSerialValidation(ot.requires_serial_validation);
      setRequiresDocument(ot.requires_document);
      setIsActive(ot.is_active);
      setDescription(ot.description || "");
    } else {
      setEditingType(null);
      setName("");
      setNature("ENTRY");
      setRequiresSerialValidation(true);
      setRequiresDocument(false);
      setIsActive(true);
      setDescription("");
    }
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id || !name.trim()) return;
    setSaving(true);
    try {
      const payload = {
        name: name.trim(),
        nature,
        requires_serial_validation: requiresSerialValidation,
        requires_document: requiresDocument,
        is_active: isActive,
        description: description.trim() || null,
      };
      if (editingType) {
        await AXIOS_INSTANCE.put(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/operation-types/${editingType.id}`,
          payload
        );
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/operation-types`,
          payload
        );
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (ot: SuprimentosOperationType) => {
    if (!activeWorkspace?.id) return;
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/operation-types/${ot.id}`
    );
    await loadData();
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Tipos de Movimentação"
        subtitle="Naturezas de entrada, saída, transferência e ajuste de saldo."
        count={filtered.length}
        countLabel="tipos"
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={loadData}
              disabled={loading}
            >
              <IconRefresh size={15} className={loading ? "animate-spin" : ""} />
              <span>Atualizar</span>
            </Button>
            <Button type="button" size="sm" onClick={() => openModal()}>
              <IconPlus size={15} />
              <span>Novo Tipo</span>
            </Button>
          </div>
        }
      />

      <KpiGrid cols={4}>
        <KpiCard
          label="Total de Tipos"
          value={operationTypes.length}
          icon={<IconArrowsExchange size={18} />}
          variant="default"
        />
        <KpiCard
          label="Entradas (+)"
          value={operationTypes.filter((o) => o.nature === "ENTRY").length}
          icon={<IconCheck size={18} />}
          variant="success"
        />
        <KpiCard
          label="Saídas (-)"
          value={operationTypes.filter((o) => o.nature === "EXIT").length}
          icon={<IconArrowsExchange size={18} />}
          variant="warning"
        />
        <KpiCard
          label="Transferências / Ajustes"
          value={
            operationTypes.filter(
              (o) => o.nature === "TRANSFER" || o.nature === "ADJUSTMENT"
            ).length
          }
          icon={<IconArrowsExchange size={18} />}
          variant="info"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por nome, natureza ou descrição..."
        onReset={() => {
          setSearch("");
          setNatureFilter("ALL");
        }}
      >
        <div className="w-56">
          <SearchableSelect
            value={natureFilter}
            onChange={(val) => setNatureFilter(val || "ALL")}
            options={[
              { value: "ALL", label: "Todas as Naturezas" },
              { value: "ENTRY", label: "Entrada (+)" },
              { value: "EXIT", label: "Saída (-)" },
              { value: "TRANSFER", label: "Transferência (↔)" },
              { value: "ADJUSTMENT", label: "Ajuste / Inventário (=)" },
            ]}
            placeholder="Natureza"
          />
        </div>
      </ListingFilters>

      <DataTableCard>
        {filtered.length === 0 ? (
          <EmptyState
            icon={<IconArrowsExchange size={28} />}
            title="Nenhum tipo de movimentação encontrado"
            description="Configure as naturezas de operação do almoxarifado."
            action={
              <Button type="button" size="sm" onClick={() => openModal()}>
                <IconPlus size={15} />
                <span>Novo Tipo</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-20">Cód.</th>
                  <th className="py-2.5 px-3">Nome da Operação</th>
                  <th className="py-2.5 px-3 w-44">Natureza</th>
                  <th className="py-2.5 px-3 w-32 text-center">Exige Serial</th>
                  <th className="py-2.5 px-3 w-32 text-center">Exige NF/Doc</th>
                  <th className="py-2.5 px-3 w-28 text-center">Operações</th>
                  <th className="py-2.5 px-3 w-28">Situação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filtered.map((ot) => (
                  <tr key={ot.id} className="hover:bg-muted/30 transition-colors">
                    <td className="py-2 px-3 text-center">
                      <ActionMenu align="left">
                        <ActionMenuItem
                          icon={<IconEdit size={14} />}
                          onClick={() => openModal(ot)}
                        >
                          Editar Tipo
                        </ActionMenuItem>
                        <ActionMenuDivider />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          variant="danger"
                          onClick={() => handleDelete(ot)}
                        >
                          Excluir Tipo
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                    <td className="py-2 px-3 font-mono font-semibold">#{ot.code}</td>
                    <td className="py-2 px-3">
                      <div className="font-medium text-foreground">{ot.name}</div>
                      {ot.description && (
                        <div className="text-[11px] text-muted-foreground">
                          {ot.description}
                        </div>
                      )}
                    </td>
                    <td className="py-2 px-3 font-medium">
                      {NATURE_LABELS[ot.nature] || ot.nature}
                    </td>
                    <td className="py-2 px-3 text-center">
                      {ot.requires_serial_validation ? "Sim" : "Não"}
                    </td>
                    <td className="py-2 px-3 text-center">
                      {ot.requires_document ? "Sim" : "Não"}
                    </td>
                    <td className="py-2 px-3 text-center font-mono">{ot.operations_count}</td>
                    <td className="py-2 px-3">
                      <span className="inline-flex items-center gap-1.5">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            ot.is_active ? "bg-emerald-500" : "bg-muted-foreground"
                          }`}
                        />
                        {ot.is_active ? "Ativo" : "Inativo"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>

      {modalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <form
            onSubmit={handleSave}
            className="w-full max-w-md rounded-xl border border-border bg-card text-card-foreground shadow-xl overflow-hidden"
          >
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <h3 className="text-sm font-bold">
                {editingType ? "Editar Tipo de Movimentação" : "Novo Tipo de Movimentação"}
              </h3>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setModalOpen(false)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>
            <div className="p-5 space-y-3 text-xs">
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Nome do Tipo *</label>
                <ClearableInput
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                  placeholder="Ex.: Entrada por Nota Fiscal"
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Natureza da Operação *</label>
                <SearchableSelect
                  value={nature}
                  onChange={(val) =>
                    setNature(
                      (val as "ENTRY" | "EXIT" | "TRANSFER" | "ADJUSTMENT") || "ENTRY"
                    )
                  }
                  options={[
                    { value: "ENTRY", label: "Entrada (+)" },
                    { value: "EXIT", label: "Saída (-)" },
                    { value: "TRANSFER", label: "Transferência entre Depósitos (↔)" },
                    { value: "ADJUSTMENT", label: "Ajuste / Inventário (=)" },
                  ]}
                  placeholder="Natureza"
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Descrição</label>
                <ClearableInput
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  onClear={() => setDescription("")}
                  placeholder="Orientação de uso desta natureza..."
                />
              </div>
              <div className="space-y-2 pt-1">
                <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                  <span className="font-semibold">Exigir Validação de Serial</span>
                  <Switch
                    checked={requiresSerialValidation}
                    onCheckedChange={setRequiresSerialValidation}
                  />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                  <span className="font-semibold">Exigir Número de Documento / NF</span>
                  <Switch
                    checked={requiresDocument}
                    onCheckedChange={setRequiresDocument}
                  />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                  <span className="font-semibold">Tipo Ativo</span>
                  <Switch checked={isActive} onCheckedChange={setIsActive} />
                </div>
              </div>
            </div>
            <div className="flex justify-end gap-2 border-t border-border px-5 py-3 bg-muted/20">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setModalOpen(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" size="sm" disabled={saving}>
                {saving ? "Salvando..." : "Salvar Tipo"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

export default SuprimentosTiposMovimentacaoView;
