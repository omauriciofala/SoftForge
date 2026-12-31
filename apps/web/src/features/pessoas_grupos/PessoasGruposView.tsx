import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconCheck,
  IconEdit,
  IconPlus,
  IconRefresh,
  IconRotateClockwise,
  IconTrash,
  IconUsersGroup,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { normalizeSearchText, normalizeUppercaseText } from "@/lib/text";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import { Switch } from "@/components/ui/switch";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { PessoasGroup, isoToBrDate } from "../pessoas_todas/pessoasApi";
import { PessoasMobile } from "../pessoas_todas/mobile/PessoasMobile";

export { FEATURE_META } from "./meta";

const GROUP_COLOR_SWATCHES = [
  "#206bc4",
  "#2fb344",
  "#f76707",
  "#ae3ec9",
  "#d63939",
  "#0ca678",
  "#4263eb",
];

const PessoasGruposViewDesktop: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const [groups, setGroups] = useState<PessoasGroup[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [showTrashed, setShowTrashed] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  // Modal State
  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [color, setColor] = useState("#206bc4");
  const [status, setStatus] = useState(true);
  const [saving, setSaving] = useState(false);

  const fetchGroups = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<PessoasGroup[]>(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/groups?trashed=${showTrashed}`
      );
      setGroups(res.data || []);
    } catch {
      setFeedback({ type: "error", text: "Erro ao carregar grupos de pessoas." });
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, showTrashed]);

  useEffect(() => {
    fetchGroups();
  }, [fetchGroups]);

  const filteredGroups = useMemo(() => {
    const q = normalizeSearchText(search);
    if (!q) return groups;
    return groups.filter(
      (g) =>
        normalizeSearchText(g.name).includes(q) ||
        normalizeSearchText(g.description).includes(q)
    );
  }, [groups, search]);

  const openCreateModal = () => {
    setEditingId(null);
    setName("");
    setDescription("");
    setColor("#206bc4");
    setStatus(true);
    setModalOpen(true);
  };

  const openEditModal = (g: PessoasGroup) => {
    setEditingId(g.id);
    setName(g.name);
    setDescription(g.description || "");
    setColor(g.color || "#206bc4");
    setStatus(g.status);
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const normalizedName = normalizeUppercaseText(name);
    const normalizedDescription = normalizeUppercaseText(description) || null;
    if (!activeWorkspace || !normalizedName) return;
    setSaving(true);
    try {
      const payload = {
        name: normalizedName,
        description: normalizedDescription,
        color,
        status,
      };
      if (editingId) {
        await AXIOS_INSTANCE.put(
          `/api/v1/workspaces/${activeWorkspace.id}/pessoas/groups/${editingId}`,
          payload
        );
        setFeedback({ type: "success", text: `Grupo "${normalizedName}" atualizado com sucesso!` });
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/pessoas/groups`,
          payload
        );
        setFeedback({ type: "success", text: `Grupo "${normalizedName}" criado com sucesso!` });
      }
      setModalOpen(false);
      await fetchGroups();
    } catch {
      setFeedback({ type: "error", text: "Erro ao salvar grupo de pessoas." });
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (g: PessoasGroup, permanent = false) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/groups/${g.id}?permanent=${permanent}`
      );
      setFeedback({
        type: "success",
        text: permanent
          ? `Grupo "${g.name}" excluído definitivamente.`
          : `Grupo "${g.name}" movido para a Lixeira.`,
      });
      await fetchGroups();
    } catch {
      setFeedback({ type: "error", text: "Erro ao excluir grupo de pessoas." });
    }
  };

  const handleRestore = async (g: PessoasGroup) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/groups/${g.id}/restore`
      );
      setFeedback({ type: "success", text: `Grupo "${g.name}" restaurado com sucesso!` });
      await fetchGroups();
    } catch {
      setFeedback({ type: "error", text: "Erro ao restaurar grupo." });
    }
  };

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Grupos de Pessoas"
        subtitle="Segmentação e agrupamento N:N do módulo Pessoas."
        actions={
          <Button type="button" size="sm" onClick={openCreateModal}>
            <IconPlus size={15} className="mr-1.5" />
            Novo Grupo
          </Button>
        }
      />

      {feedback && (
        <div
          className={`flex items-center justify-between gap-3 rounded-lg border px-4 py-2.5 text-xs ${
            feedback.type === "success"
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
              : "border-destructive/40 bg-destructive/10 text-destructive"
          }`}
        >
          <span>{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            className="opacity-70 hover:opacity-100"
          >
            <IconX size={14} />
          </button>
        </div>
      )}

      <ListingFilters
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por grupo de pessoas..."
        rightSlot={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant={showTrashed ? "default" : "outline"}
              onClick={() => setShowTrashed((prev) => !prev)}
            >
              <IconTrash size={15} className="mr-1.5" />
              {showTrashed ? "Ativos" : "Lixeira"}
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={fetchGroups}>
              <IconRefresh size={15} className={loading ? "animate-spin" : ""} />
            </Button>
          </div>
        }
      />

      <DataTableCard>
        {filteredGroups.length === 0 && !loading ? (
          <EmptyState
            icon={<IconUsersGroup className="h-5 w-5" />}
            title={showTrashed ? "Nenhum grupo na Lixeira" : "Nenhum grupo de pessoas encontrado"}
            description="Cadastre grupos para segmentar clientes, fornecedores e colaboradores."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold">Nome do Grupo</th>
                  <th className="px-4 py-3 font-semibold">Descrição</th>
                  <th className="px-4 py-3 font-semibold w-40">Pessoas Vinculadas</th>
                  <th className="px-4 py-3 font-semibold w-32">
                    {showTrashed ? "Exclusão" : "Status"}
                  </th>
                  <th className="px-4 py-3 text-right font-semibold w-20">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {filteredGroups.map((g) => (
                  <tr key={g.id} className="hover:bg-muted/30">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2 font-semibold text-foreground">
                        <span
                          className="h-2.5 w-2.5 rounded-full shrink-0"
                          style={{ backgroundColor: g.color }}
                        />
                        <span>{g.name}</span>
                      </div>
                    </td>

                    <td className="px-4 py-3 text-muted-foreground">{g.description || "—"}</td>

                    <td className="px-4 py-3 font-mono text-foreground">
                      {g.members_count} pessoa(s)
                    </td>

                    <td className="px-4 py-3">
                      {showTrashed ? (
                        <div className="text-[11px] text-destructive">
                          <div>{g.deleted_by_name || "Operador"}</div>
                          {g.deleted_at && (
                            <div className="text-[10px] opacity-80">
                              {isoToBrDate(g.deleted_at)}
                            </div>
                          )}
                        </div>
                      ) : (
                        <span
                          className={`inline-flex items-center gap-1.5 text-xs font-medium ${
                            g.status
                              ? "text-emerald-600 dark:text-emerald-400"
                              : "text-muted-foreground"
                          }`}
                        >
                          <span
                            className={`h-1.5 w-1.5 rounded-full ${
                              g.status ? "bg-emerald-500" : "bg-muted-foreground"
                            }`}
                          />
                          {g.status ? "Ativo" : "Inativo"}
                        </span>
                      )}
                    </td>

                    <td className="px-4 py-3 text-right">
                      <ActionMenu align="right" title={`Ações de ${g.name}`}>
                        {showTrashed ? (
                          <>
                            <ActionMenuItem
                              icon={<IconRotateClockwise className="h-4 w-4" />}
                              onClick={() => handleRestore(g)}
                            >
                              Restaurar
                            </ActionMenuItem>
                            <ActionMenuSeparator />
                            <ActionMenuItem
                              variant="danger"
                              icon={<IconTrash className="h-4 w-4" />}
                              onClick={() => handleDelete(g, true)}
                            >
                              Excluir Definitivamente
                            </ActionMenuItem>
                          </>
                        ) : (
                          <>
                            <ActionMenuItem
                              icon={<IconEdit className="h-4 w-4" />}
                              onClick={() => openEditModal(g)}
                            >
                              Editar Grupo
                            </ActionMenuItem>
                            <ActionMenuSeparator />
                            <ActionMenuItem
                              variant="danger"
                              icon={<IconTrash className="h-4 w-4" />}
                              onClick={() => handleDelete(g, false)}
                            >
                              Mover para Lixeira
                            </ActionMenuItem>
                          </>
                        )}
                      </ActionMenu>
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
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4"
        >
          <div className="w-full max-w-md rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <h3 className="text-sm font-bold">
                {editingId ? "Editar Grupo de Pessoas" : "Novo Grupo de Pessoas"}
              </h3>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="rounded-md p-1 text-muted-foreground hover:text-foreground"
              >
                <IconX size={16} />
              </button>
            </div>

            <form onSubmit={handleSave} className="p-5 space-y-4 text-xs">
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Nome do Grupo <span className="text-destructive">*</span>
                </label>
                <ClearableInput
                  uppercase
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                  placeholder="Ex: Clientes Corporativos, Equipe de Campo..."
                  required
                />
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Descrição</label>
                <ClearableInput
                  uppercase
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  onClear={() => setDescription("")}
                  placeholder="Finalidade deste grupo..."
                />
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1.5">Cor de Identificação</label>
                <div className="flex items-center gap-2">
                  {GROUP_COLOR_SWATCHES.map((swatch) => (
                    <button
                      key={swatch}
                      type="button"
                      onClick={() => setColor(swatch)}
                      className={`h-6 w-6 rounded-full border-2 transition-transform ${
                        color === swatch ? "scale-110 border-foreground" : "border-transparent"
                      }`}
                      style={{ backgroundColor: swatch }}
                    />
                  ))}
                </div>
              </div>

              <label className="flex items-center justify-between rounded-lg border border-border px-3 py-2 cursor-pointer">
                <span className="font-semibold">Grupo Ativo</span>
                <Switch checked={status} onCheckedChange={setStatus} />
              </label>

              <div className="flex justify-end gap-2 pt-2 border-t border-border">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setModalOpen(false)}
                >
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={saving}>
                  <IconCheck size={14} className="mr-1.5" />
                  {saving ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export const PessoasGruposView: React.FC = () =>
  useIsMobile() ? <PessoasMobile section="grupos" /> : <PessoasGruposViewDesktop />;

export default PessoasGruposView;
