import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowsExchange,
  IconBrandWhatsapp,
  IconBriefcase,
  IconBuildingStore,
  IconCopy,
  IconEdit,
  IconPaperclip,
  IconRefresh,
  IconRotateClockwise,
  IconShieldCheck,
  IconTrash,
  IconUserCheck,
  IconUserPlus,
  IconUsers,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { normalizeSearchText } from "@/lib/text";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { Modal } from "@/components/ui/modal";
import { ListingFilters } from "@/components/ui/page-header";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  PERSON_ROLE_DEFINITIONS,
  PessoasBootstrapResponse,
  PessoasDependenciesResponse,
  PessoasGroup,
  PessoasOverviewKPIs,
  PessoasPerson,
  buildWhatsAppUrl,
  copyTextToClipboard,
  formatCpfCnpj,
  formatPersonCredentialsCopyText,
  formatPhoneBr,
  isoToBrDate,
  normalizePersonNameUppercase,
  onlyDigits,
} from "./pessoasApi";
import { AutoCadastroInviteModal } from "./components/AutoCadastroInviteModal";
import { PersonAccessDataDialog } from "./components/PersonAccessDataDialog";
import { PersonFormModal, type PersonModalTab } from "./components/PersonFormModal";
import { PersonUserAccessModal } from "./components/PersonUserAccessModal";

const PAGE_SIZE = 20;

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

  // Filters & Pagination
  const [search, setSearch] = useState("");
  const [filterType, setFilterType] = useState<string>("all");
  const [filterRole, setFilterRole] = useState<string>(presetRole || "all");
  const [filterGroup, setFilterGroup] = useState<string>("all");
  const [filterStatus, setFilterStatus] = useState<string>("all");
  const [showTrashed, setShowTrashed] = useState(false);
  const [page, setPage] = useState(1);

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

  // Provisionamento & Gestão de Usuário de Acesso a partir de Pessoas
  const [userAccessPerson, setUserAccessPerson] = useState<PessoasPerson | null>(null);

  // Dados de acesso do colaborador (Curto/Completo, Copiar e WhatsApp)
  const [accessDataPerson, setAccessDataPerson] = useState<PessoasPerson | null>(null);

  const tableKey = `pessoas-directory-${presetRole || "all"}`;

  const hasActiveFilters = Boolean(
    search.trim() ||
      filterType !== "all" ||
      filterGroup !== "all" ||
      filterStatus !== "all" ||
      (!presetRole && filterRole !== "all")
  );

  const handleClearFilters = () => {
    setSearch("");
    setFilterType("all");
    setFilterGroup("all");
    setFilterStatus("all");
    if (!presetRole) setFilterRole("all");
    setPage(1);
  };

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

  useEffect(() => {
    if (createTriggerCounter > 0) {
      setEditingPerson(null);
      setModalInitialTab("main");
      setModalOpen(true);
    }
  }, [createTriggerCounter]);

  useEffect(() => {
    if (inviteTriggerCounter > 0) {
      setInviteModalOpen(true);
    }
  }, [inviteTriggerCounter]);

  useEffect(() => {
    setPage(1);
  }, [search, filterType, filterRole, filterGroup, filterStatus, showTrashed, presetRole]);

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
        const qNorm = normalizeSearchText(search);
        const qDigits = onlyDigits(search);
        const hayRaw = [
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
          .join(" ");

        const matchesText = Boolean(qNorm) && normalizeSearchText(hayRaw).includes(qNorm);
        const matchesDigits = qDigits.length >= 3 && onlyDigits(hayRaw).includes(qDigits);
        if (!matchesText && !matchesDigits) return false;
      }

      return true;
    });
  }, [persons, presetRole, filterType, filterStatus, filterGroup, filterRole, search]);

  const paginatedPersons = useMemo(() => {
    const start = (page - 1) * PAGE_SIZE;
    return filteredPersons.slice(start, start + PAGE_SIZE);
  }, [filteredPersons, page]);

  const handleOpenEdit = (person: PessoasPerson, tab: PersonModalTab = "main") => {
    setEditingPerson(person);
    setModalInitialTab(tab);
    setModalOpen(true);
  };

  const canCopyCredentials = presetRole === "employee" || presetRole === "contact";

  const handleCopyCredentials = async (person: PessoasPerson) => {
    if (presetRole === "employee") {
      setAccessDataPerson(person);
      return;
    }
    const formatted = formatPersonCredentialsCopyText(person, "contact");
    const ok = await copyTextToClipboard(formatted);
    if (ok) {
      const displayName = normalizePersonNameUppercase(person.name);
      setFeedback({
        type: "success",
        text: `Dados de "${displayName}" copiados para a área de transferência.`,
      });
    } else {
      setFeedback({
        type: "error",
        text: "Não foi possível copiar os dados para a área de transferência.",
      });
    }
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

      {/* ZONA 4.2 — KPI Grid Canônico (4 Cards) */}
      <KpiGrid cols={4}>
        <KpiCard
          label="Total"
          value={kpis.total_active}
          subtitle={`${kpis.pf_count} PF · ${kpis.pj_count} PJ`}
          icon={<IconUsers size={18} />}
        />
        <KpiCard
          label="Clientes"
          value={kpis.customers_count}
          subtitle="Contas a Receber"
          variant="info"
          icon={<IconUserCheck size={18} />}
        />
        <KpiCard
          label="Fornecedores"
          value={kpis.suppliers_count}
          subtitle="Contas a Pagar"
          variant="warning"
          icon={<IconBuildingStore size={18} />}
        />
        <KpiCard
          label="Colaboradores"
          value={kpis.employees_count}
          subtitle={`Usuários: ${kpis.users_count ?? 0}`}
          variant="success"
          icon={<IconBriefcase size={18} />}
        />
      </KpiGrid>

      {/* ZONA 4.3 — Barra Única de Filtros Canônica com Abas Ativas/Lixeira e Seletor de Colunas */}
      <ListingFilters
        tableKey={tableKey}
        showColumnSelector={true}
        tabs={[
          { id: "active", label: "Ativas", count: kpis.total_active },
          { id: "trashed", label: "Lixeira", count: kpis.total_trashed },
        ]}
        activeTab={showTrashed ? "trashed" : "active"}
        onTabChange={(tabId) => setShowTrashed(tabId === "trashed")}
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por nome, CPF/CNPJ, telefone, e-mail ou cidade..."
        rightSlot={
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
              <div className="w-44">
                <SearchableSelect
                  value={filterRole}
                  onChange={setFilterRole}
                  options={[
                    { value: "all", label: "Papel: Todos" },
                    ...PERSON_ROLE_DEFINITIONS.map((r) => ({
                      value: r.filterValue,
                      label: r.label,
                    })),
                  ]}
                  placeholder="Papel"
                />
              </div>
            )}

            <div className="w-40">
              <SearchableSelect
                value={filterGroup}
                onChange={setFilterGroup}
                options={[
                  { value: "all", label: "Grupo: Todos" },
                  ...groups.map((g) => ({
                    value: g.id,
                    label: `${g.name} (${g.members_count})`,
                  })),
                ]}
                placeholder="Grupo"
              />
            </div>

            <div className="w-32">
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

            {hasActiveFilters && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={handleClearFilters}
                className="h-8 px-2.5 text-xs"
              >
                Limpar
              </Button>
            )}

            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={fetchBootstrap}
              title="Atualizar listagem"
              className="h-8 w-8 p-0"
            >
              <IconRefresh size={15} className={loading ? "animate-spin" : ""} />
            </Button>
          </div>
        }
      />

      {/* ZONA 4.4 — DataTableCard Canônico com Coluna Ações à Esquerda e Paginação Externa */}
      <DataTableCard
        tableKey={tableKey}
        pagination={
          filteredPersons.length > 0
            ? {
                page,
                pageSize: PAGE_SIZE,
                totalItems: filteredPersons.length,
                onPageChange: setPage,
              }
            : undefined
        }
      >
        {filteredPersons.length === 0 && !loading ? (
          <EmptyState
            icon={<IconUsers className="h-5 w-5" />}
            title={showTrashed ? "Nenhum registro na Lixeira" : "Nenhuma pessoa encontrada"}
            description="Ajuste os filtros ou cadastre uma nova pessoa física ou jurídica."
            actionLabel={
              hasActiveFilters
                ? "Limpar Filtros"
                : !showTrashed
                  ? "Nova Pessoa"
                  : undefined
            }
            onAction={
              hasActiveFilters
                ? handleClearFilters
                : !showTrashed
                  ? () => {
                      setEditingPerson(null);
                      setModalInitialTab("main");
                      setModalOpen(true);
                    }
                  : undefined
            }
          />
        ) : (
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
              <tr>
                <th
                  data-col-id="acoes"
                  data-col-label="Ações"
                  data-col-locked="true"
                  className="w-12 px-3 py-3 text-center font-semibold"
                >
                  Ações
                </th>
                <th className="px-4 py-3 font-semibold w-16">ID</th>
                <th className="px-4 py-3 font-semibold">Nome / Razão Social</th>
                <th className="px-4 py-3 font-semibold">CPF / CNPJ</th>
                <th className="px-4 py-3 font-semibold">Contatos & WhatsApp</th>
                <th className="px-4 py-3 font-semibold">Papéis & Vínculos</th>
                <th className="px-4 py-3 font-semibold">Cidade / UF</th>
                <th className="px-4 py-3 font-semibold w-28">
                  {showTrashed ? "Exclusão" : "Status"}
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {paginatedPersons.map((p) => {
                const activeRoles = PERSON_ROLE_DEFINITIONS.filter((r) => p[r.key]);
                const waUrl = buildWhatsAppUrl(p.ct_whatsapp_phone || p.ct_mobile_phone);
                return (
                  <tr key={p.id} className="hover:bg-muted/30">
                    <td className="px-3 py-3 text-center">
                      <ActionMenu
                        align="left"
                        title={`Ações de ${normalizePersonNameUppercase(p.name)}`}
                      >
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
                            {canCopyCredentials && (
                              <ActionMenuItem
                                icon={<IconCopy className="h-4 w-4" />}
                                onClick={() => void handleCopyCredentials(p)}
                              >
                                Copiar Dados
                              </ActionMenuItem>
                            )}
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

                    <td className="px-4 py-3 font-mono text-xs text-muted-foreground">
                      #{p.code}
                    </td>

                    <td className="px-4 py-3">
                      <div className="font-semibold text-foreground text-xs">
                        {normalizePersonNameUppercase(p.name)}
                      </div>
                      {p.profile_name &&
                        normalizePersonNameUppercase(p.profile_name) !==
                          normalizePersonNameUppercase(p.name) && (
                          <div className="text-[11px] text-muted-foreground">
                            {normalizePersonNameUppercase(p.profile_name)}
                          </div>
                        )}
                      {p.groups.length > 0 && (
                        <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[10px] text-muted-foreground">
                          {p.groups.map((g) => (
                            <span key={g.id} className="inline-flex items-center gap-1">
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
                      <div className="text-[10px] text-muted-foreground">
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
                        {p.organization_contacts && p.organization_contacts.length > 0 && (
                          <div className="text-[10px] text-muted-foreground">
                            {p.organization_contacts.length} contato(s) na Organização
                          </div>
                        )}
                      </div>
                    </td>

                    <td className="px-4 py-3">
                      <div className="text-xs font-medium text-foreground">
                        {activeRoles.length === 0
                          ? "—"
                          : activeRoles.map((r) => r.shortLabel).join(" · ")}
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                        {p.user_id && !showTrashed && (
                          <button
                            type="button"
                            onClick={() => setUserAccessPerson(p)}
                            className={`inline-flex items-center gap-1 font-medium underline-offset-2 hover:underline ${
                              p.access_suspended
                                ? "text-destructive"
                                : "text-emerald-700 dark:text-emerald-400"
                            }`}
                            title={`Credenciais vinculadas (${p.user_email || "usuário"}) — clique para gerenciar papel RBAC ou senha`}
                          >
                            <IconShieldCheck size={12} />
                            <span>
                              {p.access_suspended
                                ? "Acesso Suspenso"
                                : p.workspace_role_label || p.workspace_role || "Usuário"}
                            </span>
                          </button>
                        )}
                        {p.financial_entries_count > 0 && (
                          <span>{p.financial_entries_count} título(s)</span>
                        )}
                        {(p.documents_count || 0) > 0 && (
                          <button
                            type="button"
                            onClick={() => handleOpenEdit(p, "documents")}
                            className="inline-flex items-center gap-1 text-primary underline-offset-2 hover:underline"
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
                  </tr>
                );
              })}
            </tbody>
          </table>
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

      {/* Modal Canônico: Mover / Unificar Recursos entre Pessoas */}
      <Modal
        open={Boolean(moveModalPerson)}
        onClose={() => setMoveModalPerson(null)}
        size="lg"
        icon={<IconArrowsExchange size={18} />}
        title="Mover / Unificar Recursos de Pessoa"
        footer={
          <div className="flex w-full items-center justify-end gap-2">
            <Button variant="outline" size="sm" onClick={() => setMoveModalPerson(null)}>
              Cancelar
            </Button>
            <Button
              size="sm"
              disabled={!moveTargetId || movingSubmitting}
              onClick={handleConfirmMove}
            >
              <IconArrowsExchange size={14} className="mr-1.5" />
              {movingSubmitting ? "Movendo..." : "Mover"}
            </Button>
          </div>
        }
      >
        {moveModalPerson ? (
          <div className="space-y-4 text-xs">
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
          </div>
        ) : null}
      </Modal>

      {/* Modal Canônico Compartilhado: Auto-Cadastro Configurável & Gestão de Links */}
      <AutoCadastroInviteModal
        open={inviteModalOpen}
        workspaceId={activeWorkspace?.id}
        presetRoles={presetRole ? [presetRole] : ["customer"]}
        onClose={() => setInviteModalOpen(false)}
      />

      <PersonAccessDataDialog
        person={accessDataPerson}
        onClose={() => setAccessDataPerson(null)}
      />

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
