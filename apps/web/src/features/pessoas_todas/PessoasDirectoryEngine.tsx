import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowsExchange,
  IconBrandWhatsapp,
  IconCopy,
  IconEdit,
  IconLink,
  IconPaperclip,
  IconRefresh,
  IconRotateClockwise,
  IconShieldCheck,
  IconTrash,
  IconUserPlus,
  IconUsers,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters } from "@/components/ui/page-header";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  PERSON_ROLE_DEFINITIONS,
  PessoasBootstrapResponse,
  PessoasDependenciesResponse,
  PessoasGroup,
  PessoasInviteRead,
  PessoasOverviewKPIs,
  PessoasPerson,
  buildWhatsAppUrl,
  formatCpfCnpj,
  formatPhoneBr,
  isoToBrDate,
  onlyDigits,
} from "./pessoasApi";
import { PersonFormModal, type PersonModalTab } from "./components/PersonFormModal";
import { PersonUserAccessModal } from "./components/PersonUserAccessModal";

export interface PessoasDirectoryEngineProps {
  presetRole?: "customer" | "supplier" | "employee" | "contact";
  createTriggerCounter?: number;
  inviteTriggerCounter?: number;
}

export const PessoasDirectoryEngine: React.FC<PessoasDirectoryEngineProps> = ({
  presetRole,
  createTriggerCounter = 0,
  inviteTriggerCounter = 0,
}) => {
  const { activeWorkspace } = useWorkspaces();
  const [loading, setLoading] = useState(true);
  const [persons, setPersons] = useState<PessoasPerson[]>([]);
  const [groups, setGroups] = useState<PessoasGroup[]>([]);
  const [educationLevels, setEducationLevels] = useState<string[]>([]);
  const [maritalStatuses, setMaritalStatuses] = useState<string[]>([]);
  const [kpis, setKpis] = useState<PessoasOverviewKPIs>({
    total_active: 0,
    total_trashed: 0,
    pf_count: 0,
    pj_count: 0,
    nd_count: 0,
    customers_count: 0,
    suppliers_count: 0,
    employees_count: 0,
    contacts_count: 0,
    users_count: 0,
    groups_count: 0,
    whatsapp_linked_count: 0,
    financas_linked_count: 0,
  });

  // Filters
  const [search, setSearch] = useState("");
  const [filterType, setFilterType] = useState<string>("all");
  const [filterRole, setFilterRole] = useState<string>(presetRole || "all");
  const [filterGroup, setFilterGroup] = useState<string>("all");
  const [filterStatus, setFilterStatus] = useState<string>("all");
  const [showTrashed, setShowTrashed] = useState(false);

  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  // Person Modal State (Tela Cheia compartilhado)
  const [modalOpen, setModalOpen] = useState(false);
  const [editingPerson, setEditingPerson] = useState<PessoasPerson | null>(null);
  const [modalInitialTab, setModalInitialTab] = useState<PersonModalTab>("main");

  // Move / Unify Resources Modal State
  const [moveModalPerson, setMoveModalPerson] = useState<PessoasPerson | null>(null);
  const [moveDeps, setMoveDeps] = useState<PessoasDependenciesResponse | null>(null);
  const [moveTargetId, setMoveTargetId] = useState<string>("");
  const [moveSelectedKeys, setMoveSelectedKeys] = useState<string[]>([
    "financas_entries",
    "whatsapp_contact",
    "groups",
    "roles",
  ]);
  const [moveTrashSource, setMoveTrashSource] = useState(true);
  const [movingSubmitting, setMovingSubmitting] = useState(false);

  // External Self-Registration Link Modal
  const [inviteModalOpen, setInviteModalOpen] = useState(false);
  const [inviteResult, setInviteResult] = useState<PessoasInviteRead | null>(null);
  const [inviteCopied, setInviteCopied] = useState(false);

  // Provisionamento & Gestão de Usuário de Acesso a partir de Pessoas
  const [userAccessPerson, setUserAccessPerson] = useState<PessoasPerson | null>(null);

  const fetchBootstrap = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<PessoasBootstrapResponse>(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/bootstrap?trashed=${showTrashed}`
      );
      setKpis(res.data.kpis);
      setPersons(res.data.persons);
      setGroups(res.data.groups);
      setEducationLevels(res.data.education_levels || []);
      setMaritalStatuses(res.data.marital_statuses || []);
    } catch {
      setFeedback({ type: "error", text: "Não foi possível carregar o cadastro de pessoas." });
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, showTrashed]);

  useEffect(() => {
    fetchBootstrap();
  }, [fetchBootstrap]);

  // Listen to header buttons from parent View
  useEffect(() => {
    if (createTriggerCounter > 0) {
      setEditingPerson(null);
      setModalInitialTab("main");
      setModalOpen(true);
    }
  }, [createTriggerCounter]);

  const handleGenerateInviteLink = useCallback(async () => {
    if (!activeWorkspace) return;
    try {
      const res = await AXIOS_INSTANCE.post<PessoasInviteRead>(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/invites`,
        {
          default_role: presetRole || "customer",
        }
      );
      setInviteResult(res.data);
      setInviteCopied(false);
      setInviteModalOpen(true);
    } catch {
      setFeedback({ type: "error", text: "Erro ao gerar link temporário de auto-cadastro." });
    }
  }, [activeWorkspace, presetRole]);

  useEffect(() => {
    if (inviteTriggerCounter > 0) {
      handleGenerateInviteLink();
    }
  }, [inviteTriggerCounter, handleGenerateInviteLink]);

  const filteredPersons = useMemo(() => {
    return persons.filter((p) => {
      if (presetRole === "customer" && !p.is_customer) return false;
      if (presetRole === "supplier" && !p.is_supplier) return false;
      if (presetRole === "employee" && !p.is_employee) return false;
      if (presetRole === "contact" && !p.is_contact) return false;

      if (filterType !== "all" && p.person_type !== filterType) return false;
      if (filterStatus !== "all" && p.status !== filterStatus) return false;
      if (filterGroup !== "all" && !p.group_ids.includes(filterGroup)) return false;

      if (!presetRole && filterRole !== "all") {
        const def = PERSON_ROLE_DEFINITIONS.find((r) => r.filterValue === filterRole);
        if (def && !p[def.key]) return false;
      }

      if (search.trim()) {
        const q = search.trim().toLowerCase();
        const qDigits = onlyDigits(q);
        const hay = [
          p.name,
          p.profile_name,
          p.doc_num,
          p.ct_main_email,
          p.ct_mobile_phone,
          p.ct_whatsapp_phone,
          p.addr_city,
          `#${p.code}`,
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();

        const matchesText = hay.includes(q);
        const matchesDigits = qDigits.length >= 3 && onlyDigits(hay).includes(qDigits);
        if (!matchesText && !matchesDigits) return false;
      }

      return true;
    });
  }, [persons, presetRole, filterType, filterStatus, filterGroup, filterRole, search]);

  const handleOpenEdit = (person: PessoasPerson, tab: PersonModalTab = "main") => {
    setEditingPerson(person);
    setModalInitialTab(tab);
    setModalOpen(true);
  };

  const handleDeleteOrTrash = async (person: PessoasPerson, permanent = false) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/items/${person.id}?permanent=${permanent}`
      );
      setFeedback({
        type: "success",
        text: permanent
          ? `Registro de "${person.name}" excluído permanentemente.`
          : `"${person.name}" movido para a Lixeira.`,
      });
      await fetchBootstrap();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Não foi possível excluir o registro.",
      });
    }
  };

  const handleRestorePerson = async (person: PessoasPerson) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/items/${person.id}/restore`
      );
      setFeedback({
        type: "success",
        text: `Cadastro de "${person.name}" restaurado da Lixeira com sucesso!`,
      });
      await fetchBootstrap();
    } catch {
      setFeedback({ type: "error", text: "Erro ao restaurar pessoa da Lixeira." });
    }
  };

  const handleOpenMoveModal = async (person: PessoasPerson) => {
    if (!activeWorkspace) return;
    setMoveModalPerson(person);
    setMoveTargetId("");
    setMoveSelectedKeys(["financas_entries", "whatsapp_contact", "groups", "roles"]);
    setMoveTrashSource(true);
    try {
      const res = await AXIOS_INSTANCE.get<PessoasDependenciesResponse>(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/items/${person.id}/dependencies`
      );
      setMoveDeps(res.data);
    } catch {
      setMoveDeps(null);
    }
  };

  const handleConfirmMove = async () => {
    if (!activeWorkspace || !moveModalPerson || !moveTargetId) return;
    setMovingSubmitting(true);
    try {
      const res = await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/items/${moveModalPerson.id}/move`,
        {
          target_person_id: moveTargetId,
          move_keys: moveSelectedKeys,
          trash_source: moveTrashSource,
        }
      );
      const r = res.data;
      setFeedback({
        type: "success",
        text: `Recursos unificados com sucesso (${r.moved_financial_entries} título(s) financeiro(s), ${r.moved_groups} grupo(s))!`,
      });
      setMoveModalPerson(null);
      await fetchBootstrap();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Erro ao transferir recursos entre pessoas.",
      });
    } finally {
      setMovingSubmitting(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Feedback Alert */}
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

      {/* KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-3">
        <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Pessoas Ativas
          </div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-xl font-bold text-foreground">{kpis.total_active}</span>
            <span className="text-[11px] text-muted-foreground">
              PF: {kpis.pf_count} · PJ: {kpis.pj_count}
            </span>
          </div>
        </div>

        <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Clientes
          </div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-xl font-bold text-sky-600 dark:text-sky-400">
              {kpis.customers_count}
            </span>
            <span className="text-[11px] text-muted-foreground">Contas a Receber</span>
          </div>
        </div>

        <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Fornecedores
          </div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-xl font-bold text-amber-600 dark:text-amber-400">
              {kpis.suppliers_count}
            </span>
            <span className="text-[11px] text-muted-foreground">Contas a Pagar</span>
          </div>
        </div>

        <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Colaboradores
          </div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-xl font-bold text-indigo-600 dark:text-indigo-400">
              {kpis.employees_count}
            </span>
            <span className="text-[11px] text-muted-foreground">
              Usuários: {kpis.users_count ?? 0}
            </span>
          </div>
        </div>

        <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Sinc. Finanças & Contatos
          </div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-xl font-bold text-emerald-600 dark:text-emerald-400">
              {kpis.financas_linked_count}
            </span>
            <span className="text-[11px] text-muted-foreground">
              Contatos: {kpis.contacts_count ?? kpis.whatsapp_linked_count}
            </span>
          </div>
        </div>

        <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Grupos & Lixeira
          </div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-xl font-bold text-foreground">{kpis.groups_count}</span>
            <span className="text-[11px] text-muted-foreground">
              Lixeira: {kpis.total_trashed}
            </span>
          </div>
        </div>
      </div>

      {/* Canonical Filters Bar */}
      <ListingFilters
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por nome, CPF/CNPJ, telefone, e-mail ou cidade..."
        leftSlot={
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-36">
              <SearchableSelect
                value={filterType}
                onChange={setFilterType}
                options={[
                  { value: "all", label: "Tipo: Todos" },
                  { value: "PF", label: "Pessoa Física (PF)" },
                  { value: "PJ", label: "Pessoa Jurídica (PJ)" },
                  { value: "ND", label: "Não Definido (ND)" },
                ]}
                placeholder="Tipo"
              />
            </div>

            {!presetRole && (
              <div className="w-48">
                <SearchableSelect
                  value={filterRole}
                  onChange={setFilterRole}
                  options={[
                    { value: "all", label: "Papel: Todos os Papéis" },
                    ...PERSON_ROLE_DEFINITIONS.map((r) => ({
                      value: r.filterValue,
                      label: r.label,
                    })),
                  ]}
                  placeholder="Papel no Sistema"
                />
              </div>
            )}

            <div className="w-48">
              <SearchableSelect
                value={filterGroup}
                onChange={setFilterGroup}
                options={[
                  { value: "all", label: "Grupo: Todos os Grupos" },
                  ...groups.map((g) => ({
                    value: g.id,
                    label: `${g.name} (${g.members_count})`,
                  })),
                ]}
                placeholder="Grupo de Pessoas"
              />
            </div>

            <div className="w-36">
              <SearchableSelect
                value={filterStatus}
                onChange={setFilterStatus}
                options={[
                  { value: "all", label: "Status: Todos" },
                  { value: "active", label: "Ativos" },
                  { value: "inactive", label: "Inativos" },
                  { value: "blocked", label: "Bloqueados" },
                ]}
                placeholder="Status"
              />
            </div>
          </div>
        }
        rightSlot={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant={showTrashed ? "default" : "outline"}
              onClick={() => setShowTrashed((prev) => !prev)}
              title={showTrashed ? "Voltar para Pessoas Ativas" : "Visualizar Lixeira"}
            >
              <IconTrash size={15} className="mr-1.5" />
              {showTrashed
                ? `Na Lixeira (${kpis.total_trashed})`
                : `Lixeira (${kpis.total_trashed})`}
            </Button>

            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={fetchBootstrap}
              title="Atualizar listagem"
            >
              <IconRefresh size={15} className={loading ? "animate-spin" : ""} />
            </Button>
          </div>
        }
      />

      {/* Main DataTableCard */}
      <DataTableCard>
        {filteredPersons.length === 0 && !loading ? (
          <EmptyState
            icon={<IconUsers className="h-5 w-5" />}
            title={showTrashed ? "Nenhum registro na Lixeira" : "Nenhuma pessoa encontrada"}
            description="Ajuste os filtros ou cadastre uma nova pessoa física ou jurídica."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold w-16">ID</th>
                  <th className="px-4 py-3 font-semibold">Nome / Razão Social</th>
                  <th className="px-4 py-3 font-semibold">CPF / CNPJ</th>
                  <th className="px-4 py-3 font-semibold">Contatos & WhatsApp</th>
                  <th className="px-4 py-3 font-semibold">Papéis & Vínculos</th>
                  <th className="px-4 py-3 font-semibold">Cidade / UF</th>
                  <th className="px-4 py-3 font-semibold w-28">
                    {showTrashed ? "Exclusão" : "Status"}
                  </th>
                  <th className="px-4 py-3 text-right font-semibold w-16">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {filteredPersons.map((p) => {
                  const activeRoles = PERSON_ROLE_DEFINITIONS.filter((r) => p[r.key]);
                  const waUrl = buildWhatsAppUrl(p.ct_whatsapp_phone || p.ct_mobile_phone);
                  return (
                    <tr key={p.id} className="hover:bg-muted/30">
                      <td className="px-4 py-3 font-mono text-xs text-muted-foreground">
                        #{p.code}
                      </td>

                      <td className="px-4 py-3">
                        <div className="font-semibold text-foreground text-xs">{p.name}</div>
                        {p.profile_name && p.profile_name !== p.name && (
                          <div className="text-[11px] text-muted-foreground">{p.profile_name}</div>
                        )}
                        {p.groups.length > 0 && (
                          <div className="mt-1 flex flex-wrap gap-1">
                            {p.groups.map((g) => (
                              <span
                                key={g.id}
                                className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium bg-muted text-muted-foreground"
                              >
                                <span
                                  className="h-1.5 w-1.5 rounded-full"
                                  style={{ backgroundColor: g.color }}
                                />
                                {g.name}
                              </span>
                            ))}
                          </div>
                        )}
                      </td>

                      <td className="px-4 py-3">
                        <div className="font-mono text-xs text-foreground">
                          {formatCpfCnpj(p.doc_num)}
                        </div>
                        <div className="text-[10px] font-semibold uppercase text-muted-foreground">
                          {p.person_type === "PF"
                            ? "Pessoa Física (PF)"
                            : p.person_type === "PJ"
                              ? "Pessoa Jurídica (PJ)"
                              : "Não Definido"}
                        </div>
                      </td>

                      <td className="px-4 py-3">
                        <div className="space-y-0.5 text-xs">
                          {(p.ct_whatsapp_phone || p.ct_mobile_phone) && (
                            <div className="flex items-center gap-1.5">
                              <span className="font-mono text-foreground">
                                {formatPhoneBr(p.ct_whatsapp_phone || p.ct_mobile_phone)}
                              </span>
                              {waUrl && (
                                <a
                                  href={waUrl}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-emerald-600 hover:text-emerald-500"
                                  title="Abrir conversa no WhatsApp"
                                >
                                  <IconBrandWhatsapp size={14} />
                                </a>
                              )}
                            </div>
                          )}
                          {p.ct_main_email && (
                            <div className="text-[11px] text-muted-foreground truncate max-w-[200px]">
                              {p.ct_main_email}
                            </div>
                          )}
                          {p.whatsapp_contact_name && (
                            <div className="text-[10px] text-emerald-600 dark:text-emerald-400">
                              Conversa: {p.whatsapp_contact_name}
                            </div>
                          )}
                        </div>
                      </td>

                      <td className="px-4 py-3">
                        <div className="flex flex-wrap gap-1">
                          {activeRoles.length === 0 ? (
                            <span className="text-[11px] text-muted-foreground">—</span>
                          ) : (
                            activeRoles.map((r) => (
                              <span
                                key={r.key}
                                className="inline-flex items-center rounded border border-border bg-muted/40 px-1.5 py-0.5 text-[10px] font-medium text-foreground"
                              >
                                {r.shortLabel}
                              </span>
                            ))
                          )}
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-2 text-[10px] text-muted-foreground">
                          {p.user_id && !showTrashed && (
                            <button
                              type="button"
                              onClick={() => setUserAccessPerson(p)}
                              className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-medium transition-colors ${
                                p.access_suspended
                                  ? "border-destructive/40 bg-destructive/10 text-destructive hover:bg-destructive/15"
                                  : "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 hover:bg-emerald-500/15"
                              }`}
                              title={`Credenciais vinculadas (${p.user_email || "usuário"}) — clique para gerenciar papel RBAC ou senha`}
                            >
                              <IconShieldCheck size={11} />
                              <span>
                                {p.access_suspended
                                  ? "Acesso Suspenso"
                                  : p.workspace_role_label || p.workspace_role || "Usuário"}
                              </span>
                            </button>
                          )}
                          {p.financial_entries_count > 0 && (
                            <span>{p.financial_entries_count} título(s) no Finanças</span>
                          )}
                          {(p.documents_count || 0) > 0 && (
                            <button
                              type="button"
                              onClick={() => handleOpenEdit(p, "documents")}
                              className="inline-flex items-center gap-1 rounded border border-primary/30 bg-primary/8 px-1.5 py-0.5 font-medium text-primary hover:bg-primary/15"
                              title="Ver documentos e arquivos vinculados a esta pessoa"
                            >
                              <IconPaperclip size={11} />
                              <span>{p.documents_count} doc(s)</span>
                            </button>
                          )}
                        </div>
                      </td>

                      <td className="px-4 py-3 text-xs text-muted-foreground">
                        {p.addr_city
                          ? `${p.addr_city}${p.addr_state ? ` / ${p.addr_state}` : ""}`
                          : "—"}
                      </td>

                      <td className="px-4 py-3">
                        {showTrashed ? (
                          <div className="text-[11px] text-destructive">
                            <div className="font-medium">{p.deleted_by_name || "Operador"}</div>
                            {p.deleted_at && (
                              <div className="text-[10px] opacity-80">
                                {isoToBrDate(p.deleted_at)}
                              </div>
                            )}
                          </div>
                        ) : (
                          <span
                            className={`inline-flex items-center gap-1.5 text-xs font-medium ${
                              p.status === "active"
                                ? "text-emerald-600 dark:text-emerald-400"
                                : p.status === "blocked"
                                  ? "text-destructive"
                                  : "text-muted-foreground"
                            }`}
                          >
                            <span
                              className={`h-1.5 w-1.5 rounded-full ${
                                p.status === "active"
                                  ? "bg-emerald-500"
                                  : p.status === "blocked"
                                    ? "bg-destructive"
                                    : "bg-muted-foreground"
                              }`}
                            />
                            {p.status === "active"
                              ? "Ativo"
                              : p.status === "blocked"
                                ? "Bloqueado"
                                : "Inativo"}
                          </span>
                        )}
                      </td>

                      <td className="px-4 py-3 text-right">
                        <ActionMenu align="right" title={`Ações de ${p.name}`}>
                          {showTrashed ? (
                            <>
                              <ActionMenuItem
                                icon={<IconRotateClockwise className="h-4 w-4" />}
                                onClick={() => handleRestorePerson(p)}
                              >
                                Restaurar da Lixeira
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconArrowsExchange className="h-4 w-4" />}
                                onClick={() => handleOpenMoveModal(p)}
                              >
                                Mover / Unificar Recursos
                              </ActionMenuItem>
                              <ActionMenuSeparator />
                              <ActionMenuItem
                                variant="danger"
                                icon={<IconTrash className="h-4 w-4" />}
                                onClick={() => handleDeleteOrTrash(p, true)}
                              >
                                Excluir Definitivamente
                              </ActionMenuItem>
                            </>
                          ) : (
                            <>
                              <ActionMenuItem
                                icon={<IconEdit className="h-4 w-4" />}
                                onClick={() => handleOpenEdit(p)}
                              >
                                Editar Cadastro
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={
                                  p.user_id ? (
                                    <IconShieldCheck className="h-4 w-4" />
                                  ) : (
                                    <IconUserPlus className="h-4 w-4" />
                                  )
                                }
                                onClick={() => setUserAccessPerson(p)}
                              >
                                {p.user_id
                                  ? "Gerenciar Usuário de Acesso"
                                  : "Criar Usuário de Acesso"}
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconPaperclip className="h-4 w-4" />}
                                onClick={() => handleOpenEdit(p, "documents")}
                              >
                                Documentos & Arquivos ({p.documents_count || 0})
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconArrowsExchange className="h-4 w-4" />}
                                onClick={() => handleOpenMoveModal(p)}
                              >
                                Mover / Unificar Recursos
                              </ActionMenuItem>
                              <ActionMenuSeparator />
                              <ActionMenuItem
                                variant="danger"
                                icon={<IconTrash className="h-4 w-4" />}
                                onClick={() => handleDeleteOrTrash(p, false)}
                              >
                                Mover para Lixeira
                              </ActionMenuItem>
                            </>
                          )}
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

      {/* Modal Universal de Cadastro / Edição de Pessoa em Tela Cheia Fixa */}
      <PersonFormModal
        open={modalOpen}
        workspaceId={activeWorkspace?.id}
        currentUserRole={activeWorkspace?.role}
        person={editingPerson}
        presetRole={presetRole}
        initialTab={modalInitialTab}
        groups={groups}
        educationLevels={educationLevels}
        maritalStatuses={maritalStatuses}
        onClose={() => {
          setModalOpen(false);
          setEditingPerson(null);
        }}
        onSaved={async () => {
          await fetchBootstrap();
        }}
        onUserAccessChanged={async () => {
          await fetchBootstrap();
        }}
        onFeedback={(fb) => setFeedback(fb)}
      />

      {/* =====================================================================
          MODAL: MOVER / UNIFICAR RECURSOS ENTRE PESSOAS (`person_move`)
         ===================================================================== */}
      {moveModalPerson && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4"
        >
          <div className="w-full max-w-xl rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <div className="flex items-center gap-2">
                <IconArrowsExchange size={18} className="text-primary" />
                <h3 className="text-sm font-bold">Mover / Unificar Recursos de Pessoa</h3>
              </div>
              <button
                type="button"
                onClick={() => setMoveModalPerson(null)}
                className="rounded-md p-1 text-muted-foreground hover:text-foreground"
              >
                <IconX size={16} />
              </button>
            </div>

            <div className="p-5 space-y-4 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal block text-muted-foreground mb-1">
                    Pessoa de Origem (Duplicada)
                  </label>
                  <div className="rounded-md border border-border bg-muted/40 px-3 py-2 font-semibold text-foreground">
                    {moveModalPerson.name}
                  </div>
                </div>

                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Pessoa de Destino <span className="text-destructive">*</span>
                  </label>
                  <SearchableSelect
                    value={moveTargetId}
                    onChange={setMoveTargetId}
                    options={[
                      { value: "", label: "Selecione a pessoa de destino..." },
                      ...persons
                        .filter((p) => p.id !== moveModalPerson.id && !p.is_trashed)
                        .map((p) => ({
                          value: p.id,
                          label: `${p.name} (${formatCpfCnpj(p.doc_num)})`,
                        })),
                    ]}
                    placeholder="Buscar pessoa de destino..."
                  />
                </div>
              </div>

              <div className="rounded-lg border border-border p-3.5 space-y-2">
                <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground">
                  Recursos Disponíveis para Transferência
                </div>
                {(moveDeps?.movable_resources || []).map((item) => {
                  const checked = moveSelectedKeys.includes(item.key);
                  return (
                    <label
                      key={item.key}
                      className="flex items-center justify-between gap-2 rounded border border-border px-3 py-2 cursor-pointer"
                    >
                      <span>{item.label}</span>
                      <Switch
                        checked={checked}
                        onCheckedChange={(val) =>
                          setMoveSelectedKeys((prev) =>
                            val ? [...prev, item.key] : prev.filter((k) => k !== item.key)
                          )
                        }
                      />
                    </label>
                  );
                })}
              </div>

              <label className="flex items-center justify-between rounded-lg border border-border bg-muted/20 px-3 py-2.5 cursor-pointer">
                <span>Mover cadastro de origem para a Lixeira após concluir a unificação</span>
                <Switch checked={moveTrashSource} onCheckedChange={setMoveTrashSource} />
              </label>

              <div className="flex justify-end gap-2 pt-2 border-t border-border">
                <Button variant="outline" size="sm" onClick={() => setMoveModalPerson(null)}>
                  Cancelar
                </Button>
                <Button
                  size="sm"
                  disabled={!moveTargetId || movingSubmitting}
                  onClick={handleConfirmMove}
                >
                  <IconArrowsExchange size={14} className="mr-1.5" />
                  {movingSubmitting ? "Transferindo..." : "Confirmar Transferência"}
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* =====================================================================
          MODAL: LINK DE AUTO-CADASTRO EXTERNO TEMPORÁRIO (24H)
         ===================================================================== */}
      {inviteModalOpen && inviteResult && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4"
        >
          <div className="w-full max-w-md rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <div className="flex items-center gap-2">
                <IconLink size={17} className="text-primary" />
                <h3 className="text-sm font-bold">Link Temporário de Auto-Cadastro (24h)</h3>
              </div>
              <button
                type="button"
                onClick={() => setInviteModalOpen(false)}
                className="rounded-md p-1 text-muted-foreground hover:text-foreground"
              >
                <IconX size={16} />
              </button>
            </div>

            <div className="p-5 space-y-4 text-xs">
              <p className="text-muted-foreground leading-relaxed">
                Compartilhe este link temporário (válido por 24 horas) para preenchimento externo
                de cadastro de pessoa:
              </p>

              <div className="flex items-center gap-2">
                <ClearableInput
                  readOnly
                  value={`${window.location.origin}${inviteResult.registration_path}`}
                />
                <Button
                  type="button"
                  size="sm"
                  onClick={() => {
                    navigator.clipboard.writeText(
                      `${window.location.origin}${inviteResult.registration_path}`
                    );
                    setInviteCopied(true);
                  }}
                >
                  <IconCopy size={14} className="mr-1" />
                  {inviteCopied ? "Copiado!" : "Copiar"}
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      <PersonUserAccessModal
        open={Boolean(userAccessPerson)}
        person={userAccessPerson}
        workspaceId={activeWorkspace?.id}
        currentUserRole={activeWorkspace?.role}
        onClose={() => setUserAccessPerson(null)}
        onCompleted={async (fb) => {
          setFeedback(fb);
          await fetchBootstrap();
        }}
      />
    </div>
  );
};
