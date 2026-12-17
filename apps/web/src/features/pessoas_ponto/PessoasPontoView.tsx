import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconCalendarEvent,
  IconClockCheck,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconUsers,
} from "@tabler/icons-react";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard } from "@/components/ui/data-table-card";
import { EmptyState } from "@/components/ui/empty-state";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import {
  WorkerAttendance,
  WorkersBootstrapResponse,
  brDateTimeToIso,
  getWorkerDisplayName,
  isoToBrDateTime,
  workersApi,
} from "../pessoas_tecnicos/workersApi";

export { FEATURE_META } from "./meta";

function currentBrDateTime(): string {
  return isoToBrDateTime(new Date().toISOString());
}

export function PessoasPontoView() {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;

  const [data, setData] = useState<WorkersBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [workerFilter, setWorkerFilter] = useState("");

  // Modal de registro
  const [modalOpen, setModalOpen] = useState(false);
  const [workerId, setWorkerId] = useState("");
  const [checkedAtBr, setCheckedAtBr] = useState(currentBrDateTime);
  const [externalDateBr, setExternalDateBr] = useState("");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await workersApi.getBootstrap(workspaceId);
      setData(res);
    } catch {
      setErrorMsg("Não foi possível carregar os registros de ponto e presença.");
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const attendances = data?.attendances || [];
  const workers = data?.workers || [];

  const workerMap = useMemo(() => {
    const map = new Map<string, (typeof workers)[number]>();
    for (const w of workers) {
      map.set(w.id, w);
    }
    return map;
  }, [workers]);

  const workerOptions = useMemo(
    () =>
      workers.map((w) => ({
        value: w.id,
        label: getWorkerDisplayName(w),
        subtitle: w.team_name || undefined,
      })),
    [workers]
  );

  const todayIsoPrefix = useMemo(() => new Date().toISOString().slice(0, 10), []);

  const uniqueWorkersCount = useMemo(() => {
    return new Set(attendances.map((a) => a.worker_id)).size;
  }, [attendances]);

  const todayCount = useMemo(() => {
    return attendances.filter((a) => (a.checked_at || "").startsWith(todayIsoPrefix)).length;
  }, [attendances, todayIsoPrefix]);

  const filteredAttendances = useMemo(() => {
    const q = search.trim().toLowerCase();
    return attendances.filter((a) => {
      if (workerFilter && a.worker_id !== workerFilter) return false;
      if (!q) return true;
      const worker = workerMap.get(a.worker_id);
      const displayName = (
        (worker ? getWorkerDisplayName(worker) : a.worker_name) ||
        a.worker_name ||
        ""
      ).toLowerCase();
      return (
        displayName.includes(q) ||
        (worker?.team_name || "").toLowerCase().includes(q) ||
        (a.notes || "").toLowerCase().includes(q) ||
        isoToBrDateTime(a.checked_at).toLowerCase().includes(q)
      );
    });
  }, [attendances, search, workerFilter, workerMap]);

  const openModal = () => {
    setErrorMsg(null);
    setWorkerId(workerFilter || workers[0]?.id || "");
    setCheckedAtBr(currentBrDateTime());
    setExternalDateBr("");
    setNotes("");
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !workerId) return;
    const isoCheckedAt = brDateTimeToIso(checkedAtBr);
    if (!isoCheckedAt) {
      setErrorMsg("Informe data e hora válidas no formato DD/MM/AAAA HH:mm.");
      return;
    }
    const isoExternalDate = externalDateBr.trim()
      ? brDateTimeToIso(externalDateBr)
      : null;
    setSaving(true);
    setErrorMsg(null);
    try {
      await workersApi.createAttendance(workspaceId, {
        worker_id: workerId,
        checked_at: isoCheckedAt,
        external_date: isoExternalDate,
        notes: notes.trim() || null,
      });
      setModalOpen(false);
      await loadData();
    } catch {
      setErrorMsg("Erro ao salvar registro de ponto.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (item: WorkerAttendance) => {
    if (!workspaceId) return;
    setErrorMsg(null);
    try {
      await workersApi.deleteAttendance(workspaceId, item.id);
      await loadData();
    } catch {
      setErrorMsg("Não foi possível excluir o registro de ponto.");
    }
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Ponto & Presença"
        subtitle="Check-in diário, presença em campo e histórico de jornadas."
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
            <Button type="button" size="sm" onClick={openModal}>
              <IconPlus size={15} />
              <span>Registrar Ponto</span>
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
          label="Total de Registros"
          value={data?.kpis?.attendances_total ?? attendances.length}
          icon={<IconClockCheck size={18} />}
          variant="default"
        />
        <KpiCard
          label="Check-ins Hoje"
          value={data?.kpis?.workers_present_today ?? todayCount}
          icon={<IconCalendarEvent size={18} />}
          variant="success"
        />
        <KpiCard
          label="Técnicos com Registro"
          value={uniqueWorkersCount}
          icon={<IconUsers size={18} />}
          variant="info"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por técnico, equipe, data ou observação..."
        tableKey="pessoas_ponto"
        rightSlot={
          <div className="w-60">
            <SearchableSelect
              value={workerFilter}
              onChange={setWorkerFilter}
              placeholder="Filtrar por técnico..."
              triggerClassName="h-8 text-xs"
              options={[{ value: "", label: "Todos os Técnicos" }, ...workerOptions]}
            />
          </div>
        }
      />

      <DataTableCard tableKey="pessoas_ponto">
        {filteredAttendances.length === 0 ? (
          <EmptyState
            icon={<IconClockCheck size={28} />}
            title="Nenhum registro de ponto encontrado"
            description="Registre o check-in diário e observações da equipe de campo."
            action={
              <Button type="button" size="sm" onClick={openModal}>
                <IconPlus size={15} />
                <span>Registrar Ponto</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3">Técnico</th>
                  <th className="py-2.5 px-3 w-48">Equipe</th>
                  <th className="py-2.5 px-3 w-44">Check-in</th>
                  <th className="py-2.5 px-3 w-44">Horário Externo</th>
                  <th className="py-2.5 px-3">Observação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredAttendances.map((item) => {
                  const worker = workerMap.get(item.worker_id);
                  const displayName =
                    (worker ? getWorkerDisplayName(worker) : item.worker_name) ||
                    item.worker_name ||
                    "—";
                  return (
                    <tr key={item.id} className="hover:bg-muted/30 transition-colors">
                      <td className="py-2 px-3 text-center">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => handleDelete(item)}
                          >
                            Excluir
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 font-semibold text-foreground">{displayName}</td>
                      <td className="py-2 px-3 text-muted-foreground">
                        {worker?.team_name || "—"}
                      </td>
                      <td className="py-2 px-3 font-mono font-semibold text-primary">
                        {isoToBrDateTime(item.checked_at)}
                      </td>
                      <td className="py-2 px-3 font-mono text-muted-foreground">
                        {item.external_date ? isoToBrDateTime(item.external_date) : "—"}
                      </td>
                      <td className="py-2 px-3 text-muted-foreground">
                        {item.notes || "—"}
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
        title="Registrar Check-in / Ponto"
        subtitle="Informe técnico, data/hora de check-in e observação."
        icon={<IconClockCheck size={18} />}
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
              <Button type="submit" form="worker-attendance-form" size="sm" disabled={saving}>
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </>
        }
      >
        <form id="worker-attendance-form" onSubmit={handleSave} className="space-y-3">
          <div>
            <label className="text-xs font-normal text-muted-foreground block mb-1">
              Técnico de Campo *
            </label>
            <SearchableSelect
              value={workerId}
              onChange={setWorkerId}
              clearable={false}
              placeholder="Selecione o técnico..."
              options={workerOptions}
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Data e Hora Check-in *
              </label>
              <MaskedInput
                mask="datetime"
                value={checkedAtBr}
                onChange={(e) => setCheckedAtBr(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Data/Hora Externa (Opcional)
              </label>
              <MaskedInput
                mask="datetime"
                value={externalDateBr}
                onChange={(e) => setExternalDateBr(e.target.value)}
              />
            </div>
          </div>

          <div>
            <label className="text-xs font-normal text-muted-foreground block mb-1">
              Observação
            </label>
            <ClearableInput
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              onClear={() => setNotes("")}
              placeholder="Base de saída, viatura, ocorrência de turno..."
            />
          </div>
        </form>
      </Modal>
    </div>
  );
}

export default PessoasPontoView;
