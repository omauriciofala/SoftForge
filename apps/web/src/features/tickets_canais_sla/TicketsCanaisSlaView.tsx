import React, { useCallback, useEffect, useState } from "react";
import {
  IconEdit,
  IconFileSpreadsheet,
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
import { ticketsApi, TicketsChannel } from "../tickets_chamados/ticketsApi";

export function TicketsCanaisSlaView() {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;

  const [channels, setChannels] = useState<TicketsChannel[]>([]);
  const [loading, setLoading] = useState(false);

  // Modal de Canal
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<TicketsChannel | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [defaultSlaHours, setDefaultSlaHours] = useState("8");
  const [description, setDescription] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [saving, setSaving] = useState(false);

  // Modal de Importação em Lote OFS
  const [importModalOpen, setImportModalOpen] = useState(false);
  const [ofsRawText, setOfsRawText] = useState(
    "OFS-998301;Rompimento de Drop Óptico Cliente Industrial;Contagem;MG;HIGH;SEG-FTTH\nOFS-998302;Aferição de Potência em Caixa CTO-22;Belo Horizonte;MG;NORMAL;SEG-FTTH"
  );
  const [importing, setImporting] = useState(false);
  const [importFeedback, setImportFeedback] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const res = await ticketsApi.getBootstrap(workspaceId);
      setChannels(res.channels);
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const openCreate = () => {
    setEditing(null);
    setCode(`CH-0${channels.length + 1}`);
    setName("");
    setDefaultSlaHours("8");
    setDescription("");
    setIsActive(true);
    setModalOpen(true);
  };

  const openEdit = (c: TicketsChannel) => {
    setEditing(c);
    setCode(c.code);
    setName(c.name);
    setDefaultSlaHours(String(c.default_sla_hours));
    setDescription(c.description || "");
    setIsActive(c.is_active);
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !name.trim()) return;
    setSaving(true);
    try {
      const payload = {
        code: code.trim() || "CH-01",
        name: name.trim(),
        default_sla_hours: Number(defaultSlaHours) || 8,
        description: description.trim() || null,
        is_active: isActive,
      };
      if (editing) {
        await ticketsApi.updateChannel(workspaceId, editing.id, payload);
      } else {
        await ticketsApi.createChannel(workspaceId, payload);
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (c: TicketsChannel) => {
    if (!workspaceId) return;
    await ticketsApi.deleteChannel(workspaceId, c.id);
    await loadData();
  };

  const handleImportOfs = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !ofsRawText.trim()) return;
    setImporting(true);
    setImportFeedback(null);
    try {
      const lines = ofsRawText
        .split("\n")
        .map((l) => l.trim())
        .filter(Boolean);
      const parsed = lines.map((line, idx) => {
        const parts = line.split(";").map((p) => p.trim());
        return {
          protocol: parts[0] || `OFS-2026-${idx + 1}`,
          title: parts[1] || "Atividade Importada OFS",
          city: parts[2] || "Belo Horizonte",
          state: parts[3] || "MG",
          priority: parts[4] || "NORMAL",
          segment_code: parts[5] || "SEG-FTTH",
          dispatch_field_occur: true,
        };
      });
      const res = await ticketsApi.importOfsBatch(workspaceId, parsed);
      setImportFeedback(
        `Importação concluída: ${res.created_tickets} chamado(s) e ${res.created_occurs} acionamento(s) criados.`
      );
    } finally {
      setImporting(false);
    }
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Canais de Atendimento, SLA & Importação OFS"
        subtitle="Canais de entrada (NOC, WhatsApp, Portal) e lote OFS."
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                setImportFeedback(null);
                setImportModalOpen(true);
              }}
              className="h-9 gap-1.5"
            >
              <IconFileSpreadsheet size={16} />
              <span>Importar Lote OFS</span>
            </Button>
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
              <span>Novo Canal</span>
            </Button>
            <ColumnSelector className="h-9 w-9" />
          </div>
        }
      />

      <DataTableCard>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-border bg-muted/30 text-muted-foreground font-semibold">
                <th className="w-12 px-3 py-2.5 text-center">Ações</th>
                <th className="px-3 py-2.5">Código</th>
                <th className="px-3 py-2.5">Canal de Entrada</th>
                <th className="px-3 py-2.5">SLA Padrão (h)</th>
                <th className="px-3 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {channels.map((c) => (
                <tr key={c.id} className="hover:bg-muted/20">
                  <td className="w-12 px-3 py-2.5 text-center">
                    <ActionMenu align="left">
                      <ActionMenuItem icon={<IconEdit size={14} />} onClick={() => openEdit(c)}>
                        Editar Canal
                      </ActionMenuItem>
                      <ActionMenuDivider />
                      <ActionMenuItem
                        icon={<IconTrash size={14} />}
                        variant="danger"
                        onClick={() => void handleDelete(c)}
                      >
                        Excluir Canal
                      </ActionMenuItem>
                    </ActionMenu>
                  </td>
                  <td className="px-3 py-2.5 font-mono font-semibold text-foreground">{c.code}</td>
                  <td className="px-3 py-2.5">
                    <div className="font-semibold text-foreground">{c.name}</div>
                    <div className="text-[11px] text-muted-foreground">{c.description || "—"}</div>
                  </td>
                  <td className="px-3 py-2.5 font-mono font-semibold text-foreground">
                    {c.default_sla_hours}h
                  </td>
                  <td className="px-3 py-2.5">
                    <span
                      className={
                        c.is_active
                          ? "text-emerald-600 dark:text-emerald-400 font-medium"
                          : "text-muted-foreground"
                      }
                    >
                      {c.is_active ? "Ativo" : "Inativo"}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </DataTableCard>

      {/* MODAL CANAL */}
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
                {editing ? "Editar Canal" : "Novo Canal de Atendimento"}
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
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Código *</label>
                  <ClearableInput
                    required
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    onClear={() => setCode("")}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    SLA Padrão (Horas) *
                  </label>
                  <ClearableInput
                    type="number"
                    required
                    value={defaultSlaHours}
                    onChange={(e) => setDefaultSlaHours(e.target.value)}
                    onClear={() => setDefaultSlaHours("8")}
                  />
                </div>
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Nome do Canal *</label>
                <ClearableInput
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                />
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Descrição</label>
                <ClearableInput
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  onClear={() => setDescription("")}
                />
              </div>
              <div className="flex items-center justify-between pt-1">
                <span className="font-semibold text-foreground">Canal Ativo</span>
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

      {/* MODAL IMPORTAÇÃO EM LOTE OFS */}
      {importModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setImportModalOpen(false)}
          />
          <div className="relative z-10 w-full max-w-lg rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold text-foreground">
                  Importação em Lote de Atividades OFS
                </h3>
                <p className="text-[11px] text-muted-foreground">
                  Formato CSV/Texto: Protocolo;Título;Cidade;UF;Prioridade;CódigoSegmento
                </p>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setImportModalOpen(false)}
                className="h-8 w-8 p-0"
              >
                <IconX size={16} />
              </Button>
            </div>
            <form onSubmit={handleImportOfs} className="p-5 space-y-4 text-xs">
              <textarea
                rows={5}
                value={ofsRawText}
                onChange={(e) => setOfsRawText(e.target.value)}
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs font-mono"
              />
              {importFeedback && (
                <div className="rounded-md border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-emerald-700 dark:text-emerald-300 font-medium">
                  {importFeedback}
                </div>
              )}
              <div className="flex justify-end gap-2 pt-3 border-t border-border">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setImportModalOpen(false)}
                >
                  Fechar
                </Button>
                <Button type="submit" size="sm" disabled={importing}>
                  {importing ? "Importando..." : "Processar Lote OFS"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

export default TicketsCanaisSlaView;
