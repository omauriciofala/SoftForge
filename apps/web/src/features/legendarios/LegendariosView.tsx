import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconAward,
  IconCalendarEvent,
  IconCheck,
  IconExternalLink,
  IconMountain,
  IconSearch,
  IconShieldCheck,
  IconSwitchHorizontal,
  IconUsers,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  getLegendariosPortalUrl,
  legendariosApi,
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
  const [activeTab, setActiveTab] = useState("consulta");
  const [search, setSearch] = useState("");
  const [searchResults, setSearchResults] = useState<LegendarioSearchResult[]>([]);
  const [searching, setSearching] = useState(false);
  const [validatingId, setValidatingId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const portalUrl = getLegendariosPortalUrl();
  const wsId = activeWorkspace?.id || "";
  const wsSlug = activeWorkspace?.slug || "";
  const wsName = activeWorkspace?.name || "";
  const isOwner = activeWorkspace?.role === "owner";
  const isValeDasMesas = wsSlug === "valedasmesas";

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
      await legendariosApi.getDashboard(wsSlug);
      const [repRes, patchRes] = await Promise.allSettled([
        legendariosApi.getReportsSummary(wsSlug),
        legendariosApi.getPatchesPayload(wsSlug),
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
    } catch {
      setSliceEnabled(true);
      setErrorMsg(
        `Não foi possível carregar o resumo da base ${wsName || "selecionada"} neste workspace.`
      );
    } finally {
      setLoading(false);
    }
  }, [wsId, wsSlug, wsName]);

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
      const res = await legendariosApi.searchLegendarios(clean, wsSlug);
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
      const res = await legendariosApi.validatePatch(item.tipo, item.target_id, wsSlug);
      setPendentes(res.gerenciamento?.pendentesValidacao || []);
      setNotice(res.message || "Patch validado com sucesso.");
    } catch {
      setErrorMsg("Falha ao validar patch pendente.");
    } finally {
      setValidatingId(null);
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

  const headerTitle = activeWorkspace
    ? `Legendários — ${activeWorkspace.name}`
    : "Legendários";
  const headerSubtitle = isValeDasMesas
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
          sliceEnabled !== false && isValeDasMesas ? (
            <a
              href={portalUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-xs font-medium text-primary-foreground transition-colors hover:bg-primary/90"
            >
              <IconExternalLink size={14} stroke={1.75} />
              <span>Abrir Bora Legendário</span>
            </a>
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
            ]}
            activeTab={activeTab}
            onTabChange={setActiveTab}
            searchValue={search}
            onSearchChange={setSearch}
            searchPlaceholder="Nome, Nº de Legendário ou cidade..."
            tableKey={
              activeTab === "consulta"
                ? "legendarios-busca"
                : "legendarios-patches-pendentes"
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
              ) : undefined
            }
          />

          {activeTab === "consulta" ? (
            <DataTableCard tableKey="legendarios-busca">
              {searchResults.length === 0 ? (
                <EmptyState
                  icon={<IconMountain size={22} stroke={1.5} />}
                  title="Digite ao menos 2 caracteres e clique em Buscar"
                  description={`Pesquise membros da base ${wsName || "ativa"} pelo nome, número de legendário, igreja ou cidade.`}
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
          ) : (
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
          )}
        </>
      )}
    </div>
  );
};
