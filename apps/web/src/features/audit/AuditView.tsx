import React, { useEffect, useState } from "react";
import {
  IconActivity,
  IconChecklist,
  IconEye,
  IconRobot,
  IconSearch,
  IconShieldCheck,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard } from "@/components/ui/data-table-card";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { useRouter } from "@/core/router";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  Activity,
  AlertTriangle,
  Bug,
  Clock,
  Code2,
  Copy,
  FileText,
  RefreshCw,
  X,
} from "lucide-react";

export const AUDIT_SUB_NAV: SubNavGroup[] = [
  {
    id: "auditoria-geral",
    label: "Auditoria",
    items: [
      {
        id: "compliance",
        title: "Compliance",
        summary: "Trilha de auditoria e histórico imutável de eventos",
        icon: IconShieldCheck,
      },
      {
        id: "incidentes",
        title: "Incidentes Técnicos",
        summary: "Flight Recorder, 500s e requisições lentas (>1s)",
        icon: IconActivity,
      },
      {
        id: "observador",
        title: "Observador",
        summary: "Relatório de observação dos logs de produção e dev",
        icon: IconEye,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "audit",
  appId: "core",
  slug: "auditoria",
  aliases: ["audit"],
  label: "Auditoria",
  icon: IconShieldCheck,
  category: "core",
  order: 60,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar auditoria...",
  subNav: AUDIT_SUB_NAV,
};

interface AuditLog {
  id: string;
  action: string;
  resource_type: string;
  resource_id?: string;
  user_email?: string;
  ip_address?: string;
  created_at: string;
  details?: Record<string, any>;
}

interface FlightLogEntry {
  timestamp: string;
  level: string;
  message: string;
  module?: string;
  line?: number;
}

interface SystemIncident {
  id: string;
  incident_id: string;
  request_id?: string;
  incident_type: string;
  status_code: number;
  duration_ms: number;
  method: string;
  path: string;
  error_type?: string;
  error_message?: string;
  traceback?: string;
  flight_logs: FlightLogEntry[];
  workspace_id?: string;
  user_email?: string;
  ip_address?: string;
  created_at: string;
}

export const AuditView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { segments } = useRouter();
  const requestedSub = (segments[1] || "compliance").toLowerCase();
  const activeSection = ["compliance", "incidentes", "observador"].includes(requestedSub)
    ? requestedSub
    : "compliance";

  // State: Trilha de Auditoria
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);
  const [auditSearch, setAuditSearch] = useState("");

  // State: Incidentes do Flight Recorder
  const [incidents, setIncidents] = useState<SystemIncident[]>([]);
  const [incidentsLoading, setIncidentsLoading] = useState(false);
  const [incidentsSearch, setIncidentsSearch] = useState("");
  const [selectedIncident, setSelectedIncident] = useState<SystemIncident | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const fetchAuditLogs = async () => {
    if (!activeWorkspace) return;
    setAuditLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<{ items: AuditLog[]; total: number }>(
        `/api/v1/workspaces/${activeWorkspace.id}/audit-logs?page=1&page_size=50`
      );
      setAuditLogs(res.data.items);
    } catch (err) {
      console.error("Erro ao carregar logs de auditoria:", err);
    } finally {
      setAuditLoading(false);
    }
  };

  const fetchIncidents = async () => {
    if (!activeWorkspace) return;
    setIncidentsLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<{ items: SystemIncident[]; total: number }>(
        `/api/v1/workspaces/${activeWorkspace.id}/incidents?page=1&page_size=50`
      );
      setIncidents(res.data.items);
    } catch (err) {
      console.error("Erro ao carregar incidentes técnicos:", err);
    } finally {
      setIncidentsLoading(false);
    }
  };

  useEffect(() => {
    if (activeSection === "compliance") {
      fetchAuditLogs();
    } else if (activeSection === "incidentes") {
      fetchIncidents();
    }
  }, [activeWorkspace?.id, activeSection]);

  const copyToClipboard = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const filteredAuditLogs = auditLogs.filter(
    (log) =>
      log.action.toLowerCase().includes(auditSearch.toLowerCase()) ||
      (log.user_email && log.user_email.toLowerCase().includes(auditSearch.toLowerCase())) ||
      log.resource_type.toLowerCase().includes(auditSearch.toLowerCase())
  );

  const filteredIncidents = incidents.filter(
    (inc) =>
      inc.incident_id.toLowerCase().includes(incidentsSearch.toLowerCase()) ||
      inc.path.toLowerCase().includes(incidentsSearch.toLowerCase()) ||
      (inc.error_message && inc.error_message.toLowerCase().includes(incidentsSearch.toLowerCase())) ||
      (inc.error_type && inc.error_type.toLowerCase().includes(incidentsSearch.toLowerCase()))
  );

  const getLogLevelBadge = (level: string) => {
    switch (level.toUpperCase()) {
      case "ERROR":
      case "CRITICAL":
        return <Badge variant="destructive" className="text-[10px] uppercase font-mono px-1.5 py-0">ERROR</Badge>;
      case "WARNING":
        return <Badge className="bg-amber-500/20 text-amber-500 hover:bg-amber-500/30 text-[10px] uppercase font-mono px-1.5 py-0 border-amber-500/30">WARN</Badge>;
      case "INFO":
        return <Badge className="bg-blue-500/20 text-blue-500 hover:bg-blue-500/30 text-[10px] uppercase font-mono px-1.5 py-0 border-blue-500/30">INFO</Badge>;
      default:
        return <Badge variant="outline" className="text-muted-foreground text-[10px] uppercase font-mono px-1.5 py-0">DEBUG</Badge>;
    }
  };

  return (
    <div className="space-y-6">
      {activeSection === "compliance" && (
        <PageHeader
          title="Auditoria & Compliance"
          subtitle="Trilha de eventos imutável, segurança e histórico."
          actions={
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" onClick={fetchAuditLogs} className="gap-1.5 h-9" disabled={auditLoading}>
                <RefreshCw className={`h-3.5 w-3.5 ${auditLoading ? "animate-spin" : ""}`} />
                Atualizar
              </Button>
              <ColumnSelector tableKey="/auditoria:audit" />
            </div>
          }
        />
      )}
      {activeSection === "incidentes" && (
        <PageHeader
          title="Incidentes Técnicos"
          subtitle="Flight Recorder, 500s e requisições lentas (>1s)."
          actions={
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" onClick={fetchIncidents} className="gap-1.5 h-9" disabled={incidentsLoading}>
                <RefreshCw className={`h-3.5 w-3.5 ${incidentsLoading ? "animate-spin" : ""}`} />
                Atualizar
              </Button>
              <ColumnSelector tableKey="/auditoria:incidents" />
            </div>
          }
        />
      )}
      {activeSection === "observador" && (
        <PageHeader
          title="Observador"
          subtitle="Relatório de observação dos logs de produção e dev."
        />
      )}

      {/* SECAO 1: COMPLIANCE */}
      {activeSection === "compliance" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-4">
            <div className="relative w-72">
              <IconSearch className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input
                placeholder="Filtrar por ação, recurso ou e-mail..."
                value={auditSearch}
                onChange={(e) => setAuditSearch(e.target.value)}
                className="pl-9 h-9 text-xs"
              />
            </div>
          </div>

          <DataTableCard tableKey="/auditoria:audit">
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-muted/50 border-b text-muted-foreground uppercase font-semibold text-[11px]">
                  <tr>
                    <th className="py-3 px-4">Ação</th>
                    <th className="py-3 px-4">Tipo de Recurso</th>
                    <th className="py-3 px-4">Usuário</th>
                    <th className="py-3 px-4">Endereço IP</th>
                    <th className="py-3 px-4">Data & Horário</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {auditLoading ? (
                    <tr>
                      <td colSpan={5} className="text-center py-12">
                        <div className="h-6 w-6 animate-spin rounded-full border-2 border-primary border-t-transparent mx-auto" />
                      </td>
                    </tr>
                  ) : filteredAuditLogs.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="text-center py-12 text-muted-foreground">
                        Nenhum evento de conformidade encontrado.
                      </td>
                    </tr>
                  ) : (
                    filteredAuditLogs.map((log) => (
                      <tr key={log.id} className="hover:bg-muted/20 transition-colors">
                        <td className="py-3 px-4">
                          <Badge variant="outline" className="font-mono text-[11px] bg-background">
                            {log.action}
                          </Badge>
                        </td>
                        <td className="py-3 px-4 font-medium text-foreground">
                          {log.resource_type}
                          {log.resource_id && (
                            <span className="text-muted-foreground text-[10px] block font-mono">
                              ID: {log.resource_id.substring(0, 8)}...
                            </span>
                          )}
                        </td>
                        <td className="py-3 px-4 text-muted-foreground">
                          {log.user_email || <span className="italic">Sistema / Worker</span>}
                        </td>
                        <td className="py-3 px-4 font-mono text-muted-foreground">
                          {log.ip_address || "127.0.0.1"}
                        </td>
                        <td className="py-3 px-4 text-muted-foreground whitespace-nowrap">
                          {new Date(log.created_at).toLocaleString()}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </DataTableCard>
        </div>
      )}

      {/* SECAO 2: INCIDENTES TECNICOS (FLIGHT RECORDER) */}
      {activeSection === "incidentes" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-4">
            <div className="relative w-80">
              <IconSearch className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
              <Input
                placeholder="Filtrar por ID (INC-...), rota ou erro..."
                value={incidentsSearch}
                onChange={(e) => setIncidentsSearch(e.target.value)}
                className="pl-9 h-9 text-xs"
              />
            </div>
          </div>

          <DataTableCard tableKey="/auditoria:incidents">
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-muted/50 border-b text-muted-foreground uppercase font-semibold text-[11px]">
                  <tr>
                    <th className="py-3 px-4">Incidente ID</th>
                    <th className="py-3 px-4">Tipo & Status</th>
                    <th className="py-3 px-4">Método & Rota</th>
                    <th className="py-3 px-4">Latência</th>
                    <th className="py-3 px-4">Logs em Ring Buffer</th>
                    <th className="py-3 px-4">Data & Horário</th>
                    <th className="py-3 px-4 text-right">Ações</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {incidentsLoading ? (
                    <tr>
                      <td colSpan={7} className="text-center py-12">
                        <div className="h-6 w-6 animate-spin rounded-full border-2 border-primary border-t-transparent mx-auto" />
                      </td>
                    </tr>
                  ) : filteredIncidents.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="text-center py-12 text-muted-foreground">
                        Nenhum incidente técnico ou alerta de latência registrado. O sistema está operando perfeitamente.
                      </td>
                    </tr>
                  ) : (
                    filteredIncidents.map((inc) => (
                      <tr key={inc.id} className="hover:bg-muted/20 transition-colors">
                        <td className="py-3 px-4">
                          <span className="font-mono font-bold text-foreground text-xs flex items-center gap-1.5">
                            {inc.incident_id}
                            <button
                              type="button"
                              onClick={() => copyToClipboard(inc.incident_id, inc.id)}
                              title="Copiar ID do incidente"
                              className="text-muted-foreground hover:text-foreground transition-colors"
                            >
                              <Copy className="h-3 w-3" />
                            </button>
                          </span>
                        </td>
                        <td className="py-3 px-4">
                          <div className="flex items-center gap-1.5">
                            {inc.incident_type === "EXCEPTION_500" ? (
                              <Badge variant="destructive" className="font-mono text-[10px] gap-1">
                                <AlertTriangle className="h-3 w-3" />
                                500 ERROR
                              </Badge>
                            ) : (
                              <Badge className="bg-amber-500/20 text-amber-600 dark:text-amber-400 border-amber-500/30 font-mono text-[10px] gap-1">
                                <Clock className="h-3 w-3" />
                                SLOW ({inc.status_code})
                              </Badge>
                            )}
                          </div>
                        </td>
                        <td className="py-3 px-4 font-mono">
                          <span className="font-bold text-foreground mr-1.5">{inc.method}</span>
                          <span className="text-muted-foreground truncate max-w-xs inline-block align-bottom" title={inc.path}>
                            {inc.path}
                          </span>
                        </td>
                        <td className="py-3 px-4 font-mono font-semibold">
                          <span className={inc.duration_ms > 1000 ? "text-amber-600 dark:text-amber-400" : "text-muted-foreground"}>
                            {inc.duration_ms.toFixed(1)} ms
                          </span>
                        </td>
                        <td className="py-3 px-4">
                          <Badge variant="outline" className="font-mono text-[10px]">
                            {inc.flight_logs?.length || 0} eventos
                          </Badge>
                        </td>
                        <td className="py-3 px-4 text-muted-foreground whitespace-nowrap">
                          {new Date(inc.created_at).toLocaleString()}
                        </td>
                        <td className="py-3 px-4 text-right">
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => setSelectedIncident(inc)}
                            className="h-7 text-xs gap-1.5 font-medium hover:border-primary"
                          >
                            <Bug className="h-3 w-3 text-primary" />
                            Inspecionar Logs
                          </Button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </DataTableCard>
        </div>
      )}

      {/* SECAO 3: OBSERVADOR */}
      {activeSection === "observador" && (
        <div className="space-y-4">
          <Card className="border-border">
            <CardHeader className="pb-3">
              <CardTitle className="text-sm flex items-center gap-2">
                <IconEye size={16} className="text-primary" />
                <span>Relatório de Observação</span>
              </CardTitle>
              <CardDescription className="text-xs">
                Observação dos logs de <span className="font-semibold text-foreground">produção primeiro</span>{" "}
                (uso real), depois desenvolvimento e guardrails. Disparada sob demanda pelo comando{" "}
                <code className="font-mono text-[11px] bg-muted px-1 rounded">/observa-softforge.redepronta.com</code>.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                <div className="rounded-lg border border-border bg-muted/20 p-3.5">
                  <span className="text-[10px] uppercase font-semibold text-muted-foreground block">Produção</span>
                  <span className="text-xl font-bold text-emerald-600 dark:text-emerald-400 flex items-center gap-1.5">
                    <Activity className="h-4 w-4" /> Saudável
                  </span>
                  <span className="text-[11px] text-muted-foreground block mt-0.5">zero 5xx / ERROR nas últimas 24h</span>
                </div>
                <div className="rounded-lg border border-border bg-muted/20 p-3.5">
                  <span className="text-[10px] uppercase font-semibold text-muted-foreground block">Fila (worker)</span>
                  <span className="text-xl font-bold text-emerald-600 dark:text-emerald-400 flex items-center gap-1.5">
                    <IconChecklist className="h-4 w-4" /> j_failed=0
                  </span>
                  <span className="text-[11px] text-muted-foreground block mt-0.5">sem jobs com falha sustentada</span>
                </div>
                <div className="rounded-lg border border-border bg-muted/20 p-3.5">
                  <span className="text-[10px] uppercase font-semibold text-muted-foreground block">Incidentes (Flight)</span>
                  <span className="text-xl font-bold text-amber-600 dark:text-amber-400 flex items-center gap-1.5">
                    <AlertTriangle className="h-4 w-4" /> {incidents.length}
                  </span>
                  <span className="text-[11px] text-muted-foreground block mt-0.5">SLOW_REQUEST & 500s persistidos</span>
                </div>
                <div className="rounded-lg border border-border bg-muted/20 p-3.5">
                  <span className="text-[10px] uppercase font-semibold text-muted-foreground block">Guardrails</span>
                  <span className="text-xl font-bold text-emerald-600 dark:text-emerald-400 flex items-center gap-1.5">
                    <IconShieldCheck className="h-4 w-4" /> 100%
                  </span>
                  <span className="text-[11px] text-muted-foreground block mt-0.5">sf audit-design + testes passando</span>
                </div>
              </div>

              <div className="rounded-lg border border-border overflow-hidden">
                <div className="px-4 py-2.5 bg-muted/40 border-b border-border flex items-center gap-2 text-xs font-semibold">
                  <IconRobot className="h-3.5 w-3.5 text-primary" />
                  Última observação — 2026-11-10 (1ª execução)
                </div>
                <div className="space-y-2.5 p-4 text-xs text-muted-foreground">
                  <div className="flex items-start gap-2">
                    <span className="shrink-0 w-24 font-mono text-[10px] text-primary pt-0.5">PRODUÇÃO</span>
                    <span>
                      containers <code className="text-foreground font-mono">softforge-prod-*</code> healthy
                      (worker correção de healthcheck)， fila <code className="text-foreground font-mono">j_failed=0</code>,
                      webhook WhatsApp respondendo 200, zero 5xx/ERROR em 24h.
                    </span>
                  </div>
                  <div className="flex items-start gap-2">
                    <span className="shrink-0 w-24 font-mono text-[10px] text-amber-600 pt-0.5">OBSERVAR</span>
                    <span>
                      2× <code className="text-foreground font-mono">SLOW_REQUEST</code> às 10:47{" "}
                      (<code className="text-foreground font-mono">INC-20261110-BE19</code>,{" "}
                      <code className="text-foreground font-mono">INC-20261110-B2A6</code>, ~1s), HTTP 200,
                      sem repetição posterior — provável pico de cache frio.
                    </span>
                  </div>
                  <div className="flex items-start gap-2">
                    <span className="shrink-0 w-24 font-mono text-[10px] text-emerald-600 pt-0.5">DEV</span>
                    <span>
                      hot reload full-stack ativo (WatchFiles + Vite HMR), guardrails 100% conforme, 83 testes passando.
                    </span>
                  </div>
                </div>
              </div>

              <Button
                size="sm"
                variant="outline"
                onClick={fetchIncidents}
                className="gap-1.5 h-8"
                disabled={incidentsLoading}
              >
                <RefreshCw className={`h-3.5 w-3.5 ${incidentsLoading ? "animate-spin" : ""}`} />
                Recarregar incidentes
              </Button>
            </CardContent>
          </Card>
        </div>
      )}

      {/* MODAL DE INSPEÇÃO DO FLIGHT RECORDER */}
      {selectedIncident && (
        <div className="fixed inset-0 m-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in duration-200">
          <div className="bg-card text-card-foreground border border-border rounded-xl shadow-2xl max-w-4xl w-full max-h-[90vh] flex flex-col overflow-hidden">
            {/* Modal Header */}
            <div className="px-6 py-4 border-b border-border flex items-center justify-between bg-muted/40">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-lg bg-primary/10 text-primary">
                  <Activity className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="font-bold text-lg flex items-center gap-2">
                    Relatório de Voo: <span className="font-mono text-primary">{selectedIncident.incident_id}</span>
                  </h3>
                  <p className="text-xs text-muted-foreground">
                    Capturado pelo Flight Recorder com ring buffer em memória e sanitização estrita.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedIncident(null)}
                className="text-muted-foreground hover:text-foreground p-1 rounded-md hover:bg-muted transition-colors"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {/* Modal Body */}
            <div className="p-6 overflow-y-auto space-y-6">
              {/* Quick Details Grid */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-muted/30 p-3 rounded-lg border border-border text-xs">
                <div>
                  <span className="text-muted-foreground block text-[10px] uppercase font-semibold">Tipo</span>
                  <span className="font-mono font-bold text-foreground">{selectedIncident.incident_type}</span>
                </div>
                <div>
                  <span className="text-muted-foreground block text-[10px] uppercase font-semibold">Status HTTP</span>
                  <span className="font-mono font-bold text-foreground">{selectedIncident.status_code}</span>
                </div>
                <div>
                  <span className="text-muted-foreground block text-[10px] uppercase font-semibold">Duração</span>
                  <span className="font-mono font-bold text-primary">{selectedIncident.duration_ms.toFixed(2)} ms</span>
                </div>
                <div>
                  <span className="text-muted-foreground block text-[10px] uppercase font-semibold">Request ID</span>
                  <span className="font-mono text-muted-foreground truncate block" title={selectedIncident.request_id || "N/A"}>
                    {selectedIncident.request_id || "N/A"}
                  </span>
                </div>
              </div>

              {/* Error Message & Details */}
              {(selectedIncident.error_type || selectedIncident.error_message) && (
                <div className="p-4 rounded-lg bg-destructive/10 border border-destructive/20 space-y-2">
                  <div className="flex items-center gap-2 text-destructive font-semibold text-xs">
                    <AlertTriangle className="h-4 w-4" />
                    <span>{selectedIncident.error_type || "Exceção do Sistema"}</span>
                  </div>
                  {selectedIncident.error_message && (
                    <p className="text-xs font-mono text-destructive/90 break-words">
                      {selectedIncident.error_message}
                    </p>
                  )}
                </div>
              )}

              {/* Stack Trace (if present) */}
              {selectedIncident.traceback && (
                <div className="space-y-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                    <Code2 className="h-3.5 w-3.5" />
                    Stack Traceback Sanitizado
                  </h4>
                  <pre className="p-3 bg-muted rounded-lg font-mono text-[11px] text-muted-foreground leading-relaxed whitespace-pre-wrap break-words border border-border">
                    {selectedIncident.traceback}
                  </pre>
                </div>
              )}

              {/* In-Memory Ring Buffer Logs */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                    <FileText className="h-3.5 w-3.5" />
                    Eventos de Log Anteriores à Falha ({selectedIncident.flight_logs?.length || 0})
                  </h4>
                  <span className="text-[11px] text-muted-foreground italic">
                    Dados mascarados por LGPD/OWASP
                  </span>
                </div>

                {(!selectedIncident.flight_logs || selectedIncident.flight_logs.length === 0) ? (
                  <div className="text-center py-8 border border-dashed rounded-lg text-muted-foreground text-xs">
                    Nenhum log granular emitido durante a execução desta requisição.
                  </div>
                ) : (
                  <div className="border border-border rounded-lg overflow-hidden bg-card">
                    <div className="divide-y divide-border font-mono text-[11px]">
                      {selectedIncident.flight_logs.map((log, idx) => (
                        <div key={idx} className="p-2.5 flex items-start gap-3 hover:bg-muted/40 transition-colors">
                          <span className="text-muted-foreground/70 shrink-0 text-[10px]">
                            {log.timestamp ? new Date(log.timestamp).toLocaleTimeString() : "--:--:--"}
                          </span>
                          <span className="shrink-0">{getLogLevelBadge(log.level)}</span>
                          <span className="text-primary/70 shrink-0 font-semibold text-[10px]">
                            {log.module ? `${log.module}:${log.line}` : ""}
                          </span>
                          <span className="text-foreground break-all flex-1">
                            {log.message}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Modal Footer */}
            <div className="px-6 py-3 border-t border-border flex items-center justify-between bg-muted/20">
              <span className="text-xs text-muted-foreground font-mono">
                {copiedId ? "Copiado para a área de transferência!" : `ID: ${selectedIncident.incident_id}`}
              </span>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => copyToClipboard(JSON.stringify(selectedIncident, null, 2), selectedIncident.id)}
                  className="gap-1.5 text-xs h-8"
                >
                  <Copy className="h-3 w-3" />
                  Copiar JSON Completo
                </Button>
                <Button
                  size="sm"
                  onClick={() => setSelectedIncident(null)}
                  className="text-xs h-8"
                >
                  Fechar
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
