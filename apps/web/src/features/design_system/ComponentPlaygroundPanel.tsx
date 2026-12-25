import React, { useEffect, useMemo, useState } from "react";
import {
  IconCheck,
  IconCode,
  IconComponents,
  IconCubePlus,
  IconDeviceFloppy,
  IconEye,
  IconFingerprint,
  IconLayersSubtract,
  IconSparkles,
} from "@tabler/icons-react";
import registryData from "@/components/ui/registry.json";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { KpiCard } from "@/components/ui/kpi-card";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { StatusBadge } from "@/components/ui/status-badge";
import { Switch } from "@/components/ui/switch";

interface RegistryPreset {
  id: string;
  name: string;
  props: Record<string, string | boolean | number>;
}

interface RegistryComponentEntry {
  name: string;
  file: string;
  importPath: string;
  category: string;
  version: string;
  sha256: string;
  enforced: boolean;
  replacesHtmlTags: string[];
  description: string;
  editableProps: Record<string, string | string[]>;
  presets: RegistryPreset[];
}

interface CompositeBlockEntry {
  slug: string;
  name: string;
  category: string;
  description: string;
  nodes: Array<{
    component: string;
    colSpan: number;
    props: Record<string, unknown>;
  }>;
}

const DEMO_OPTIONS: SearchableOption[] = [
  { value: "ativo", label: "Ativo", subtitle: "Em operação" },
  { value: "pendente", label: "Pendente", subtitle: "Aguardando revisão" },
  { value: "critico", label: "Crítico", subtitle: "Prioridade máxima" },
];

function buildInitialProps(comp: RegistryComponentEntry): Record<string, string | boolean> {
  const firstPreset = comp.presets[0]?.props || {};
  const result: Record<string, string | boolean> = {
    label: String(firstPreset.label ?? comp.name),
  };
  for (const [propName, schema] of Object.entries(comp.editableProps)) {
    if (firstPreset[propName] !== undefined) {
      result[propName] =
        typeof firstPreset[propName] === "boolean"
          ? Boolean(firstPreset[propName])
          : String(firstPreset[propName]);
    } else if (schema === "boolean") {
      result[propName] = false;
    } else if (Array.isArray(schema)) {
      result[propName] = schema[0] || "";
    } else {
      result[propName] =
        propName === "placeholder"
          ? "Digite aqui..."
          : propName === "value"
            ? "94%"
            : propName === "title"
              ? "Título de exemplo"
              : propName === "subtitle"
                ? "Resumo curto"
                : "";
    }
  }
  return result;
}

export const ComponentPlaygroundPanel: React.FC = () => {
  const [components, setComponents] = useState<RegistryComponentEntry[]>(
    () => (registryData.components || []) as unknown as RegistryComponentEntry[]
  );
  const [compositeBlocks, setCompositeBlocks] = useState<CompositeBlockEntry[]>(
    () => (registryData.compositeBlocks || []) as unknown as CompositeBlockEntry[]
  );
  const [selectedName, setSelectedName] = useState<string>(
    () => components[0]?.name || "Button"
  );
  const [activeTab, setActiveTab] = useState<"visual" | "code">("visual");
  const [propValues, setPropValues] = useState<Record<string, string | boolean>>(() =>
    components[0] ? buildInitialProps(components[0]) : {}
  );
  const [demoInputVal, setDemoInputVal] = useState("Registro SF-2026");
  const [demoSelectVal, setDemoSelectVal] = useState("ativo");
  const [demoSwitchVal, setDemoSwitchVal] = useState(true);

  const [presetName, setPresetName] = useState("");
  const [blockName, setBlockName] = useState("");
  const [savingPreset, setSavingPreset] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "success" | "error"; text: string } | null>(
    null
  );

  // Aba opcional de edição ao vivo (.tsx)
  const [sourceCode, setSourceCode] = useState("");
  const [sourceLoading, setSourceLoading] = useState(false);
  const [sourceReadOnlyReason, setSourceReadOnlyReason] = useState<string | null>(null);
  const [savingSource, setSavingSource] = useState(false);

  const selectedComp = useMemo(
    () => components.find((c) => c.name === selectedName) || components[0],
    [components, selectedName]
  );

  const handleSelectComponent = (name: string) => {
    setSelectedName(name);
    const next = components.find((c) => c.name === name);
    if (next) {
      setPropValues(buildInitialProps(next));
    }
    setFeedback(null);
  };

  useEffect(() => {
    if (activeTab !== "code" || !selectedComp) return;
    let cancelled = false;
    setSourceLoading(true);
    setSourceReadOnlyReason(null);
    AXIOS_INSTANCE.get<{ ok: boolean; file: string; content: string; sha256: string }>(
      "/api/v1/design-mode/component-source",
      { params: { file: selectedComp.file } }
    )
      .then((res) => {
        if (!cancelled) {
          setSourceCode(res.data.content || "");
        }
      })
      .catch(() => {
        if (!cancelled) {
          setSourceCode(
            `// Edição .tsx ao vivo disponível apenas em ambiente dev.\n// Arquivo: apps/web/${selectedComp.file}\n// Hash SHA-256: ${selectedComp.sha256}`
          );
          setSourceReadOnlyReason(
            "Ponte dev indisponível neste ambiente. Modo somente leitura ativo."
          );
        }
      })
      .finally(() => {
        if (!cancelled) setSourceLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeTab, selectedComp]);

  const handleApplyPreset = (preset: RegistryPreset) => {
    setPropValues((prev) => {
      const merged: Record<string, string | boolean> = { ...prev };
      for (const [k, v] of Object.entries(preset.props)) {
        merged[k] = typeof v === "boolean" ? v : String(v);
      }
      return merged;
    });
    setFeedback({ kind: "success", text: `Preset "${preset.name}" carregado no palco.` });
  };

  const handleSavePreset = async () => {
    if (!selectedComp || !presetName.trim()) return;
    setSavingPreset(true);
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.post<{
        ok: boolean;
        slug: string;
        commit_sha?: string;
      }>("/api/v1/design-mode/registry-preset", {
        kind: "preset",
        component_name: selectedComp.name,
        name: presetName.trim(),
        props: propValues,
      });
      setComponents((prev) =>
        prev.map((c) =>
          c.name === selectedComp.name
            ? {
                ...c,
                presets: [
                  ...c.presets.filter((p) => p.id !== res.data.slug),
                  { id: res.data.slug, name: presetName.trim(), props: { ...propValues } },
                ],
              }
            : c
        )
      );
      setPresetName("");
      setFeedback({
        kind: "success",
        text: `Variante salva no registry.json${res.data.commit_sha ? ` (${res.data.commit_sha})` : ""}.`,
      });
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível salvar o preset na ponte dev.";
      setFeedback({ kind: "error", text: detail });
    } finally {
      setSavingPreset(false);
    }
  };

  const handleSaveCompositeBlock = async () => {
    if (!selectedComp || !blockName.trim()) return;
    setSavingPreset(true);
    setFeedback(null);
    const nodeEntry = {
      component: selectedComp.name,
      colSpan: 6,
      props: { ...propValues },
    };
    try {
      const res = await AXIOS_INSTANCE.post<{
        ok: boolean;
        slug: string;
        commit_sha?: string;
      }>("/api/v1/design-mode/registry-preset", {
        kind: "composite_block",
        name: blockName.trim(),
        category: selectedComp.category,
        description: `Bloco composto baseado em ${selectedComp.name}.`,
        nodes: [nodeEntry],
      });
      setCompositeBlocks((prev) => [
        ...prev.filter((b) => b.slug !== res.data.slug),
        {
          slug: res.data.slug,
          name: blockName.trim(),
          category: selectedComp.category,
          description: `Bloco composto baseado em ${selectedComp.name}.`,
          nodes: [nodeEntry],
        },
      ]);
      setBlockName("");
      setFeedback({
        kind: "success",
        text: `Bloco composto salvo no registry.json${res.data.commit_sha ? ` (${res.data.commit_sha})` : ""}.`,
      });
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível salvar o bloco composto.";
      setFeedback({ kind: "error", text: detail });
    } finally {
      setSavingPreset(false);
    }
  };

  const handleSaveSourceCode = async () => {
    if (!selectedComp || sourceReadOnlyReason) return;
    setSavingSource(true);
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.post<{
        ok: boolean;
        sha256: string;
        version?: string;
        commit_sha?: string;
      }>("/api/v1/design-mode/component-source", {
        file: selectedComp.file,
        content: sourceCode,
        summary: `atualizar ${selectedComp.name} via Playground`,
      });
      setComponents((prev) =>
        prev.map((c) =>
          c.file === selectedComp.file
            ? {
                ...c,
                sha256: res.data.sha256,
                version: res.data.version || c.version,
              }
            : c
        )
      );
      setFeedback({
        kind: "success",
        text: `Código atualizado e hash sincronizado${res.data.commit_sha ? ` (${res.data.commit_sha})` : ""}.`,
      });
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Erro ao salvar código do componente.";
      setFeedback({ kind: "error", text: detail });
    } finally {
      setSavingSource(false);
    }
  };

  const renderLivePreview = () => {
    if (!selectedComp) return null;
    const str = (key: string, fallback = "") => String(propValues[key] ?? fallback);
    const bool = (key: string) => Boolean(propValues[key]);

    switch (selectedComp.name) {
      case "Button":
        return (
          <Button
            variant={
              (str("variant", "default") as
                | "default"
                | "outline"
                | "secondary"
                | "ghost"
                | "destructive"
                | "link") || "default"
            }
            size={(str("size", "sm") as "default" | "sm" | "lg" | "icon") || "sm"}
            disabled={bool("disabled")}
          >
            {str("label", "Confirmar")}
          </Button>
        );
      case "Input":
        return (
          <div className="w-full max-w-sm">
            <Input
              value={demoInputVal}
              onChange={(e) => setDemoInputVal(e.target.value)}
              placeholder={str("placeholder", "Digite...")}
              uppercase={bool("uppercase")}
              disabled={bool("disabled")}
              required={bool("required")}
            />
          </div>
        );
      case "ClearableInput":
        return (
          <div className="w-full max-w-sm">
            <ClearableInput
              value={demoInputVal}
              onChange={(e) => setDemoInputVal(e.target.value)}
              onClear={() => setDemoInputVal("")}
              placeholder={str("placeholder", "Pesquisar...")}
              uppercase={bool("uppercase")}
              disabled={bool("disabled")}
            />
          </div>
        );
      case "SearchableSelect":
        return (
          <div className="w-full max-w-sm">
            <SearchableSelect
              options={DEMO_OPTIONS}
              value={demoSelectVal}
              onChange={setDemoSelectVal}
              placeholder={str("placeholder", "Selecionar...")}
              searchPlaceholder={str("searchPlaceholder", "Filtrar...")}
              clearable={bool("clearable")}
              disabled={bool("disabled")}
            />
          </div>
        );
      case "StatusBadge":
        return (
          <StatusBadge
            variant={
              (str("variant", "success") as
                | "primary"
                | "success"
                | "warning"
                | "danger"
                | "info"
                | "purple"
                | "neutral") || "success"
            }
            dot={bool("dot")}
          >
            {str("label", "Ativo")}
          </StatusBadge>
        );
      case "Badge":
        return (
          <Badge
            variant={
              (str("variant", "default") as
                | "default"
                | "secondary"
                | "outline"
                | "success"
                | "destructive") || "default"
            }
          >
            {str("label", "Etiqueta")}
          </Badge>
        );
      case "KpiCard":
        return (
          <div className="w-full max-w-xs">
            <KpiCard
              label={str("label", "Adoção")}
              value={str("value", "94%")}
              subtitle={str("subtitle", "Telas padronizadas")}
              variant={
                (str("variant", "success") as
                  | "default"
                  | "success"
                  | "warning"
                  | "danger"
                  | "info") || "success"
              }
            />
          </div>
        );
      case "Switch":
        return (
          <div className="flex items-center gap-3">
            <Switch
              checked={demoSwitchVal}
              onCheckedChange={setDemoSwitchVal}
              disabled={bool("disabled")}
            />
            <span className="text-xs text-foreground">
              {demoSwitchVal ? "Ativado" : "Desativado"}
            </span>
          </div>
        );
      case "EmptyState":
        return (
          <EmptyState
            title={str("title", "Nenhum registro")}
            description={str("description", "Adicione um item para começar.")}
          />
        );
      default:
        return (
          <Card className="w-full max-w-md border-border">
            <CardHeader className="py-3 px-4 border-b border-border">
              <CardTitle className="text-xs font-bold">
                {str("title", selectedComp.name)}
              </CardTitle>
            </CardHeader>
            <CardContent className="p-4 text-xs text-muted-foreground">
              {selectedComp.description}
            </CardContent>
          </Card>
        );
    }
  };

  if (!selectedComp) return null;

  return (
    <div className="space-y-4" data-testid="component-playground-panel">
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

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Lista de componentes registrados estilo shadcn */}
        <Card className="lg:col-span-4 border-border">
          <CardHeader className="py-3 px-4 border-b border-border">
            <CardTitle className="text-xs font-bold flex items-center gap-1.5">
              <IconComponents size={15} className="text-primary" />
              <span>Registro Central ({components.length})</span>
            </CardTitle>
          </CardHeader>
          <CardContent className="p-2 max-h-[520px] overflow-y-auto space-y-1">
            {components.map((comp) => {
              const isSelected = comp.name === selectedComp.name;
              return (
                <Button
                  key={comp.name}
                  type="button"
                  variant={isSelected ? "secondary" : "ghost"}
                  size="sm"
                  onClick={() => handleSelectComponent(comp.name)}
                  data-testid={`registry-item-${comp.name}`}
                  className="w-full justify-between h-auto py-2 px-2.5 text-left"
                >
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-foreground truncate">
                      {comp.name}
                    </div>
                    <div className="text-[10px] font-mono text-muted-foreground truncate">
                      v{comp.version} · {comp.sha256.slice(0, 10)}
                    </div>
                  </div>
                  <span className="text-[10px] font-mono text-muted-foreground shrink-0">
                    {comp.category}
                  </span>
                </Button>
              );
            })}
          </CardContent>
        </Card>

        {/* Palco interativo + editor .tsx opcional */}
        <div className="lg:col-span-8 space-y-4">
          <Card className="border-border">
            <CardHeader className="py-3 px-4 border-b border-border flex flex-row items-center justify-between gap-2 flex-wrap">
              <div className="min-w-0">
                <CardTitle className="text-sm font-bold flex items-center gap-2">
                  <span>{selectedComp.name}</span>
                  <span className="font-mono text-[11px] font-normal text-muted-foreground">
                    v{selectedComp.version}
                  </span>
                </CardTitle>
                <div className="mt-0.5 flex items-center gap-2 text-[11px] font-mono text-muted-foreground">
                  <IconFingerprint size={13} className="text-primary shrink-0" />
                  <span data-testid="playground-component-hash" className="truncate">
                    sha256:{selectedComp.sha256.slice(0, 16)}
                  </span>
                </div>
              </div>

              <div className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 p-0.5">
                <Button
                  type="button"
                  size="sm"
                  variant={activeTab === "visual" ? "default" : "ghost"}
                  className="h-7 px-2.5 text-xs gap-1"
                  onClick={() => setActiveTab("visual")}
                >
                  <IconEye size={13} />
                  <span>Visual</span>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant={activeTab === "code" ? "default" : "ghost"}
                  className="h-7 px-2.5 text-xs gap-1"
                  onClick={() => setActiveTab("code")}
                >
                  <IconCode size={13} />
                  <span>Código</span>
                </Button>
              </div>
            </CardHeader>

            <CardContent className="p-4 space-y-4">
              {activeTab === "visual" ? (
                <>
                  <div
                    data-testid="playground-live-stage"
                    className="min-h-[140px] rounded-lg border border-dashed border-border bg-muted/20 p-6 flex items-center justify-center"
                  >
                    {renderLivePreview()}
                  </div>

                  {/* Controles de propriedades */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                    {(selectedComp.name === "Button" ||
                      selectedComp.name === "StatusBadge" ||
                      selectedComp.name === "Badge") && (
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Texto
                        </label>
                        <Input
                          value={String(propValues.label ?? "")}
                          onChange={(e) =>
                            setPropValues((prev) => ({ ...prev, label: e.target.value }))
                          }
                          className="h-8 text-xs"
                        />
                      </div>
                    )}

                    {Object.entries(selectedComp.editableProps).map(([propName, schema]) => {
                      if (schema === "boolean") {
                        return (
                          <div
                            key={propName}
                            className="flex items-center justify-between rounded-md border border-border px-3 py-2"
                          >
                            <span className="text-xs text-muted-foreground">{propName}</span>
                            <Switch
                              checked={Boolean(propValues[propName])}
                              onCheckedChange={(checked) =>
                                setPropValues((prev) => ({ ...prev, [propName]: checked }))
                              }
                            />
                          </div>
                        );
                      }
                      if (Array.isArray(schema)) {
                        return (
                          <div key={propName} className="space-y-1">
                            <label className="text-xs font-normal text-muted-foreground">
                              {propName}
                            </label>
                            <SearchableSelect
                              options={schema.map((opt) => ({ value: opt, label: opt }))}
                              value={String(propValues[propName] || "")}
                              onChange={(val) =>
                                setPropValues((prev) => ({ ...prev, [propName]: val }))
                              }
                              clearable={false}
                            />
                          </div>
                        );
                      }
                      return (
                        <div key={propName} className="space-y-1">
                          <label className="text-xs font-normal text-muted-foreground">
                            {propName}
                          </label>
                          <Input
                            value={String(propValues[propName] ?? "")}
                            onChange={(e) =>
                              setPropValues((prev) => ({ ...prev, [propName]: e.target.value }))
                            }
                            className="h-8 text-xs"
                          />
                        </div>
                      );
                    })}
                  </div>

                  {/* Presets existentes */}
                  {selectedComp.presets.length > 0 && (
                    <div className="space-y-2 border-t border-border pt-3">
                      <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
                        <IconSparkles size={14} className="text-primary" />
                        <span>Variantes Salvas</span>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {selectedComp.presets.map((preset) => (
                          <Button
                            key={preset.id}
                            type="button"
                            size="sm"
                            variant="outline"
                            className="h-7 text-xs gap-1"
                            onClick={() => handleApplyPreset(preset)}
                          >
                            <IconCheck size={12} />
                            <span>{preset.name}</span>
                          </Button>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Salvar nova variante ou bloco composto */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 border-t border-border pt-3">
                    <div className="flex items-end gap-2">
                      <div className="flex-1 space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Nova variante
                        </label>
                        <Input
                          value={presetName}
                          onChange={(e) => setPresetName(e.target.value)}
                          placeholder="Ex: Ação Rápida"
                          className="h-8 text-xs"
                          data-testid="playground-preset-name-input"
                        />
                      </div>
                      <Button
                        type="button"
                        size="sm"
                        disabled={savingPreset || !presetName.trim()}
                        onClick={handleSavePreset}
                        className="h-8 text-xs gap-1"
                        data-testid="playground-save-preset-btn"
                      >
                        <IconDeviceFloppy size={14} />
                        <span>Salvar</span>
                      </Button>
                    </div>

                    <div className="flex items-end gap-2">
                      <div className="flex-1 space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Novo bloco composto
                        </label>
                        <Input
                          value={blockName}
                          onChange={(e) => setBlockName(e.target.value)}
                          placeholder="Ex: Bloco de Filtro"
                          className="h-8 text-xs"
                          data-testid="playground-block-name-input"
                        />
                      </div>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={savingPreset || !blockName.trim()}
                        onClick={handleSaveCompositeBlock}
                        className="h-8 text-xs gap-1"
                        data-testid="playground-save-block-btn"
                      >
                        <IconCubePlus size={14} />
                        <span>Bloco</span>
                      </Button>
                    </div>
                  </div>
                </>
              ) : (
                <div className="space-y-3" data-testid="playground-code-tab">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <code className="text-xs font-mono text-muted-foreground">
                      apps/web/{selectedComp.file}
                    </code>
                    <Button
                      type="button"
                      size="sm"
                      disabled={savingSource || sourceLoading || Boolean(sourceReadOnlyReason)}
                      onClick={handleSaveSourceCode}
                      className="h-8 text-xs gap-1"
                      data-testid="playground-save-source-btn"
                    >
                      <IconDeviceFloppy size={14} />
                      <span>Salvar</span>
                    </Button>
                  </div>
                  {sourceReadOnlyReason && (
                    <div className="rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">
                      {sourceReadOnlyReason}
                    </div>
                  )}
                  <textarea
                    value={sourceLoading ? "Carregando código-fonte..." : sourceCode}
                    onChange={(e) => setSourceCode(e.target.value)}
                    readOnly={Boolean(sourceReadOnlyReason)}
                    rows={18}
                    className="w-full rounded-md border border-border bg-zinc-950 p-3 font-mono text-xs text-zinc-100 focus:outline-none focus:ring-1 focus:ring-primary"
                  />
                </div>
              )}
            </CardContent>
          </Card>

          {/* Galeria de Blocos Compostos registrados */}
          <Card className="border-border">
            <CardHeader className="py-3 px-4 border-b border-border">
              <CardTitle className="text-xs font-bold flex items-center gap-1.5">
                <IconLayersSubtract size={15} className="text-primary" />
                <span>Blocos Compostos ({compositeBlocks.length})</span>
              </CardTitle>
            </CardHeader>
            <CardContent className="p-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
              {compositeBlocks.map((block) => (
                <div
                  key={block.slug}
                  className="rounded-lg border border-border bg-muted/20 p-3 space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-foreground">{block.name}</span>
                    <span className="text-[10px] font-mono text-muted-foreground">
                      {block.nodes.length} nós
                    </span>
                  </div>
                  <p className="text-[11px] text-muted-foreground">{block.description}</p>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
};
