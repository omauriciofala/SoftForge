import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowDown,
  IconArrowUp,
  IconCheck,
  IconCode,
  IconCopy,
  IconCubePlus,
  IconDeviceFloppy,
  IconExternalLink,
  IconGripVertical,
  IconLayoutGrid,
  IconPlus,
  IconRocket,
  IconTrash,
} from "@tabler/icons-react";
import registryData from "@/components/ui/registry.json";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { useOptionalWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { KpiCard } from "@/components/ui/kpi-card";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { StatusBadge } from "@/components/ui/status-badge";
import { Switch } from "@/components/ui/switch";
import {
  generateBlueprintTsx,
  type StageColSpan,
  type StageNode,
} from "./tsxCodegen";

interface SavedBlueprint {
  id: string;
  code: string;
  name: string;
  target_feature: string | null;
  layout_json: StageNode[];
  generated_tsx: string;
}

interface SavedBlock {
  id?: string;
  slug: string;
  name: string;
  category: string;
  description?: string | null;
  nodes_json: Array<{
    component: string;
    colSpan: number;
    props: Record<string, string | boolean | number>;
  }>;
}

const PALETTE_COMPONENTS: Array<{
  component: string;
  defaultSpan: StageColSpan;
  defaultProps: Record<string, string | boolean | number>;
}> = [
  {
    component: "KpiCard",
    defaultSpan: 3,
    defaultProps: { label: "Total", value: "128", variant: "success", subtitle: "Últimos 30 dias" },
  },
  {
    component: "ClearableInput",
    defaultSpan: 6,
    defaultProps: { placeholder: "Pesquisar registros..." },
  },
  {
    component: "SearchableSelect",
    defaultSpan: 4,
    defaultProps: { placeholder: "Selecionar opção..." },
  },
  {
    component: "Button",
    defaultSpan: 3,
    defaultProps: { label: "Confirmar", variant: "default", size: "sm" },
  },
  {
    component: "Input",
    defaultSpan: 6,
    defaultProps: { placeholder: "Digite o valor...", uppercase: false },
  },
  {
    component: "StatusBadge",
    defaultSpan: 3,
    defaultProps: { label: "Ativo", variant: "success", dot: true },
  },
  {
    component: "Card",
    defaultSpan: 6,
    defaultProps: { title: "Painel de Dados" },
  },
  {
    component: "DataTableCard",
    defaultSpan: 12,
    defaultProps: { title: "Listagem" },
  },
  {
    component: "EmptyState",
    defaultSpan: 12,
    defaultProps: { title: "Nenhum item", description: "Crie um registro para iniciar." },
  },
  {
    component: "Switch",
    defaultSpan: 3,
    defaultProps: {},
  },
];

const SPAN_OPTIONS: StageColSpan[] = [3, 4, 6, 8, 12];

function makeNodeId(): string {
  return `n-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}

function toPascalCase(raw: string): string {
  const words = raw
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^A-Za-z0-9]+/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (words.length === 0) return "NovaTelaView";
  const base = words.map((w) => w[0].toUpperCase() + w.slice(1)).join("");
  return base.endsWith("View") ? base : `${base}View`;
}

function toSnakeSlug(raw: string): string {
  const clean = raw
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  return clean && /^[a-z]/.test(clean) ? clean.slice(0, 36) : "blueprint_demo";
}

function renderStageNodePreview(node: StageNode): React.ReactNode {
  const p = node.props || {};
  const str = (k: string, fb = "") => String(p[k] ?? fb);
  const bool = (k: string) => Boolean(p[k]);

  switch (node.component) {
    case "KpiCard":
      return (
        <KpiCard
          label={str("label", "Indicador")}
          value={str("value", "128")}
          subtitle={str("subtitle", "")}
          variant={
            (str("variant", "default") as
              | "default"
              | "success"
              | "warning"
              | "danger"
              | "info") || "default"
          }
        />
      );
    case "Button":
      return (
        <Button
          type="button"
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
        >
          {str("label", "Confirmar")}
        </Button>
      );
    case "Input":
      return (
        <Input
          readOnly
          value=""
          placeholder={str("placeholder", "Digite...")}
          uppercase={bool("uppercase")}
        />
      );
    case "ClearableInput":
      return <ClearableInput readOnly value="" placeholder={str("placeholder", "Pesquisar...")} />;
    case "SearchableSelect":
      return (
        <SearchableSelect
          options={[{ value: "a", label: "Opção A" }]}
          value=""
          placeholder={str("placeholder", "Selecionar...")}
        />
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
      return <Badge>{str("label", "Etiqueta")}</Badge>;
    case "Switch":
      return <Switch checked onCheckedChange={() => {}} />;
    case "EmptyState":
      return (
        <EmptyState
          title={str("title", "Nenhum registro")}
          description={str("description", "Adicione um item.")}
        />
      );
    case "DataTableCard":
      return (
        <div className="rounded-md border border-border bg-card p-3 text-xs text-muted-foreground">
          Tabela canônica ({str("title", "Registros")})
        </div>
      );
    default:
      return (
        <Card className="border-border">
          <CardHeader className="py-2 px-3 border-b border-border">
            <CardTitle className="text-xs font-bold">{str("title", node.component)}</CardTitle>
          </CardHeader>
          <CardContent className="p-3 text-xs text-muted-foreground">
            Bloco estrutural {node.component}
          </CardContent>
        </Card>
      );
  }
}

export const VisualStageBuilder: React.FC = () => {
  const { navigate } = useRouter();
  const wsCtx = useOptionalWorkspaces();
  const activeWorkspaceId = wsCtx?.activeWorkspace?.id || "";

  const [blueprintCode, setBlueprintCode] = useState<string | null>(null);
  const [blueprintName, setBlueprintName] = useState("Painel Operacional");
  const [targetFeature, setTargetFeature] = useState("painel_operacional");
  const [nodes, setNodes] = useState<StageNode[]>((): StageNode[] => [
    {
      id: "init-kpi-1",
      component: "KpiCard",
      colSpan: 4,
      props: { label: "Ativos", value: "96", variant: "success", subtitle: "Em operação" },
    },
    {
      id: "init-kpi-2",
      component: "KpiCard",
      colSpan: 4,
      props: { label: "Pendentes", value: "14", variant: "warning", subtitle: "Em revisão" },
    },
    {
      id: "init-kpi-3",
      component: "KpiCard",
      colSpan: 4,
      props: { label: "Críticos", value: "3", variant: "danger", subtitle: "Ação imediata" },
    },
    {
      id: "init-table",
      component: "DataTableCard",
      colSpan: 12,
      props: { title: "Registros" },
    },
  ]);

  const [selectedNodeId, setSelectedNodeId] = useState<string | null>("init-kpi-1");
  const [draggedNodeId, setDraggedNodeId] = useState<string | null>(null);
  const [savedBlueprints, setSavedBlueprints] = useState<SavedBlueprint[]>([]);
  const [workspaceBlocks, setWorkspaceBlocks] = useState<SavedBlock[]>([]);
  const [blockNameInput, setBlockNameInput] = useState("");
  const [showCodeModal, setShowCodeModal] = useState(false);
  const [copiedCode, setCopiedCode] = useState(false);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "success" | "error"; text: string } | null>(
    null
  );

  const registryBlocks = useMemo<SavedBlock[]>(
    () =>
      ((registryData.compositeBlocks || []) as Array<{
        slug: string;
        name: string;
        category: string;
        description?: string;
        nodes: Array<{
          component: string;
          colSpan: number;
          props: Record<string, string | boolean | number>;
        }>;
      }>).map((b) => ({
        slug: b.slug,
        name: b.name,
        category: b.category,
        description: b.description,
        nodes_json: b.nodes,
      })),
    []
  );

  const allBlocks = useMemo(() => {
    const bySlug = new Map<string, SavedBlock>();
    for (const b of registryBlocks) bySlug.set(b.slug, b);
    for (const b of workspaceBlocks) bySlug.set(b.slug, b);
    return Array.from(bySlug.values());
  }, [registryBlocks, workspaceBlocks]);

  const loadWorkspaceStudio = useCallback(async () => {
    if (!activeWorkspaceId) return;
    try {
      const [bpRes, blkRes] = await Promise.all([
        AXIOS_INSTANCE.get<SavedBlueprint[]>(
          `/api/v1/workspaces/${activeWorkspaceId}/design-studio/blueprints`
        ),
        AXIOS_INSTANCE.get<SavedBlock[]>(
          `/api/v1/workspaces/${activeWorkspaceId}/design-studio/blocks`
        ),
      ]);
      setSavedBlueprints(bpRes.data || []);
      setWorkspaceBlocks(blkRes.data || []);
    } catch {
      // Fatia design_studio pode estar podada em projetos minimalistas; degradar com graça.
    }
  }, [activeWorkspaceId]);

  useEffect(() => {
    loadWorkspaceStudio();
  }, [loadWorkspaceStudio]);

  const selectedNode = useMemo(
    () => nodes.find((n) => n.id === selectedNodeId) || null,
    [nodes, selectedNodeId]
  );

  const generatedTsx = useMemo(
    () =>
      generateBlueprintTsx({
        componentName: toPascalCase(blueprintName),
        title: blueprintName,
        subtitle: "Tela montada no Palco Visual Grid 12.",
        nodes,
      }),
    [blueprintName, nodes]
  );

  const addComponentNode = (
    component: string,
    defaultSpan: StageColSpan,
    defaultProps: Record<string, string | boolean | number>
  ) => {
    const next: StageNode = {
      id: makeNodeId(),
      component,
      colSpan: defaultSpan,
      props: { ...defaultProps },
    };
    setNodes((prev) => [...prev, next]);
    setSelectedNodeId(next.id);
  };

  const addCompositeBlock = (block: SavedBlock) => {
    const created: StageNode[] = (block.nodes_json || []).map((n) => ({
      id: makeNodeId(),
      component: n.component,
      colSpan: ([3, 4, 6, 8, 12].includes(n.colSpan) ? n.colSpan : 6) as StageColSpan,
      props: { ...(n.props || {}) },
    }));
    if (created.length === 0) return;
    setNodes((prev) => [...prev, ...created]);
    setSelectedNodeId(created[0].id);
  };

  const updateSelectedProp = (key: string, value: string | boolean) => {
    if (!selectedNodeId) return;
    setNodes((prev) =>
      prev.map((n) =>
        n.id === selectedNodeId ? { ...n, props: { ...n.props, [key]: value } } : n
      )
    );
  };

  const updateNodeSpan = (id: string, span: StageColSpan) => {
    setNodes((prev) => prev.map((n) => (n.id === id ? { ...n, colSpan: span } : n)));
  };

  const moveNode = (id: string, delta: -1 | 1) => {
    setNodes((prev) => {
      const idx = prev.findIndex((n) => n.id === id);
      const targetIdx = idx + delta;
      if (idx === -1 || targetIdx < 0 || targetIdx >= prev.length) return prev;
      const copy = [...prev];
      const [moved] = copy.splice(idx, 1);
      copy.splice(targetIdx, 0, moved);
      return copy;
    });
  };

  const removeNode = (id: string) => {
    setNodes((prev) => prev.filter((n) => n.id !== id));
    if (selectedNodeId === id) setSelectedNodeId(null);
  };

  const handleDropOnStage = (e: React.DragEvent, targetId?: string) => {
    e.preventDefault();
    const paletteComp = e.dataTransfer.getData("application/x-sf-component");
    if (paletteComp) {
      const found = PALETTE_COMPONENTS.find((p) => p.component === paletteComp);
      if (found) {
        addComponentNode(found.component, found.defaultSpan, found.defaultProps);
      }
      return;
    }
    const sourceId = draggedNodeId || e.dataTransfer.getData("application/x-sf-node-id");
    if (!sourceId || !targetId || sourceId === targetId) return;
    setNodes((prev) => {
      const fromIdx = prev.findIndex((n) => n.id === sourceId);
      const toIdx = prev.findIndex((n) => n.id === targetId);
      if (fromIdx === -1 || toIdx === -1) return prev;
      const copy = [...prev];
      const [moved] = copy.splice(fromIdx, 1);
      copy.splice(toIdx, 0, moved);
      return copy;
    });
    setDraggedNodeId(null);
  };

  const handleSaveBlueprint = async () => {
    if (!activeWorkspaceId || !blueprintName.trim()) return;
    setBusy(true);
    setFeedback(null);
    const payload = {
      name: blueprintName.trim(),
      design_system: "sf-design",
      target_feature: toSnakeSlug(targetFeature || blueprintName),
      layout_json: nodes,
      generated_tsx: generatedTsx,
    };
    try {
      const res = blueprintCode
        ? await AXIOS_INSTANCE.put<SavedBlueprint>(
            `/api/v1/workspaces/${activeWorkspaceId}/design-studio/blueprints/${blueprintCode}`,
            payload
          )
        : await AXIOS_INSTANCE.post<SavedBlueprint>(
            `/api/v1/workspaces/${activeWorkspaceId}/design-studio/blueprints`,
            payload
          );
      setBlueprintCode(res.data.code);
      setFeedback({
        kind: "success",
        text: `Blueprint ${res.data.code} salvo com sucesso.`,
      });
      await loadWorkspaceStudio();
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível salvar o Blueprint.";
      setFeedback({ kind: "error", text: detail });
    } finally {
      setBusy(false);
    }
  };

  const handleSaveBlock = async () => {
    if (!activeWorkspaceId || !blockNameInput.trim() || nodes.length === 0) return;
    setBusy(true);
    setFeedback(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspaceId}/design-studio/blocks`,
        {
          name: blockNameInput.trim(),
          category: "composicao",
          design_system: "sf-design",
          description: `Bloco com ${nodes.length} componentes.`,
          nodes_json: nodes.map((n) => ({
            component: n.component,
            colSpan: n.colSpan,
            props: n.props,
          })),
        }
      );
      setBlockNameInput("");
      setFeedback({ kind: "success", text: "Bloco composto salvo no workspace." });
      await loadWorkspaceStudio();
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Não foi possível salvar o bloco.";
      setFeedback({ kind: "error", text: detail });
    } finally {
      setBusy(false);
    }
  };

  const handleCopyCode = () => {
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      navigator.clipboard.writeText(generatedTsx).catch(() => {});
    }
    setCopiedCode(true);
    setTimeout(() => setCopiedCode(false), 2000);
  };

  const handleMaterialize = async () => {
    setBusy(true);
    setFeedback(null);
    const featureSlug = toSnakeSlug(targetFeature || blueprintName);
    const compName = toPascalCase(blueprintName);
    try {
      const res = await AXIOS_INSTANCE.post<{
        ok: boolean;
        file: string;
        commit_sha?: string;
      }>("/api/v1/design-mode/materialize-blueprint", {
        blueprint_code: blueprintCode || "BP-DRAFT",
        feature_slug: featureSlug,
        component_name: compName,
        tsx_content: generatedTsx,
      });
      setFeedback({
        kind: "success",
        text: `Tela esqueleto criada em ${res.data.file}${res.data.commit_sha ? ` (${res.data.commit_sha})` : ""}.`,
      });
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Materialização 1-clique disponível apenas no ambiente dev.";
      setFeedback({ kind: "error", text: detail });
    } finally {
      setBusy(false);
    }
  };

  const handleOpenLinkedTask = () => {
    const codeLabel = blueprintCode || "novo Blueprint";
    const summary = `Implementar regras de negócio e integração de API para ${codeLabel} (${blueprintName}) via get_design_blueprint.`;
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      navigator.clipboard.writeText(summary).catch(() => {});
    }
    setFeedback({
      kind: "success",
      text: `Briefing de ${codeLabel} copiado. Abrindo módulo de Tarefas...`,
    });
    navigate("/ia/tarefas");
  };

  const handleLoadBlueprint = (code: string) => {
    const found = savedBlueprints.find((b) => b.code === code);
    if (!found) return;
    setBlueprintCode(found.code);
    setBlueprintName(found.name);
    setTargetFeature(found.target_feature || toSnakeSlug(found.name));
    setNodes(
      (found.layout_json || []).map((n) => ({
        id: n.id || makeNodeId(),
        component: n.component,
        colSpan: ([3, 4, 6, 8, 12].includes(n.colSpan) ? n.colSpan : 6) as StageColSpan,
        props: { ...(n.props || {}) },
      }))
    );
    setSelectedNodeId(null);
  };

  return (
    <div className="space-y-4" data-testid="visual-stage-builder">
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

      {/* Barra superior do Estúdio */}
      <Card className="border-border">
        <CardContent className="p-3 flex flex-wrap items-end gap-3">
          <div className="w-52 space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Nome do Blueprint
            </label>
            <Input
              value={blueprintName}
              onChange={(e) => setBlueprintName(e.target.value)}
              className="h-8 text-xs"
              data-testid="stage-blueprint-name"
            />
          </div>
          <div className="w-44 space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Fatia destino
            </label>
            <Input
              value={targetFeature}
              onChange={(e) => setTargetFeature(e.target.value)}
              className="h-8 text-xs font-mono"
            />
          </div>

          {savedBlueprints.length > 0 && (
            <div className="w-52 space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Carregar salvo
              </label>
              <SearchableSelect
                options={savedBlueprints.map((bp) => ({
                  value: bp.code,
                  label: `${bp.code} · ${bp.name}`,
                }))}
                value={blueprintCode || ""}
                onChange={handleLoadBlueprint}
                placeholder="Selecionar BP..."
                clearable={false}
              />
            </div>
          )}

          <div className="ml-auto flex flex-wrap items-center gap-1.5">
            {blueprintCode && (
              <span
                data-testid="stage-blueprint-code"
                className="font-mono text-xs font-bold text-primary px-2 py-1 rounded bg-primary/10"
              >
                {blueprintCode}
              </span>
            )}
            <Button
              type="button"
              size="sm"
              disabled={busy}
              onClick={handleSaveBlueprint}
              className="h-8 text-xs gap-1"
              data-testid="stage-save-blueprint-btn"
            >
              <IconDeviceFloppy size={14} />
              <span>Salvar</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => setShowCodeModal((v) => !v)}
              className="h-8 text-xs gap-1"
            >
              <IconCode size={14} />
              <span>TSX</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={handleCopyCode}
              className="h-8 text-xs gap-1"
              data-testid="stage-copy-tsx-btn"
            >
              {copiedCode ? <IconCheck size={14} /> : <IconCopy size={14} />}
              <span>{copiedCode ? "Copiado" : "Copiar"}</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={busy}
              onClick={handleMaterialize}
              className="h-8 text-xs gap-1"
              data-testid="stage-materialize-btn"
            >
              <IconRocket size={14} />
              <span>Materializar</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={handleOpenLinkedTask}
              className="h-8 text-xs gap-1"
            >
              <IconExternalLink size={14} />
              <span>Tarefa</span>
            </Button>
          </div>
        </CardContent>
      </Card>

      {showCodeModal && (
        <Card className="border-border" data-testid="stage-tsx-preview">
          <CardHeader className="py-2 px-4 border-b border-border flex flex-row items-center justify-between">
            <CardTitle className="text-xs font-mono">
              {toPascalCase(blueprintName)}.tsx
            </CardTitle>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="h-6 text-xs"
              onClick={() => setShowCodeModal(false)}
            >
              Fechar
            </Button>
          </CardHeader>
          <CardContent className="p-3 bg-zinc-950 text-zinc-100 rounded-b-lg">
            <pre className="whitespace-pre-wrap break-words font-mono text-[11px] leading-relaxed">
              {generatedTsx}
            </pre>
          </CardContent>
        </Card>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Paleta de Componentes e Blocos Compostos */}
        <Card className="lg:col-span-3 border-border">
          <CardHeader className="py-2.5 px-3 border-b border-border">
            <CardTitle className="text-xs font-bold flex items-center gap-1.5">
              <IconLayoutGrid size={14} className="text-primary" />
              <span>Paleta Oficial</span>
            </CardTitle>
          </CardHeader>
          <CardContent className="p-2.5 space-y-3 max-h-[560px] overflow-y-auto">
            <div className="space-y-1">
              {PALETTE_COMPONENTS.map((item) => (
                <div
                  key={item.component}
                  draggable
                  onDragStart={(e) => {
                    e.dataTransfer.setData("application/x-sf-component", item.component);
                  }}
                  className="flex items-center justify-between gap-2 rounded-md border border-border bg-card px-2.5 py-1.5 text-xs hover:border-primary/50 cursor-grab"
                >
                  <span className="flex items-center gap-1.5 font-medium truncate">
                    <IconGripVertical size={13} className="text-muted-foreground shrink-0" />
                    <span>{item.component}</span>
                  </span>
                  <Button
                    type="button"
                    size="icon"
                    variant="ghost"
                    className="h-6 w-6 shrink-0"
                    onClick={() =>
                      addComponentNode(item.component, item.defaultSpan, item.defaultProps)
                    }
                    aria-label={`Adicionar ${item.component}`}
                    data-testid={`palette-add-${item.component}`}
                  >
                    <IconPlus size={13} />
                  </Button>
                </div>
              ))}
            </div>

            {allBlocks.length > 0 && (
              <div className="space-y-1.5 border-t border-border pt-2.5">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Blocos Compostos
                </div>
                {allBlocks.map((block) => (
                  <Button
                    key={block.slug}
                    type="button"
                    size="sm"
                    variant="outline"
                    className="w-full justify-between h-auto py-1.5 px-2.5 text-xs"
                    onClick={() => addCompositeBlock(block)}
                  >
                    <span className="truncate">{block.name}</span>
                    <IconPlus size={12} className="shrink-0" />
                  </Button>
                ))}
              </div>
            )}

            <div className="space-y-1.5 border-t border-border pt-2.5">
              <label className="text-xs font-normal text-muted-foreground">
                Salvar palco como bloco
              </label>
              <div className="flex items-center gap-1.5">
                <Input
                  value={blockNameInput}
                  onChange={(e) => setBlockNameInput(e.target.value)}
                  placeholder="Nome do bloco..."
                  className="h-7 text-xs"
                />
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={busy || !blockNameInput.trim() || nodes.length === 0}
                  onClick={handleSaveBlock}
                  className="h-7 px-2 text-xs gap-1"
                >
                  <IconCubePlus size={13} />
                  <span>Bloco</span>
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Palco Interativo Grid 12 */}
        <Card className="lg:col-span-6 border-border">
          <CardHeader className="py-2.5 px-3 border-b border-border flex flex-row items-center justify-between">
            <CardTitle className="text-xs font-bold">Palco Grid 12 ({nodes.length})</CardTitle>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="h-6 text-xs text-muted-foreground"
              onClick={() => {
                setNodes([]);
                setSelectedNodeId(null);
              }}
            >
              Limpar
            </Button>
          </CardHeader>
          <CardContent
            data-testid="stage-grid-canvas"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => handleDropOnStage(e)}
            className="p-3 min-h-[420px] bg-muted/15"
          >
            {nodes.length === 0 ? (
              <div className="flex h-64 items-center justify-center rounded-lg border-2 border-dashed border-border text-xs text-muted-foreground">
                Arraste componentes da paleta ou clique no sinal + para montar a tela.
              </div>
            ) : (
              <div className="grid grid-cols-12 gap-3">
                {nodes.map((node, idx) => {
                  const isSelected = node.id === selectedNodeId;
                  const colClass =
                    node.colSpan === 3
                      ? "col-span-12 md:col-span-3"
                      : node.colSpan === 4
                        ? "col-span-12 md:col-span-4"
                        : node.colSpan === 6
                          ? "col-span-12 md:col-span-6"
                          : node.colSpan === 8
                            ? "col-span-12 md:col-span-8"
                            : "col-span-12";
                  return (
                    <div
                      key={node.id}
                      draggable
                      onDragStart={(e) => {
                        setDraggedNodeId(node.id);
                        e.dataTransfer.setData("application/x-sf-node-id", node.id);
                      }}
                      onDragOver={(e) => e.preventDefault()}
                      onDrop={(e) => {
                        e.stopPropagation();
                        handleDropOnStage(e, node.id);
                      }}
                      onClick={() => setSelectedNodeId(node.id)}
                      data-testid={`stage-node-${node.id}`}
                      className={`${colClass} rounded-lg border p-2 transition-colors cursor-pointer bg-background ${
                        isSelected
                          ? "border-primary ring-1 ring-primary/40"
                          : "border-border hover:border-primary/40"
                      }`}
                    >
                      <div className="mb-1.5 flex items-center justify-between gap-1 text-[10px] font-mono text-muted-foreground">
                        <span className="truncate">
                          {node.component} ({node.colSpan}/12)
                        </span>
                        <div className="flex items-center gap-0.5 shrink-0">
                          <Button
                            type="button"
                            size="icon"
                            variant="ghost"
                            className="h-5 w-5"
                            disabled={idx === 0}
                            onClick={(e) => {
                              e.stopPropagation();
                              moveNode(node.id, -1);
                            }}
                            aria-label="Subir"
                          >
                            <IconArrowUp size={11} />
                          </Button>
                          <Button
                            type="button"
                            size="icon"
                            variant="ghost"
                            className="h-5 w-5"
                            disabled={idx === nodes.length - 1}
                            onClick={(e) => {
                              e.stopPropagation();
                              moveNode(node.id, 1);
                            }}
                            aria-label="Descer"
                          >
                            <IconArrowDown size={11} />
                          </Button>
                          <Button
                            type="button"
                            size="icon"
                            variant="ghost"
                            className="h-5 w-5 text-destructive"
                            onClick={(e) => {
                              e.stopPropagation();
                              removeNode(node.id);
                            }}
                            aria-label="Remover"
                          >
                            <IconTrash size={11} />
                          </Button>
                        </div>
                      </div>
                      <div className="pointer-events-none">{renderStageNodePreview(node)}</div>
                    </div>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Inspetor Lateral de Propriedades e Largura */}
        <Card className="lg:col-span-3 border-border">
          <CardHeader className="py-2.5 px-3 border-b border-border">
            <CardTitle className="text-xs font-bold">Inspetor</CardTitle>
          </CardHeader>
          <CardContent className="p-3 space-y-3">
            {!selectedNode ? (
              <p className="text-xs text-muted-foreground">
                Selecione um componente no palco para ajustar largura e propriedades.
              </p>
            ) : (
              <>
                <div className="text-xs font-semibold text-primary">
                  {selectedNode.component}
                </div>

                <div className="space-y-1.5">
                  <div className="text-xs text-muted-foreground">Largura na grade</div>
                  <div className="flex flex-wrap gap-1">
                    {SPAN_OPTIONS.map((span) => (
                      <Button
                        key={span}
                        type="button"
                        size="sm"
                        variant={selectedNode.colSpan === span ? "default" : "outline"}
                        className="h-6 px-2 text-[11px]"
                        onClick={() => updateNodeSpan(selectedNode.id, span)}
                        data-testid={`inspector-span-${span}`}
                      >
                        {span} cols
                      </Button>
                    ))}
                  </div>
                </div>

                <div className="space-y-2 border-t border-border pt-2">
                  {Object.entries(selectedNode.props).map(([k, v]) => {
                    if (typeof v === "boolean") {
                      return (
                        <div key={k} className="flex items-center justify-between">
                          <span className="text-xs text-muted-foreground">{k}</span>
                          <Switch
                            checked={v}
                            onCheckedChange={(checked) => updateSelectedProp(k, checked)}
                          />
                        </div>
                      );
                    }
                    return (
                      <div key={k} className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">{k}</label>
                        <Input
                          value={String(v)}
                          onChange={(e) => updateSelectedProp(k, e.target.value)}
                          className="h-7 text-xs"
                        />
                      </div>
                    );
                  })}
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
};
