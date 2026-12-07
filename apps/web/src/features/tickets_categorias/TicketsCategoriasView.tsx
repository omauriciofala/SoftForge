import React, { useCallback, useEffect, useState } from "react";
import {
  IconAlertTriangle,
  IconEdit,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ListingHeader } from "@/components/ui/listing-header";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard } from "@/components/ui/data-table-card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { ticketsApi, TicketsCategory } from "../tickets_chamados/ticketsApi";

export { FEATURE_META } from "./meta";

function extractApiErrorMessage(err: unknown, fallback: string): string {
  const anyErr = err as { response?: { data?: { detail?: unknown } }; message?: string };
  const detail = anyErr?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (anyErr?.message && typeof anyErr.message === "string") return anyErr.message;
  return fallback;
}

export function TicketsCategoriasView() {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;

  const [categories, setCategories] = useState<TicketsCategory[]>([]);
  const [loading, setLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<TicketsCategory | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [saving, setSaving] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await ticketsApi.getBootstrap(workspaceId);
      setCategories(res.categories || []);
    } catch (err) {
      setErrorMessage(
        extractApiErrorMessage(err, "Não foi possível carregar as categorias / tipos de rede.")
      );
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const openCreate = () => {
    setEditing(null);
    setCode("");
    setName("");
    setDescription("");
    setIsActive(true);
    setModalError(null);
    setModalOpen(true);
  };

  const openEdit = (cat: TicketsCategory) => {
    setEditing(cat);
    setCode(cat.code);
    setName(cat.name);
    setDescription(cat.description || "");
    setIsActive(cat.is_active);
    setModalError(null);
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanCode = code.trim().toUpperCase();
    const cleanName = name.trim();
    if (!workspaceId || !cleanCode || !cleanName) return;

    setSaving(true);
    setModalError(null);
    try {
      const payload = {
        code: cleanCode,
        name: cleanName,
        description: description.trim() || null,
        is_active: isActive,
      };
      if (editing) {
        await ticketsApi.updateCategory(workspaceId, editing.id, payload);
      } else {
        await ticketsApi.createCategory(workspaceId, payload);
      }
      setModalOpen(false);
      setErrorMessage(null);
      await loadData();
    } catch (err) {
      setModalError(extractApiErrorMessage(err, "Não foi possível salvar a categoria."));
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (cat: TicketsCategory) => {
    if (!workspaceId) return;
    setErrorMessage(null);
    try {
      await ticketsApi.deleteCategory(workspaceId, cat.id);
      await loadData();
    } catch (err) {
      setErrorMessage(
        extractApiErrorMessage(
          err,
          `Não foi possível excluir a categoria '${cat.code}'. Verifique se há segmentos vinculados.`
        )
      );
    }
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Categorias / Tipos de Rede"
        subtitle="Tipos de rede vinculados aos segmentos operacionais."
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void loadData()}
              disabled={loading}
              className="h-9 gap-1.5"
            >
              <IconRefresh size={16} className={loading ? "animate-spin" : ""} />
              <span>Atualizar</span>
            </Button>
            <Button type="button" size="sm" onClick={openCreate} className="h-9 gap-1.5">
              <IconPlus size={16} />
              <span>Nova Categoria</span>
            </Button>
            <ColumnSelector />
          </div>
        }
      />

      {errorMessage && (
        <div
          role="alert"
          className="flex items-start justify-between gap-3 rounded-lg border border-destructive/40 bg-destructive/10 px-4 py-3 text-xs text-destructive"
        >
          <div className="flex items-start gap-2.5">
            <IconAlertTriangle size={16} className="mt-0.5 shrink-0" />
            <span>{errorMessage}</span>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => setErrorMessage(null)}
            className="h-6 w-6 p-0 text-destructive hover:bg-destructive/15"
            aria-label="Fechar aviso"
          >
            <IconX size={14} />
          </Button>
        </div>
      )}

      <DataTableCard>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-border bg-muted/30 text-muted-foreground font-semibold">
                <th className="w-12 px-3 py-2.5 text-center">Ações</th>
                <th className="px-3 py-2.5">Código</th>
                <th className="px-3 py-2.5">Categoria / Tipo de Rede</th>
                <th className="px-3 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {categories.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-4 py-8 text-center text-muted-foreground">
                    Nenhuma categoria / tipo de rede cadastrada neste workspace.
                  </td>
                </tr>
              ) : (
                categories.map((cat) => (
                  <tr key={cat.id} className="hover:bg-muted/20">
                    <td className="w-12 px-3 py-2.5 text-center">
                      <ActionMenu align="left">
                        <ActionMenuItem icon={<IconEdit size={14} />} onClick={() => openEdit(cat)}>
                          Editar Categoria
                        </ActionMenuItem>
                        <ActionMenuDivider />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          variant="danger"
                          onClick={() => void handleDelete(cat)}
                        >
                          Excluir Categoria
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                    <td className="px-3 py-2.5 font-mono font-semibold text-foreground">
                      {cat.code}
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="font-semibold text-foreground">{cat.name}</div>
                      <div className="text-[11px] text-muted-foreground">
                        {cat.description || "—"}
                      </div>
                    </td>
                    <td className="px-3 py-2.5">
                      <span
                        className={
                          cat.is_active
                            ? "text-emerald-600 dark:text-emerald-400 font-medium"
                            : "text-muted-foreground"
                        }
                      >
                        {cat.is_active ? "Ativa" : "Inativa"}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </DataTableCard>

      {modalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setModalOpen(false)}
          />
          <div className="relative z-10 w-full max-w-md rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between">
              <h3 className="text-sm font-bold text-foreground">
                {editing ? "Editar Categoria / Tipo de Rede" : "Nova Categoria / Tipo de Rede"}
              </h3>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setModalOpen(false)}
                className="h-8 w-8 p-0"
              >
                <IconX size={16} />
              </Button>
            </div>
            <form onSubmit={handleSave} className="p-5 space-y-4 text-xs">
              {modalError && (
                <div
                  role="alert"
                  className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive"
                >
                  {modalError}
                </div>
              )}
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Código *
                </label>
                <ClearableInput
                  required
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  onClear={() => setCode("")}
                  placeholder="Ex: BACKBONE, FTTH, IOT"
                />
                {editing && (
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    Alterar o código sincroniza automaticamente os segmentos vinculados.
                  </p>
                )}
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Nome da Categoria / Tipo de Rede *
                </label>
                <ClearableInput
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                  placeholder="Ex: Backbone / Transporte DWDM"
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Descrição
                </label>
                <ClearableInput
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  onClear={() => setDescription("")}
                  placeholder="Escopo operacional deste tipo de rede..."
                />
              </div>
              <div className="flex items-center justify-between pt-1">
                <span className="font-semibold text-foreground">Categoria Ativa</span>
                <Switch checked={isActive} onCheckedChange={setIsActive} />
              </div>
              <div className="flex justify-end gap-2 pt-3 border-t border-border">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setModalOpen(false)}
                >
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={saving}>
                  {saving ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

export default TicketsCategoriasView;
