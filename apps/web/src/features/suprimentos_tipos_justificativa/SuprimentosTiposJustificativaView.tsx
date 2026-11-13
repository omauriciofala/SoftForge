import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconCheck,
  IconEdit,
  IconListDetails,
  IconPlus,
  IconRefresh,
  IconStar,
  IconStarFilled,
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
import { Switch } from "@/components/ui/switch";
import {
  SuprimentosBootstrapResponse,
  SuprimentosJustificationType,
  fetchSuprimentosBootstrap,
} from "../suprimentos_saldos/suprimentosApi";

export const FEATURE_META = {
  id: "suprimentos_tipos_justificativa",
  appId: "suprimentos",
  slug: "justificativas",
  aliases: ["tipos-justificativa", "cadastro-tipo-justificativa", "justification-types"],
  label: "Tipos de Justificativa",
  icon: IconListDetails,
  category: "addon" as const,
  order: 105,
  showInSidebar: false,
};

export function SuprimentosTiposJustificativaView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  const [modalOpen, setModalOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<SuprimentosJustificationType | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [isDefault, setIsDefault] = useState(false);
  const [isActive, setIsActive] = useState(true);
  const [modalError, setModalError] = useState<string | null>(null);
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
    void loadData();
  }, [loadData]);

  const justificationTypes = useMemo(
    () => data?.justification_types || [],
    [data?.justification_types]
  );

  const defaultType = useMemo(
    () =>
      justificationTypes.find((jt) => jt.is_active && jt.is_default) ||
      justificationTypes.find((jt) => jt.is_active) ||
      null,
    [justificationTypes]
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return justificationTypes.filter((jt) => {
      if (!q) return true;
      return (
        String(jt.code).includes(q) ||
        jt.name.toLowerCase().includes(q) ||
        (jt.description || "").toLowerCase().includes(q)
      );
    });
  }, [justificationTypes, search]);

  const openModal = (item?: SuprimentosJustificationType) => {
    setModalError(null);
    if (item) {
      setEditingItem(item);
      setName(item.name);
      setDescription(item.description || "");
      setIsDefault(item.is_default);
      setIsActive(item.is_active);
    } else {
      setEditingItem(null);
      setName("");
      setDescription("");
      setIsDefault(justificationTypes.filter((jt) => jt.is_active).length === 0);
      setIsActive(true);
    }
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id || !name.trim()) return;
    setSaving(true);
    setModalError(null);
    try {
      const payload = {
        name: name.trim(),
        description: description.trim() || null,
        is_default: isDefault,
        is_active: isDefault ? true : isActive,
      };
      if (editingItem) {
        await AXIOS_INSTANCE.put(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/justification-types/${editingItem.id}`,
          payload
        );
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/justification-types`,
          payload
        );
      }
      setModalOpen(false);
      setFeedback({
        type: "success",
        text: editingItem
          ? "Tipo de justificativa atualizado com sucesso."
          : "Tipo de justificativa cadastrado com sucesso.",
      });
      await loadData();
    } catch (err: any) {
      const detail =
        err?.response?.data?.detail || "Não foi possível salvar o tipo de justificativa.";
      setModalError(typeof detail === "string" ? detail : "Erro ao salvar registro.");
    } finally {
      setSaving(false);
    }
  };

  const handleSetDefault = async (item: SuprimentosJustificationType) => {
    if (!activeWorkspace?.id) return;
    try {
      await AXIOS_INSTANCE.put(
        `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/justification-types/${item.id}`,
        { is_default: true, is_active: true }
      );
      setFeedback({
        type: "success",
        text: `'${item.name}' definido como padrão inicial nas novas linhas.`,
      });
      await loadData();
    } catch {
      setFeedback({
        type: "error",
        text: "Não foi possível alterar o tipo padrão.",
      });
    }
  };

  const handleDelete = async (item: SuprimentosJustificationType) => {
    if (!activeWorkspace?.id) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/justification-types/${item.id}`
      );
      setFeedback({
        type: "success",
        text: "Tipo de justificativa removido.",
      });
      await loadData();
    } catch {
      setFeedback({
        type: "error",
        text: "Não foi possível remover o tipo de justificativa.",
      });
    }
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Tipos de Justificativa"
        subtitle="Motivos padronizados para justificar faltas de inventário."
        count={filtered.length}
        countLabel="tipos"
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void loadData()}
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

      {feedback && (
        <div
          role="status"
          className={`flex items-center justify-between gap-3 rounded-lg border px-4 py-2.5 text-xs ${
            feedback.type === "error"
              ? "border-destructive/40 bg-destructive/10 text-destructive"
              : "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
          }`}
        >
          <span>{feedback.text}</span>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-6 w-6 p-0"
            onClick={() => setFeedback(null)}
          >
            <IconX size={13} />
          </Button>
        </div>
      )}

      <KpiGrid cols={3}>
        <KpiCard
          label="Total de Tipos"
          value={justificationTypes.length}
          icon={<IconListDetails size={18} />}
          variant="default"
        />
        <KpiCard
          label="Tipos Ativos"
          value={justificationTypes.filter((jt) => jt.is_active).length}
          icon={<IconCheck size={18} />}
          variant="success"
        />
        <KpiCard
          label="Padrão Inicial"
          value={defaultType ? defaultType.name : "—"}
          icon={<IconStarFilled size={18} />}
          variant="info"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por código, nome ou descrição do tipo de justificativa..."
        onReset={() => setSearch("")}
      />

      <DataTableCard>
        {filtered.length === 0 ? (
          <EmptyState
            icon={<IconListDetails size={28} />}
            title="Nenhum tipo de justificativa encontrado"
            description="Cadastre os motivos disponíveis no modal 3. Justificar Faltas do inventário."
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
                  <th className="py-2.5 px-3">Tipo de Justificativa</th>
                  <th className="py-2.5 px-3">Descrição</th>
                  <th className="py-2.5 px-3 w-36">Padrão Inicial</th>
                  <th className="py-2.5 px-3 w-24 text-center">Usos</th>
                  <th className="py-2.5 px-3 w-28">Situação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filtered.map((jt) => (
                  <tr key={jt.id} className="hover:bg-muted/30 transition-colors">
                    <td className="py-2 px-3 text-center">
                      <ActionMenu align="left">
                        <ActionMenuItem
                          icon={<IconEdit size={14} />}
                          onClick={() => openModal(jt)}
                        >
                          Editar Tipo
                        </ActionMenuItem>
                        {!jt.is_default && (
                          <ActionMenuItem
                            icon={<IconStar size={14} />}
                            onClick={() => void handleSetDefault(jt)}
                          >
                            Definir Padrão
                          </ActionMenuItem>
                        )}
                        <ActionMenuDivider />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          variant="danger"
                          onClick={() => void handleDelete(jt)}
                        >
                          Excluir Tipo
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                    <td className="py-2 px-3 font-mono font-semibold">#{jt.code}</td>
                    <td className="py-2 px-3 font-medium text-foreground">{jt.name}</td>
                    <td className="py-2 px-3 text-muted-foreground">{jt.description || "—"}</td>
                    <td className="py-2 px-3">
                      {jt.is_default ? (
                        <span className="inline-flex items-center gap-1.5 font-semibold text-primary">
                          <IconStarFilled size={13} />
                          <span>Padrão inicial</span>
                        </span>
                      ) : (
                        <span className="text-muted-foreground">—</span>
                      )}
                    </td>
                    <td className="py-2 px-3 text-center font-mono">{jt.usages_count}</td>
                    <td className="py-2 px-3">
                      <span className="inline-flex items-center gap-1.5">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            jt.is_active ? "bg-emerald-500" : "bg-muted-foreground"
                          }`}
                        />
                        {jt.is_active ? "Ativo" : "Inativo"}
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
                {editingItem ? "Editar Tipo de Justificativa" : "Novo Tipo de Justificativa"}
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
              {modalError && (
                <div className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-destructive">
                  {modalError}
                </div>
              )}
              <div>
                <label
                  htmlFor="just-type-name-input"
                  className="text-xs font-normal text-muted-foreground block mb-1"
                >
                  Nome do Tipo de Justificativa *
                </label>
                <ClearableInput
                  id="just-type-name-input"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                  placeholder="Ex.: APLICADO EM CAMPO"
                />
              </div>
              <div>
                <label
                  htmlFor="just-type-desc-input"
                  className="text-xs font-normal text-muted-foreground block mb-1"
                >
                  Descrição
                </label>
                <ClearableInput
                  id="just-type-desc-input"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  onClear={() => setDescription("")}
                  placeholder="Orientação resumida de uso..."
                />
              </div>
              <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                <div>
                  <div className="font-semibold">Padrão inicial</div>
                  <div className="text-[11px] text-muted-foreground">
                    Vem pré-selecionado ao criar novas linhas no modal
                  </div>
                </div>
                <Switch
                  checked={isDefault}
                  onCheckedChange={(checked) => {
                    setIsDefault(checked);
                    if (checked) {
                      setIsActive(true);
                    }
                  }}
                />
              </div>
              <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                <span className="font-semibold">Tipo Ativo</span>
                <Switch
                  checked={isActive}
                  onCheckedChange={(checked) => {
                    setIsActive(checked);
                    if (!checked) {
                      setIsDefault(false);
                    }
                  }}
                />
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
              <Button type="submit" size="sm" disabled={saving || !name.trim()}>
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

export default SuprimentosTiposJustificativaView;
