import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconAlertTriangle,
  IconBolt,
  IconBrandWhatsapp,
  IconBuildingFactory2,
  IconCalendarEvent,
  IconChecklist,
  IconExternalLink,
  IconPlus,
  IconRefresh,
  IconShieldCheck,
  IconTrash,
  IconUsersGroup,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { Modal } from "@/components/ui/modal";
import { StatusBadge } from "@/components/ui/status-badge";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  getRdoSatelliteUrl,
  normalizeErpOverview,
  rdoObrasApi,
  type RdoErpOverview,
  type RdoObraItem,
  type RdoPessoaGrupoItem,
  type RdoPessoaItem,
  type RdoWhatsappGrupoOption,
} from "./rdoObrasApi";

export { FEATURE_META } from "./meta";

export type RdoObrasTab = "obras" | "grupos" | "equipe";

const PREFERRED_WHATSAPP_INSTANCE = "M&M Representações";

interface FlattenedGroupLink {
  profileId: string;
  prestadorNome: string;
  prestadorApelido?: string | null;
  prestadorAtivo: boolean;
  grupo: RdoPessoaGrupoItem;
}

function isPreferredInstance(instanceName?: string | null): boolean {
  if (!instanceName) return false;
  const normalized = instanceName
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
  return normalized.includes("m&m");
}

function formatNumberPt(value: number | null | undefined): string {
  const num = typeof value === "number" && Number.isFinite(value) ? value : 0;
  return new Intl.NumberFormat("pt-BR").format(num);
}

function formatDatePt(iso?: string | null): string {
  if (!iso) return "—";
  const clean = iso.slice(0, 10);
  const parts = clean.split("-");
  if (parts.length === 3) {
    return `${parts[2]}/${parts[1]}/${parts[0]}`;
  }
  return iso;
}

function extractApiErrorMessage(err: unknown, fallback: string): string {
  const responseData = (err as { response?: { data?: { detail?: unknown; message?: unknown } } })
    ?.response?.data;
  if (typeof responseData?.message === "string" && responseData.message.trim()) {
    return responseData.message;
  }
  if (typeof responseData?.detail === "string" && responseData.detail.trim()) {
    return responseData.detail;
  }
  return fallback;
}

export interface RdoObrasViewProps {
  hideSliceSettings?: boolean;
}

export const RdoObrasView: React.FC<RdoObrasViewProps> = ({
  hideSliceSettings = false,
}) => {
  const { activeWorkspace } = useWorkspaces();
  const wsSlug = activeWorkspace?.slug || undefined;
  const wsName = activeWorkspace?.name || "";

  const [activeTab, setActiveTab] = useState<RdoObrasTab>("obras");
  const [search, setSearch] = useState("");
  const [onlyPreferredInstance, setOnlyPreferredInstance] = useState(false);

  const [loading, setLoading] = useState(true);
  const [overviewRaw, setOverviewRaw] = useState<RdoErpOverview | null>(null);
  const [obras, setObras] = useState<RdoObraItem[]>([]);
  const [pessoas, setPessoas] = useState<RdoPessoaItem[]>([]);
  const [whatsappGrupos, setWhatsappGrupos] = useState<RdoWhatsappGrupoOption[]>([]);

  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Modal de vínculo de grupo WhatsApp (@g.us)
  const [linkModalOpen, setLinkModalOpen] = useState(false);
  const [selectedProfileId, setSelectedProfileId] = useState("");
  const [selectedObraId, setSelectedObraId] = useState("");
  const [selectedSecao, setSelectedSecao] = useState<"fusao" | "lancamento">("fusao");
  const [selectedGroupJid, setSelectedGroupJid] = useState("");
  const [submittingLink, setSubmittingLink] = useState(false);
  const [removingKey, setRemovingKey] = useState<string | null>(null);

  const satelliteUrl = getRdoSatelliteUrl();

  const loadData = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const [overviewRes, obrasRes, pessoasRes, gruposRes] = await Promise.allSettled([
        rdoObrasApi.getOverview(wsSlug),
        rdoObrasApi.listObras(wsSlug),
        rdoObrasApi.listPessoas(wsSlug),
        rdoObrasApi.listWhatsappGrupos(wsSlug),
      ]);

      const nextObras = obrasRes.status === "fulfilled" ? obrasRes.value : [];
      const nextPessoas = pessoasRes.status === "fulfilled" ? pessoasRes.value : [];
      const nextGrupos = gruposRes.status === "fulfilled" ? gruposRes.value : [];
      const nextOverview =
        overviewRes.status === "fulfilled" ? overviewRes.value : null;

      setObras(nextObras);
      setPessoas(nextPessoas);
      setWhatsappGrupos(nextGrupos);
      setOverviewRaw(nextOverview);

      const allFailed =
        overviewRes.status === "rejected" &&
        obrasRes.status === "rejected" &&
        pessoasRes.status === "rejected" &&
        gruposRes.status === "rejected";

      if (allFailed) {
        setErrorMsg(
          "Não foi possível carregar os dados de Obras & RDO neste workspace. Verifique se sua conta possui permissão de equipe interna RDO."
        );
      }
    } finally {
      setLoading(false);
    }
  }, [wsSlug]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const overview = useMemo(
    () => normalizeErpOverview(overviewRaw, obras, pessoas),
    [overviewRaw, obras, pessoas]
  );

  const flattenedLinks = useMemo<FlattenedGroupLink[]>(() => {
    const items: FlattenedGroupLink[] = [];
    for (const pessoa of pessoas) {
      for (const grupo of pessoa.grupos || []) {
        items.push({
          profileId: pessoa.id,
          prestadorNome: pessoa.nome_civil,
          prestadorApelido: pessoa.apelido_rdo,
          prestadorAtivo: pessoa.ativo,
          grupo,
        });
      }
    }
    return items.sort((a, b) => {
      const prefA = isPreferredInstance(a.grupo.instance_name) ? 0 : 1;
      const prefB = isPreferredInstance(b.grupo.instance_name) ? 0 : 1;
      if (prefA !== prefB) return prefA - prefB;
      return a.grupo.group_name.localeCompare(b.grupo.group_name, "pt-BR");
    });
  }, [pessoas]);

  const sortedWhatsappGrupos = useMemo(() => {
    return [...whatsappGrupos].sort((a, b) => {
      const prefA = isPreferredInstance(a.instance_name) ? 0 : 1;
      const prefB = isPreferredInstance(b.instance_name) ? 0 : 1;
      if (prefA !== prefB) return prefA - prefB;
      return a.group_name.localeCompare(b.group_name, "pt-BR");
    });
  }, [whatsappGrupos]);

  const preferredInstanceCount = useMemo(
    () => whatsappGrupos.filter((g) => isPreferredInstance(g.instance_name)).length,
    [whatsappGrupos]
  );

  const filteredObras = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return obras;
    return obras.filter((o) =>
      [o.nome, o.codigo_projeto || "", o.eps || "", o.codigo_deposito || "", o.ticket_padrao || ""]
        .join(" ")
        .toLowerCase()
        .includes(q)
    );
  }, [obras, search]);

  const filteredLinks = useMemo(() => {
    const q = search.trim().toLowerCase();
    return flattenedLinks.filter((item) => {
      if (onlyPreferredInstance && !isPreferredInstance(item.grupo.instance_name)) {
        return false;
      }
      if (!q) return true;
      return [
        item.prestadorNome,
        item.prestadorApelido || "",
        item.grupo.obra_nome,
        item.grupo.group_name,
        item.grupo.group_jid,
        item.grupo.instance_name || "",
        item.grupo.secao,
      ]
        .join(" ")
        .toLowerCase()
        .includes(q);
    });
  }, [flattenedLinks, onlyPreferredInstance, search]);

  const filteredPessoas = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return pessoas;
    return pessoas.filter((p) =>
      [
        p.nome_civil,
        p.apelido_rdo || "",
        p.email,
        p.login_alias || "",
        p.whatsapp || "",
        ...(p.obras || []).map((o) => o.obra_nome),
      ]
        .join(" ")
        .toLowerCase()
        .includes(q)
    );
  }, [pessoas, search]);

  const openLinkModal = (presetProfileId?: string) => {
    const defaultProfile =
      presetProfileId ||
      pessoas.find((p) => p.ativo)?.id ||
      pessoas[0]?.id ||
      "";
    const defaultObra =
      obras.find((o) => o.ativa)?.id || obras[0]?.id || "";
    const defaultGrupo =
      sortedWhatsappGrupos.find((g) => isPreferredInstance(g.instance_name))?.group_jid ||
      sortedWhatsappGrupos[0]?.group_jid ||
      "";

    setSelectedProfileId(defaultProfile);
    setSelectedObraId(defaultObra);
    setSelectedSecao("fusao");
    setSelectedGroupJid(defaultGrupo);
    setLinkModalOpen(true);
  };

  const handleLinkGrupo = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProfileId || !selectedObraId || !selectedGroupJid) return;

    const grupoOption = whatsappGrupos.find((g) => g.group_jid === selectedGroupJid);
    setSubmittingLink(true);
    setNotice(null);
    setErrorMsg(null);
    try {
      await rdoObrasApi.addPessoaGrupo(
        selectedProfileId,
        {
          obra_id: selectedObraId,
          secao: selectedSecao,
          group_jid: selectedGroupJid,
          group_name: grupoOption?.group_name || selectedGroupJid,
          instance_name: grupoOption?.instance_name || null,
          ativo: true,
        },
        wsSlug
      );
      setLinkModalOpen(false);
      setNotice(
        `Grupo "${grupoOption?.group_name || selectedGroupJid}" vinculado com sucesso.`
      );
      await loadData();
    } catch (err) {
      setErrorMsg(
        extractApiErrorMessage(err, "Não foi possível vincular o grupo WhatsApp ao prestador.")
      );
    } finally {
      setSubmittingLink(false);
    }
  };

  const handleRemoveGrupo = async (item: FlattenedGroupLink) => {
    const key = `${item.profileId}:${item.grupo.id}`;
    setRemovingKey(key);
    setNotice(null);
    setErrorMsg(null);
    try {
      await rdoObrasApi.removePessoaGrupo(item.profileId, item.grupo.id, wsSlug);
      setNotice(
        `Vínculo do grupo "${item.grupo.group_name}" removido de ${item.prestadorNome}.`
      );
      await loadData();
    } catch (err) {
      setErrorMsg(
        extractApiErrorMessage(err, "Não foi possível desvincular o grupo WhatsApp.")
      );
    } finally {
      setRemovingKey(null);
    }
  };

  const headerTitle = wsName ? `Obras & RDO — ${wsName}` : "Obras & RDO";
  const headerSubtitle =
    "Painel executivo multi-obra, governança de grupos WhatsApp (@g.us) e prestadores Zero-Member";

  return (
    <div className="space-y-4">
      <ListingHeader
        title={headerTitle}
        subtitle={headerSubtitle}
        sliceId="rdo_obras"
        hideSliceSettings={hideSliceSettings}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={loading}
              onClick={() => void loadData()}
              className="h-8 gap-1.5 text-xs"
            >
              <IconRefresh size={14} stroke={1.75} />
              <span>Atualizar</span>
            </Button>
            <a
              href={satelliteUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-xs font-medium text-primary-foreground shadow-2xs transition-colors hover:bg-primary/90"
            >
              <IconExternalLink size={14} stroke={1.75} />
              <span>Abrir Operação RDO</span>
            </a>
          </div>
        }
      />

      {notice && (
        <div
          role="status"
          className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs font-medium text-emerald-700 dark:text-emerald-300"
        >
          {notice}
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive"
        >
          {errorMsg}
        </div>
      )}

      <KpiGrid cols={3}>
        <KpiCard
          label="Obras Ativas"
          value={loading ? "—" : formatNumberPt(overview.obras_ativas)}
          subtitle={`${formatNumberPt(overview.total_obras)} obras no workspace`}
          variant="info"
          icon={<IconBuildingFactory2 size={18} stroke={1.75} />}
        />
        <KpiCard
          label="Dias RDO Lançados"
          value={loading ? "—" : formatNumberPt(overview.total_dias_rdo)}
          subtitle={`${formatNumberPt(overview.total_evidencias)} evidências fotográficas`}
          variant="default"
          icon={<IconCalendarEvent size={18} stroke={1.75} />}
        />
        <KpiCard
          label="Elementos MESA"
          value={
            loading ? "—" : `${formatNumberPt(overview.elementos_conciliados)} conciliados`
          }
          subtitle={`${formatNumberPt(overview.elementos_pendentes)} pendentes • ${formatNumberPt(overview.elementos_reprovados)} reprovados`}
          variant={overview.elementos_reprovados > 0 ? "warning" : "success"}
          icon={<IconChecklist size={18} stroke={1.75} />}
        />
        <KpiCard
          label="Total de Fusões"
          value={loading ? "—" : formatNumberPt(overview.total_fusoes)}
          subtitle={
            overview.total_metros_lancamento > 0
              ? `${formatNumberPt(overview.total_metros_lancamento)} m lançados`
              : "Produção consolidada multi-obra"
          }
          variant="info"
          icon={<IconBolt size={18} stroke={1.75} />}
        />
        <KpiCard
          label="Pendências Abertas"
          value={loading ? "—" : formatNumberPt(overview.pendencias_abertas)}
          subtitle={`${formatNumberPt(overview.elementos_reprovados)} reprovados em auditoria`}
          variant={overview.pendencias_abertas > 0 ? "warning" : "success"}
          icon={<IconAlertTriangle size={18} stroke={1.75} />}
        />
        <KpiCard
          label="Prestadores Ativos"
          value={loading ? "—" : formatNumberPt(overview.prestadores_ativos)}
          subtitle={`${formatNumberPt(overview.total_prestadores)} Zero-Member • ${formatNumberPt(overview.grupos_whatsapp_vinculados)} grupos @g.us`}
          variant="default"
          icon={<IconUsersGroup size={18} stroke={1.75} />}
        />
      </KpiGrid>

      <ListingFilters
        tabs={[
          { id: "obras", label: "Visão Geral de Obras", count: obras.length },
          {
            id: "grupos",
            label: "Governança de Grupos WhatsApp",
            count: flattenedLinks.length,
          },
          { id: "equipe", label: "Equipe & Prestadores", count: pessoas.length },
        ]}
        activeTab={activeTab}
        onTabChange={(id) => {
          setActiveTab(id as RdoObrasTab);
          setSearch("");
        }}
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder={
          activeTab === "obras"
            ? "Filtrar por obra, projeto, EPS ou depósito..."
            : activeTab === "grupos"
              ? "Filtrar por grupo @g.us, instância, prestador ou obra..."
              : "Filtrar por prestador, login Zero-Member, WhatsApp ou obra..."
        }
        tableKey={
          activeTab === "obras"
            ? "rdo-erp-obras"
            : activeTab === "grupos"
              ? "rdo-erp-grupos-whatsapp"
              : "rdo-erp-prestadores"
        }
        rightSlot={
          activeTab === "grupos" ? (
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                size="sm"
                variant={onlyPreferredInstance ? "default" : "outline"}
                onClick={() => setOnlyPreferredInstance((prev) => !prev)}
                className="h-8 gap-1.5 text-xs"
              >
                <IconBrandWhatsapp size={14} stroke={1.75} />
                <span>
                  {PREFERRED_WHATSAPP_INSTANCE} ({preferredInstanceCount})
                </span>
              </Button>
              <Button
                type="button"
                size="sm"
                onClick={() => openLinkModal()}
                disabled={pessoas.length === 0 || obras.length === 0 || whatsappGrupos.length === 0}
                className="h-8 gap-1.5 text-xs"
              >
                <IconPlus size={14} stroke={1.75} />
                <span>Vincular Grupo</span>
              </Button>
            </div>
          ) : undefined
        }
      />

      {activeTab === "obras" ? (
        <DataTableCard tableKey="rdo-erp-obras">
          {filteredObras.length === 0 ? (
            <EmptyState
              icon={<IconBuildingFactory2 size={22} stroke={1.5} />}
              title={loading ? "Carregando obras..." : "Nenhuma obra encontrada"}
              description="Cadastre e gerencie obras operacionais diretamente no satélite RDO ou ajuste o filtro de busca."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-border text-left text-muted-foreground">
                    <th className="py-2.5 px-3 font-medium">Obra / Projeto</th>
                    <th className="py-2.5 px-3 font-medium">EPS / Depósito</th>
                    <th className="py-2.5 px-3 font-medium">Período</th>
                    <th className="py-2.5 px-3 font-medium text-right">Dias RDO</th>
                    <th className="py-2.5 px-3 font-medium">MESA (Conc. / Pend. / Repr.)</th>
                    <th className="py-2.5 px-3 font-medium text-right">Evidências</th>
                    <th className="py-2.5 px-3 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredObras.map((obra) => {
                    const pendentes = Math.max(
                      0,
                      (obra.total_elementos || 0) -
                        (obra.total_elementos_conciliados || 0) -
                        (obra.total_elementos_reprovados || 0)
                    );
                    return (
                      <tr
                        key={obra.id}
                        className="border-b border-border/60 last:border-0 hover:bg-muted/30"
                      >
                        <td className="py-2.5 px-3">
                          <div className="font-semibold text-foreground">{obra.nome}</div>
                          <div className="text-[11px] text-muted-foreground">
                            {[obra.codigo_projeto, obra.ticket_padrao]
                              .filter(Boolean)
                              .join(" • ") || "Sem código de projeto"}
                          </div>
                        </td>
                        <td className="py-2.5 px-3 text-muted-foreground">
                          <div>{obra.eps || "—"}</div>
                          {obra.codigo_deposito && (
                            <div className="font-mono text-[11px]">
                              Dep. {obra.codigo_deposito}
                            </div>
                          )}
                        </td>
                        <td className="py-2.5 px-3 text-muted-foreground whitespace-nowrap">
                          {formatDatePt(obra.data_inicio)} —{" "}
                          {obra.data_termino ? formatDatePt(obra.data_termino) : "Em andamento"}
                        </td>
                        <td className="py-2.5 px-3 text-right font-mono font-semibold text-foreground">
                          {formatNumberPt(obra.total_dias_rdo)}
                        </td>
                        <td className="py-2.5 px-3">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <StatusBadge variant="success">
                              {formatNumberPt(obra.total_elementos_conciliados)} conc.
                            </StatusBadge>
                            <StatusBadge variant={pendentes > 0 ? "warning" : "neutral"}>
                              {formatNumberPt(pendentes)} pend.
                            </StatusBadge>
                            {obra.total_elementos_reprovados > 0 && (
                              <StatusBadge variant="danger">
                                {formatNumberPt(obra.total_elementos_reprovados)} repr.
                              </StatusBadge>
                            )}
                          </div>
                        </td>
                        <td className="py-2.5 px-3 text-right font-mono text-muted-foreground">
                          {formatNumberPt(obra.total_evidencias)}
                        </td>
                        <td className="py-2.5 px-3">
                          <StatusBadge variant={obra.ativa ? "success" : "neutral"} dot>
                            {obra.ativa ? "Ativa" : "Inativa"}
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
      ) : activeTab === "grupos" ? (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/20 px-3.5 py-2.5 text-xs">
            <div className="flex items-center gap-2 text-foreground">
              <IconBrandWhatsapp size={16} stroke={1.75} className="text-emerald-600" />
              <span>
                <strong>{whatsappGrupos.length}</strong> grupos <code className="font-mono">@g.us</code>{" "}
                descobertos no workspace ({preferredInstanceCount} na instância{" "}
                <strong>{PREFERRED_WHATSAPP_INSTANCE}</strong>) •{" "}
                <strong>{flattenedLinks.length}</strong> vínculos ativos em prestadores/obras.
              </span>
            </div>
          </div>

          <DataTableCard tableKey="rdo-erp-grupos-whatsapp">
            {filteredLinks.length === 0 ? (
              <EmptyState
                icon={<IconBrandWhatsapp size={22} stroke={1.5} />}
                title="Nenhum vínculo de grupo WhatsApp (@g.us)"
                description={`Vincule grupos da instância ${PREFERRED_WHATSAPP_INSTANCE} aos prestadores e obras para ingestão automática de evidências fotográficas.`}
                action={
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => openLinkModal()}
                    disabled={
                      pessoas.length === 0 || obras.length === 0 || whatsappGrupos.length === 0
                    }
                    className="h-8 gap-1.5 text-xs"
                  >
                    <IconPlus size={14} stroke={1.75} />
                    <span>Vincular Grupo</span>
                  </Button>
                }
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-border text-left text-muted-foreground">
                      <th className="py-2.5 px-3 font-medium">Grupo WhatsApp (@g.us)</th>
                      <th className="py-2.5 px-3 font-medium">Instância</th>
                      <th className="py-2.5 px-3 font-medium">Prestador</th>
                      <th className="py-2.5 px-3 font-medium">Obra</th>
                      <th className="py-2.5 px-3 font-medium">Seção</th>
                      <th className="py-2.5 px-3 font-medium text-right">Ações</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredLinks.map((item) => {
                      const key = `${item.profileId}:${item.grupo.id}`;
                      const isPreferred = isPreferredInstance(item.grupo.instance_name);
                      return (
                        <tr
                          key={key}
                          className="border-b border-border/60 last:border-0 hover:bg-muted/30"
                        >
                          <td className="py-2.5 px-3">
                            <div className="font-semibold text-foreground">
                              {item.grupo.group_name}
                            </div>
                            <div className="font-mono text-[11px] text-muted-foreground">
                              {item.grupo.group_jid}
                            </div>
                          </td>
                          <td className="py-2.5 px-3">
                            <StatusBadge
                              variant={isPreferred ? "success" : "neutral"}
                              dot={isPreferred}
                            >
                              {item.grupo.instance_name || "Sem instância"}
                            </StatusBadge>
                          </td>
                          <td className="py-2.5 px-3">
                            <div className="font-medium text-foreground">
                              {item.prestadorNome}
                            </div>
                            {item.prestadorApelido && (
                              <div className="text-[11px] text-muted-foreground">
                                RDO: {item.prestadorApelido}
                              </div>
                            )}
                          </td>
                          <td className="py-2.5 px-3 text-foreground">
                            {item.grupo.obra_nome}
                          </td>
                          <td className="py-2.5 px-3">
                            <StatusBadge
                              variant={item.grupo.secao === "fusao" ? "info" : "purple"}
                            >
                              {item.grupo.secao === "fusao" ? "Fusão" : "Lançamento"}
                            </StatusBadge>
                          </td>
                          <td className="py-2.5 px-3 text-right">
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              disabled={removingKey === key}
                              onClick={() => void handleRemoveGrupo(item)}
                              className="h-7 gap-1 text-xs text-destructive hover:text-destructive"
                            >
                              <IconTrash size={13} stroke={1.75} />
                              <span>
                                {removingKey === key ? "Removendo..." : "Desvincular"}
                              </span>
                            </Button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </DataTableCard>
        </div>
      ) : (
        <DataTableCard tableKey="rdo-erp-prestadores">
          {filteredPessoas.length === 0 ? (
            <EmptyState
              icon={<IconUsersGroup size={22} stroke={1.5} />}
              title={loading ? "Carregando prestadores..." : "Nenhum prestador encontrado"}
              description="Prestadores RDO operam com contas isoladas Zero-Member sem acesso ao painel interno do SoftForge."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-border text-left text-muted-foreground">
                    <th className="py-2.5 px-3 font-medium">Prestador</th>
                    <th className="py-2.5 px-3 font-medium">Conta Zero-Member</th>
                    <th className="py-2.5 px-3 font-medium">WhatsApp</th>
                    <th className="py-2.5 px-3 font-medium">Obras Vinculadas</th>
                    <th className="py-2.5 px-3 font-medium">Grupos @g.us</th>
                    <th className="py-2.5 px-3 font-medium text-right">Ações</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredPessoas.map((pessoa) => (
                    <tr
                      key={pessoa.id}
                      className="border-b border-border/60 last:border-0 hover:bg-muted/30"
                    >
                      <td className="py-2.5 px-3">
                        <div className="font-semibold text-foreground">{pessoa.nome_civil}</div>
                        <div className="text-[11px] text-muted-foreground">
                          {pessoa.apelido_rdo ? `Apelido RDO: ${pessoa.apelido_rdo}` : pessoa.email}
                        </div>
                      </td>
                      <td className="py-2.5 px-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <StatusBadge
                            variant="info"
                            icon={<IconShieldCheck size={12} stroke={1.75} />}
                          >
                            Zero-Member
                          </StatusBadge>
                          <StatusBadge variant={pessoa.ativo ? "success" : "neutral"} dot>
                            {pessoa.ativo ? "Ativo" : "Inativo"}
                          </StatusBadge>
                        </div>
                        <div className="mt-0.5 font-mono text-[11px] text-muted-foreground">
                          {pessoa.login_alias || pessoa.email}
                        </div>
                      </td>
                      <td className="py-2.5 px-3 font-mono text-muted-foreground">
                        {pessoa.whatsapp || "—"}
                      </td>
                      <td className="py-2.5 px-3">
                        {pessoa.obras && pessoa.obras.length > 0 ? (
                          <div className="flex flex-wrap gap-1">
                            {pessoa.obras.map((obra) => (
                              <StatusBadge key={obra.obra_id} variant="neutral">
                                {obra.obra_nome}
                              </StatusBadge>
                            ))}
                          </div>
                        ) : (
                          <span className="text-muted-foreground">Sem obra vinculada</span>
                        )}
                      </td>
                      <td className="py-2.5 px-3">
                        <span className="font-mono font-semibold text-foreground">
                          {pessoa.grupos?.length || 0}
                        </span>{" "}
                        <span className="text-muted-foreground">
                          {pessoa.grupos?.length === 1 ? "grupo" : "grupos"}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-right">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={obras.length === 0 || whatsappGrupos.length === 0}
                          onClick={() => openLinkModal(pessoa.id)}
                          className="h-7 gap-1 text-xs"
                        >
                          <IconPlus size={13} stroke={1.75} />
                          <span>Vincular Grupo</span>
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </DataTableCard>
      )}

      <Modal
        open={linkModalOpen}
        onClose={() => setLinkModalOpen(false)}
        title="Vincular Grupo WhatsApp (@g.us)"
        subtitle={`Associe um grupo da instância ${PREFERRED_WHATSAPP_INSTANCE} a um prestador e obra RDO`}
        icon={<IconBrandWhatsapp size={18} stroke={1.75} />}
        size="md"
        footer={
          <div className="flex items-center justify-end gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => setLinkModalOpen(false)}
              disabled={submittingLink}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="rdo-link-whatsapp-form"
              size="sm"
              disabled={
                submittingLink || !selectedProfileId || !selectedObraId || !selectedGroupJid
              }
            >
              {submittingLink ? "Vinculando..." : "Confirmar Vínculo"}
            </Button>
          </div>
        }
      >
        <form id="rdo-link-whatsapp-form" onSubmit={handleLinkGrupo} className="space-y-3.5">
          <div className="space-y-1">
            <label
              htmlFor="rdo-link-prestador"
              className="block text-xs font-medium text-foreground"
            >
              Prestador RDO
            </label>
            <select
              id="rdo-link-prestador"
              aria-label="Prestador RDO"
              value={selectedProfileId}
              onChange={(e) => setSelectedProfileId(e.target.value)}
              className="h-9 w-full rounded-md border border-border bg-card px-2.5 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
              required
            >
              {pessoas.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.nome_civil}
                  {p.apelido_rdo ? ` (${p.apelido_rdo})` : ""}
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label
                htmlFor="rdo-link-obra"
                className="block text-xs font-medium text-foreground"
              >
                Obra
              </label>
              <select
                id="rdo-link-obra"
                aria-label="Obra"
                value={selectedObraId}
                onChange={(e) => setSelectedObraId(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-card px-2.5 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
                required
              >
                {obras.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.nome}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1">
              <label
                htmlFor="rdo-link-secao"
                className="block text-xs font-medium text-foreground"
              >
                Seção RDO
              </label>
              <select
                id="rdo-link-secao"
                aria-label="Seção RDO"
                value={selectedSecao}
                onChange={(e) =>
                  setSelectedSecao(e.target.value as "fusao" | "lancamento")
                }
                className="h-9 w-full rounded-md border border-border bg-card px-2.5 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
                required
              >
                <option value="fusao">Fusão</option>
                <option value="lancamento">Lançamento</option>
              </select>
            </div>
          </div>

          <div className="space-y-1">
            <label
              htmlFor="rdo-link-grupo"
              className="block text-xs font-medium text-foreground"
            >
              Grupo WhatsApp (@g.us)
            </label>
            <select
              id="rdo-link-grupo"
              aria-label="Grupo WhatsApp"
              value={selectedGroupJid}
              onChange={(e) => setSelectedGroupJid(e.target.value)}
              className="h-9 w-full rounded-md border border-border bg-card px-2.5 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
              required
            >
              {sortedWhatsappGrupos.map((g) => (
                <option key={g.group_jid} value={g.group_jid}>
                  {g.group_name}
                  {g.instance_name ? ` — ${g.instance_name}` : ""} ({g.group_jid})
                </option>
              ))}
            </select>
          </div>
        </form>
      </Modal>
    </div>
  );
};
