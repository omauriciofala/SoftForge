import React, { useEffect, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard } from "@/components/ui/data-table-card";
import { Input } from "@/components/ui/input";
import { ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { IconAlertTriangle, IconCheck, IconCopy } from "@tabler/icons-react";

const AVAILABLE_MCP_SLICES: Array<{ id: string; label: string }> = [
  { id: "financas", label: "Finanças" },
  { id: "conversa", label: "Conversa / CRM" },
  { id: "pessoas", label: "Pessoas" },
  { id: "tickets", label: "Tickets" },
  { id: "suprimentos", label: "Suprimentos" },
  { id: "projects", label: "Projetos" },
  { id: "knowledge", label: "Conhecimento" },
  { id: "docs", label: "Docs" },
  { id: "skills", label: "Skills" },
  { id: "storage", label: "Drive / Storage" },
  { id: "workspaces", label: "Workspaces" },
  { id: "audit", label: "Auditoria" },
  { id: "dev_tasks", label: "DevTasks" },
  { id: "webmail", label: "Webmail" },
];

interface ApiKeyItem {
  id: string;
  name: string;
  key_prefix: string;
  scopes: string[];
  expires_at?: string;
  last_used_at?: string;
  is_revoked: boolean;
  created_at: string;
}

interface ApiKeyListResponse {
  items: ApiKeyItem[];
  total: number;
}

interface NewKeyCreated {
  id: string;
  name: string;
  raw_key: string;
  key_prefix: string;
  scopes?: string[];
}

export const ApiKeysView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const [keys, setKeys] = useState<ApiKeyItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [isCreating, setIsCreating] = useState(false);
  const [newKeyName, setNewKeyName] = useState("");
  const [accessMode, setAccessMode] = useState<"read" | "read_write">("read");
  const [sliceMode, setSliceMode] = useState<"all" | "selected">("all");
  const [selectedSlices, setSelectedSlices] = useState<string[]>([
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
  const [expiresInDays, setExpiresInDays] = useState<string>("none");
  const [createError, setCreateError] = useState<string | null>(null);
  const [createdKeyData, setCreatedKeyData] = useState<NewKeyCreated | null>(null);
  const [copied, setCopied] = useState(false);

  const fetchKeys = async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<ApiKeyListResponse | ApiKeyItem[]>(
        `/api/v1/workspaces/${activeWorkspace.id}/api-keys`
      );
      if (Array.isArray(res.data)) {
        setKeys(res.data);
      } else if (res.data && Array.isArray((res.data as ApiKeyListResponse).items)) {
        setKeys((res.data as ApiKeyListResponse).items);
      } else {
        setKeys([]);
      }
    } catch (err) {
      console.error("Erro ao carregar chaves de API:", err);
      setKeys([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchKeys();
  }, [activeWorkspace?.id]);

  const toggleSlice = (sliceId: string) => {
    setSelectedSlices((prev) => {
      if (prev.includes(sliceId)) {
        return prev.filter((item) => item !== sliceId);
      }
      setSliceAccessMap((mapPrev) => ({
        ...mapPrev,
        [sliceId]: mapPrev[sliceId] ?? accessMode,
      }));
      return [...prev, sliceId];
    });
  };

  const setSliceAccess = (sliceId: string, mode: "read" | "read_write") => {
    setSliceAccessMap((prev) => ({ ...prev, [sliceId]: mode }));
  };

  const applyXaraPreset = () => {
    if (!newKeyName.trim()) {
      setNewKeyName("Xará (Muse)");
    }
    setSliceMode("selected");
    setAccessMode("read_write");
    setSelectedSlices(["financas", "conversa", "pessoas", "dev_tasks"]);
    setSliceAccessMap({
      financas: "read",
      conversa: "read",
      pessoas: "read",
      dev_tasks: "read_write",
    });
  };

  const handleGlobalAccessModeChange = (val: string) => {
    const next: "read" | "read_write" = val === "read_write" ? "read_write" : "read";
    setAccessMode(next);
    setSliceAccessMap((prev) => {
      const updated = { ...prev };
      selectedSlices.forEach((sliceId) => {
        updated[sliceId] = next;
      });
      return updated;
    });
  };

  const resolveScopesPayload = (): string[] => {
    if (sliceMode === "all") {
      return accessMode === "read" ? ["read"] : ["read", "write"];
    }
    const result: string[] = [];
    selectedSlices.forEach((sliceId) => {
      const mode = sliceAccessMap[sliceId] ?? accessMode;
      result.push(`${sliceId}:read`);
      if (mode === "read_write") {
        result.push(`${sliceId}:write`);
      }
    });
    return result;
  };

  const handleCreateKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !newKeyName.trim()) return;
    setCreateError(null);

    const scopes = resolveScopesPayload();
    if (scopes.length === 0) {
      setCreateError("Selecione ao menos uma fatia ou escolha 'Todas as fatias'.");
      return;
    }

    const parsedDays = expiresInDays === "none" ? null : Number(expiresInDays);

    try {
      const res = await AXIOS_INSTANCE.post<NewKeyCreated>(
        `/api/v1/workspaces/${activeWorkspace.id}/api-keys`,
        {
          name: newKeyName.trim(),
          scopes,
          expires_in_days: Number.isFinite(parsedDays) && parsedDays ? parsedDays : null,
        }
      );
      setCreatedKeyData(res.data);
      setNewKeyName("");
      setIsCreating(false);
      fetchKeys();
    } catch (err) {
      console.error("Erro ao gerar chave de API:", err);
      setCreateError("Não foi possível gerar a chave de API.");
    }
  };

  const handleRevokeKey = async (keyId: string) => {
    if (!activeWorkspace) return;
    if (!confirm("Revogar esta chave de API imediatamente? Essa ação não pode ser desfeita.")) return;

    try {
      await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${activeWorkspace.id}/api-keys/${keyId}`);
      fetchKeys();
    } catch (err) {
      console.error(err);
    }
  };

  const copyRawKey = () => {
    if (createdKeyData?.raw_key) {
      navigator.clipboard.writeText(createdKeyData.raw_key);
      setCopied(true);
      setTimeout(() => setCopied(false), 3000);
    }
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Chaves de API & Tokens PAT"
        subtitle="Credenciais de acesso para integrações e agentes."
        actions={<ColumnSelector />}
        primaryActionLabel="Gerar Chave de API"
        onPrimaryAction={() => setIsCreating(!isCreating)}
      />

      {/* Alerta de Chave Recém-Criada */}
      {createdKeyData && (
        <Card className="border-yellow-500/50 bg-yellow-500/10 shadow-md">
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between">
              <CardTitle className="text-base flex items-center gap-2 text-yellow-700 dark:text-yellow-400">
                <IconAlertTriangle className="h-5 w-5" />
                Guarde sua Chave de API Agora
              </CardTitle>
              <Button variant="ghost" size="sm" onClick={() => setCreatedKeyData(null)}>
                Entendido
              </Button>
            </div>
            <CardDescription className="text-xs">
              Por motivos de segurança com hash SHA-256 no banco, esta chave <strong>não será exibida novamente</strong>.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            <div className="flex gap-2">
              <input
                type="text"
                readOnly
                value={createdKeyData.raw_key}
                className="w-full font-mono text-xs bg-background border rounded px-3 py-2 select-all"
              />
              <Button onClick={copyRawKey} variant="default" className="shrink-0 gap-1.5">
                {copied ? <IconCheck className="h-4 w-4 text-green-300" /> : <IconCopy className="h-4 w-4" />}
                {copied ? "Copiado!" : "Copiar Chave"}
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {isCreating && (
        <Card className="border-primary/40 bg-card/60 backdrop-blur">
          <CardHeader>
            <CardTitle className="text-lg">Gerar Nova Chave de Acesso</CardTitle>
            <CardDescription>
              As chaves concedem acesso total ou granular à API do tenant no cabeçalho <code>Authorization: Bearer &lt;key&gt;</code>.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreateKey} className="space-y-4 max-w-2xl">
              <div>
                <label className="text-xs font-medium text-foreground">Nome Identificador</label>
                <Input
                  placeholder="Ex: Xará (Muse)"
                  value={newKeyName}
                  onChange={(e) => setNewKeyName(e.target.value)}
                  required
                  className="mt-1"
                />
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-foreground">
                    Nível de Acesso
                  </label>
                  <SearchableSelect
                    options={[
                      {
                        value: "read",
                        label: "Somente Leitura",
                        subtitle: "Bloqueia qualquer operação de escrita",
                      },
                      {
                        value: "read_write",
                        label: "Leitura + Escrita",
                        subtitle: "Permite consultas e ações",
                      },
                    ]}
                    value={accessMode}
                    onChange={handleGlobalAccessModeChange}
                  />
                </div>

                <div>
                  <label className="mb-1 block text-xs font-medium text-foreground">
                    Abrangência de Fatias
                  </label>
                  <SearchableSelect
                    options={[
                      {
                        value: "all",
                        label: "Todas as fatias",
                        subtitle: "Escopo global no workspace",
                      },
                      {
                        value: "selected",
                        label: "Fatias específicas",
                        subtitle: "Restringe por módulo (ex: finanças)",
                      },
                    ]}
                    value={sliceMode}
                    onChange={(val: string) =>
                      setSliceMode(val === "selected" ? "selected" : "all")
                    }
                  />
                </div>

                <div>
                  <label className="mb-1 block text-xs font-medium text-foreground">
                    Validade
                  </label>
                  <SearchableSelect
                    options={[
                      { value: "none", label: "Sem expiração", subtitle: "Revogue quando quiser" },
                      { value: "30", label: "30 dias", subtitle: "Expira automaticamente" },
                      { value: "90", label: "90 dias", subtitle: "Expira automaticamente" },
                      { value: "365", label: "365 dias", subtitle: "Expira automaticamente" },
                    ]}
                    value={expiresInDays}
                    onChange={(val: string) => setExpiresInDays(val || "none")}
                  />
                </div>
              </div>

              {sliceMode === "selected" && (
                <div className="space-y-3 rounded-lg border border-border bg-muted/30 p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-medium text-foreground">
                      Fatias autorizadas ({selectedSlices.length}) — permissão individual por fatia
                    </span>
                    <div className="flex flex-wrap gap-2">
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
                        onClick={() => setSelectedSlices([])}
                      >
                        Limpar
                      </Button>
                    </div>
                  </div>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {AVAILABLE_MCP_SLICES.map((slice) => {
                      const checked = selectedSlices.includes(slice.id);
                      const sliceModeValue = sliceAccessMap[slice.id] ?? accessMode;
                      return (
                        <div
                          key={slice.id}
                          className="flex items-center justify-between gap-2 rounded border border-border/70 bg-background px-2.5 py-1.5 text-xs"
                        >
                          <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleSlice(slice.id)}
                              className="h-3.5 w-3.5 shrink-0 rounded border-border accent-primary"
                            />
                            <span className="truncate">{slice.label}</span>
                          </label>
                          {checked && (
                            <div className="flex shrink-0 items-center rounded border border-border bg-muted/40 p-0.5 text-[11px]">
                              <button
                                type="button"
                                onClick={() => setSliceAccess(slice.id, "read")}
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
                                onClick={() => setSliceAccess(slice.id, "read_write")}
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

              {createError && (
                <p className="text-xs font-medium text-destructive">{createError}</p>
              )}

              <div className="flex gap-2">
                <Button type="submit">Gerar Chave</Button>
                <Button type="button" variant="outline" onClick={() => setIsCreating(false)}>
                  Cancelar
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <DataTableCard>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-muted/50 border-b text-muted-foreground uppercase font-semibold text-[11px]">
              <tr>
                <th className="py-3 px-4">Nome</th>
                <th className="py-3 px-4">Prefixo Mascarado</th>
                <th className="py-3 px-4">Escopos</th>
                <th className="py-3 px-4">Criada em</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4 text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {loading ? (
                <tr>
                  <td colSpan={6} className="text-center py-12">
                    <div className="h-6 w-6 animate-spin rounded-full border-2 border-primary border-t-transparent mx-auto" />
                  </td>
                </tr>
              ) : !Array.isArray(keys) || keys.length === 0 ? (
                <tr>
                  <td colSpan={6} className="text-center py-12 text-muted-foreground">
                    Nenhuma chave de API gerada.
                  </td>
                </tr>
              ) : (
                keys.map((k) => (
                  <tr key={k.id} className="hover:bg-muted/20 transition-colors">
                    <td className="py-3 px-4 font-semibold text-foreground">{k.name}</td>
                    <td className="py-3 px-4 font-mono text-muted-foreground">
                      {k.key_prefix}...••••••••
                    </td>
                    <td className="py-3 px-4">
                      <div className="flex gap-1">
                        {Array.isArray(k.scopes) && k.scopes.map((s) => (
                          <Badge key={s} variant="outline" className="text-[10px]">
                            {s}
                          </Badge>
                        ))}
                      </div>
                    </td>
                    <td className="py-3 px-4 text-muted-foreground">
                      {new Date(k.created_at).toLocaleDateString()}
                    </td>
                    <td className="py-3 px-4">
                      <Badge
                        variant={k.is_revoked ? "destructive" : "secondary"}
                        className="text-[10px]"
                      >
                        {k.is_revoked ? "Revogada" : "Ativa"}
                      </Badge>
                    </td>
                    <td className="py-3 px-4 text-right">
                      {!k.is_revoked && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => handleRevokeKey(k.id)}
                          className="h-7 text-xs text-destructive hover:bg-destructive/10"
                        >
                          Revogar
                        </Button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </DataTableCard>
    </div>
  );
};
