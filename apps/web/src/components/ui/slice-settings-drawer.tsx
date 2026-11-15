import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconAdjustmentsHorizontal,
  IconArrowRight,
  IconCheck,
  IconChevronRight,
  IconExternalLink,
  IconListDetails,
  IconLock,
  IconPlus,
  IconRefresh,
  IconSettings,
  IconShieldCheck,
  IconTrash,
  IconUsers,
  IconX,
} from "@tabler/icons-react";
import { useRouter } from "@/core/router";
import {
  resolveSliceSettings,
  type AuxiliaryStringListDefinition,
  type RelatedModuleCardLink,
  type SliceSettingsRenderContext,
} from "@/features/settings-registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "./button";
import { ClearableInput } from "./clearable-input";
import { Switch } from "./switch";

export interface SlicePermissionFlags {
  view: boolean;
  create: boolean;
  edit: boolean;
  delete: boolean;
  manage: boolean;
}

export interface SliceRolePermissionEntry {
  role_key: string;
  role_name: string;
  base_role: "owner" | "admin" | "member" | "viewer";
  is_system: boolean;
  permissions: SlicePermissionFlags;
}

export interface WorkspaceSliceSettingsData {
  workspace_id: string;
  slice_id: string;
  is_enabled: boolean;
  audit_mutations: boolean;
  emit_webhooks: boolean;
  custom_params: Record<string, any>;
  role_permissions: SliceRolePermissionEntry[];
}

type ActiveModalType =
  | null
  | { kind: "custom"; key: string }
  | { kind: "aux_list"; def: AuxiliaryStringListDefinition }
  | { kind: "custom_slot" }
  | { kind: "parameters" }
  | { kind: "permissions" };

export interface SliceSettingsDrawerProps {
  open?: boolean;
  isOpen?: boolean;
  onClose: () => void;
  sliceId: string;
  sliceLabel: string;
  sliceSlug: string;
  customSlot?: React.ReactNode;
}

export const SliceSettingsDrawer: React.FC<SliceSettingsDrawerProps> = ({
  open: openProp,
  isOpen,
  onClose,
  sliceId,
  sliceLabel,
  sliceSlug,
  customSlot,
}) => {
  const open = openProp ?? isOpen ?? false;
  const { activeWorkspace } = useWorkspaces();
  const { navigate } = useRouter();

  const resolvedSettings = useMemo(() => resolveSliceSettings(sliceId), [sliceId]);

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const [activeModal, setActiveModal] = useState<ActiveModalType>(null);
  const [isEnabled, setIsEnabled] = useState(true);
  const [auditMutations, setAuditMutations] = useState(true);
  const [emitWebhooks, setEmitWebhooks] = useState(true);
  const [customParams, setCustomParams] = useState<Record<string, any>>({});
  const [rolePermissions, setRolePermissions] = useState<SliceRolePermissionEntry[]>([]);
  const [auxInputs, setAuxInputs] = useState<Record<string, string>>({});

  const loadSettings = useCallback(async () => {
    if (!activeWorkspace || !sliceId) return;
    setLoading(true);
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.get<WorkspaceSliceSettingsData>(
        `/api/v1/workspaces/${activeWorkspace.id}/slices/${sliceId}/settings`
      );
      const data = res.data;
      setIsEnabled(data.is_enabled);
      setAuditMutations(data.audit_mutations);
      setEmitWebhooks(data.emit_webhooks);

      let mergedParams: Record<string, any> = { ...(data.custom_params || {}) };
      for (const p of resolvedSettings.paramPresets) {
        if (mergedParams[p.key] === undefined) {
          mergedParams[p.key] = p.defaultValue;
        }
      }
      for (const def of resolvedSettings.auxiliaryLists) {
        if (!Array.isArray(mergedParams[def.paramKey])) {
          mergedParams[def.paramKey] = def.defaultItems;
        }
      }
      for (const normalizeFn of resolvedSettings.normalizeFunctions) {
        mergedParams = normalizeFn(mergedParams, sliceId);
      }

      setCustomParams(mergedParams);
      setRolePermissions(data.role_permissions || []);
    } catch (err) {
      console.error("Erro ao carregar configurações do slice:", err);
      setFeedback({
        type: "error",
        text: "Não foi possível carregar as informações deste módulo.",
      });
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, sliceId, resolvedSettings]);

  useEffect(() => {
    if (open) {
      void loadSettings();
    } else {
      setActiveModal(null);
    }
  }, [open, loadSettings]);

  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (activeModal) {
          setActiveModal(null);
        } else {
          onClose();
        }
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, activeModal, onClose]);

  if (!open || !activeWorkspace) return null;

  const handleTogglePermission = (
    roleKey: string,
    permKey: keyof SlicePermissionFlags
  ) => {
    if (roleKey === "owner") return;
    setRolePermissions((prev) =>
      prev.map((entry) => {
        if (entry.role_key !== roleKey) return entry;
        const nextVal = !entry.permissions[permKey];
        const nextPerms = { ...entry.permissions, [permKey]: nextVal };
        if (nextVal && permKey !== "view") {
          nextPerms.view = true;
        }
        if (!nextVal && permKey === "view") {
          nextPerms.create = false;
          nextPerms.edit = false;
          nextPerms.delete = false;
          nextPerms.manage = false;
        }
        return {
          ...entry,
          permissions: nextPerms,
        };
      })
    );
  };

  const handleAddAuxItem = (paramKey: string, currentList: string[]) => {
    const raw = (auxInputs[paramKey] || "").trim();
    if (!raw || currentList.includes(raw)) return;
    setCustomParams((prev) => ({
      ...prev,
      [paramKey]: [...currentList, raw],
    }));
    setAuxInputs((prev) => ({ ...prev, [paramKey]: "" }));
  };

  const handleRemoveAuxItem = (paramKey: string, currentList: string[], item: string) => {
    setCustomParams((prev) => ({
      ...prev,
      [paramKey]: currentList.filter((x) => x !== item),
    }));
  };

  const persistSettingsAndCloseModal = async (successMsg: string) => {
    if (!activeWorkspace) return;
    setSaving(true);
    setFeedback(null);
    try {
      const permsPayload: Record<string, SlicePermissionFlags> = {};
      for (const entry of rolePermissions) {
        if (entry.role_key !== "owner") {
          permsPayload[entry.role_key] = entry.permissions;
        }
      }

      const res = await AXIOS_INSTANCE.put<WorkspaceSliceSettingsData>(
        `/api/v1/workspaces/${activeWorkspace.id}/slices/${sliceId}/settings`,
        {
          is_enabled: isEnabled,
          audit_mutations: auditMutations,
          emit_webhooks: emitWebhooks,
          custom_params: customParams,
          role_permissions: permsPayload,
        }
      );

      setRolePermissions(res.data.role_permissions || []);
      setActiveModal(null);
      setFeedback({
        type: "success",
        text: successMsg,
      });

      if (typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent("softforge:slice-settings-updated", {
            detail: {
              sliceId,
              isEnabled: res.data.is_enabled,
              customParams: res.data.custom_params,
            },
          })
        );
      }
    } catch (err: unknown) {
      const axiosErr = err as {
        response?: { data?: { message?: string; detail?: string } };
      };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Erro ao salvar alterações do módulo.",
      });
    } finally {
      setSaving(false);
    }
  };

  const copyToClipboard = async (value: string, label: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setFeedback({
        type: "success",
        text: `${label} copiado para a área de transferência.`,
      });
    } catch {
      setFeedback({
        type: "error",
        text: "Não foi possível copiar automaticamente.",
      });
    }
  };

  const resolvedWorkspaceSlug = String(
    activeWorkspace.slug || activeWorkspace.id.slice(0, 8)
  )
    .trim()
    .toLowerCase();

  const renderContext: SliceSettingsRenderContext = {
    sliceId,
    sliceLabel,
    sliceSlug,
    workspaceId: activeWorkspace.id,
    workspaceName: activeWorkspace.name,
    workspaceSlug: resolvedWorkspaceSlug,
    customParams,
    setCustomParams,
    saving,
    activeCustomModalKey: activeModal?.kind === "custom" ? activeModal.key : null,
    openCustomModal: (key: string) => setActiveModal({ kind: "custom", key }),
    closeModal: () => setActiveModal(null),
    openParametersModal: () => setActiveModal({ kind: "parameters" }),
    closeDrawer: onClose,
    navigate,
    persistSettingsAndCloseModal,
    copyToClipboard,
  };

  const relatedLinks: RelatedModuleCardLink[] = [
    ...resolvedSettings.relatedLinks,
    {
      title: "Trilha de Auditoria",
      description: `Eventos registrados no módulo ${sliceLabel}.`,
      href: "/auditoria",
    },
    {
      title: "Matriz Global de Permissões",
      description: "Visão consolidada de cargos e acessos em /pes/usuarios/permissoes.",
      href: "/pes/usuarios/permissoes",
    },
  ];

  const activeRolesCount = rolePermissions.filter((r) => r.permissions.view).length;
  const hasAuxSection =
    resolvedSettings.auxiliaryRoutes.length > 0 ||
    resolvedSettings.auxCardRenderers.length > 0 ||
    resolvedSettings.auxiliaryLists.length > 0 ||
    Boolean(customSlot);

  return (
    <>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Painel de Operações de ${sliceLabel}`}
        className="fixed inset-0 m-0 z-50 flex justify-end"
      >
        <div
          className="fixed inset-0 m-0 bg-black/50 backdrop-blur-xs transition-opacity animate-in fade-in-0 duration-150"
          onClick={onClose}
        />

        <aside className="relative z-10 w-full max-w-sm h-full bg-card text-card-foreground border-l border-border shadow-2xl flex flex-col animate-in slide-in-from-right duration-200">
          <div className="p-4 border-b border-border bg-muted/20 shrink-0 space-y-1">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs">
                <span className="inline-flex h-6 w-6 items-center justify-center rounded-md bg-primary/10 text-primary border border-primary/20">
                  <IconSettings size={14} stroke={2} />
                </span>
                <span className="font-mono font-bold uppercase tracking-wider text-primary text-[11px]">
                  Painel de Operações
                </span>
              </div>

              <div className="flex items-center gap-1">
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={loadSettings}
                  disabled={loading}
                  className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground"
                  title="Atualizar dados do módulo"
                >
                  <IconRefresh size={14} className={loading ? "animate-spin" : ""} />
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={onClose}
                  className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground"
                  title="Fechar Painel (ESC)"
                  aria-label="Fechar Painel"
                >
                  <IconX size={15} />
                </Button>
              </div>
            </div>

            <div className="flex items-baseline justify-between gap-2 pt-0.5">
              <h2 className="text-sm font-bold text-foreground truncate">{sliceLabel}</h2>
              <span className="font-mono text-[10px] text-muted-foreground shrink-0">
                /{sliceSlug}
              </span>
            </div>
            <p className="text-[11px] text-muted-foreground leading-relaxed">
              Acesse os cadastros auxiliares, permissões e atalhos operacionais deste módulo.
            </p>
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-5 text-xs">
            {feedback && (
              <div
                className={`rounded-md border px-3 py-2 text-xs flex items-center justify-between gap-2 ${
                  feedback.type === "success"
                    ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                    : "border-destructive/40 bg-destructive/10 text-destructive"
                }`}
              >
                <span>{feedback.text}</span>
                <button
                  type="button"
                  onClick={() => setFeedback(null)}
                  className="opacity-70 hover:opacity-100"
                >
                  <IconX size={13} />
                </button>
              </div>
            )}

            {resolvedSettings.topBlockRenderers.map((renderTop, idx) => (
              <React.Fragment key={idx}>{renderTop(renderContext)}</React.Fragment>
            ))}

            {hasAuxSection && (
              <div className="space-y-2">
                <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
                  <IconListDetails size={13} className="text-primary" />
                  <span>Cadastros Auxiliares</span>
                </div>

                <div className="space-y-2">
                  {resolvedSettings.auxiliaryRoutes.map((item) => {
                    const ItemIcon = item.icon;
                    const isCurrentAux = sliceId === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => {
                          onClose();
                          navigate(item.href);
                        }}
                        className={`w-full text-left rounded-lg border p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs ${
                          isCurrentAux
                            ? "border-primary/50 bg-primary/5"
                            : "border-border bg-background hover:bg-muted/50 hover:border-primary/40"
                        }`}
                      >
                        <div className="flex items-start gap-2.5 min-w-0">
                          <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                            <ItemIcon size={16} />
                          </div>
                          <div className="min-w-0">
                            <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                              {item.title}
                            </div>
                            <p className="text-[11px] text-muted-foreground truncate">
                              {item.description}
                            </p>
                          </div>
                        </div>
                        <IconChevronRight
                          size={15}
                          className="text-muted-foreground group-hover:text-primary shrink-0"
                        />
                      </button>
                    );
                  })}

                  {resolvedSettings.auxCardRenderers.map((renderCard, idx) => (
                    <React.Fragment key={idx}>{renderCard(renderContext)}</React.Fragment>
                  ))}

                  {resolvedSettings.auxiliaryLists.map((def) => {
                    const count = Array.isArray(customParams[def.paramKey])
                      ? customParams[def.paramKey].length
                      : def.defaultItems.length;
                    return (
                      <button
                        key={def.paramKey}
                        type="button"
                        onClick={() => setActiveModal({ kind: "aux_list", def })}
                        className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
                      >
                        <div className="flex items-start gap-2.5 min-w-0">
                          <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                            <IconListDetails size={16} />
                          </div>
                          <div className="min-w-0">
                            <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                              {def.title}
                            </div>
                            <p className="text-[11px] text-muted-foreground truncate">
                              {count} {def.unitLabel} cadastrados
                            </p>
                          </div>
                        </div>
                        <IconChevronRight
                          size={15}
                          className="text-muted-foreground group-hover:text-primary shrink-0"
                        />
                      </button>
                    );
                  })}

                  {customSlot && (
                    <button
                      type="button"
                      onClick={() => setActiveModal({ kind: "custom_slot" })}
                      className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
                    >
                      <div className="flex items-start gap-2.5 min-w-0">
                        <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                          <IconAdjustmentsHorizontal size={16} />
                        </div>
                        <div className="min-w-0">
                          <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                            Opções Específicas de {sliceLabel}
                          </div>
                          <p className="text-[11px] text-muted-foreground truncate">
                            Abrir configurações dedicadas do módulo
                          </p>
                        </div>
                      </div>
                      <IconChevronRight
                        size={15}
                        className="text-muted-foreground group-hover:text-primary shrink-0"
                      />
                    </button>
                  )}
                </div>
              </div>
            )}

            <div className="space-y-2 pt-2 border-t border-border/70">
              <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
                <IconShieldCheck size={13} className="text-primary" />
                <span>Governança & Permissões</span>
              </div>

              <div className="space-y-2">
                <button
                  type="button"
                  onClick={() => setActiveModal({ kind: "permissions" })}
                  className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
                >
                  <div className="flex items-start gap-2.5 min-w-0">
                    <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                      <IconUsers size={16} />
                    </div>
                    <div className="min-w-0">
                      <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                        Permissões de Acesso (RBAC)
                      </div>
                      <p className="text-[11px] text-muted-foreground truncate">
                        {activeRolesCount} de {rolePermissions.length} papéis com acesso ativo
                      </p>
                    </div>
                  </div>
                  <IconChevronRight
                    size={15}
                    className="text-muted-foreground group-hover:text-primary shrink-0"
                  />
                </button>

                <button
                  type="button"
                  onClick={() => setActiveModal({ kind: "parameters" })}
                  className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
                >
                  <div className="flex items-start gap-2.5 min-w-0">
                    <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                      <IconAdjustmentsHorizontal size={16} />
                    </div>
                    <div className="min-w-0">
                      <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                        Parâmetros & Visibilidade
                      </div>
                      <p className="text-[11px] text-muted-foreground truncate">
                        {isEnabled ? "Visível na Sidebar" : "Oculto na Sidebar"} ·{" "}
                        {auditMutations ? "Auditoria ativa" : "Sem auditoria"}
                      </p>
                    </div>
                  </div>
                  <IconChevronRight
                    size={15}
                    className="text-muted-foreground group-hover:text-primary shrink-0"
                  />
                </button>
              </div>
            </div>

            <div className="space-y-2 pt-2 border-t border-border/70">
              <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
                <IconExternalLink size={13} className="text-primary" />
                <span>Links & Módulos Relacionados</span>
              </div>

              <div className="space-y-1.5">
                {relatedLinks.map((lnk) => (
                  <button
                    key={lnk.href + lnk.title}
                    type="button"
                    onClick={() => {
                      onClose();
                      navigate(lnk.href);
                    }}
                    className="w-full text-left rounded-lg border border-border/70 bg-muted/20 hover:bg-muted/50 hover:border-primary/40 px-3 py-2.5 transition-all flex items-center justify-between gap-2.5 group"
                  >
                    <div className="min-w-0">
                      <div className="font-semibold text-foreground group-hover:text-primary transition-colors truncate">
                        {lnk.title}
                      </div>
                      <div className="text-[11px] text-muted-foreground truncate">
                        {lnk.description}
                      </div>
                    </div>
                    <IconArrowRight
                      size={14}
                      className="text-muted-foreground group-hover:text-primary shrink-0"
                    />
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="px-4 py-2.5 border-t border-border bg-muted/20 flex items-center justify-between text-[11px] text-muted-foreground shrink-0">
            <span className="font-mono">ESC para fechar</span>
            <button
              type="button"
              onClick={onClose}
              className="font-semibold text-foreground hover:text-primary transition-colors"
            >
              Fechar
            </button>
          </div>
        </aside>
      </div>

      {activeModal?.kind === "custom" &&
        resolvedSettings.customModalRenderers.map((renderModal, idx) => (
          <React.Fragment key={idx}>{renderModal(renderContext)}</React.Fragment>
        ))}

      {activeModal?.kind === "aux_list" && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={activeModal.def.title}
          className="fixed inset-0 m-0 z-[60] flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setActiveModal(null)}
          />
          <div className="relative z-10 w-full max-w-md rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-primary font-bold">
                  <IconListDetails size={14} />
                  <span>Cadastro Auxiliar · {sliceLabel}</span>
                </div>
                <h3 className="text-base font-bold text-foreground mt-0.5">
                  {activeModal.def.title}
                </h3>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>

            {(() => {
              const def = activeModal.def;
              const list: string[] = Array.isArray(customParams[def.paramKey])
                ? customParams[def.paramKey]
                : def.defaultItems;
              const inputVal = auxInputs[def.paramKey] || "";

              return (
                <>
                  <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto text-xs">
                    <p className="text-muted-foreground">{def.description}</p>

                    <div className="divide-y divide-border/60 rounded-md border border-border bg-muted/15">
                      {list.length === 0 ? (
                        <div className="p-4 text-center text-muted-foreground">
                          Nenhum item cadastrado.
                        </div>
                      ) : (
                        list.map((item) => (
                          <div
                            key={item}
                            className="flex items-center justify-between px-3 py-2 text-xs"
                          >
                            <span className="font-medium text-foreground">{item}</span>
                            <button
                              type="button"
                              onClick={() => handleRemoveAuxItem(def.paramKey, list, item)}
                              className="text-muted-foreground hover:text-destructive p-1"
                              title="Remover item"
                            >
                              <IconTrash size={13} />
                            </button>
                          </div>
                        ))
                      )}
                    </div>

                    <div className="flex items-center gap-2 pt-2 border-t border-border">
                      <div className="flex-1">
                        <ClearableInput
                          placeholder={def.placeholder}
                          value={inputVal}
                          onChange={(e) =>
                            setAuxInputs((prev) => ({
                              ...prev,
                              [def.paramKey]: e.target.value,
                            }))
                          }
                          onClear={() =>
                            setAuxInputs((prev) => ({ ...prev, [def.paramKey]: "" }))
                          }
                          className="h-8 text-xs"
                        />
                      </div>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => handleAddAuxItem(def.paramKey, list)}
                        disabled={!inputVal.trim()}
                        className="h-8 text-xs gap-1"
                      >
                        <IconPlus size={14} />
                        <span>Adicionar</span>
                      </Button>
                    </div>
                  </div>

                  <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-end gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setActiveModal(null)}
                      className="h-8 text-xs"
                    >
                      Cancelar
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      disabled={saving}
                      onClick={() =>
                        persistSettingsAndCloseModal(`${def.title} atualizados com sucesso!`)
                      }
                      className="h-8 text-xs gap-1.5"
                    >
                      <IconCheck size={14} />
                      <span>{saving ? "Salvando..." : "Salvar"}</span>
                    </Button>
                  </div>
                </>
              );
            })()}
          </div>
        </div>
      )}

      {activeModal?.kind === "parameters" && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Parâmetros e Governança de ${sliceLabel}`}
          className="fixed inset-0 m-0 z-[60] flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setActiveModal(null)}
          />
          <div className="relative z-10 w-full max-w-lg rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-primary font-bold">
                  <IconAdjustmentsHorizontal size={14} />
                  <span>Governança Operacional</span>
                </div>
                <h3 className="text-base font-bold text-foreground mt-0.5">
                  Parâmetros & Visibilidade — {sliceLabel}
                </h3>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>

            <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto text-xs">
              {resolvedSettings.paramPresets.length > 0 && (
                <div className="rounded-lg border border-border bg-muted/15 p-3.5 space-y-3.5">
                  {resolvedSettings.paramPresets.map((field) => {
                    const val =
                      customParams[field.key] !== undefined
                        ? customParams[field.key]
                        : field.defaultValue;

                    if (field.type === "boolean") {
                      return (
                        <div
                          key={field.key}
                          className="flex items-start justify-between gap-3"
                        >
                          <div className="space-y-0.5">
                            <div className="font-semibold text-foreground">{field.label}</div>
                            <div className="text-[11px] text-muted-foreground">
                              {field.description}
                            </div>
                          </div>
                          <Switch
                            checked={Boolean(val)}
                            onCheckedChange={(next) =>
                              setCustomParams((prev) => ({ ...prev, [field.key]: next }))
                            }
                          />
                        </div>
                      );
                    }

                    return (
                      <div key={field.key} className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground block">
                          {field.label}
                        </label>
                        <p className="text-[11px] text-muted-foreground">
                          {field.description}
                        </p>
                        <ClearableInput
                          value={String(val ?? "")}
                          onChange={(e) =>
                            setCustomParams((prev) => ({
                              ...prev,
                              [field.key]:
                                field.type === "number"
                                  ? Number(e.target.value) || 0
                                  : e.target.value,
                            }))
                          }
                          onClear={() =>
                            setCustomParams((prev) => ({
                              ...prev,
                              [field.key]: field.defaultValue,
                            }))
                          }
                          className="h-8 text-xs font-mono"
                        />
                      </div>
                    );
                  })}
                </div>
              )}

              <div className="rounded-lg border border-border bg-muted/15 p-3.5 space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="space-y-0.5">
                    <div className="font-semibold text-foreground">
                      Módulo Visível na Sidebar para a Equipe
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Quando desativado, o módulo fica oculto na navegação para não-Owners.
                    </div>
                  </div>
                  <Switch checked={isEnabled} onCheckedChange={setIsEnabled} />
                </div>

                <div className="border-t border-border pt-2.5 flex items-start justify-between gap-3">
                  <div className="space-y-0.5">
                    <div className="font-semibold text-foreground">
                      Auditoria Estrita de Mutações
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Registra eventos de escrita deste módulo em /auditoria.
                    </div>
                  </div>
                  <Switch checked={auditMutations} onCheckedChange={setAuditMutations} />
                </div>

                <div className="border-t border-border pt-2.5 flex items-start justify-between gap-3">
                  <div className="space-y-0.5">
                    <div className="font-semibold text-foreground">
                      Emissão de Eventos para Webhooks
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Notifica integrações configuradas em /webhooks sobre ações neste módulo.
                    </div>
                  </div>
                  <Switch checked={emitWebhooks} onCheckedChange={setEmitWebhooks} />
                </div>
              </div>
            </div>

            <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-8 text-xs"
              >
                Cancelar
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={saving}
                onClick={() =>
                  persistSettingsAndCloseModal(
                    "Parâmetros do módulo atualizados com sucesso!"
                  )
                }
                className="h-8 text-xs gap-1.5"
              >
                <IconCheck size={14} />
                <span>{saving ? "Salvando..." : "Salvar"}</span>
              </Button>
            </div>
          </div>
        </div>
      )}

      {activeModal?.kind === "custom_slot" && customSlot && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Opções de ${sliceLabel}`}
          className="fixed inset-0 m-0 z-[60] flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setActiveModal(null)}
          />
          <div className="relative z-10 w-full max-w-lg rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3">
              <h3 className="text-base font-bold text-foreground">
                Opções de {sliceLabel}
              </h3>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>
            <div className="p-5 max-h-[70vh] overflow-y-auto text-xs">{customSlot}</div>
          </div>
        </div>
      )}

      {activeModal?.kind === "permissions" && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Permissões RBAC do módulo ${sliceLabel}`}
          className="fixed inset-0 m-0 z-[60] flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setActiveModal(null)}
          />

          <div className="relative z-10 w-full max-w-2xl rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-1.5 text-xs font-mono uppercase tracking-wider text-primary font-bold">
                  <IconUsers size={14} />
                  <span>Matriz de Permissões do Módulo (RBAC)</span>
                </div>
                <h3 className="text-base font-bold text-foreground mt-0.5">
                  {sliceLabel}{" "}
                  <span className="font-mono text-xs font-normal text-muted-foreground">
                    (/{sliceSlug})
                  </span>
                </h3>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setActiveModal(null);
                    onClose();
                    navigate("/pes/usuarios/permissoes");
                  }}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                >
                  <span>Abrir Matriz Global</span>
                  <IconExternalLink size={13} />
                </button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setActiveModal(null)}
                  className="h-7 w-7 p-0"
                >
                  <IconX size={15} />
                </Button>
              </div>
            </div>

            <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto">
              <p className="text-xs text-muted-foreground">
                Defina quais cargos do Workspace{" "}
                <strong className="text-foreground">{activeWorkspace.name}</strong> podem
                visualizar, criar, editar, excluir ou administrar registros em{" "}
                <strong className="text-foreground">{sliceLabel}</strong>.
              </p>

              <div className="rounded-lg border border-border bg-card overflow-hidden">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-border bg-muted/40 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                      <th className="py-2.5 px-3">Papel / Cargo</th>
                      <th className="py-2.5 px-2 text-center">Ver</th>
                      <th className="py-2.5 px-2 text-center">Criar</th>
                      <th className="py-2.5 px-2 text-center">Editar</th>
                      <th className="py-2.5 px-2 text-center">Excluir</th>
                      <th className="py-2.5 px-2 text-center">Gerir</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border text-xs">
                    {rolePermissions.map((entry) => {
                      const isOwnerRole = entry.role_key === "owner";
                      return (
                        <tr
                          key={entry.role_key}
                          className="hover:bg-muted/25 transition-colors"
                        >
                          <td className="py-2.5 px-3">
                            <div className="font-semibold text-foreground flex items-center gap-1.5">
                              <span>{entry.role_name}</span>
                              {isOwnerRole && (
                                <IconLock
                                  size={12}
                                  className="text-muted-foreground"
                                  title="O papel Owner possui acesso total imutável"
                                />
                              )}
                            </div>
                            <div className="font-mono text-[10px] text-muted-foreground">
                              {entry.role_key} ·{" "}
                              {entry.is_system ? "Nativo" : `Base: ${entry.base_role}`}
                            </div>
                          </td>
                          {(
                            ["view", "create", "edit", "delete", "manage"] as Array<
                              keyof SlicePermissionFlags
                            >
                          ).map((permKey) => {
                            const checked = entry.permissions[permKey];
                            return (
                              <td key={permKey} className="py-2.5 px-2 text-center">
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  disabled={isOwnerRole}
                                  onChange={() =>
                                    handleTogglePermission(entry.role_key, permKey)
                                  }
                                  aria-label={`${entry.role_name} - ${permKey}`}
                                  className="h-4 w-4 rounded border-border text-primary focus:ring-primary cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed accent-primary"
                                />
                              </td>
                            );
                          })}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-8 text-xs"
              >
                Cancelar
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={saving}
                onClick={() =>
                  persistSettingsAndCloseModal(
                    "Permissões do módulo atualizadas com sucesso!"
                  )
                }
                className="h-8 text-xs gap-1.5"
              >
                <IconCheck size={14} />
                <span>{saving ? "Salvando..." : "Salvar"}</span>
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
};
