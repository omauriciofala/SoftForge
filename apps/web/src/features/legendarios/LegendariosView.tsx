import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconAward,
  IconCalendarEvent,
  IconCheck,
  IconExternalLink,
  IconMountain,
  IconSearch,
  IconShieldCheck,
  IconUsers,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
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
  const [loading, setLoading] = useState(true);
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

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      await legendariosApi.getDashboard();
      const [repRes, patchRes] = await Promise.allSettled([
        legendariosApi.getReportsSummary(),
        legendariosApi.getPatchesPayload(),
      ]);
      if (repRes.status === "fulfilled") {
        setReports(repRes.value);
      }
      if (patchRes.status === "fulfilled") {
        setPendentes(patchRes.value.gerenciamento?.pendentesValidacao || []);
      }
    } catch {
      setErrorMsg(
        "Não foi possível carregar o resumo da base Vale das Mesas neste workspace."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSummary();
  }, [loadSummary]);

  const runSearch = async (query: string) => {
    const clean = query.trim();
    if (clean.length < 2) {
      setSearchResults([]);
      return;
    }
    setSearching(true);
    try {
      const res = await legendariosApi.searchLegendarios(clean);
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
      const res = await legendariosApi.validatePatch(item.tipo, item.target_id);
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
        title="Legendários — Vale das Mesas"
        subtitle="Workspace integrado da Plataforma Bora Legendário"
        sliceId="legendarios"
        hideSliceSettings={hideSliceSettings}
        actions={
          <a
            href={portalUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-xs font-medium text-primary-foreground transition-colors hover:bg-primary/90"
          >
            <IconExternalLink size={14} stroke={1.75} />
            <span>Abrir Bora Legendário</span>
          </a>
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
              description="Pesquise membros da base valedasmesas pelo nome, número de legendário, igreja ou cidade."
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
    </div>
  );
};
