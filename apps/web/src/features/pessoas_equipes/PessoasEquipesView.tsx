import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBrandTelegram,
  IconBrandWhatsapp,
  IconCheck,
  IconEdit,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconUsersGroup,
} from "@tabler/icons-react";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard } from "@/components/ui/data-table-card";
import { EmptyState } from "@/components/ui/empty-state";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { Modal } from "@/components/ui/modal";
import { StatusBadge } from "@/components/ui/status-badge";
import { Switch } from "@/components/ui/switch";
import {
  WorkerTeam,
  WorkersBootstrapResponse,
  workersApi,
} from "../pessoas_tecnicos/workersApi";

export { FEATURE_META } from "./meta";

export function PessoasEquipesView() {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;

  const [data, setData] = useState<WorkersBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<WorkerTeam | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [phoneWhatsapp, setPhoneWhatsapp] = useState("");
  const [phoneTelegram, setPhoneTelegram] = useState("");
  const [cnl, setCnl] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [saving, setSaving] = useState(false);

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await workersApi.getBootstrap(workspaceId);
      setData(res);
    } catch {
      setErrorMsg("Não foi possível carregar as equipes de campo.");
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const teams = data?.teams || [];
  const workers = data?.workers || [];

  const workerCountByTeam = useMemo(() => {
    const map = new Map<string, number>();
    for (const w of workers) {
      if (w.team_id) {
        map.set(w.team_id, (map.get(w.team_id) || 0) + 1);
      }
    }
    return map;
  }, [workers]);

  const filteredTeams = useMemo(() => {
    const q = search.trim().toLowerCase();
    return teams.filter((t) => {
      if (statusFilter === "active" && !t.is_active) return false;
      if (statusFilter === "inactive" && t.is_active) return false;
      if (!q) return true;
      return (
        String(t.code ?? "").toLowerCase().includes(q) ||
        t.name.toLowerCase().includes(q) ||
        (t.cnl || "").toLowerCase().includes(q) ||
        (t.phone_whatsapp || "").toLowerCase().includes(q) ||
        (t.phone_telegram || "").toLowerCase().includes(q)
      );
    });
  }, [teams, search, statusFilter]);

  const openModal = (team?: WorkerTeam) => {
    setErrorMsg(null);
    if (team) {
      setEditing(team);
      setCode(team.code !== null && team.code !== undefined ? String(team.code) : "");
      setName(team.name || "");
      setPhoneWhatsapp(team.phone_whatsapp || "");
      setPhoneTelegram(team.phone_telegram || "");
      setCnl(team.cnl || "");
      setIsActive(team.is_active);
    } else {
      setEditing(null);
      setCode("");
      setName("");
      setPhoneWhatsapp("");
      setPhoneTelegram("");
      setCnl("");
      setIsActive(true);
    }
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !name.trim()) return;
    setSaving(true);
    setErrorMsg(null);
    try {
      const parsedCode = code.trim() ? Number(code.trim()) : null;
      const payload = {
        code: parsedCode !== null && !Number.isNaN(parsedCode) ? parsedCode : null,
        name: name.trim(),
        phone_whatsapp: phoneWhatsapp.trim() || null,
        phone_telegram: phoneTelegram.trim() || null,
        cnl: cnl.trim() || null,
        is_active: isActive,
      };
      if (editing) {
        await workersApi.updateTeam(workspaceId, editing.id, payload);
      } else {
        await workersApi.createTeam(workspaceId, payload);
      }
      setModalOpen(false);
      await loadData();
    } catch {
      setErrorMsg("Erro ao salvar equipe de campo.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (team: WorkerTeam) => {
    if (!workspaceId) return;
    setErrorMsg(null);
    try {
      await workersApi.deleteTeam(workspaceId, team.id);
      await loadData();
    } catch {
      setErrorMsg("Não foi possível excluir a equipe.");
    }
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Equipes de Campo"
        subtitle="Estrutura de equipes, regionais CNL e grupos de despacho."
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
              <span>Nova Equipe</span>
            </Button>
          </div>
        }
      />

      {errorMsg && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-xs text-destructive">
          {errorMsg}
        </div>
      )}

      <KpiGrid cols={3}>
        <KpiCard
          label="Total de Equipes"
          value={data?.kpis?.teams_total ?? teams.length}
          icon={<IconUsersGroup size={18} />}
          variant="default"
        />
        <KpiCard
          label="Equipes Ativas"
          value={teams.filter((t) => t.is_active).length}
          icon={<IconCheck size={18} />}
          variant="success"
        />
        <KpiCard
          label="Com Canais de Despacho"
          value={teams.filter((t) => Boolean(t.phone_whatsapp || t.phone_telegram)).length}
          icon={<IconBrandWhatsapp size={18} />}
          variant="info"
        />
      </KpiGrid>

      <ListingFilters
        tabs={[
          { id: "all", label: "Todas", count: teams.length },
          { id: "active", label: "Ativas", count: teams.filter((t) => t.is_active).length },
          { id: "inactive", label: "Inativas", count: teams.filter((t) => !t.is_active).length },
        ]}
        activeTab={statusFilter}
        onTabChange={(id) => setStatusFilter(id as "all" | "active" | "inactive")}
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar equipe por código, nome, CNL, WhatsApp ou Telegram..."
        tableKey="pessoas_equipes"
      />

      <DataTableCard tableKey="pessoas_equipes">
        {filteredTeams.length === 0 ? (
          <EmptyState
            icon={<IconUsersGroup size={28} />}
            title="Nenhuma equipe encontrada"
            description="Cadastre as equipes técnicas de campo e seus grupos operacionais."
            action={
              <Button type="button" size="sm" onClick={() => openModal()}>
                <IconPlus size={15} />
                <span>Nova Equipe</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-24">Código</th>
                  <th className="py-2.5 px-3">Nome da Equipe</th>
                  <th className="py-2.5 px-3 w-28">CNL</th>
                  <th className="py-2.5 px-3 w-56">WhatsApp / Telegram</th>
                  <th className="py-2.5 px-3 w-28 text-center">Técnicos</th>
                  <th className="py-2.5 px-3 w-28">Situação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredTeams.map((team) => {
                  const count = team.workers_count ?? workerCountByTeam.get(team.id) ?? 0;
                  return (
                    <tr key={team.id} className="hover:bg-muted/30 transition-colors">
                      <td className="py-2 px-3 text-center">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() => openModal(team)}
                          >
                            Editar
                          </ActionMenuItem>
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => handleDelete(team)}
                          >
                            Excluir
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 font-mono font-semibold text-primary">
                        {team.code !== null && team.code !== undefined ? `#${team.code}` : "—"}
                      </td>
                      <td className="py-2 px-3 font-medium text-foreground">{team.name}</td>
                      <td className="py-2 px-3 font-mono text-muted-foreground">
                        {team.cnl || "—"}
                      </td>
                      <td className="py-2 px-3">
                        <div className="space-y-0.5 text-[11px]">
                          {team.phone_whatsapp && (
                            <div className="flex items-center gap-1 text-foreground truncate max-w-[210px]">
                              <IconBrandWhatsapp
                                size={13}
                                className="shrink-0 text-muted-foreground"
                              />
                              <span className="truncate">{team.phone_whatsapp}</span>
                            </div>
                          )}
                          {team.phone_telegram && (
                            <div className="flex items-center gap-1 text-muted-foreground truncate max-w-[210px]">
                              <IconBrandTelegram size={13} className="shrink-0" />
                              <span className="truncate">{team.phone_telegram}</span>
                            </div>
                          )}
                          {!team.phone_whatsapp && !team.phone_telegram && (
                            <span className="text-muted-foreground">—</span>
                          )}
                        </div>
                      </td>
                      <td className="py-2 px-3 text-center font-mono font-semibold">
                        {count}
                      </td>
                      <td className="py-2 px-3">
                        <StatusBadge variant={team.is_active ? "success" : "neutral"} dot>
                          {team.is_active ? "Ativa" : "Inativa"}
                        </StatusBadge>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? "Editar Equipe" : "Nova Equipe de Campo"}
        subtitle="Configure código, nome, CNL e canais de comunicação da equipe."
        icon={<IconUsersGroup size={18} />}
        size="md"
        footer={
          <>
            <div />
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setModalOpen(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" form="worker-team-form" size="sm" disabled={saving}>
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </>
        }
      >
        <form id="worker-team-form" onSubmit={handleSave} className="space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Código Numérico
              </label>
              <ClearableInput
                type="number"
                min="0"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                onClear={() => setCode("")}
                placeholder="Auto"
                className="font-mono"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Nome da Equipe *
              </label>
              <ClearableInput
                value={name}
                onChange={(e) => setName(e.target.value)}
                onClear={() => setName("")}
                placeholder="Ex.: Equipe Backbone Sul"
                required
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                CNL
              </label>
              <ClearableInput
                value={cnl}
                onChange={(e) => setCnl(e.target.value)}
                onClear={() => setCnl("")}
                placeholder="Ex.: 19000"
                className="font-mono"
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                WhatsApp (Grupo / Fone)
              </label>
              <ClearableInput
                value={phoneWhatsapp}
                onChange={(e) => setPhoneWhatsapp(e.target.value)}
                onClear={() => setPhoneWhatsapp("")}
                placeholder="ID ou telefone"
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Telegram (Grupo / ID)
              </label>
              <ClearableInput
                value={phoneTelegram}
                onChange={(e) => setPhoneTelegram(e.target.value)}
                onClear={() => setPhoneTelegram("")}
                placeholder="@grupo ou Chat ID"
              />
            </div>
          </div>

          <div className="flex items-center justify-between rounded-lg border border-border p-3">
            <span className="text-xs font-medium text-foreground">Equipe Ativa</span>
            <Switch checked={isActive} onCheckedChange={setIsActive} />
          </div>
        </form>
      </Modal>
    </div>
  );
}

export default PessoasEquipesView;
