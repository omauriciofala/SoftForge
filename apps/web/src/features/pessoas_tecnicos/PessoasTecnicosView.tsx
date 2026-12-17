import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBed,
  IconCheck,
  IconEdit,
  IconPlus,
  IconRefresh,
  IconTools,
  IconTrash,
  IconUserCheck,
  IconUsers,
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
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { StatusBadge } from "@/components/ui/status-badge";
import { Switch } from "@/components/ui/switch";
import {
  CONTRACT_TYPE_LABELS,
  FieldWorker,
  WorkersBootstrapResponse,
  brDateToIso,
  formatCurrencyBRL,
  getPersonOptionLabel,
  getWorkerDisplayName,
  isoToBrDate,
  workersApi,
} from "./workersApi";

export { FEATURE_META } from "./meta";

const CONTRACT_TYPE_OPTIONS = [
  { value: "0", label: "0 — CLT / Padrão" },
  { value: "1", label: "1 — PJ / Terceiro" },
  { value: "2", label: "2 — Diarista / Avulso" },
];

type StatusTab = "all" | "active" | "present" | "off";
type WorkerModalTab = "vinculo" | "docs" | "saldos";

export function PessoasTecnicosView() {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;

  const [data, setData] = useState<WorkersBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [teamFilter, setTeamFilter] = useState("");
  const [statusTab, setStatusTab] = useState<StatusTab>("all");

  const [modalOpen, setModalOpen] = useState(false);
  const [modalTab, setModalTab] = useState<WorkerModalTab>("vinculo");
  const [editing, setEditing] = useState<FieldWorker | null>(null);

  const [personId, setPersonId] = useState("");
  const [teamId, setTeamId] = useState("");
  const [requesterExclusiveId, setRequesterExclusiveId] = useState("");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [cpf, setCpf] = useState("");
  const [rg, setRg] = useState("");
  const [motherName, setMotherName] = useState("");
  const [cnpj, setCnpj] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [phone, setPhone] = useState("");
  const [phoneGroup, setPhoneGroup] = useState("");
  const [email, setEmail] = useState("");
  const [pix, setPix] = useState("");
  const [city, setCity] = useState("");
  const [contractType, setContractType] = useState("0");
  const [hasOt, setHasOt] = useState(false);
  const [odometerStart, setOdometerStart] = useState("");
  const [balanceStartAmount, setBalanceStartAmount] = useState("0");
  const [balanceKmStartAmount, setBalanceKmStartAmount] = useState("");
  const [attendanceStatus, setAttendanceStatus] = useState(false);
  const [dayOffStatus, setDayOffStatus] = useState(false);
  const [dayOffReturnDateBr, setDayOffReturnDateBr] = useState("");
  const [interJourneyStatus, setInterJourneyStatus] = useState(false);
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
      setErrorMsg("Não foi possível carregar os técnicos de campo.");
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const workers = data?.workers || [];
  const teams = data?.teams || [];
  const persons = data?.persons || [];

  const personOptions = useMemo(
    () =>
      persons.map((p) => ({
        value: p.id,
        label: getPersonOptionLabel(p),
        subtitle: p.subtitle || undefined,
      })),
    [persons]
  );

  const requesterOptions = useMemo(() => {
    const reqList =
      data?.requesters && data.requesters.length > 0
        ? data.requesters
        : persons.filter((p) => p.is_requester);
    const list = reqList.length > 0 ? reqList : persons;
    return list.map((p) => ({
      value: p.id,
      label: getPersonOptionLabel(p),
      subtitle: p.subtitle || undefined,
    }));
  }, [data?.requesters, persons]);

  const filteredWorkers = useMemo(() => {
    const q = search.trim().toLowerCase();
    return workers.filter((w) => {
      if (statusTab === "active" && !w.is_active) return false;
      if (statusTab === "present" && !w.attendance_status) return false;
      if (statusTab === "off" && !w.day_off_status && !w.inter_journey_status) return false;
      if (teamFilter && (w.team_id || "") !== teamFilter) return false;
      if (!q) return true;
      const displayName = getWorkerDisplayName(w).toLowerCase();
      return (
        displayName.includes(q) ||
        w.name.toLowerCase().includes(q) ||
        String(w.code ?? "").includes(q) ||
        (w.cpf || "").toLowerCase().includes(q) ||
        (w.cnpj || "").toLowerCase().includes(q) ||
        (w.team_name || "").toLowerCase().includes(q) ||
        (w.city || "").toLowerCase().includes(q) ||
        (w.pix || "").toLowerCase().includes(q) ||
        (w.email || "").toLowerCase().includes(q)
      );
    });
  }, [workers, search, teamFilter, statusTab]);

  const handlePersonChange = (nextPersonId: string) => {
    setPersonId(nextPersonId);
    const found = persons.find((p) => p.id === nextPersonId);
    if (found && !name.trim()) {
      setName(getPersonOptionLabel(found));
    }
  };

  const openModal = (worker?: FieldWorker) => {
    setErrorMsg(null);
    setModalTab("vinculo");
    if (worker) {
      setEditing(worker);
      setPersonId(worker.person_id || "");
      setTeamId(worker.team_id || "");
      setRequesterExclusiveId(worker.requester_exclusive_person_id || "");
      setCode(worker.code !== null && worker.code !== undefined ? String(worker.code) : "");
      setName(worker.name || "");
      setCpf(worker.cpf || "");
      setRg(worker.rg || "");
      setMotherName(worker.mother_name || "");
      setCnpj(worker.cnpj || "");
      setCompanyName(worker.company_name || "");
      setPhone(worker.phone || "");
      setPhoneGroup(worker.phone_group || "");
      setEmail(worker.email || "");
      setPix(worker.pix || "");
      setCity(worker.city || "");
      setContractType(String(worker.contract_type ?? 0));
      setHasOt(Boolean(worker.has_ot));
      setOdometerStart(
        worker.odometer_start !== null && worker.odometer_start !== undefined
          ? String(worker.odometer_start)
          : ""
      );
      setBalanceStartAmount(String(worker.balance_start_amount ?? 0));
      setBalanceKmStartAmount(
        worker.balance_km_start_amount !== null && worker.balance_km_start_amount !== undefined
          ? String(worker.balance_km_start_amount)
          : ""
      );
      setAttendanceStatus(Boolean(worker.attendance_status));
      setDayOffStatus(Boolean(worker.day_off_status));
      setDayOffReturnDateBr(isoToBrDate(worker.day_off_return_date));
      setInterJourneyStatus(Boolean(worker.inter_journey_status));
      setIsActive(Boolean(worker.is_active));
    } else {
      setEditing(null);
      setPersonId("");
      setTeamId(teams[0]?.id || "");
      setRequesterExclusiveId("");
      setCode("");
      setName("");
      setCpf("");
      setRg("");
      setMotherName("");
      setCnpj("");
      setCompanyName("");
      setPhone("");
      setPhoneGroup("");
      setEmail("");
      setPix("");
      setCity("");
      setContractType("0");
      setHasOt(false);
      setOdometerStart("");
      setBalanceStartAmount("0");
      setBalanceKmStartAmount("");
      setAttendanceStatus(false);
      setDayOffStatus(false);
      setDayOffReturnDateBr("");
      setInterJourneyStatus(false);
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
        person_id: personId || null,
        team_id: teamId || null,
        requester_exclusive_person_id: requesterExclusiveId || null,
        code: parsedCode !== null && !Number.isNaN(parsedCode) ? parsedCode : null,
        name: name.trim(),
        cpf: cpf.trim() || null,
        rg: rg.trim() || null,
        mother_name: motherName.trim() || null,
        cnpj: cnpj.trim() || null,
        company_name: companyName.trim() || null,
        phone: phone.trim() || null,
        phone_group: phoneGroup.trim() || null,
        email: email.trim() || null,
        pix: pix.trim() || null,
        city: city.trim() || null,
        contract_type: Number(contractType || 0),
        has_ot: hasOt,
        odometer_start: odometerStart.trim() ? Number(odometerStart) : null,
        balance_start_amount: Number(balanceStartAmount || 0),
        balance_km_start_amount: balanceKmStartAmount.trim()
          ? Number(balanceKmStartAmount)
          : null,
        attendance_status: attendanceStatus,
        day_off_status: dayOffStatus,
        day_off_return_date: dayOffReturnDateBr.trim()
          ? brDateToIso(dayOffReturnDateBr)
          : null,
        inter_journey_status: interJourneyStatus,
        is_active: isActive,
      };
      if (editing) {
        await workersApi.updateWorker(workspaceId, editing.id, payload);
      } else {
        await workersApi.createWorker(workspaceId, payload);
      }
      setModalOpen(false);
      await loadData();
    } catch {
      setErrorMsg("Erro ao salvar técnico de campo.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (worker: FieldWorker) => {
    if (!workspaceId) return;
    setErrorMsg(null);
    try {
      await workersApi.deleteWorker(workspaceId, worker.id);
      await loadData();
    } catch {
      setErrorMsg("Não foi possível excluir o técnico selecionado.");
    }
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Técnicos de Campo"
        subtitle="Cadastro operacional, equipe, jornada e saldos iniciais."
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
              <span>Novo Técnico</span>
            </Button>
          </div>
        }
      />

      {errorMsg && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-xs text-destructive">
          {errorMsg}
        </div>
      )}

      <KpiGrid cols={4}>
        <KpiCard
          label="Total de Técnicos"
          value={data?.kpis?.workers_total ?? workers.length}
          icon={<IconUsers size={18} />}
          variant="default"
        />
        <KpiCard
          label="Técnicos Ativos"
          value={data?.kpis?.workers_active ?? workers.filter((w) => w.is_active).length}
          icon={<IconCheck size={18} />}
          variant="success"
        />
        <KpiCard
          label="Presentes / Em Campo"
          value={workers.filter((w) => w.is_active && w.attendance_status).length}
          icon={<IconUserCheck size={18} />}
          variant="info"
        />
        <KpiCard
          label="Folga / Interjornada"
          value={workers.filter((w) => w.day_off_status || w.inter_journey_status).length}
          icon={<IconBed size={18} />}
          variant="warning"
        />
      </KpiGrid>

      <ListingFilters
        tabs={[
          { id: "all", label: "Todos", count: workers.length },
          { id: "active", label: "Ativos", count: workers.filter((w) => w.is_active).length },
          {
            id: "present",
            label: "Presentes",
            count: workers.filter((w) => w.attendance_status).length,
          },
          {
            id: "off",
            label: "Folga / Interjornada",
            count: workers.filter((w) => w.day_off_status || w.inter_journey_status).length,
          },
        ]}
        activeTab={statusTab}
        onTabChange={(id) => setStatusTab(id as StatusTab)}
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por nome, perfil, CPF, equipe, cidade ou PIX..."
        tableKey="pessoas_tecnicos"
        rightSlot={
          <div className="w-52">
            <SearchableSelect
              value={teamFilter}
              onChange={setTeamFilter}
              placeholder="Filtrar por equipe..."
              triggerClassName="h-8 text-xs"
              options={[
                { value: "", label: "Todas as Equipes" },
                ...teams.map((t) => ({
                  value: t.id,
                  label: t.code ? `#${t.code} — ${t.name}` : t.name,
                })),
              ]}
            />
          </div>
        }
      />

      <DataTableCard tableKey="pessoas_tecnicos">
        {filteredWorkers.length === 0 ? (
          <EmptyState
            icon={<IconTools size={28} />}
            title="Nenhum técnico encontrado"
            description="Cadastre técnicos de campo vinculando pessoa, equipe, PIX e saldos iniciais."
            action={
              <Button type="button" size="sm" onClick={() => openModal()}>
                <IconPlus size={15} />
                <span>Novo Técnico</span>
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
                  <th className="py-2.5 px-3 w-48">Equipe / Solicitante</th>
                  <th className="py-2.5 px-3 w-44">Contato</th>
                  <th className="py-2.5 px-3 w-44">Cidade / PIX</th>
                  <th className="py-2.5 px-3 w-44">Jornada</th>
                  <th className="py-2.5 px-3 w-40 text-right">Saldos (Atual / Inicial)</th>
                  <th className="py-2.5 px-3 w-28">Situação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredWorkers.map((w) => {
                  const displayName = getWorkerDisplayName(w);
                  const contractLabel = CONTRACT_TYPE_LABELS[w.contract_type] || "CLT / Padrão";
                  return (
                    <tr key={w.id} className="hover:bg-muted/30 transition-colors">
                      <td className="py-2 px-3 text-center">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() => openModal(w)}
                          >
                            Editar
                          </ActionMenuItem>
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => handleDelete(w)}
                          >
                            Excluir
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3">
                        <div className="font-semibold text-foreground">
                          {w.code !== null && w.code !== undefined ? `#${w.code} ` : ""}
                          {displayName}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {[contractLabel, w.cpf || w.cnpj].filter(Boolean).join(" • ") || "—"}
                        </div>
                      </td>
                      <td className="py-2 px-3">
                        <div className="font-medium text-foreground">
                          {w.team_name || "Sem equipe"}
                        </div>
                        {w.requester_exclusive_person_name && (
                          <div className="text-[11px] text-muted-foreground truncate max-w-[180px]">
                            Exclusivo: {w.requester_exclusive_person_name}
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-3">
                        <div className="text-foreground">{w.phone || "—"}</div>
                        <div className="text-[11px] text-muted-foreground truncate max-w-[170px]">
                          {w.email || w.phone_group || "—"}
                        </div>
                      </td>
                      <td className="py-2 px-3">
                        <div className="text-foreground">{w.city || "—"}</div>
                        {w.pix && (
                          <div className="text-[11px] font-mono text-muted-foreground truncate max-w-[170px]">
                            PIX: {w.pix}
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-3">
                        <div className="flex flex-wrap gap-1">
                          {w.attendance_status && (
                            <StatusBadge variant="info" dot>
                              Presente
                            </StatusBadge>
                          )}
                          {w.day_off_status && <StatusBadge variant="warning">Folga</StatusBadge>}
                          {w.inter_journey_status && (
                            <StatusBadge variant="purple">Interjornada</StatusBadge>
                          )}
                          {!w.attendance_status &&
                            !w.day_off_status &&
                            !w.inter_journey_status && (
                              <span className="text-muted-foreground">—</span>
                            )}
                        </div>
                      </td>
                      <td className="py-2 px-3 text-right font-mono">
                        <div className="font-semibold text-foreground">
                          {formatCurrencyBRL(w.balance_current_amount ?? w.balance_start_amount)}
                        </div>
                        <div className="text-[10px] text-muted-foreground">
                          Ini: {formatCurrencyBRL(w.balance_start_amount)} •{" "}
                          {Number(w.balance_km_start_amount || 0)} km
                        </div>
                      </td>
                      <td className="py-2 px-3">
                        <StatusBadge variant={w.is_active ? "success" : "neutral"} dot>
                          {w.is_active ? "Ativo" : "Inativo"}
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
        title={editing ? "Editar Técnico de Campo" : "Novo Técnico de Campo"}
        subtitle="Vínculo cadastral, documentos, equipe e saldos iniciais."
        icon={<IconTools size={18} />}
        size="xl"
        subHeader={
          <div className="inline-flex h-8 items-center gap-1 rounded-md bg-muted/60 p-0.5 border border-border/60">
            {[
              { id: "vinculo", label: "Vínculo & Contato" },
              { id: "docs", label: "Documentos & PJ" },
              { id: "saldos", label: "Saldos & Jornada" },
            ].map((tab) => {
              const active = modalTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setModalTab(tab.id as WorkerModalTab)}
                  className={`h-full inline-flex items-center rounded px-2.5 text-xs font-semibold transition-all ${
                    active
                      ? "bg-background text-primary shadow-2xs border border-border"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {tab.label}
                </button>
              );
            })}
          </div>
        }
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
              <Button type="submit" form="field-worker-form" size="sm" disabled={saving}>
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </>
        }
      >
        <form id="field-worker-form" onSubmit={handleSave} className="space-y-4">
          {modalTab === "vinculo" && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Pessoa Vinculada
                  </label>
                  <SearchableSelect
                    value={personId}
                    onChange={handlePersonChange}
                    placeholder="Vincular pessoa..."
                    options={[{ value: "", label: "— Nenhuma —" }, ...personOptions]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Equipe
                  </label>
                  <SearchableSelect
                    value={teamId}
                    onChange={setTeamId}
                    placeholder="Selecione a equipe..."
                    options={[
                      { value: "", label: "— Sem Equipe —" },
                      ...teams.map((t) => ({
                        value: t.id,
                        label: t.code ? `#${t.code} — ${t.name}` : t.name,
                      })),
                    ]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Solicitante Exclusivo
                  </label>
                  <SearchableSelect
                    value={requesterExclusiveId}
                    onChange={setRequesterExclusiveId}
                    placeholder="Opcional..."
                    options={[
                      { value: "", label: "— Atendimento Geral —" },
                      ...requesterOptions,
                    ]}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Código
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
                    Nome do Técnico *
                  </label>
                  <ClearableInput
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    onClear={() => setName("")}
                    placeholder="Nome completo ou identificação em campo"
                    required
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Tipo de Contrato
                  </label>
                  <SearchableSelect
                    value={contractType}
                    onChange={setContractType}
                    clearable={false}
                    options={CONTRACT_TYPE_OPTIONS}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Telefone / Celular
                  </label>
                  <MaskedInput
                    mask="phone"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    E-mail
                  </label>
                  <ClearableInput
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    onClear={() => setEmail("")}
                    placeholder="tecnico@empresa.com.br"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Grupo WhatsApp
                  </label>
                  <ClearableInput
                    value={phoneGroup}
                    onChange={(e) => setPhoneGroup(e.target.value)}
                    onClear={() => setPhoneGroup("")}
                    placeholder="Grupo ou ID"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Cidade Base
                  </label>
                  <ClearableInput
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    onClear={() => setCity("")}
                    placeholder="Ex.: Campinas"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Chave PIX
                  </label>
                  <ClearableInput
                    value={pix}
                    onChange={(e) => setPix(e.target.value)}
                    onClear={() => setPix("")}
                    placeholder="CPF, CNPJ, e-mail ou aleatória"
                  />
                </div>
              </div>
            </div>
          )}

          {modalTab === "docs" && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    CPF
                  </label>
                  <MaskedInput
                    mask="cpf_cnpj"
                    value={cpf}
                    onChange={(e) => setCpf(e.target.value)}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    RG
                  </label>
                  <ClearableInput
                    value={rg}
                    onChange={(e) => setRg(e.target.value)}
                    onClear={() => setRg("")}
                    className="font-mono"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Nome da Mãe
                  </label>
                  <ClearableInput
                    value={motherName}
                    onChange={(e) => setMotherName(e.target.value)}
                    onClear={() => setMotherName("")}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 rounded-lg border border-border bg-muted/20 p-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    CNPJ
                  </label>
                  <MaskedInput
                    mask="cpf_cnpj"
                    value={cnpj}
                    onChange={(e) => setCnpj(e.target.value)}
                  />
                </div>
                <div className="sm:col-span-2">
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Razão Social
                  </label>
                  <ClearableInput
                    value={companyName}
                    onChange={(e) => setCompanyName(e.target.value)}
                    onClear={() => setCompanyName("")}
                    placeholder="Razão social da empresa prestadora"
                  />
                </div>
              </div>

              <div className="flex items-center justify-between rounded-lg border border-border p-3">
                <div>
                  <div className="text-xs font-medium text-foreground">Habilitar Hora Extra (OT)</div>
                  <div className="text-[11px] text-muted-foreground">
                    Permite apontamento de horas extras em campo.
                  </div>
                </div>
                <Switch checked={hasOt} onCheckedChange={setHasOt} />
              </div>
            </div>
          )}

          {modalTab === "saldos" && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Odômetro Inicial
                  </label>
                  <ClearableInput
                    type="number"
                    min="0"
                    value={odometerStart}
                    onChange={(e) => setOdometerStart(e.target.value)}
                    onClear={() => setOdometerStart("")}
                    placeholder="0"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Saldo Inicial (R$)
                  </label>
                  <ClearableInput
                    type="number"
                    step="0.01"
                    value={balanceStartAmount}
                    onChange={(e) => setBalanceStartAmount(e.target.value)}
                    onClear={() => setBalanceStartAmount("0")}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Saldo Inicial (KM)
                  </label>
                  <ClearableInput
                    type="number"
                    step="0.1"
                    value={balanceKmStartAmount}
                    onChange={(e) => setBalanceKmStartAmount(e.target.value)}
                    onClear={() => setBalanceKmStartAmount("")}
                    placeholder="0"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Retorno da Folga
                  </label>
                  <MaskedInput
                    mask="date"
                    value={dayOffReturnDateBr}
                    onChange={(e) => setDayOffReturnDateBr(e.target.value)}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="flex items-center justify-between rounded-lg border border-border p-3">
                  <div>
                    <div className="text-xs font-medium text-foreground">Presente em Campo</div>
                    <div className="text-[11px] text-muted-foreground">
                      Disponível para acionamentos e escala do dia.
                    </div>
                  </div>
                  <Switch checked={attendanceStatus} onCheckedChange={setAttendanceStatus} />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-border p-3">
                  <div>
                    <div className="text-xs font-medium text-foreground">Em Folga</div>
                    <div className="text-[11px] text-muted-foreground">
                      Técnico em descanso programado.
                    </div>
                  </div>
                  <Switch checked={dayOffStatus} onCheckedChange={setDayOffStatus} />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-border p-3">
                  <div>
                    <div className="text-xs font-medium text-foreground">Interjornada</div>
                    <div className="text-[11px] text-muted-foreground">
                      Intervalo obrigatório entre jornadas.
                    </div>
                  </div>
                  <Switch
                    checked={interJourneyStatus}
                    onCheckedChange={setInterJourneyStatus}
                  />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-border p-3">
                  <div>
                    <div className="text-xs font-medium text-foreground">Cadastro Ativo</div>
                    <div className="text-[11px] text-muted-foreground">
                      Habilitado na operação e faturamento.
                    </div>
                  </div>
                  <Switch checked={isActive} onCheckedChange={setIsActive} />
                </div>
              </div>
            </div>
          )}
        </form>
      </Modal>
    </div>
  );
}

export default PessoasTecnicosView;
