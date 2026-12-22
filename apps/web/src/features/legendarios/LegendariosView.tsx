import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconAward,
  IconBuildingCommunity,
  IconCalendarEvent,
  IconCheck,
  IconEdit,
  IconExternalLink,
  IconMountain,
  IconPlus,
  IconSearch,
  IconShieldCheck,
  IconSwitchHorizontal,
  IconUsers,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { Input } from "@/components/ui/input";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { Modal } from "@/components/ui/modal";
import { Switch } from "@/components/ui/switch";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  getLegendariosPortalUrl,
  legendariosApi,
  type LegendarioBaseItem,
  type LegendarioSearchResult,
  type LegendariosReportsSummary,
  type PendingPatchValidation,
} from "./legendariosApi";

export { FEATURE_META } from "./meta";

export interface LegendariosViewProps {
  hideSliceSettings?: boolean;
}

export const LegendariosView: React.FC<LegendariosViewProps> = ({
  hideSliceSettings = false,
}) => {
  const { activeWorkspace, workspaces, setActiveWorkspace } = useWorkspaces();
  const [loading, setLoading] = useState(true);
  const [sliceEnabled, setSliceEnabled] = useState<boolean | null>(null);
  const [activating, setActivating] = useState(false);
  const [reports, setReports] = useState<LegendariosReportsSummary | null>(null);
  const [pendentes, setPendentes] = useState<PendingPatchValidation[]>([]);
  const [bases, setBases] = useState<LegendarioBaseItem[]>([]);
  const [selectedBaseId, setSelectedBaseId] = useState<string>("");
  const [defaultBaseId, setDefaultBaseId] = useState<string>("");
  const [activeTab, setActiveTab] = useState("consulta");
  const [search, setSearch] = useState("");
  const [searchResults, setSearchResults] = useState<LegendarioSearchResult[]>([]);
  const [searching, setSearching] = useState(false);
  const [validatingId, setValidatingId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [baseModalOpen, setBaseModalOpen] = useState(false);
  const [editingBase, setEditingBase] = useState<LegendarioBaseItem | null>(null);
  const [baseNome, setBaseNome] = useState("");
  const [baseSlug, setBaseSlug] = useState("");
  const [baseCidade, setBaseCidade] = useState("");
  const [baseUf, setBaseUf] = useState("");
  const [baseDomains, setBaseDomains] = useState("");
  const [baseDescricao, setBaseDescricao] = useState("");
  const [baseAtivo, setBaseAtivo] = useState(true);
  const [baseDefault, setBaseDefault] = useState(false);
  const [savingBase, setSavingBase] = useState(false);

  const portalUrl = getLegendariosPortalUrl();
  const wsId = activeWorkspace?.id || "";
  const wsSlug = activeWorkspace?.slug || "";
  const wsName = activeWorkspace?.name || "";
  const isOwner = activeWorkspace?.role === "owner";
  const effectiveBaseId = selectedBaseId || defaultBaseId;
  const activeBase = useMemo(
    () =>
      bases.find((b) => b.id === effectiveBaseId) ??
      bases.find((b) => b.is_default) ??
      bases[0] ??
      null,
    [bases, effectiveBaseId]
  );
  const isValeDasMesas =
    wsSlug === "valedasmesas" || wsSlug === "rdp" || activeBase?.slug === "valedasmesas";

  const otherWorkspaces = useMemo(() => {
    return workspaces
      .filter((w) => w.id !== wsId)
      .sort((a, b) => {
        if (a.slug === "valedasmesas") return -1;
        if (b.slug === "valedasmesas") return 1;
        return a.name.localeCompare(b.name, "pt-BR");
      });
  }, [workspaces, wsId]);

  const loadSummary = useCallback(async () => {
    if (!wsId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const cfg = await legendariosApi.getSliceSettings(wsId);
      if (cfg.is_enabled === false) {
        setSliceEnabled(false);
        setReports(null);
        setPendentes([]);
        setSearchResults([]);
        setErrorMsg(null);
        return;
      }

      setSliceEnabled(true);
      const baseArg = selectedBaseId || undefined;
      await (baseArg
        ? legendariosApi.getDashboard(wsSlug, baseArg)
        : legendariosApi.getDashboard(wsSlug));
      const [repRes, patchRes, basesRes] = await Promise.allSettled([
        baseArg
          ? legendariosApi.getReportsSummary(wsSlug, baseArg)
          : legendariosApi.getReportsSummary(wsSlug),
        baseArg
          ? legendariosApi.getPatchesPayload(wsSlug, baseArg)
          : legendariosApi.getPatchesPayload(wsSlug),
        legendariosApi.listBases(wsSlug),
      ]);
      if (repRes.status === "fulfilled") {
        setReports(repRes.value);
      } else {
        setReports(null);
      }
      if (patchRes.status === "fulfilled") {
        setPendentes(patchRes.value.gerenciamento?.pendentesValidacao || []);
      } else {
        setPendentes([]);
      }
      if (basesRes.status === "fulfilled" && basesRes.value?.bases) {
        setBases(basesRes.value.bases);
        if (basesRes.value.active_base_id) {
          setDefaultBaseId(basesRes.value.active_base_id);
        }
      } else {
        setBases([]);
      }
    } catch {
      setSliceEnabled(true);
      setErrorMsg(
        `Não foi possível carregar o resumo da base ${wsName || "selecionada"} neste workspace.`
      );
    } finally {
      setLoading(false);
    }
  }, [wsId, wsSlug, wsName, selectedBaseId]);

  useEffect(() => {
    void loadSummary();
  }, [loadSummary]);

  useEffect(() => {
    const handler = (event: Event) => {
      const custom = event as CustomEvent<{ sliceId?: string; source?: string }>;
      if (custom.detail?.source === "legendarios-view") {
        return;
      }
      if (!custom.detail?.sliceId || custom.detail.sliceId === "legendarios") {
        void loadSummary();
      }
    };
    window.addEventListener("softforge:slice-settings-updated", handler);
    return () => window.removeEventListener("softforge:slice-settings-updated", handler);
  }, [loadSummary]);

  const handleEnableSlice = async () => {
    if (!wsId) return;
    setActivating(true);
    setNotice(null);
    setErrorMsg(null);
    try {
      await legendariosApi.enableSlice(wsId);
      window.dispatchEvent(
        new CustomEvent("softforge:slice-settings-updated", {
          detail: {
            sliceId: "legendarios",
            isEnabled: true,
            source: "legendarios-view",
          },
        })
      );
      setNotice(`Módulo Legendários ativado no workspace ${wsName}.`);
      await loadSummary();
    } catch {
      setErrorMsg("Não foi possível ativar o módulo Legendários neste workspace.");
    } finally {
      setActivating(false);
    }
  };

  const runSearch = async (query: string) => {
    const clean = query.trim();
    if (clean.length < 2) {
      setSearchResults([]);
      return;
    }
    setSearching(true);
    try {
      const baseArg = selectedBaseId || undefined;
      const res = await (baseArg
        ? legendariosApi.searchLegendarios(clean, wsSlug, baseArg)
        : legendariosApi.searchLegendarios(clean, wsSlug));
      setSearchResults(res.results || []);
    } catch {
      setSearchResults([]);
    } finally {
      setSearching(false);
    }
  };

  const handleValidate = async (item: PendingPatchValidation) => {
    setValidatingId(item.target_id);
    setNotice(null);
    try {
      const baseArg = selectedBaseId || undefined;
      const res = await (baseArg
        ? legendariosApi.validatePatch(item.tipo, item.target_id, wsSlug, baseArg)
        : legendariosApi.validatePatch(item.tipo, item.target_id, wsSlug));
      setPendentes(res.gerenciamento?.pendentesValidacao || []);
      setNotice(res.message || "Patch validado com sucesso.");
    } catch {
      setErrorMsg("Falha ao validar patch pendente.");
    } finally {
      setValidatingId(null);
    }
  };

  const openCreateBaseModal = () => {
    setEditingBase(null);
    setBaseNome("");
    setBaseSlug("");
    setBaseCidade("");
    setBaseUf("");
    setBaseDomains("");
    setBaseDescricao("");
    setBaseAtivo(true);
    setBaseDefault(bases.length === 0);
    setBaseModalOpen(true);
  };

  const openEditBaseModal = (base: LegendarioBaseItem) => {
    setEditingBase(base);
    setBaseNome(base.nome);
    setBaseSlug(base.slug);
    setBaseCidade(base.cidade || "");
    setBaseUf(base.uf || "");
    setBaseDomains((base.domains || []).join(", "));
    setBaseDescricao(base.descricao || "");
    setBaseAtivo(base.ativo);
    setBaseDefault(base.is_default);
    setBaseModalOpen(true);
  };

  const handleSaveBase = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!baseNome.trim()) return;
    setSavingBase(true);
    setNotice(null);
    setErrorMsg(null);
    const parsedDomains = baseDomains
      .split(/[\s,;]+/)
      .map((d) => d.trim())
      .filter(Boolean);
    const payload = {
      nome: baseNome.trim(),
      slug: baseSlug.trim() || undefined,
      cidade: baseCidade.trim() || null,
      uf: baseUf.trim().toUpperCase().slice(0, 2) || null,
      descricao: baseDescricao.trim() || null,
      domains: parsedDomains,
      ativo: baseAtivo,
      is_default: baseDefault,
    };
    try {
      const res = editingBase
        ? await legendariosApi.updateBase(editingBase.id, payload, wsSlug)
        : await legendariosApi.createBase(payload, wsSlug);
      setBaseModalOpen(false);
      setNotice(res.message || "Base salva com sucesso.");
      if (!editingBase && res.base?.id) {
        setSelectedBaseId(res.base.id);
      }
      await loadSummary();
    } catch {
      setErrorMsg("Não foi possível salvar os dados da Base.");
    } finally {
      setSavingBase(false);
    }
  };

  const filteredPendentes = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return pendentes;
    return pendentes.filter((item) =>
      [item.person_name, item.numero_id || "", item.titulo, item.detalhe]
        .join(" ")
        .toLowerCase()
        .includes(q)
    );
  }, [pendentes, search]);

  const filteredBases = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return bases;
    return bases.filter((b) =>
      [b.nome, b.slug, b.cidade || "", b.uf || "", ...(b.domains || [])]
        .join(" ")
        .toLowerCase()
        .includes(q)
    );
  }, [bases, search]);

  const headerTitle = activeBase
    ? `Legendários — ${activeBase.nome}`
    : activeWorkspace
      ? `Legendários — ${activeWorkspace.name}`
      : "Legendários";
  const headerSubtitle = activeBase
    ? `Base Regional (${activeBase.slug}) • Plataforma Bora Legendário`
    : isValeDasMesas
      ? "Workspace integrado da Plataforma Bora Legendário"
      : "Painel multi-tenant do módulo Legendários";

  const kpis = [
    {
      label: "Total de Legendários",
      value: reports?.totalLegendarios ?? 0,
      icon: IconUsers,
    },
    {
      label: "Eventos Cadastrados",
      value: reports?.totalEventos ?? 0,
      icon: IconCalendarEvent,
    },
    {
      label: "Servos Atuantes",
      value: reports?.totalServos ?? 0,
      icon: IconShieldCheck,
    },
    {
      label: "Patches Pendentes",
      value: pendentes.length,
      icon: IconAward,
    },
  ];

  return (
    <div className="space-y-4">
      <ListingHeader
        title={headerTitle}
        subtitle={headerSubtitle}
        sliceId="legendarios"
        hideSliceSettings={hideSliceSettings}
        actions={
          sliceEnabled !== false ? (
            <div className="flex flex-wrap items-center gap-2">
              {bases.length > 0 && (
                <select
                  aria-label="Selecionar Base Legendários"
                  value={effectiveBaseId || activeBase?.id || ""}
                  onChange={(e) => {
                    setSelectedBaseId(e.target.value);
                    setSearchResults([]);
                  }}
                  className="h-8 rounded-md border border-border bg-card px-2.5 text-xs font-medium text-foreground shadow-2xs focus:outline-none focus:ring-1 focus:ring-ring"
                >
                  {bases.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.nome} ({b.slug})
                    </option>
                  ))}
                </select>
              )}
              {isValeDasMesas && (
                <a
                  href={portalUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-xs font-medium text-primary-foreground transition-colors hover:bg-primary/90"
                >
                  <IconExternalLink size={14} stroke={1.75} />
                  <span>Abrir Bora Legendário</span>
                </a>
              )}
            </div>
          ) : undefined
        }
      />

      {notice && (
        <div className="rounded-md border border-border bg-primary/10 px-3 py-2 text-xs font-medium text-foreground">
          {notice}
        </div>
      )}

      {errorMsg && (
        <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive">
          {errorMsg}
        </div>
      )}

      {sliceEnabled === false ? (
        <DataTableCard tableKey="legendarios-desabilitado">
          <EmptyState
            icon={<IconMountain size={22} stroke={1.5} />}
            title="Módulo Legendários desabilitado neste workspace"
            description={
              isOwner
                ? `O módulo Legendários é opt-in e está desativado em ${wsName}. Ative-o neste workspace ou troque para um workspace onde já esteja habilitado.`
                : `O módulo Legendários é opt-in e está desativado em ${wsName}. Solicite a ativação ao proprietário ou troque para um workspace habilitado.`
            }
            action={
              isOwner || otherWorkspaces.length > 0 ? (
                <div className="flex flex-wrap items-center justify-center gap-2">
                  {isOwner && (
                    <Button
                      type="button"
                      size="sm"
                      disabled={activating}
                      onClick={() => void handleEnableSlice()}
                      className="h-8 gap-1.5 text-xs"
                    >
                      <IconCheck size={14} stroke={1.75} />
                      <span>
                        {activating
                          ? "Ativando..."
                          : "Ativar Legendários neste workspace"}
                      </span>
                    </Button>
                  )}
                  {otherWorkspaces.map((ws) => (
                    <Button
                      key={ws.id}
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => setActiveWorkspace(ws)}
                      className="h-8 gap-1.5 text-xs"
                    >
                      <IconSwitchHorizontal size={14} stroke={1.75} />
                      <span>Trocar para {ws.name}</span>
                    </Button>
                  ))}
                </div>
              ) : undefined
            }
          />
        </DataTableCard>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {kpis.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.label}
                  className="rounded-lg border border-border bg-card p-3.5 shadow-2xs space-y-1.5"
                >
                  <div className="flex items-center justify-between text-xs text-muted-foreground">
                    <span>{item.label}</span>
                    <Icon size={15} stroke={1.75} className="text-primary" />
                  </div>
                  <div className="text-xl font-bold tracking-tight text-foreground">
                    {loading ? "—" : item.value}
                  </div>
                </div>
              );
            })}
          </div>

          <ListingFilters
            tabs={[
              { id: "consulta", label: "Consulta na Base", count: searchResults.length },
              { id: "validacoes", label: "Validações de Patches", count: pendentes.length },
              { id: "bases", label: "Bases", count: bases.length },
            ]}
            activeTab={activeTab}
            onTabChange={setActiveTab}
            searchValue={search}
            onSearchChange={setSearch}
            searchPlaceholder={
              activeTab === "bases"
                ? "Buscar base por nome, slug ou domínio..."
                : "Nome, Nº de Legendário ou cidade..."
            }
            tableKey={
              activeTab === "consulta"
                ? "legendarios-busca"
                : activeTab === "validacoes"
                  ? "legendarios-patches-pendentes"
                  : "legendarios-bases"
            }
            rightSlot={
              activeTab === "consulta" ? (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={searching}
                  onClick={() => void runSearch(search)}
                  className="h-8 gap-1.5 text-xs"
                >
                  <IconSearch size={14} stroke={1.75} />
                  <span>{searching ? "Buscando..." : "Buscar"}</span>
                </Button>
              ) : activeTab === "bases" ? (
                <Button
                  type="button"
                  size="sm"
                  onClick={openCreateBaseModal}
                  className="h-8 gap-1.5 text-xs"
                >
                  <IconPlus size={14} stroke={1.75} />
                  <span>Nova Base</span>
                </Button>
              ) : undefined
            }
          />

          {activeTab === "consulta" ? (
            <DataTableCard tableKey="legendarios-busca">
              {searchResults.length === 0 ? (
                <EmptyState
                  icon={<IconMountain size={22} stroke={1.5} />}
                  title="Digite ao menos 2 caracteres e clique em Buscar"
                  description={`Pesquise membros da base ${activeBase?.nome || wsName || "ativa"} pelo nome, número de legendário, igreja ou cidade.`}
                />
              ) : (
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border text-left text-muted-foreground">
                      <th className="py-2 px-3 font-medium">Nome</th>
                      <th className="py-2 px-3 font-medium">Nº</th>
                      <th className="py-2 px-3 font-medium">1º TOP</th>
                      <th className="py-2 px-3 font-medium">Igreja / Cidade</th>
                    </tr>
                  </thead>
                  <tbody>
                    {searchResults.map((row) => (
                      <tr key={row.id} className="border-b border-border/60 last:border-0">
                        <td className="py-2 px-3 font-medium text-foreground">{row.name}</td>
                        <td className="py-2 px-3 text-muted-foreground">
                          {row.numero_id ? `#${row.numero_id}` : "—"}
                        </td>
                        <td className="py-2 px-3 text-muted-foreground">{row.top_label || "—"}</td>
                        <td className="py-2 px-3 text-muted-foreground">
                          {[row.igreja, row.municipio].filter(Boolean).join(" • ") || "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </DataTableCard>
          ) : activeTab === "validacoes" ? (
            <DataTableCard tableKey="legendarios-patches-pendentes">
              {filteredPendentes.length === 0 ? (
                <EmptyState
                  icon={<IconAward size={22} stroke={1.5} />}
                  title="Nenhum patch aguardando validação"
                  description="Todas as autodeclarações de Número, 1º TOP, Serviço e Outros Patches estão em dia."
                />
              ) : (
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border text-left text-muted-foreground">
                      <th className="py-2 px-3 font-medium">Legendário</th>
                      <th className="py-2 px-3 font-medium">Patch</th>
                      <th className="py-2 px-3 font-medium">Detalhe</th>
                      <th className="py-2 px-3 font-medium text-right">Ação</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredPendentes.map((item) => (
                      <tr key={item.chave} className="border-b border-border/60 last:border-0">
                        <td className="py-2 px-3 font-medium text-foreground">
                          {item.person_name}
                          {item.numero_id ? ` (#${item.numero_id})` : ""}
                        </td>
                        <td className="py-2 px-3 text-foreground">{item.titulo}</td>
                        <td className="py-2 px-3 text-muted-foreground">{item.detalhe}</td>
                        <td className="py-2 px-3 text-right">
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={validatingId === item.target_id}
                            onClick={() => void handleValidate(item)}
                            className="h-7 gap-1 text-xs"
                          >
                            <IconCheck size={13} stroke={1.75} />
                            <span>
                              {validatingId === item.target_id ? "Validando..." : "Validar"}
                            </span>
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </DataTableCard>
          ) : (
            <DataTableCard tableKey="legendarios-bases">
              {filteredBases.length === 0 ? (
                <EmptyState
                  icon={<IconBuildingCommunity size={22} stroke={1.5} />}
                  title="Nenhuma Base cadastrada"
                  description="Crie a primeira Base regional (ex.: Vale das Mesas) para vincular domínios e gerenciar eventos isolados."
                  action={
                    <Button
                      type="button"
                      size="sm"
                      onClick={openCreateBaseModal}
                      className="h-8 gap-1.5 text-xs"
                    >
                      <IconPlus size={14} stroke={1.75} />
                      <span>Nova Base</span>
                    </Button>
                  }
                />
              ) : (
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border text-left text-muted-foreground">
                      <th className="py-2 px-3 font-medium">Base</th>
                      <th className="py-2 px-3 font-medium">Cidade / UF</th>
                      <th className="py-2 px-3 font-medium">Domínios</th>
                      <th className="py-2 px-3 font-medium">Indicadores</th>
                      <th className="py-2 px-3 font-medium">Status</th>
                      <th className="py-2 px-3 font-medium text-right">Ações</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredBases.map((b) => (
                      <tr key={b.id} className="border-b border-border/60 last:border-0">
                        <td className="py-2 px-3">
                          <div className="flex items-center gap-1.5 font-medium text-foreground">
                            <span>{b.nome}</span>
                            {b.is_default && (
                              <span className="rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary">
                                Padrão
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-muted-foreground">{b.slug}</div>
                        </td>
                        <td className="py-2 px-3 text-muted-foreground">
                          {b.cidade ? `${b.cidade}${b.uf ? `/${b.uf}` : ""}` : "—"}
                        </td>
                        <td className="py-2 px-3 text-muted-foreground">
                          {(b.domains || []).join(", ") || "—"}
                        </td>
                        <td className="py-2 px-3 text-muted-foreground">
                          {b.pessoas_count} pessoas • {b.eventos_count} eventos
                        </td>
                        <td className="py-2 px-3">
                          <span
                            className={
                              b.ativo
                                ? "rounded bg-primary/10 px-1.5 py-0.5 text-[11px] font-medium text-primary"
                                : "rounded bg-muted px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground"
                            }
                          >
                            {b.ativo ? "Ativa" : "Inativa"}
                          </span>
                        </td>
                        <td className="py-2 px-3 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={() => setSelectedBaseId(b.id)}
                              className="h-7 text-xs"
                            >
                              Ativar
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={() => openEditBaseModal(b)}
                              className="h-7 gap-1 text-xs"
                            >
                              <IconEdit size={13} stroke={1.75} />
                              <span>Editar</span>
                            </Button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </DataTableCard>
          )}
        </>
      )}

      <Modal
        open={baseModalOpen}
        onClose={() => setBaseModalOpen(false)}
        title={editingBase ? `Editar Base — ${editingBase.nome}` : "Nova Base Legendários"}
        subtitle="Slug, domínios vinculados e status operacional da Base."
        size="md"
        footer={
          <div className="flex items-center justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setBaseModalOpen(false)}
              className="h-8 text-xs"
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="legendarios-base-form"
              size="sm"
              disabled={savingBase || !baseNome.trim()}
              className="h-8 text-xs"
            >
              {savingBase ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <form id="legendarios-base-form" onSubmit={(e) => void handleSaveBase(e)} className="space-y-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Nome da Base *</label>
              <Input
                value={baseNome}
                onChange={(e) => setBaseNome(e.target.value)}
                placeholder="Ex.: Vale das Mesas"
                required
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Slug</label>
              <Input
                value={baseSlug}
                onChange={(e) => setBaseSlug(e.target.value)}
                placeholder="valedasmesas"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">Cidade</label>
              <Input
                value={baseCidade}
                onChange={(e) => setBaseCidade(e.target.value)}
                placeholder="Ipatinga"
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs font-medium text-foreground">UF</label>
              <Input
                value={baseUf}
                onChange={(e) => setBaseUf(e.target.value)}
                placeholder="MG"
                maxLength={2}
              />
            </div>
          </div>

          <div className="space-y-1">
            <label className="text-xs font-medium text-foreground">
              Domínios vinculados (separados por vírgula)
            </label>
            <Input
              value={baseDomains}
              onChange={(e) => setBaseDomains(e.target.value)}
              placeholder="valedasmesas.com, dev2.valedasmesas.com"
            />
          </div>

          <div className="space-y-1">
            <label className="text-xs font-medium text-foreground">Descrição</label>
            <Input
              value={baseDescricao}
              onChange={(e) => setBaseDescricao(e.target.value)}
              placeholder="Resumo operacional da Base regional"
            />
          </div>

          <div className="flex flex-wrap items-center gap-6 pt-1">
            <Switch checked={baseAtivo} onCheckedChange={setBaseAtivo} label="Base ativa" />
            <Switch
              checked={baseDefault}
              onCheckedChange={setBaseDefault}
              label="Base padrão do workspace"
            />
          </div>
        </form>
      </Modal>
    </div>
  );
};
