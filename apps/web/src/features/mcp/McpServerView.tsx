import { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBolt,
  IconCheck,
  IconCode,
  IconCopy,
  IconFilterOff,
  IconKey,
  IconPlayerPlay,
  IconPlugConnected,
  IconRefresh,
  IconRobot,
  IconSearch,
  IconShieldLock,
  IconTerminal2,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export { FEATURE_META } from "./meta";

interface McpToolDescriptor {
  name: string;
  slice_id: string;
  slice_label: string;
  category: string;
  description: string;
  required_scope: "read" | "write" | string;
  inputSchema: {
    type?: string;
    properties?: Record<string, any>;
    required?: string[];
  };
}

interface McpSliceCatalogEntry {
  slice_id: string;
  slice_label: string;
  category: string;
  description: string;
  tools_count: number;
  tools: McpToolDescriptor[];
}

interface McpCatalogResponse {
  server_name: string;
  server_version: string;
  protocol_version: string;
  endpoint_url: string;
  workspace_id: string;
  total_slices: number;
  total_tools: number;
  read_tools_count: number;
  write_tools_count: number;
  slices: McpSliceCatalogEntry[];
  tools: McpToolDescriptor[];
}

interface McpToolExecuteResponse {
  tool_name: string;
  slice_id: string;
  required_scope: string;
  is_error: boolean;
  duration_ms: number;
  content: Array<{ type: string; text?: string }>;
  parsed_json?: any;
}

type ActiveTab = "catalog" | "playground" | "connect";

export function McpServerView() {
  const { activeWorkspace: currentWorkspace } = useWorkspaces();
  const [activeTab, setActiveTab] = useState<ActiveTab>("catalog");
  const [catalog, setCatalog] = useState<McpCatalogResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Filtros do catálogo
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [sliceFilter, setSliceFilter] = useState<string>("ALL");
  const [scopeFilter, setScopeFilter] = useState<string>("ALL");

  // Playground state
  const [selectedToolName, setSelectedToolName] = useState<string>("");
  const [formValues, setFormValues] = useState<Record<string, any>>({});
  const [rawJsonMode, setRawJsonMode] = useState<boolean>(false);
  const [rawJsonInput, setRawJsonInput] = useState<string>("{}");
  const [executing, setExecuting] = useState<boolean>(false);
  const [execResult, setExecResult] = useState<McpToolExecuteResponse | null>(null);
  const [execError, setExecError] = useState<string | null>(null);

  // Connect & API Key generator state
  const [generatingKey, setGeneratingKey] = useState<boolean>(false);
  const [generatedRawKey, setGeneratedRawKey] = useState<string | null>(null);
  const [newKeyName, setNewKeyName] = useState<string>("Xará (Muse)");
  const [newKeyScopeMode, setNewKeyScopeMode] = useState<string>("read_only");
  const [newKeySliceMode, setNewKeySliceMode] = useState<"all" | "selected">("all");
  const [selectedKeySlices, setSelectedKeySlices] = useState<string[]>([
    "financas",
    "conversa",
    "pessoas",
    "dev_tasks",
  ]);
  const [sliceAccessMap, setSliceAccessMap] = useState<Record<string, "read" | "read_write">>({
    financas: "read",
    conversa: "read",
    pessoas: "read",
    dev_tasks: "read_write",
  });
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const loadCatalog = useCallback(async () => {
    if (!currentWorkspace?.id) return;
    setLoading(true);
    setError(null);
    try {
      const res = await AXIOS_INSTANCE.get<McpCatalogResponse>(
        `/api/v1/workspaces/${currentWorkspace.id}/mcp/catalog`
      );
      setCatalog(res.data);
      if (res.data.tools.length > 0 && !selectedToolName) {
        const firstTool = res.data.tools[0];
        setSelectedToolName(firstTool.name);
        initToolArguments(firstTool);
      }
    } catch (err: any) {
      setError(
        err?.response?.data?.error?.message ||
          err?.message ||
          "Não foi possível carregar o catálogo do Servidor MCP."
      );
    } finally {
      setLoading(false);
    }
  }, [currentWorkspace?.id, selectedToolName]);

  useEffect(() => {
    void loadCatalog();
  }, [loadCatalog]);

  const initToolArguments = (tool: McpToolDescriptor) => {
    const props = tool.inputSchema?.properties || {};
    const defaults: Record<string, any> = {};
    Object.entries(props).forEach(([k, spec]: [string, any]) => {
      if (spec?.default !== undefined) {
        defaults[k] = spec.default;
      }
    });
    setFormValues(defaults);
    setRawJsonInput(JSON.stringify(defaults, null, 2));
    setExecResult(null);
    setExecError(null);
  };

  const selectedTool = useMemo(() => {
    if (!catalog) return null;
    return catalog.tools.find((t) => t.name === selectedToolName) || catalog.tools[0] || null;
  }, [catalog, selectedToolName]);

  const handleSelectToolForPlayground = (tool: McpToolDescriptor) => {
    setSelectedToolName(tool.name);
    initToolArguments(tool);
    setActiveTab("playground");
  };

  const handleCopy = (id: string, text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const sliceOptions: SearchableOption[] = useMemo(() => {
    const base: SearchableOption[] = [{ value: "ALL", label: "Todas as Fatias (Slices)" }];
    if (!catalog) return base;
    catalog.slices.forEach((s) => {
      base.push({
        value: s.slice_id,
        label: `${s.slice_label} (${s.tools_count})`,
        subtitle: s.slice_id,
      });
    });
    return base;
  }, [catalog]);

  const scopeOptions: SearchableOption[] = useMemo(
    () => [
      { value: "ALL", label: "Todos os Escopos" },
      { value: "read", label: "Leitura (read)" },
      { value: "write", label: "Escrita / Mutação (write)" },
    ],
    []
  );

  const toolSelectOptions: SearchableOption[] = useMemo(() => {
    if (!catalog) return [];
    return catalog.tools.map((t) => ({
      value: t.name,
      label: `${t.name} — ${t.slice_label}`,
      subtitle: `[${t.required_scope.toUpperCase()}] ${t.description}`,
    }));
  }, [catalog]);

  const filteredSlices = useMemo(() => {
    if (!catalog) return [];
    const q = searchQuery.trim().toLowerCase();
    return catalog.slices
      .filter((s) => sliceFilter === "ALL" || s.slice_id === sliceFilter)
      .map((s) => {
        const matchingTools = s.tools.filter((t) => {
          if (scopeFilter !== "ALL" && t.required_scope !== scopeFilter) return false;
          if (!q) return true;
          return (
            t.name.toLowerCase().includes(q) ||
            t.description.toLowerCase().includes(q) ||
            t.slice_label.toLowerCase().includes(q) ||
            t.slice_id.toLowerCase().includes(q)
          );
        });
        return { ...s, tools: matchingTools };
      })
      .filter((s) => s.tools.length > 0);
  }, [catalog, searchQuery, sliceFilter, scopeFilter]);

  const hasActiveFilters = searchQuery.trim() !== "" || sliceFilter !== "ALL" || scopeFilter !== "ALL";

  const handleExecuteTool = async () => {
    if (!currentWorkspace?.id || !selectedTool) return;
    setExecuting(true);
    setExecError(null);
    setExecResult(null);

    let finalArgs: Record<string, any> = {};
    if (rawJsonMode) {
      try {
        finalArgs = JSON.parse(rawJsonInput || "{}");
      } catch (e: any) {
        setExecError(`JSON de argumentos inválido: ${e?.message || "Erro de sintaxe"}`);
        setExecuting(false);
        return;
      }
    } else {
      Object.entries(formValues).forEach(([k, v]) => {
        if (v !== "" && v !== undefined && v !== null) {
          finalArgs[k] = v;
        }
      });
    }

    try {
      const res = await AXIOS_INSTANCE.post<McpToolExecuteResponse>(
        `/api/v1/workspaces/${currentWorkspace.id}/mcp/execute`,
        {
          tool_name: selectedTool.name,
          arguments: finalArgs,
        }
      );
      setExecResult(res.data);
    } catch (err: any) {
      setExecError(
        err?.response?.data?.error?.message ||
          err?.response?.data?.detail ||
          err?.message ||
          "Falha ao executar tool MCP."
      );
    } finally {
      setExecuting(false);
    }
  };

  const toggleKeySlice = (sliceId: string) => {
    setSelectedKeySlices((prev) => {
      if (prev.includes(sliceId)) {
        return prev.filter((item) => item !== sliceId);
      }
      setSliceAccessMap((mapPrev) => ({
        ...mapPrev,
        [sliceId]:
          mapPrev[sliceId] ?? (newKeyScopeMode === "read_only" ? "read" : "read_write"),
      }));
      return [...prev, sliceId];
    });
  };

  const setKeySliceAccess = (sliceId: string, mode: "read" | "read_write") => {
    setSliceAccessMap((prev) => ({ ...prev, [sliceId]: mode }));
  };

  const applyXaraPreset = () => {
    setNewKeyName("Xará (Muse)");
    setNewKeySliceMode("selected");
    setNewKeyScopeMode("read_write");
    setSelectedKeySlices(["financas", "conversa", "pessoas", "dev_tasks"]);
    setSliceAccessMap({
      financas: "read",
      conversa: "read",
      pessoas: "read",
      dev_tasks: "read_write",
    });
  };

  const handleGlobalScopeModeChange = (val: string) => {
    const next = val || "read_only";
    setNewKeyScopeMode(next);
    const mapped: "read" | "read_write" = next === "read_only" ? "read" : "read_write";
    setSliceAccessMap((prev) => {
      const updated = { ...prev };
      selectedKeySlices.forEach((sliceId) => {
        updated[sliceId] = mapped;
      });
      return updated;
    });
  };

  const handleGenerateMcpApiKey = async () => {
    if (!currentWorkspace?.id) return;
    setGeneratingKey(true);
    setExecError(null);
    try {
      let scopes: string[] = [];
      if (newKeySliceMode === "selected") {
        if (selectedKeySlices.length === 0) {
          setExecError("Selecione ao menos uma fatia para gerar a chave com escopo granular.");
          setGeneratingKey(false);
          return;
        }
        selectedKeySlices.forEach((sliceId) => {
          const mode =
            sliceAccessMap[sliceId] ??
            (newKeyScopeMode === "read_only" ? "read" : "read_write");
          scopes.push(`${sliceId}:read`);
          if (mode === "read_write") {
            scopes.push(`${sliceId}:write`);
          }
        });
      } else {
        scopes = newKeyScopeMode === "read_only" ? ["read"] : ["read", "write"];
      }

      const fallbackName = `Agente MCP (${newKeyScopeMode === "read_only" ? "Leitura" : "Leitura + Escrita"})`;
      const res = await AXIOS_INSTANCE.post(`/api/v1/workspaces/${currentWorkspace.id}/api-keys`, {
        name: newKeyName.trim() || fallbackName,
        scopes,
      });
      setGeneratedRawKey(res.data.raw_key);
    } catch (err: any) {
      setExecError(
        err?.response?.data?.error?.message || "Não foi possível gerar a Chave de API para o MCP."
      );
    } finally {
      setGeneratingKey(false);
    }
  };

  const endpointUrl =
    catalog?.endpoint_url || `${window.location.origin}/api/v1/mcp`;
  const workspaceIdStr = currentWorkspace?.id || "<WORKSPACE_ID>";
  const displayApiKey = generatedRawKey || "sf_live_<SUA_CHAVE_API>";

  const agyBridgeSnippet = JSON.stringify(
    {
      mcpServers: {
        softforge: {
          command: "/usr/bin/python3",
          args: ["/var/www/sf.redepronta.com/tools/bridges/sf-mcp.py"],
          env: {
            SOFTFORGE_MCP_URL: endpointUrl,
            SOFTFORGE_API_KEY: displayApiKey,
            SOFTFORGE_WORKSPACE_ID: workspaceIdStr,
          },
        },
      },
    },
    null,
    2
  );

  const claudeCliSnippet = `# 1. Transporte HTTP direto (padrão canônico POST /api/v1/mcp + Bearer)
claude mcp add -s user --transport http softforge "${endpointUrl}" \\
  --header "Authorization: Bearer ${displayApiKey}" \\
  --header "X-Workspace-Id: ${workspaceIdStr}"

# 2. Ou via Bridge stdio local no servidor agy1
claude mcp add -s user softforge \\
  -e SOFTFORGE_MCP_URL="${endpointUrl}" \\
  -e SOFTFORGE_API_KEY="${displayApiKey}" \\
  -e SOFTFORGE_WORKSPACE_ID="${workspaceIdStr}" \\
  -- /usr/bin/python3 /var/www/sf.redepronta.com/tools/bridges/sf-mcp.py`;

  const codexCliSnippet = `# 1. Via Bridge stdio local no servidor agy1 (~/.codex/config.toml)
codex mcp add softforge \\
  --env SOFTFORGE_MCP_URL="${endpointUrl}" \\
  --env SOFTFORGE_API_KEY="${displayApiKey}" \\
  --env SOFTFORGE_WORKSPACE_ID="${workspaceIdStr}" \\
  -- /usr/bin/python3 /var/www/sf.redepronta.com/tools/bridges/sf-mcp.py

# 2. Ou usando as credenciais locais (~/.config/sf-mcp/credentials.json)
codex mcp add softforge -- /usr/bin/python3 /var/www/sf.redepronta.com/tools/bridges/sf-mcp.py`;

  const openCodeCliSnippet = `# 1. Via endpoint HTTP remoto no OpenCode CLI (padrão canônico Bearer)
opencode mcp add --global \\
  --url "${endpointUrl}" \\
  --header "Authorization=Bearer ${displayApiKey}" \\
  --header "X-Workspace-Id=${workspaceIdStr}" \\
  softforge

# 2. Ou via Bridge stdio local no servidor agy1 (mcp.servers.softforge em ~/.config/opencode/opencode.json)
# "command": ["/usr/bin/python3", "/var/www/sf.redepronta.com/tools/bridges/sf-mcp.py"]`;

  const museSnippet = `URL Streamable HTTP: ${endpointUrl}
Header canônico:     Authorization: Bearer ${displayApiKey}
Protocolos aceitos:  2025-11-25, 2025-06-18, 2025-03-26, 2024-11-05
X-Workspace-Id:      Opcional (derivado automaticamente da chave)
Retrocompatibilidade: X-API-Key continua aceito para clientes legados`;

  const curlSnippet = `curl -sS -X POST "${endpointUrl}" \\
  -H "Content-Type: application/json" \\
  -H "Authorization: Bearer ${displayApiKey}" \\
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/list",
    "params": {}
  }'`;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Servidor MCP (Model Context Protocol)"
        subtitle="Barramento JSON-RPC 2.0 com autodescoberta de fatias para IA."
        actions={
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => void loadCatalog()}
              disabled={loading}
              className="gap-1.5"
            >
              <IconRefresh className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
              Atualizar Catálogo
            </Button>
            <Button
              size="sm"
              onClick={() => setActiveTab("connect")}
              className="gap-1.5"
            >
              <IconKey className="h-4 w-4" />
              Conectar Agente IA
            </Button>
          </div>
        }
      />

      {/* KPIs de Governança do Servidor MCP */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-muted-foreground">
                Protocolo & Status
              </span>
              <IconPlugConnected className="h-4 w-4 text-primary" />
            </div>
            <div className="mt-2 flex items-baseline gap-2">
              <span className="text-xl font-bold text-foreground">
                MCP {catalog?.protocol_version || "2024-11-05"}
              </span>
              <span className="inline-flex items-center rounded-md bg-emerald-500/10 px-2 py-0.5 text-xs font-medium text-emerald-600 dark:text-emerald-400">
                Ativo
              </span>
            </div>
            <p className="mt-1 truncate text-xs text-muted-foreground" title={endpointUrl}>
              POST /api/v1/mcp
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-muted-foreground">
                Fatias com MCP Descobertas
              </span>
              <IconBolt className="h-4 w-4 text-primary" />
            </div>
            <div className="mt-2 text-2xl font-bold text-foreground">
              {catalog?.total_slices ?? 0}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              Descobertas via <code className="font-mono">src/core/discovery.py</code>
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-muted-foreground">
                Tools de Leitura (read)
              </span>
              <IconSearch className="h-4 w-4 text-primary" />
            </div>
            <div className="mt-2 text-2xl font-bold text-foreground">
              {catalog?.read_tools_count ?? 0}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              Consultas seguras e busca semântica RAG
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-muted-foreground">
                Tools de Escrita (write)
              </span>
              <IconShieldLock className="h-4 w-4 text-primary" />
            </div>
            <div className="mt-2 text-2xl font-bold text-foreground">
              {catalog?.write_tools_count ?? 0}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              Auditadas e protegidas por RBAC + Escopo
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Navegação de Abas */}
      <div className="flex flex-wrap items-center gap-2 border-b border-border pb-2">
        <Button
          variant={activeTab === "catalog" ? "default" : "ghost"}
          size="sm"
          onClick={() => setActiveTab("catalog")}
          className="gap-1.5"
        >
          <IconRobot className="h-4 w-4" />
          Catálogo de Tools ({catalog?.total_tools ?? 0})
        </Button>
        <Button
          variant={activeTab === "playground" ? "default" : "ghost"}
          size="sm"
          onClick={() => setActiveTab("playground")}
          className="gap-1.5"
        >
          <IconPlayerPlay className="h-4 w-4" />
          Playground JSON-RPC 2.0
        </Button>
        <Button
          variant={activeTab === "connect" ? "default" : "ghost"}
          size="sm"
          onClick={() => setActiveTab("connect")}
          className="gap-1.5"
        >
          <IconTerminal2 className="h-4 w-4" />
          Conectar Agentes (Antigravity / Hermes / CLI)
        </Button>
      </div>

      {error && (
        <div className="rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive">
          {error}
        </div>
      )}

      {/* ABA 1: CATÁLOGO DE TOOLS */}
      {activeTab === "catalog" && (
        <div className="space-y-4">
          <ListingFilters>
            <div className="min-w-[240px] flex-1">
              <ClearableInput
                placeholder="Buscar tool por nome, descrição ou fatia..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                onClear={() => setSearchQuery("")}
              />
            </div>
            <div className="w-full sm:w-64">
              <SearchableSelect
                options={sliceOptions}
                value={sliceFilter}
                onChange={(val: string) => setSliceFilter(val || "ALL")}
                placeholder="Filtrar por Fatia"
              />
            </div>
            <div className="w-full sm:w-52">
              <SearchableSelect
                options={scopeOptions}
                value={scopeFilter}
                onChange={(val: string) => setScopeFilter(val || "ALL")}
                placeholder="Filtrar por Escopo"
              />
            </div>
            {hasActiveFilters && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setSearchQuery("");
                  setSliceFilter("ALL");
                  setScopeFilter("ALL");
                }}
                className="gap-1.5 text-muted-foreground"
              >
                <IconFilterOff className="h-4 w-4" />
                Limpar
              </Button>
            )}
          </ListingFilters>

          {loading ? (
            <Card>
              <CardContent className="p-8 text-center text-sm text-muted-foreground">
                Descobrindo módulos <code className="font-mono">mcp.py</code> nas fatias verticais...
              </CardContent>
            </Card>
          ) : filteredSlices.length === 0 ? (
            <Card>
              <CardContent className="p-6">
                <EmptyState
                  icon={<IconPlugConnected className="h-6 w-6" />}
                  title="Nenhuma ferramenta MCP encontrada"
                  description="Ajuste os filtros de busca ou crie um arquivo mcp.py na fatia desejada."
                />
              </CardContent>
            </Card>
          ) : (
            <div className="space-y-4">
              {filteredSlices.map((slice) => (
                <Card key={slice.slice_id}>
                  <CardHeader className="border-b border-border/60 pb-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <CardTitle className="text-base font-semibold">
                          {slice.slice_label}{" "}
                          <span className="font-mono text-xs font-normal text-muted-foreground">
                            ({slice.slice_id})
                          </span>
                        </CardTitle>
                        <CardDescription className="mt-0.5 text-xs">
                          {slice.description}
                        </CardDescription>
                      </div>
                      <span className="text-xs font-medium text-muted-foreground">
                        {slice.tools.length} {slice.tools.length === 1 ? "tool" : "tools"}
                      </span>
                    </div>
                  </CardHeader>
                  <CardContent className="divide-y divide-border/60 p-0">
                    {slice.tools.map((tool) => {
                      const props = tool.inputSchema?.properties || {};
                      const requiredList = tool.inputSchema?.required || [];
                      const propNames = Object.keys(props);
                      const isWrite = tool.required_scope === "write";
                      return (
                        <div
                          key={tool.name}
                          className="flex flex-col justify-between gap-4 p-4 sm:flex-row sm:items-center"
                        >
                          <div className="space-y-1.5">
                            <div className="flex flex-wrap items-center gap-2">
                              <code className="rounded bg-muted px-2 py-0.5 font-mono text-xs font-semibold text-foreground">
                                {tool.name}
                              </code>
                              <span
                                className={`inline-flex items-center rounded px-2 py-0.5 text-[11px] font-medium ${
                                  isWrite
                                    ? "bg-amber-500/10 text-amber-600 dark:text-amber-400"
                                    : "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                                }`}
                              >
                                escopo: {tool.required_scope}
                              </span>
                            </div>
                            <p className="text-sm text-muted-foreground">{tool.description}</p>
                            {propNames.length > 0 && (
                              <div className="flex flex-wrap items-center gap-1.5 pt-1">
                                <span className="text-[11px] text-muted-foreground">
                                  Parâmetros:
                                </span>
                                {propNames.map((pName) => {
                                  const isReq = requiredList.includes(pName);
                                  return (
                                    <span
                                      key={pName}
                                      className="rounded border border-border bg-background px-1.5 py-0.5 font-mono text-[11px] text-foreground"
                                    >
                                      {pName}
                                      {isReq ? "*" : ""}
                                    </span>
                                  );
                                })}
                              </div>
                            )}
                          </div>
                          <div className="flex shrink-0 items-center gap-2">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => handleSelectToolForPlayground(tool)}
                              className="gap-1.5"
                            >
                              <IconPlayerPlay className="h-3.5 w-3.5" />
                              Testar Tool
                            </Button>
                          </div>
                        </div>
                      );
                    })}
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </div>
      )}

      {/* ABA 2: PLAYGROUND INTERATIVO JSON-RPC 2.0 */}
      {activeTab === "playground" && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <Card className="lg:col-span-5">
            <CardHeader className="border-b border-border/60 pb-3">
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle className="text-base">Executar Tool MCP</CardTitle>
                  <CardDescription className="text-xs">
                    Simule uma chamada real <code className="font-mono">tools/call</code> no Workspace ativo.
                  </CardDescription>
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    if (!rawJsonMode) {
                      setRawJsonInput(JSON.stringify(formValues, null, 2));
                    } else {
                      try {
                        setFormValues(JSON.parse(rawJsonInput || "{}"));
                      } catch {
                        // mantém formValues atual
                      }
                    }
                    setRawJsonMode(!rawJsonMode);
                  }}
                  className="gap-1 text-xs"
                >
                  <IconCode className="h-3.5 w-3.5" />
                  {rawJsonMode ? "Modo Formulário" : "Modo JSON"}
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-4 pt-4">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-foreground">
                  Ferramenta (Tool)
                </label>
                <SearchableSelect
                  options={toolSelectOptions}
                  value={selectedTool?.name || ""}
                  onChange={(val: string) => {
                    const found = catalog?.tools.find((t) => t.name === val);
                    if (found) {
                      setSelectedToolName(found.name);
                      initToolArguments(found);
                    }
                  }}
                  placeholder="Selecione uma tool..."
                />
              </div>

              {selectedTool && (
                <div className="rounded-md border border-border/70 bg-muted/30 p-3 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-foreground">
                      Fatia: {selectedTool.slice_label}
                    </span>
                    <span className="font-mono text-[11px] text-muted-foreground">
                      escopo: {selectedTool.required_scope}
                    </span>
                  </div>
                  <p className="mt-1 text-muted-foreground">{selectedTool.description}</p>
                </div>
              )}

              {rawJsonMode ? (
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-foreground">
                    Argumentos JSON (<code className="font-mono">params.arguments</code>)
                  </label>
                  <textarea
                    rows={8}
                    value={rawJsonInput}
                    onChange={(e) => setRawJsonInput(e.target.value)}
                    className="w-full rounded-md border border-input bg-background p-3 font-mono text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                  />
                </div>
              ) : (
                <div className="space-y-3">
                  {Object.entries(selectedTool?.inputSchema?.properties || {}).length === 0 ? (
                    <p className="text-xs text-muted-foreground">
                      Esta ferramenta não requer parâmetros de entrada.
                    </p>
                  ) : (
                    Object.entries(selectedTool?.inputSchema?.properties || {}).map(
                      ([propName, spec]: [string, any]) => {
                        const isRequired = (
                          selectedTool?.inputSchema?.required || []
                        ).includes(propName);
                        const propType = spec?.type || "string";
                        const enumValues: string[] | undefined = spec?.enum;

                        return (
                          <div key={propName} className="space-y-1">
                            <label className="flex items-center justify-between text-xs font-medium text-foreground">
                              <span>
                                <code className="font-mono">{propName}</code>
                                {isRequired && (
                                  <span className="ml-1 text-destructive">*</span>
                                )}
                              </span>
                              <span className="font-mono text-[10px] text-muted-foreground">
                                {propType}
                              </span>
                            </label>
                            {enumValues ? (
                              <SearchableSelect
                                options={[
                                  { value: "", label: "(Opcional / Padrão)" },
                                  ...enumValues.map((ev) => ({ value: ev, label: ev })),
                                ]}
                                value={String(formValues[propName] ?? "")}
                                onChange={(val: string) =>
                                  setFormValues((prev) => ({
                                    ...prev,
                                    [propName]: val || undefined,
                                  }))
                                }
                                placeholder={`Selecione ${propName}...`}
                              />
                            ) : propType === "boolean" ? (
                              <SearchableSelect
                                options={[
                                  { value: "false", label: "false (Não)" },
                                  { value: "true", label: "true (Sim)" },
                                ]}
                                value={String(Boolean(formValues[propName]))}
                                onChange={(val: string) =>
                                  setFormValues((prev) => ({
                                    ...prev,
                                    [propName]: val === "true",
                                  }))
                                }
                              />
                            ) : (
                              <ClearableInput
                                type={
                                  propType === "integer" || propType === "number"
                                    ? "number"
                                    : "text"
                                }
                                placeholder={spec?.description || propName}
                                value={String(formValues[propName] ?? "")}
                                onChange={(e) => {
                                  const rawVal = e.target.value;
                                  const parsedVal =
                                    propType === "integer"
                                      ? rawVal === ""
                                        ? ""
                                        : parseInt(rawVal, 10)
                                      : propType === "number"
                                        ? rawVal === ""
                                          ? ""
                                          : parseFloat(rawVal)
                                        : rawVal;
                                  setFormValues((prev) => ({
                                    ...prev,
                                    [propName]: parsedVal,
                                  }));
                                }}
                                onClear={() =>
                                  setFormValues((prev) => ({
                                    ...prev,
                                    [propName]: "",
                                  }))
                                }
                              />
                            )}
                            {spec?.description && (
                              <p className="text-[11px] text-muted-foreground">
                                {spec.description}
                              </p>
                            )}
                          </div>
                        );
                      }
                    )
                  )}
                </div>
              )}

              <Button
                onClick={() => void handleExecuteTool()}
                disabled={executing || !selectedTool}
                className="w-full gap-1.5"
              >
                <IconPlayerPlay className="h-4 w-4" />
                {executing ? "Executando no Barramento MCP..." : "Executar Tool (JSON-RPC 2.0)"}
              </Button>
            </CardContent>
          </Card>

          <Card className="lg:col-span-7">
            <CardHeader className="border-b border-border/60 pb-3">
              <div className="flex items-center justify-between">
                <div>
                  <CardTitle className="text-base">Resposta do Servidor MCP</CardTitle>
                  <CardDescription className="text-xs">
                    Envelope JSON-RPC 2.0 e payload retornado pela fatia vertical.
                  </CardDescription>
                </div>
                {execResult && (
                  <div className="flex items-center gap-2">
                    <span
                      className={`inline-flex items-center rounded px-2 py-0.5 text-xs font-medium ${
                        execResult.is_error
                          ? "bg-destructive/15 text-destructive"
                          : "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                      }`}
                    >
                      {execResult.is_error ? "Erro" : "Sucesso"} · {execResult.duration_ms} ms
                    </span>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        handleCopy(
                          "exec-output",
                          JSON.stringify(
                            execResult.parsed_json ?? execResult.content,
                            null,
                            2
                          )
                        )
                      }
                      className="gap-1 text-xs"
                    >
                      {copiedId === "exec-output" ? (
                        <IconCheck className="h-3.5 w-3.5 text-emerald-500" />
                      ) : (
                        <IconCopy className="h-3.5 w-3.5" />
                      )}
                      Copiar
                    </Button>
                  </div>
                )}
              </div>
            </CardHeader>
            <CardContent className="p-4">
              {execError && (
                <div className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive">
                  {execError}
                </div>
              )}
              {!execResult && !execError ? (
                <EmptyState
                  icon={<IconTerminal2 className="h-6 w-6" />}
                  title="Aguardando execução"
                  description="Selecione uma tool à esquerda, preencha os argumentos opcionais e clique em Executar Tool."
                />
              ) : (
                execResult && (
                  <pre className="max-h-[520px] overflow-auto rounded-lg border border-border bg-muted/40 p-4 font-mono text-xs text-foreground">
                    {JSON.stringify(
                      execResult.parsed_json ?? execResult.content,
                      null,
                      2
                    )}
                  </pre>
                )
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* ABA 3: CONECTAR AGENTES (ANTIGRAVITY, HERMES, CLAUDE CODE, OPENAI CODEX, HTTP) */}
      {activeTab === "connect" && (
        <div className="space-y-6">
          <Card>
            <CardHeader className="border-b border-border/60 pb-3">
              <CardTitle className="text-base">
                1. Credencial de Agente (Chave de API com Escopo MCP)
              </CardTitle>
              <CardDescription className="text-xs">
                Gere uma Chave de API exclusiva para o seu agente autônomo autenticar no endpoint{" "}
                <code className="font-mono">{endpointUrl}</code>.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4 pt-4">
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3 md:items-end">
                <div>
                  <label className="mb-1 block text-xs font-medium text-foreground">
                    Nome da Chave
                  </label>
                  <ClearableInput
                    value={newKeyName}
                    onChange={(e) => setNewKeyName(e.target.value)}
                    onClear={() => setNewKeyName("")}
                    placeholder="Ex: Xará (Muse)"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-foreground">
                    Permissão do Agente
                  </label>
                  <SearchableSelect
                    options={[
                      {
                        value: "read_only",
                        label: "Somente Leitura (read)",
                        subtitle: "Bloqueia qualquer tool de mutação",
                      },
                      {
                        value: "read_write",
                        label: "Leitura + Escrita (read, write)",
                        subtitle: "Permite consultar e executar ações nas fatias",
                      },
                    ]}
                    value={newKeyScopeMode}
                    onChange={handleGlobalScopeModeChange}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-foreground">
                    Escopo de Fatias
                  </label>
                  <SearchableSelect
                    options={[
                      {
                        value: "all",
                        label: "Todas as fatias",
                        subtitle: "Acesso às fatias ativas do workspace",
                      },
                      {
                        value: "selected",
                        label: "Fatias selecionadas",
                        subtitle: "Escopo granular (ex: financas:read)",
                      },
                    ]}
                    value={newKeySliceMode}
                    onChange={(val: string) =>
                      setNewKeySliceMode(val === "selected" ? "selected" : "all")
                    }
                  />
                </div>
              </div>

              {newKeySliceMode === "selected" && catalog && (
                <div className="space-y-3 rounded-lg border border-border bg-muted/30 p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-medium text-foreground">
                      Fatias autorizadas ({selectedKeySlices.length}) — permissão individual por fatia
                    </span>
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="h-7 text-xs"
                        onClick={applyXaraPreset}
                      >
                        Xará (Muse) — Leitura Negócio + DevTasks
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="h-7 text-xs"
                        onClick={() => setSelectedKeySlices([])}
                      >
                        Limpar
                      </Button>
                    </div>
                  </div>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 md:grid-cols-3">
                    {catalog.slices.map((slice) => {
                      const checked = selectedKeySlices.includes(slice.slice_id);
                      const sliceModeValue =
                        sliceAccessMap[slice.slice_id] ??
                        (newKeyScopeMode === "read_only" ? "read" : "read_write");
                      return (
                        <div
                          key={slice.slice_id}
                          className="flex items-center justify-between gap-2 rounded border border-border/70 bg-background px-2.5 py-1.5 text-xs"
                        >
                          <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleKeySlice(slice.slice_id)}
                              className="h-3.5 w-3.5 shrink-0 rounded border-border accent-primary"
                            />
                            <span className="truncate">{slice.slice_label}</span>
                          </label>
                          {checked && (
                            <div className="flex shrink-0 items-center rounded border border-border bg-muted/40 p-0.5 text-[11px]">
                              <button
                                type="button"
                                onClick={() => setKeySliceAccess(slice.slice_id, "read")}
                                className={`rounded px-1.5 py-0.5 transition-colors ${
                                  sliceModeValue === "read"
                                    ? "bg-background font-medium text-foreground shadow-xs"
                                    : "text-muted-foreground hover:text-foreground"
                                }`}
                              >
                                Leitura
                              </button>
                              <button
                                type="button"
                                onClick={() => setKeySliceAccess(slice.slice_id, "read_write")}
                                className={`rounded px-1.5 py-0.5 transition-colors ${
                                  sliceModeValue === "read_write"
                                    ? "bg-primary font-medium text-primary-foreground shadow-xs"
                                    : "text-muted-foreground hover:text-foreground"
                                }`}
                              >
                                Leitura + Escrita
                              </button>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              <div className="flex flex-wrap items-center gap-3">
                <Button
                  onClick={() => void handleGenerateMcpApiKey()}
                  disabled={generatingKey}
                  className="gap-1.5"
                >
                  <IconKey className="h-4 w-4" />
                  {generatingKey ? "Gerando Chave..." : "Gerar Chave de API para Agente"}
                </Button>
                {execError && (
                  <span className="text-xs font-medium text-destructive">{execError}</span>
                )}
              </div>

              {generatedRawKey && (
                <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-xs font-semibold text-emerald-700 dark:text-emerald-300">
                        Chave de API gerada com sucesso (copie agora — exibida uma única vez):
                      </p>
                      <code className="mt-1 block font-mono text-xs text-foreground">
                        {generatedRawKey}
                      </code>
                    </div>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => handleCopy("raw-key", generatedRawKey)}
                      className="gap-1.5"
                    >
                      {copiedId === "raw-key" ? (
                        <IconCheck className="h-3.5 w-3.5 text-emerald-500" />
                      ) : (
                        <IconCopy className="h-3.5 w-3.5" />
                      )}
                      Copiar Chave
                    </Button>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader className="border-b border-border/60 pb-3">
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="text-base">
                      2. Antigravity & Hermes Agent (Bridge stdio)
                    </CardTitle>
                    <CardDescription className="text-xs">
                      Configuração para <code className="font-mono">~/.gemini/config/mcp_config.json</code> e{" "}
                      <code className="font-mono">~/.hermes/config.yaml</code>
                    </CardDescription>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => handleCopy("agy-snippet", agyBridgeSnippet)}
                    className="gap-1.5 text-xs"
                  >
                    {copiedId === "agy-snippet" ? (
                      <IconCheck className="h-3.5 w-3.5 text-emerald-500" />
                    ) : (
                      <IconCopy className="h-3.5 w-3.5" />
                    )}
                    Copiar JSON
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="p-4">
                <pre className="overflow-x-auto rounded-lg border border-border bg-muted/40 p-3 font-mono text-xs text-foreground">
                  {agyBridgeSnippet}
                </pre>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="border-b border-border/60 pb-3">
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="text-base">
                      3. Claude Code CLI (claude mcp add / ~/.claude.json)
                    </CardTitle>
                    <CardDescription className="text-xs">
                      Registre no escopo global <code className="font-mono">user</code> ou no{" "}
                      <code className="font-mono">.mcp.json</code> do projeto.
                    </CardDescription>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => handleCopy("claude-snippet", claudeCliSnippet)}
                    className="gap-1.5 text-xs"
                  >
                    {copiedId === "claude-snippet" ? (
                      <IconCheck className="h-3.5 w-3.5 text-emerald-500" />
                    ) : (
                      <IconCopy className="h-3.5 w-3.5" />
                    )}
                    Copiar Comando
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="p-4">
                <pre className="overflow-x-auto rounded-lg border border-border bg-muted/40 p-3 font-mono text-xs text-foreground">
                  {claudeCliSnippet}
                </pre>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="border-b border-border/60 pb-3">
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="text-base">
                      4. OpenAI Codex CLI (codex mcp add / ~/.codex/config.toml)
                    </CardTitle>
                    <CardDescription className="text-xs">
                      Registra globalmente o barramento SoftForge no{" "}
                      <code className="font-mono">~/.codex/config.toml</code>.
                    </CardDescription>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => handleCopy("codex-snippet", codexCliSnippet)}
                    className="gap-1.5 text-xs"
                  >
                    {copiedId === "codex-snippet" ? (
                      <IconCheck className="h-3.5 w-3.5 text-emerald-500" />
                    ) : (
                      <IconCopy className="h-3.5 w-3.5" />
                    )}
                    Copiar Comando
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="p-4">
                <pre className="overflow-x-auto rounded-lg border border-border bg-muted/40 p-3 font-mono text-xs text-foreground">
                  {codexCliSnippet}
                </pre>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="border-b border-border/60 pb-3">
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="text-base">
                      5. OpenCode CLI (opencode mcp add / ~/.config/opencode/opencode.json)
                    </CardTitle>
                    <CardDescription className="text-xs">
                      Registra globalmente o barramento SoftForge no{" "}
                      <code className="font-mono">~/.config/opencode/opencode.json</code> (schema v2 <code className="font-mono">mcp.servers</code>).
                    </CardDescription>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => handleCopy("opencode-snippet", openCodeCliSnippet)}
                    className="gap-1.5 text-xs"
                  >
                    {copiedId === "opencode-snippet" ? (
                      <IconCheck className="h-3.5 w-3.5 text-emerald-500" />
                    ) : (
                      <IconCopy className="h-3.5 w-3.5" />
                    )}
                    Copiar Comando
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="p-4">
                <pre className="overflow-x-auto rounded-lg border border-border bg-muted/40 p-3 font-mono text-xs text-foreground">
                  {openCodeCliSnippet}
                </pre>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="border-b border-border/60 pb-3">
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="text-base">
                      6. Muse / Xará (Streamable HTTP — Credencial Única)
                    </CardTitle>
                    <CardDescription className="text-xs">
                      Workspace derivado automaticamente da chave (sem necessidade de{" "}
                      <code className="font-mono">X-Workspace-Id</code>).
                    </CardDescription>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => handleCopy("muse-snippet", museSnippet)}
                    className="gap-1.5 text-xs"
                  >
                    {copiedId === "muse-snippet" ? (
                      <IconCheck className="h-3.5 w-3.5 text-emerald-500" />
                    ) : (
                      <IconCopy className="h-3.5 w-3.5" />
                    )}
                    Copiar Config
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="p-4">
                <pre className="overflow-x-auto rounded-lg border border-border bg-muted/40 p-3 font-mono text-xs text-foreground">
                  {museSnippet}
                </pre>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="border-b border-border/60 pb-3">
                <div className="flex items-center justify-between">
                  <div>
                    <CardTitle className="text-base">
                      7. Chamada Direta HTTP JSON-RPC 2.0 (cURL / M2M)
                    </CardTitle>
                    <CardDescription className="text-xs">
                      Qualquer agente externo pode invocar <code className="font-mono">POST /api/v1/mcp</code> com{" "}
                      <code className="font-mono">Authorization: Bearer</code> via HTTPS ({" "}
                      <code className="font-mono">X-API-Key</code> mantido apenas para compatibilidade legada).
                    </CardDescription>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => handleCopy("curl-snippet", curlSnippet)}
                    className="gap-1.5 text-xs"
                  >
                    {copiedId === "curl-snippet" ? (
                      <IconCheck className="h-3.5 w-3.5 text-emerald-500" />
                    ) : (
                      <IconCopy className="h-3.5 w-3.5" />
                    )}
                    Copiar cURL
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="p-4">
                <pre className="overflow-x-auto rounded-lg border border-border bg-muted/40 p-3 font-mono text-xs text-foreground">
                  {curlSnippet}
                </pre>
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
export default McpServerView;
