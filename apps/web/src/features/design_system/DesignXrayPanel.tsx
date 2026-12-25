import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconCode,
  IconExternalLink,
  IconRefresh,
  IconScan,
  IconWand,
} from "@tabler/icons-react";
import registryData from "@/components/ui/registry.json";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard } from "@/components/ui/data-table-card";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { StatusBadge } from "@/components/ui/status-badge";

interface XrayComponentStat {
  name: string;
  file: string;
  category: string;
  version: string;
  sha256: string;
  enforced: boolean;
  canonicalCount: number;
  legacyCount: number;
  directCount: number;
  complexCount: number;
  adoptionRate: number;
}

interface XrayLegacyItem {
  id: string;
  file: string;
  line: number;
  column: number;
  loc: string;
  tag: "button" | "input" | "select" | "table";
  suggestedComponent: string;
  classification: "direto" | "complexo";
  reason: string;
  snippet: string;
}

interface XrayViolationItem {
  id: string;
  rule: string;
  severity: string;
  file: string;
  line: number;
  loc: string;
  text: string;
  message: string;
}

interface XrayReport {
  ok: boolean;
  scannedFiles: number;
  summary: {
    canonicalCount: number;
    legacyCount: number;
    directLegacyCount: number;
    complexLegacyCount: number;
    violationCount: number;
    adoptionRate: number;
  };
  components: XrayComponentStat[];
  legacyItems: XrayLegacyItem[];
  violations: XrayViolationItem[];
}

function buildFallbackReport(): XrayReport {
  const comps = (registryData.components || []).map((c) => ({
    name: c.name,
    file: c.file,
    category: c.category,
    version: c.version,
    sha256: c.sha256,
    enforced: Boolean(c.enforced),
    canonicalCount: 0,
    legacyCount: 0,
    directCount: 0,
    complexCount: 0,
    adoptionRate: 100,
  }));
  return {
    ok: true,
    scannedFiles: 0,
    summary: {
      canonicalCount: 0,
      legacyCount: 0,
      directLegacyCount: 0,
      complexLegacyCount: 0,
      violationCount: 0,
      adoptionRate: 100,
    },
    components: comps,
    legacyItems: [],
    violations: [],
  };
}

export const DesignXrayPanel: React.FC = () => {
  const { navigate } = useRouter();
  const [report, setReport] = useState<XrayReport>(() => buildFallbackReport());
  const [loading, setLoading] = useState(false);
  const [offlineNote, setOfflineNote] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"adocao" | "legado" | "desvios">("adocao");

  const [tagFilter, setTagFilter] = useState("all");
  const [classFilter, setClassFilter] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedLocs, setSelectedLocs] = useState<Set<string>>(() => new Set());
  const [diffPreview, setDiffPreview] = useState<string | null>(null);
  const [applyingSwap, setApplyingSwap] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "success" | "error"; text: string } | null>(
    null
  );

  const loadXray = useCallback(async () => {
    setLoading(true);
    setOfflineNote(null);
    try {
      const res = await AXIOS_INSTANCE.get<XrayReport>("/api/v1/design-mode/xray");
      setReport(res.data);
      setSelectedLocs(new Set());
    } catch {
      setOfflineNote(
        "Scanner AST ao vivo disponível apenas no ambiente dev com ponte ativa."
      );
      setReport(buildFallbackReport());
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadXray();
  }, [loadXray]);

  const filteredLegacy = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return report.legacyItems.filter((item) => {
      if (tagFilter !== "all" && item.tag !== tagFilter) return false;
      if (classFilter !== "all" && item.classification !== classFilter) return false;
      if (q) {
        return (
          item.file.toLowerCase().includes(q) ||
          item.suggestedComponent.toLowerCase().includes(q) ||
          item.snippet.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [report.legacyItems, tagFilter, classFilter, searchQuery]);

  const filteredViolations = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return report.violations;
    return report.violations.filter(
      (v) =>
        v.file.toLowerCase().includes(q) ||
        v.message.toLowerCase().includes(q) ||
        v.text.toLowerCase().includes(q)
    );
  }, [report.violations, searchQuery]);

  const toggleSelect = (loc: string) => {
    setSelectedLocs((prev) => {
      const next = new Set(prev);
      if (next.has(loc)) next.delete(loc);
      else next.add(loc);
      return next;
    });
  };

  const selectedSwapPayload = useMemo(() => {
    const byLoc = new Map(report.legacyItems.map((item) => [item.loc, item]));
    const items: Array<{ loc: string; targetComponent: string }> = [];
    for (const loc of selectedLocs) {
      const found = byLoc.get(loc);
      if (
        found &&
        found.classification === "direto" &&
        ["Button", "Input", "ClearableInput", "SearchableSelect"].includes(
          found.suggestedComponent
        )
      ) {
        items.push({ loc: found.loc, targetComponent: found.suggestedComponent });
      }
    }
    return items;
  }, [selectedLocs, report.legacyItems]);

  const handleRunCodemod = async (dryRun: boolean) => {
    if (selectedSwapPayload.length === 0) return;
    setApplyingSwap(true);
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.post<{
        ok: boolean;
        diff: string;
        swapped_count: number;
        commit_sha?: string;
      }>("/api/v1/design-mode/codemod-swap", {
        items: selectedSwapPayload,
        dry_run: dryRun,
        summary: `padronizar ${selectedSwapPayload.length} elemento(s) via Raio-X`,
      });
      if (dryRun) {
        setDiffPreview(res.data.diff || "(nenhuma alteração gerada)");
      } else {
        setDiffPreview(null);
        setFeedback({
          kind: "success",
          text: `${res.data.swapped_count} elemento(s) padronizado(s)${res.data.commit_sha ? ` (${res.data.commit_sha})` : ""}.`,
        });
        await loadXray();
      }
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Falha ao executar substituição AST.";
      setFeedback({ kind: "error", text: detail });
    } finally {
      setApplyingSwap(false);
    }
  };

  const handleOpenDevTask = (item: XrayLegacyItem) => {
    const brief = `Padronizar <${item.tag}> para <${item.suggestedComponent} /> em apps/web/${item.file}:${item.line} (${item.reason})`;
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      navigator.clipboard.writeText(brief).catch(() => {});
    }
    setFeedback({
      kind: "success",
      text: "Contexto da tarefa copiado. Abrindo módulo de Tarefas...",
    });
    navigate("/ia/tarefas");
  };

  return (
    <div className="space-y-4" data-testid="design-xray-panel">
      {offlineNote && (
        <div className="rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">
          {offlineNote}
        </div>
      )}

      {feedback && (
        <div
          className={`rounded-md border px-3 py-2 text-xs font-medium ${
            feedback.kind === "success"
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
              : "border-destructive/30 bg-destructive/10 text-destructive"
          }`}
        >
          {feedback.text}
        </div>
      )}

      <KpiGrid cols={4}>
        <KpiCard
          label="Arquivos"
          value={report.scannedFiles}
          subtitle="Módulos TSX varridos"
          icon={<IconScan size={18} />}
        />
        <KpiCard
          label="Adoção"
          value={`${report.summary.adoptionRate}%`}
          subtitle={`${report.summary.canonicalCount} usos canônicos`}
          variant="success"
          icon={<IconCheck size={18} />}
        />
        <KpiCard
          label="Legado"
          value={report.summary.legacyCount}
          subtitle={`${report.summary.directLegacyCount} diretos · ${report.summary.complexLegacyCount} complexos`}
          variant={report.summary.legacyCount > 0 ? "warning" : "success"}
          icon={<IconWand size={18} />}
        />
        <KpiCard
          label="Desvios"
          value={report.summary.violationCount}
          subtitle="Regras DESIGN.md"
          variant={report.summary.violationCount > 0 ? "danger" : "success"}
          icon={<IconAlertTriangle size={18} />}
        />
      </KpiGrid>

      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 p-0.5">
          <Button
            type="button"
            size="sm"
            variant={activeTab === "adocao" ? "default" : "ghost"}
            className="h-7 px-3 text-xs"
            onClick={() => setActiveTab("adocao")}
          >
            Adoção
          </Button>
          <Button
            type="button"
            size="sm"
            variant={activeTab === "legado" ? "default" : "ghost"}
            className="h-7 px-3 text-xs"
            onClick={() => setActiveTab("legado")}
          >
            Legado
          </Button>
          <Button
            type="button"
            size="sm"
            variant={activeTab === "desvios" ? "default" : "ghost"}
            className="h-7 px-3 text-xs"
            onClick={() => setActiveTab("desvios")}
          >
            Desvios
          </Button>
        </div>

        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={loading}
          onClick={loadXray}
          className="h-8 text-xs gap-1.5"
        >
          <IconRefresh size={14} className={loading ? "animate-spin" : ""} />
          <span>Atualizar</span>
        </Button>
      </div>

      {activeTab === "adocao" && (
        <DataTableCard
          pagination={{
            page: 1,
            pageSize: 25,
            totalItems: report.components.length,
          }}
        >
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                <th className="px-3 py-2.5">Componente</th>
                <th className="px-3 py-2.5">Versão</th>
                <th className="px-3 py-2.5">SHA-256</th>
                <th className="px-3 py-2.5 text-right">Canônicos</th>
                <th className="px-3 py-2.5 text-right">Legados</th>
                <th className="px-3 py-2.5 text-right">Adoção</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {report.components.map((comp, idx) => (
                <tr
                  key={comp.name}
                  className={idx % 2 === 1 ? "bg-muted/20" : "bg-card"}
                >
                  <td className="px-3 py-2 font-semibold text-foreground">{comp.name}</td>
                  <td className="px-3 py-2 font-mono text-muted-foreground">
                    v{comp.version}
                  </td>
                  <td className="px-3 py-2 font-mono text-[11px] text-muted-foreground">
                    {comp.sha256.slice(0, 12)}
                  </td>
                  <td className="px-3 py-2 text-right font-mono">{comp.canonicalCount}</td>
                  <td className="px-3 py-2 text-right font-mono">{comp.legacyCount}</td>
                  <td className="px-3 py-2 text-right">
                    <StatusBadge
                      variant={
                        comp.adoptionRate >= 90
                          ? "success"
                          : comp.adoptionRate >= 60
                            ? "warning"
                            : "danger"
                      }
                    >
                      {comp.adoptionRate}%
                    </StatusBadge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </DataTableCard>
      )}

      {activeTab === "legado" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-64">
              <ClearableInput
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                onClear={() => setSearchQuery("")}
                placeholder="Filtrar arquivo ou tag..."
              />
            </div>
            <div className="w-40">
              <SearchableSelect
                options={[
                  { value: "all", label: "Todas tags" },
                  { value: "button", label: "button" },
                  { value: "input", label: "input" },
                  { value: "select", label: "select" },
                  { value: "table", label: "table" },
                ]}
                value={tagFilter}
                onChange={setTagFilter}
                clearable={false}
              />
            </div>
            <div className="w-44">
              <SearchableSelect
                options={[
                  { value: "all", label: "Todas classes" },
                  { value: "direto", label: "Direto (AST)" },
                  { value: "complexo", label: "Complexo (Tarefa)" },
                ]}
                value={classFilter}
                onChange={setClassFilter}
                clearable={false}
              />
            </div>

            <div className="ml-auto flex items-center gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={applyingSwap || selectedSwapPayload.length === 0}
                onClick={() => handleRunCodemod(true)}
                className="h-8 text-xs gap-1"
                data-testid="xray-diff-btn"
              >
                <IconCode size={14} />
                <span>Diff</span>
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={applyingSwap || selectedSwapPayload.length === 0}
                onClick={() => handleRunCodemod(false)}
                className="h-8 text-xs gap-1"
                data-testid="xray-apply-swap-btn"
              >
                <IconWand size={14} />
                <span>Padronizar</span>
              </Button>
            </div>
          </div>

          {diffPreview && (
            <Card className="border-border">
              <CardHeader className="py-2 px-3 border-b border-border flex flex-row items-center justify-between">
                <CardTitle className="text-xs font-mono">Preview Diff AST</CardTitle>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  className="h-6 text-xs"
                  onClick={() => setDiffPreview(null)}
                >
                  Fechar
                </Button>
              </CardHeader>
              <CardContent className="p-3 bg-zinc-950 text-zinc-100 rounded-b-lg">
                <pre className="whitespace-pre-wrap break-words font-mono text-[11px]">
                  {diffPreview}
                </pre>
              </CardContent>
            </Card>
          )}

          <DataTableCard
            pagination={{
              page: 1,
              pageSize: 50,
              totalItems: filteredLegacy.length,
            }}
          >
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <th className="px-3 py-2.5 w-8">Sel</th>
                  <th className="px-3 py-2.5">Arquivo e Linha</th>
                  <th className="px-3 py-2.5">Tag</th>
                  <th className="px-3 py-2.5">Alvo Oficial</th>
                  <th className="px-3 py-2.5">Tipo</th>
                  <th className="px-3 py-2.5 text-right">Ação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredLegacy.slice(0, 50).map((item, idx) => (
                  <tr
                    key={item.id}
                    className={idx % 2 === 1 ? "bg-muted/20" : "bg-card"}
                  >
                    <td className="px-3 py-2">
                      {item.classification === "direto" ? (
                        <input
                          type="checkbox"
                          checked={selectedLocs.has(item.loc)}
                          onChange={() => toggleSelect(item.loc)}
                          aria-label={`Selecionar ${item.loc}`}
                          className="h-3.5 w-3.5 accent-primary"
                        />
                      ) : (
                        <span className="text-muted-foreground">—</span>
                      )}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      <div>
                        {item.file}:{item.line}
                      </div>
                      <div className="text-muted-foreground truncate max-w-md">
                        {item.snippet}
                      </div>
                    </td>
                    <td className="px-3 py-2 font-mono">&lt;{item.tag}&gt;</td>
                    <td className="px-3 py-2 font-semibold text-primary">
                      {item.suggestedComponent}
                    </td>
                    <td className="px-3 py-2">
                      <StatusBadge
                        variant={item.classification === "direto" ? "success" : "warning"}
                      >
                        {item.classification === "direto" ? "Direto" : "Complexo"}
                      </StatusBadge>
                    </td>
                    <td className="px-3 py-2 text-right">
                      {item.classification === "complexo" ? (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          className="h-7 px-2 text-[11px] gap-1"
                          onClick={() => handleOpenDevTask(item)}
                        >
                          <span>Tarefa</span>
                          <IconExternalLink size={12} />
                        </Button>
                      ) : (
                        <span className="text-[11px] text-muted-foreground">Pronto AST</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </DataTableCard>
        </div>
      )}

      {activeTab === "desvios" && (
        <div className="space-y-3">
          <div className="w-72">
            <ClearableInput
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onClear={() => setSearchQuery("")}
              placeholder="Filtrar desvio ou arquivo..."
            />
          </div>

          <DataTableCard
            pagination={{
              page: 1,
              pageSize: 50,
              totalItems: filteredViolations.length,
            }}
          >
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <th className="px-3 py-2.5">Regra</th>
                  <th className="px-3 py-2.5">Arquivo e Linha</th>
                  <th className="px-3 py-2.5">Detalhe</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredViolations.slice(0, 50).map((v, idx) => (
                  <tr key={v.id} className={idx % 2 === 1 ? "bg-muted/20" : "bg-card"}>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      <StatusBadge
                        variant={v.severity === "warning" ? "warning" : "info"}
                      >
                        {v.rule}
                      </StatusBadge>
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      {v.file}:{v.line}
                    </td>
                    <td className="px-3 py-2 text-foreground">{v.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </DataTableCard>
        </div>
      )}
    </div>
  );
};
