import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconClipboardList,
  IconDatabaseImport,
  IconEdit,
  IconFileSpreadsheet,
  IconPaperclip,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import {
  AUTH_SESSION_EXPIRED_EVENT,
  AUTH_TOKEN_REFRESHED_EVENT,
  AXIOS_INSTANCE,
  ensureFreshAccessTokenOnActivity,
} from "@/lib/api-client";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { registerTableBaseColumns } from "@/components/ui/column-selector";
import { DataTableCard } from "@/components/ui/data-table-card";
import { EmptyState } from "@/components/ui/empty-state";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import {
  INVENTORY_JUSTIFICATION_TYPE_OPTIONS,
  SuprimentosBootstrapResponse,
  SuprimentosInventory,
  SuprimentosInventoryJustificationLine,
  SuprimentosInventorySnapshotRow,
  brDateToIso,
  fetchSuprimentosBootstrap,
  formatPhysicalDepotLabel,
  getInventoryRowShortageInitialQty,
  isoToBrDate,
} from "../suprimentos_saldos/suprimentosApi";
import { InventoryCountModal } from "./components/InventoryCountModal";
import { JustificationsModal } from "./components/JustificationsModal";
import { RequesterBalanceModal } from "./components/RequesterBalanceModal";
import {
  INV_COUNT_MODAL_TABLE_KEY,
  INV_JUST_MODAL_TABLE_KEY,
  INV_REQ_MODAL_TABLE_KEY,
  type JustificationAutosaveState,
  buildInitialJustificationLines,
  computeDuplicateSerialKeys,
  computeJustificationStats,
  createBlankJustificationLine,
  extractPersistableLinesForRow,
  getInventoryJustReopenKey,
  isInventoryRowValidForAutosave,
  readInventoryJustificationsDraft,
  reconcileJustificationLinesForRow,
  serializeDraftLinesSignature,
  serializePersistableLinesSignature,
  syncInventoryJustificationsDraftToStorage,
} from "./justificationUtils";

export { FEATURE_META } from "./meta";

export function SuprimentosInventarioView() {
  const { activeWorkspace } = useWorkspaces();

  useEffect(() => {
    registerTableBaseColumns(INV_REQ_MODAL_TABLE_KEY, [
      { id: "sku", label: "SKU", visible: true },
      { id: "cod-solicitante", label: "Cód. Solicitante", visible: true },
      { id: "material", label: "Material", visible: true },
      { id: "controle", label: "Controle", visible: true },
      { id: "saldo-solicitante", label: "Saldo Solicitante", visible: true },
    ]);
    registerTableBaseColumns(INV_COUNT_MODAL_TABLE_KEY, [
      { id: "sku", label: "SKU", visible: true },
      { id: "cod-solicitante", label: "Cód. Solicitante", visible: true },
      { id: "material", label: "Material", visible: true },
      { id: "controle", label: "Controle", visible: true },
      { id: "saldo-sistema", label: "Saldo Sistema", visible: true },
      { id: "saldo-solicitante", label: "Saldo Solicitante", visible: true },
      { id: "contagem-fisica", label: "Contagem Física", visible: true },
      { id: "dif-sistema", label: "Dif. Sistema", visible: true },
      { id: "dif-solicitante", label: "Dif. Solicitante", visible: true },
    ]);
    registerTableBaseColumns(INV_JUST_MODAL_TABLE_KEY, [
      { id: "codigo", label: "CÓDIGO", visible: true },
      { id: "descricao-de-material", label: "Descrição de Material", visible: true },
      { id: "serial", label: "Serial", visible: true },
      { id: "qtd", label: "QTD", visible: true },
      { id: "protocolo", label: "Protocolo", visible: true },
      { id: "os", label: "OS", visible: true },
      { id: "tipo-da-ocorrencia", label: "Tipo de Justificativa", visible: true },
      { id: "observacao", label: "Observação", visible: true },
      { id: "acao", label: "Ação", visible: true, locked: true },
    ]);
  }, []);

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"ALL" | "IN_PROGRESS" | "CLOSED">(
    "IN_PROGRESS"
  );
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  // Modal de abertura de inventário
  const [createOpen, setCreateOpen] = useState(false);
  const [depotId, setDepotId] = useState("");
  const [responsibleId, setResponsibleId] = useState("");
  const [invDateBr, setInvDateBr] = useState(() =>
    isoToBrDate(new Date().toISOString().slice(0, 10))
  );
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  // Modal de 2. Saldo do Solicitante (Tela Cheia)
  const [reqBalanceInv, setReqBalanceInv] = useState<SuprimentosInventory | null>(null);
  const [reqBalanceRows, setReqBalanceRows] = useState<SuprimentosInventorySnapshotRow[]>([]);
  const [attachmentInv, setAttachmentInv] = useState<SuprimentosInventory | null>(null);

  // Modal de 1. Contagem e fechamento (Tela Cheia)
  const [countingInv, setCountingInv] = useState<SuprimentosInventory | null>(null);
  const [countedRows, setCountedRows] = useState<SuprimentosInventorySnapshotRow[]>([]);

  // Modal de 3. Justificar Faltas (Tela Cheia) — Salvamento Automático
  const [justifyingInv, setJustifyingInv] = useState<SuprimentosInventory | null>(null);
  const [justRows, setJustRows] = useState<SuprimentosInventorySnapshotRow[]>([]);
  const [exportingXlsx, setExportingXlsx] = useState(false);
  const [justAutosaveState, setJustAutosaveState] = useState<JustificationAutosaveState>("idle");
  const [justAutosaveError, setJustAutosaveError] = useState<string | null>(null);
  const justAutosaveTimerRef = useRef<number | null>(null);
  const justRetryTimerRef = useRef<number | null>(null);
  const justSaveInFlightRef = useRef<Promise<boolean> | null>(null);
  const justQueuedAfterFlightRef = useRef<boolean>(false);
  const lastSavedByMaterialRef = useRef<Map<string, string>>(new Map());
  const serverDraftBaselineRef = useRef<Map<string, string>>(new Map());
  const justLatestContextRef = useRef<{
    workspaceId: string | null;
    inv: SuprimentosInventory | null;
    rows: SuprimentosInventorySnapshotRow[];
  }>({ workspaceId: null, inv: null, rows: [] });

  const loadData = useCallback(async () => {
    if (!activeWorkspace?.id) return;
    setLoading(true);
    try {
      const res = await fetchSuprimentosBootstrap(activeWorkspace.id);
      setData(res);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace?.id]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const inventories = data?.inventories || [];
  const depots = data?.depots || [];
  const physicalDepots = useMemo(
    () => depots.filter((d) => d.position_level === 3),
    [depots]
  );
  const persons = data?.persons || [];

  const justificationTypeOptions = useMemo(() => {
    const rawTypes = data?.justification_types;
    if (!Array.isArray(rawTypes)) {
      return [...INVENTORY_JUSTIFICATION_TYPE_OPTIONS];
    }
    const activeNames = rawTypes
      .filter((jt) => jt.is_active && Boolean(jt.name.trim()))
      .map((jt) => jt.name.trim());
    return [
      { value: "", label: "Selecione o tipo..." },
      ...activeNames.map((name) => ({ value: name, label: name })),
    ];
  }, [data?.justification_types]);

  const defaultJustificationType = useMemo(() => {
    const rawTypes = data?.justification_types;
    if (!Array.isArray(rawTypes)) {
      return "APLICADO EM CAMPO";
    }
    const activeDefault = rawTypes.find(
      (jt) => jt.is_active && jt.is_default && Boolean(jt.name.trim())
    );
    if (activeDefault) return activeDefault.name.trim();
    const firstActive = rawTypes.find((jt) => jt.is_active && Boolean(jt.name.trim()));
    return firstActive ? firstActive.name.trim() : "";
  }, [data?.justification_types]);

  const selectedPhysicalDepot = useMemo(
    () => physicalDepots.find((d) => d.id === depotId) || null,
    [physicalDepots, depotId]
  );

  const filteredInventories = useMemo(() => {
    const q = search.trim().toLowerCase();
    return inventories.filter((inv) => {
      if (statusFilter !== "ALL" && inv.status !== statusFilter) return false;
      if (!q) return true;
      return (
        inv.protocol.toLowerCase().includes(q) ||
        inv.depot_name.toLowerCase().includes(q) ||
        (inv.requester_person_name || "").toLowerCase().includes(q) ||
        (inv.responsible_person_name || "").toLowerCase().includes(q)
      );
    });
  }, [inventories, statusFilter, search]);

  const handleCreateInventory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id || !depotId) {
      setFeedback({ type: "error", text: "Selecione o depósito físico a ser inventariado." });
      return;
    }
    setSaving(true);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/inventories`,
        {
          depot_id: depotId,
          responsible_person_id: responsibleId || null,
          inventory_date: brDateToIso(invDateBr) || new Date().toISOString().slice(0, 10),
          is_unified: false,
          notes: notes.trim() || null,
        }
      );
      setCreateOpen(false);
      setFeedback({ type: "success", text: "Inventário aberto com snapshot de saldos atuais." });
      await loadData();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Erro ao abrir inventário.",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleSaveCount = async (closeInventory: boolean) => {
    if (!activeWorkspace?.id || !countingInv) return;
    setSaving(true);
    try {
      await AXIOS_INSTANCE.put(
        `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/inventories/${countingInv.id}/count`,
        {
          items: countedRows.map((r) => ({
            material_id: r.material_id,
            counted_qty: Number(r.counted_qty || 0),
          })),
          close_and_adjust: closeInventory,
          notes: countingInv.notes,
        }
      );
      setCountingInv(null);
      setFeedback({
        type: "success",
        text: closeInventory
          ? "Contagem de inventário concluída e registrada com sucesso."
          : "Contagem parcial salva com sucesso.",
      });
      await loadData();
    } catch {
      setFeedback({ type: "error", text: "Erro ao salvar contagem do inventário." });
    } finally {
      setSaving(false);
    }
  };

  const handleSaveRequesterBalance = async () => {
    if (!activeWorkspace?.id || !reqBalanceInv) return;
    setSaving(true);
    try {
      await AXIOS_INSTANCE.put(
        `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/inventories/${reqBalanceInv.id}/requester-balance`,
        {
          items: reqBalanceRows.map((r) => ({
            material_id: r.material_id,
            requester_qty: Number(r.requester_qty || 0),
          })),
          notes: reqBalanceInv.notes,
        }
      );
      setReqBalanceInv(null);
      setFeedback({
        type: "success",
        text: "Saldo do Inventário (informado pelo Solicitante) salvo com sucesso.",
      });
      await loadData();
    } catch {
      setFeedback({
        type: "error",
        text: "Erro ao salvar o Saldo do Inventário.",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteInventory = async (inv: SuprimentosInventory) => {
    if (!activeWorkspace?.id) return;
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/inventories/${inv.id}`
    );
    await loadData();
  };

  const openRequesterBalanceModal = (inv: SuprimentosInventory) => {
    setReqBalanceInv(inv);
    setReqBalanceRows(inv.items_snapshot || []);
  };

  const openCountingModal = (inv: SuprimentosInventory) => {
    setCountingInv(inv);
    setCountedRows(inv.items_snapshot || []);
  };

  const openJustificationsModal = useCallback(
    (inv: SuprimentosInventory) => {
      if (justAutosaveTimerRef.current !== null) {
        window.clearTimeout(justAutosaveTimerRef.current);
        justAutosaveTimerRef.current = null;
      }
      if (justRetryTimerRef.current !== null) {
        window.clearTimeout(justRetryTimerRef.current);
        justRetryTimerRef.current = null;
      }
      void ensureFreshAccessTokenOnActivity();

      const serverShortageItems = (inv.items_snapshot || [])
        .filter(
          (r) =>
            getInventoryRowShortageInitialQty(r) < -1e-6 ||
            Boolean(r.justifications && r.justifications.length > 0)
        )
        .map((r) => {
          const existingLines = (r.justifications || []).map((j, idx) => ({
            id: j.id || `just-${idx + 1}`,
            serial_number: j.serial_number || "",
            quantity: r.has_serial_number ? 1 : Number(j.quantity ?? 0),
            protocol: j.protocol || "",
            work_order_ref: j.work_order_ref || "",
            occurrence_type: j.occurrence_type || defaultJustificationType,
            notes: j.notes || "",
          }));
          return {
            ...r,
            justifications: buildInitialJustificationLines(
              r,
              existingLines,
              defaultJustificationType
            ),
          };
        });

      const initialPersistableSignatures = new Map<string, string>();
      const initialDraftSignatures = new Map<string, string>();
      for (const row of serverShortageItems) {
        initialPersistableSignatures.set(
          row.material_id,
          serializePersistableLinesSignature(row)
        );
        initialDraftSignatures.set(row.material_id, serializeDraftLinesSignature(row));
      }
      lastSavedByMaterialRef.current = initialPersistableSignatures;
      serverDraftBaselineRef.current = initialDraftSignatures;

      const localDraft = readInventoryJustificationsDraft(activeWorkspace?.id, inv.id);
      const mergedItems = localDraft
        ? serverShortageItems.map((row) => {
            const draftLines = localDraft.materials[row.material_id];
            if (!Array.isArray(draftLines)) return row;
            const normalizedDraft = draftLines.map((j, idx) => ({
              id: j.id || `just-draft-${idx + 1}`,
              serial_number: j.serial_number || "",
              quantity: row.has_serial_number ? 1 : Number(j.quantity ?? 0),
              protocol: j.protocol || "",
              work_order_ref: j.work_order_ref || "",
              occurrence_type: j.occurrence_type || defaultJustificationType,
              notes: j.notes || "",
            }));
            const candidateRow: SuprimentosInventorySnapshotRow = {
              ...row,
              justifications: reconcileJustificationLinesForRow(
                row,
                normalizedDraft,
                undefined,
                defaultJustificationType
              ),
            };
            const candidateDraftSig = serializeDraftLinesSignature(candidateRow);
            if (candidateDraftSig === initialDraftSignatures.get(row.material_id)) {
              return row;
            }
            return candidateRow;
          })
        : serverShortageItems;

      justLatestContextRef.current = {
        workspaceId: activeWorkspace?.id || null,
        inv,
        rows: mergedItems,
      };
      setJustAutosaveState("idle");
      setJustAutosaveError(null);
      setJustifyingInv(inv);
      setJustRows(mergedItems);
    },
    [activeWorkspace?.id, defaultJustificationType]
  );

  useEffect(() => {
    if (!activeWorkspace?.id || !inventories.length || justifyingInv) return;
    if (typeof localStorage === "undefined") return;
    try {
      const reopenKey = getInventoryJustReopenKey(activeWorkspace.id);
      const reopenInvId = localStorage.getItem(reopenKey);
      if (!reopenInvId) return;
      const targetInv = inventories.find((item) => item.id === reopenInvId);
      localStorage.removeItem(reopenKey);
      if (targetInv) {
        openJustificationsModal(targetInv);
      }
    } catch {
      // Ignora
    }
  }, [activeWorkspace?.id, inventories, justifyingInv, openJustificationsModal]);

  const addJustificationLine = (materialId: string, afterIndex?: number) => {
    setJustRows((prev) =>
      prev.map((row) => {
        if (row.material_id !== materialId) return row;
        const currentLines = row.justifications || [];
        const newLine = createBlankJustificationLine(
          currentLines.length + 1,
          row.has_serial_number,
          defaultJustificationType
        );
        if (
          typeof afterIndex === "number" &&
          afterIndex >= 0 &&
          afterIndex < currentLines.length
        ) {
          const next = [...currentLines];
          next.splice(afterIndex + 1, 0, newLine);
          return { ...row, justifications: next };
        }
        return {
          ...row,
          justifications: [...currentLines, newLine],
        };
      })
    );
  };

  const duplicateJustificationLine = (materialId: string, lineIndex: number) => {
    setJustRows((prev) =>
      prev.map((row) => {
        if (row.material_id !== materialId) return row;
        const currentLines = row.justifications || [];
        const source = currentLines[lineIndex];
        if (!source) return row;
        const cloned: SuprimentosInventoryJustificationLine = {
          ...source,
          id: `just-${Date.now()}-${Math.random().toString(36).slice(2, 6)}-${currentLines.length + 1}`,
          serial_number: "",
          quantity: row.has_serial_number ? 1 : source.quantity,
        };
        const next = [...currentLines];
        next.splice(lineIndex + 1, 0, cloned);
        return { ...row, justifications: next };
      })
    );
  };

  const clearMaterialJustifications = (materialId: string) => {
    setJustRows((prev) =>
      prev.map((row) =>
        row.material_id === materialId
          ? {
              ...row,
              justifications: buildInitialJustificationLines(
                row,
                [],
                defaultJustificationType
              ),
            }
          : row
      )
    );
  };

  const updateJustificationLine = (
    materialId: string,
    lineIndex: number,
    patch: Partial<SuprimentosInventoryJustificationLine>
  ) => {
    void ensureFreshAccessTokenOnActivity();
    setJustRows((prev) =>
      prev.map((row) => {
        if (row.material_id !== materialId) return row;
        const nextLines = (row.justifications || []).map((l, idx) =>
          idx === lineIndex
            ? {
                ...l,
                ...patch,
                quantity: row.has_serial_number ? 1 : (patch.quantity ?? l.quantity),
              }
            : l
        );
        const reconciled = reconcileJustificationLinesForRow(
          row,
          nextLines,
          lineIndex,
          defaultJustificationType
        );
        return {
          ...row,
          justifications: reconciled,
        };
      })
    );
  };

  const removeJustificationLine = (materialId: string, lineIndex: number) => {
    setJustRows((prev) =>
      prev.map((row) => {
        if (row.material_id !== materialId) return row;
        const nextLines = (row.justifications || []).filter((_, idx) => idx !== lineIndex);
        return {
          ...row,
          justifications: reconcileJustificationLinesForRow(
            row,
            nextLines,
            undefined,
            defaultJustificationType
          ),
        };
      })
    );
  };

  const fillRemainingJustificationLine = (materialId: string, lineIndex: number) => {
    setJustRows((prev) =>
      prev.map((row) => {
        if (row.material_id !== materialId || row.has_serial_number) return row;
        const shortageInitial = getInventoryRowShortageInitialQty(row);
        const currentLines = row.justifications || [];
        const otherLinesSum = currentLines.reduce(
          (acc, l, idx) =>
            idx === lineIndex ? acc : acc + Math.max(0, Number(l.quantity || 0)),
          0
        );
        const needed = Math.max(
          0,
          Math.round((Math.abs(shortageInitial) - otherLinesSum) * 10000) / 10000
        );
        const nextLines = currentLines.map((l, idx) =>
          idx === lineIndex ? { ...l, quantity: needed } : l
        );
        return {
          ...row,
          justifications: reconcileJustificationLinesForRow(
            row,
            nextLines,
            lineIndex,
            defaultJustificationType
          ),
        };
      })
    );
  };

  const duplicateSerialKeys = useMemo(
    () => computeDuplicateSerialKeys(justRows),
    [justRows]
  );

  const flushValidJustificationsAutosave = useCallback(async (): Promise<boolean> => {
    if (justAutosaveTimerRef.current !== null) {
      window.clearTimeout(justAutosaveTimerRef.current);
      justAutosaveTimerRef.current = null;
    }
    if (justRetryTimerRef.current !== null) {
      window.clearTimeout(justRetryTimerRef.current);
      justRetryTimerRef.current = null;
    }

    if (justSaveInFlightRef.current) {
      justQueuedAfterFlightRef.current = true;
      return justSaveInFlightRef.current;
    }

    const ctx = justLatestContextRef.current;
    if (!ctx.workspaceId || !ctx.inv) return true;

    const dupKeys = computeDuplicateSerialKeys(ctx.rows);
    const validSignatures = new Map<string, string>();
    const validDraftSignatures = new Map<string, string>();
    const validPayloadItems: Array<{
      material_id: string;
      justifications: ReturnType<typeof extractPersistableLinesForRow>;
    }> = [];
    let changedCount = 0;

    for (const r of ctx.rows) {
      if (!isInventoryRowValidForAutosave(r, dupKeys)) continue;
      const sig = serializePersistableLinesSignature(r);
      validSignatures.set(r.material_id, sig);
      validDraftSignatures.set(r.material_id, serializeDraftLinesSignature(r));
      validPayloadItems.push({
        material_id: r.material_id,
        justifications: extractPersistableLinesForRow(r),
      });
      if (lastSavedByMaterialRef.current.get(r.material_id) !== sig) {
        changedCount += 1;
      }
    }

    if (changedCount === 0) {
      syncInventoryJustificationsDraftToStorage(
        ctx.workspaceId,
        ctx.inv.id,
        ctx.rows,
        serverDraftBaselineRef.current
      );
      setJustAutosaveState((prev) => (prev === "dirty" ? "saved" : prev));
      return true;
    }

    setJustAutosaveState("saving");
    setJustAutosaveError(null);

    const runPromise = (async (): Promise<boolean> => {
      try {
        const res = await AXIOS_INSTANCE.put<SuprimentosInventory>(
          `/api/v1/workspaces/${ctx.workspaceId}/suprimentos/inventories/${ctx.inv!.id}/justifications`,
          {
            items: validPayloadItems,
            notes: ctx.inv!.notes,
          }
        );
        for (const [matId, sig] of validSignatures.entries()) {
          lastSavedByMaterialRef.current.set(matId, sig);
        }
        for (const [matId, draftSig] of validDraftSignatures.entries()) {
          serverDraftBaselineRef.current.set(matId, draftSig);
        }
        const latestCtx = justLatestContextRef.current;
        if (latestCtx.workspaceId && latestCtx.inv) {
          syncInventoryJustificationsDraftToStorage(
            latestCtx.workspaceId,
            latestCtx.inv.id,
            latestCtx.rows,
            serverDraftBaselineRef.current
          );
        }
        if (res?.data?.id) {
          setData((prev) =>
            prev
              ? {
                  ...prev,
                  inventories: prev.inventories.map((item) =>
                    item.id === res.data.id ? res.data : item
                  ),
                }
              : prev
          );
        }
        setJustAutosaveState("saved");
        return true;
      } catch (err: any) {
        const errStatus = err?.response?.status as number | undefined;
        const isNetworkOrServerError = !errStatus || errStatus >= 500;
        const apiMessage =
          err?.response?.data?.message || err?.response?.data?.detail || null;
        const msg = isNetworkOrServerError
          ? "Sem conexão — rascunho salvo localmente (reenviando...)"
          : apiMessage || "Falha ao salvar justificativas automaticamente.";
        setJustAutosaveState("error");
        setJustAutosaveError(msg);

        if (isNetworkOrServerError && typeof window !== "undefined") {
          if (justRetryTimerRef.current !== null) {
            window.clearTimeout(justRetryTimerRef.current);
          }
          justRetryTimerRef.current = window.setTimeout(() => {
            justRetryTimerRef.current = null;
            void flushValidJustificationsAutosave();
          }, 4000);
        }
        return false;
      } finally {
        justSaveInFlightRef.current = null;
        if (justQueuedAfterFlightRef.current) {
          justQueuedAfterFlightRef.current = false;
          void flushValidJustificationsAutosave();
        }
      }
    })();

    justSaveInFlightRef.current = runPromise;
    return runPromise;
  }, []);

  useEffect(() => {
    justLatestContextRef.current = {
      workspaceId: activeWorkspace?.id || null,
      inv: justifyingInv,
      rows: justRows,
    };
    if (!activeWorkspace?.id || !justifyingInv) return;

    syncInventoryJustificationsDraftToStorage(
      activeWorkspace.id,
      justifyingInv.id,
      justRows,
      serverDraftBaselineRef.current
    );

    const dupKeys = computeDuplicateSerialKeys(justRows);
    let hasChangedValid = false;
    for (const r of justRows) {
      if (!isInventoryRowValidForAutosave(r, dupKeys)) continue;
      const sig = serializePersistableLinesSignature(r);
      if (lastSavedByMaterialRef.current.get(r.material_id) !== sig) {
        hasChangedValid = true;
        break;
      }
    }

    if (!hasChangedValid) return;

    setJustAutosaveState((prev) => (prev === "saving" ? "saving" : "dirty"));
    if (justAutosaveTimerRef.current !== null) {
      window.clearTimeout(justAutosaveTimerRef.current);
    }
    justAutosaveTimerRef.current = window.setTimeout(() => {
      justAutosaveTimerRef.current = null;
      void flushValidJustificationsAutosave();
    }, 450);

    return () => {
      if (justAutosaveTimerRef.current !== null) {
        window.clearTimeout(justAutosaveTimerRef.current);
        justAutosaveTimerRef.current = null;
      }
    };
  }, [justRows, justifyingInv, activeWorkspace?.id, flushValidJustificationsAutosave]);

  useEffect(() => {
    if (!activeWorkspace?.id || !justifyingInv || typeof window === "undefined") return;

    const handleResumeAndFlush = () => {
      void ensureFreshAccessTokenOnActivity();
      void flushValidJustificationsAutosave();
    };

    const handleVisibilityResume = () => {
      if (typeof document !== "undefined" && document.visibilityState === "visible") {
        handleResumeAndFlush();
      }
    };

    const handleSessionExpiredProtectDraft = () => {
      const latestCtx = justLatestContextRef.current;
      if (!latestCtx.workspaceId || !latestCtx.inv) return;
      syncInventoryJustificationsDraftToStorage(
        latestCtx.workspaceId,
        latestCtx.inv.id,
        latestCtx.rows,
        serverDraftBaselineRef.current
      );
      try {
        localStorage.setItem(
          getInventoryJustReopenKey(latestCtx.workspaceId),
          latestCtx.inv.id
        );
      } catch {
        // Ignora
      }
    };

    window.addEventListener("online", handleResumeAndFlush);
    window.addEventListener("focus", handleResumeAndFlush);
    window.addEventListener(AUTH_TOKEN_REFRESHED_EVENT, handleResumeAndFlush);
    window.addEventListener(AUTH_SESSION_EXPIRED_EVENT, handleSessionExpiredProtectDraft);
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", handleVisibilityResume);
    }

    return () => {
      if (justRetryTimerRef.current !== null) {
        window.clearTimeout(justRetryTimerRef.current);
        justRetryTimerRef.current = null;
      }
      window.removeEventListener("online", handleResumeAndFlush);
      window.removeEventListener("focus", handleResumeAndFlush);
      window.removeEventListener(AUTH_TOKEN_REFRESHED_EVENT, handleResumeAndFlush);
      window.removeEventListener(
        AUTH_SESSION_EXPIRED_EVENT,
        handleSessionExpiredProtectDraft
      );
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", handleVisibilityResume);
      }
    };
  }, [activeWorkspace?.id, justifyingInv, flushValidJustificationsAutosave]);

  const handleCloseJustificationsModal = () => {
    if (justRetryTimerRef.current !== null) {
      window.clearTimeout(justRetryTimerRef.current);
      justRetryTimerRef.current = null;
    }
    void flushValidJustificationsAutosave();
    setJustifyingInv(null);
  };

  const justificationStats = useMemo(
    () => computeJustificationStats(justRows, duplicateSerialKeys),
    [justRows, duplicateSerialKeys]
  );

  const handleExportJustificationsXlsx = async () => {
    if (!activeWorkspace?.id || !justifyingInv || justificationStats.hasBlockingErrors) return;
    setExportingXlsx(true);
    try {
      const saved = await flushValidJustificationsAutosave();
      if (!saved) return;
      const res = await AXIOS_INSTANCE.get(
        `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/inventories/${justifyingInv.id}/justifications/export-xlsx`,
        { responseType: "blob" }
      );
      const blob = new Blob([res.data], {
        type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `JUSTIFICATIVA_FALTAS_${justifyingInv.protocol}_${justifyingInv.depot_code || "DEP"}.xlsx`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch {
      setFeedback({
        type: "error",
        text: "Erro ao exportar planilha (.xlsx) de justificativas.",
      });
    } finally {
      setExportingXlsx(false);
    }
  };

  const materialExtraCodesMap = useMemo(() => {
    const map = new Map<string, string[]>();
    for (const m of data?.materials || []) {
      const codes: string[] = [];
      if (m.code_own) codes.push(m.code_own.toLowerCase());
      for (const rc of m.requester_codes || []) {
        if (rc.code) codes.push(rc.code.toLowerCase());
      }
      if (codes.length > 0) {
        map.set(m.id, codes);
      }
    }
    return map;
  }, [data?.materials]);

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Inventários"
        subtitle="Registro de contagem física de materiais por depósito."
        count={filteredInventories.length}
        countLabel="inventários"
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={loadData}
              disabled={loading}
            >
              <IconRefresh size={15} className={loading ? "animate-spin" : ""} />
              <span>Atualizar</span>
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => {
                setDepotId(physicalDepots[0]?.id || "");
                setResponsibleId("");
                setNotes("");
                setCreateOpen(true);
              }}
            >
              <IconPlus size={15} />
              <span>Novo Inventário</span>
            </Button>
          </div>
        }
      />

      {feedback && (
        <div
          className={`rounded-md border px-3 py-2 text-xs flex items-center justify-between ${
            feedback.type === "success"
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
              : "border-destructive/40 bg-destructive/10 text-destructive"
          }`}
        >
          <span>{feedback.text}</span>
          <button type="button" onClick={() => setFeedback(null)}>
            <IconX size={14} />
          </button>
        </div>
      )}

      <KpiGrid cols={4}>
        <KpiCard
          label="Total de Inventários"
          value={inventories.length}
          icon={<IconClipboardList size={18} />}
          variant="default"
        />
        <KpiCard
          label="Em Contagem (Abertos)"
          value={inventories.filter((i) => i.status === "IN_PROGRESS").length}
          icon={<IconEdit size={18} />}
          variant="info"
        />
        <KpiCard
          label="Contagens Concluídas"
          value={inventories.filter((i) => i.status === "CLOSED").length}
          icon={<IconCheck size={18} />}
          variant="success"
        />
        <KpiCard
          label="Com Divergências"
          value={inventories.filter((i) => i.divergent_items > 0).length}
          icon={<IconAlertTriangle size={18} />}
          variant="danger"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por protocolo, depósito, solicitante ou responsável..."
        onReset={() => {
          setSearch("");
          setStatusFilter("IN_PROGRESS");
        }}
      >
        <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
          {[
            { id: "IN_PROGRESS", label: "Em Andamento" },
            { id: "CLOSED", label: "Encerrados" },
            { id: "ALL", label: "Todos" },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setStatusFilter(t.id as "ALL" | "IN_PROGRESS" | "CLOSED")}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                statusFilter === t.id
                  ? "bg-background text-primary shadow-2xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </ListingFilters>

      <DataTableCard>
        {filteredInventories.length === 0 ? (
          <EmptyState
            icon={<IconClipboardList size={28} />}
            title={
              inventories.length > 0 && statusFilter === "IN_PROGRESS" && !search.trim()
                ? "Nenhum inventário em andamento"
                : "Nenhum inventário encontrado"
            }
            description={
              inventories.length > 0 && statusFilter === "IN_PROGRESS" && !search.trim()
                ? "Não há inventários em andamento no momento. Você pode abrir um novo ou visualizar todos os registros."
                : inventories.length > 0
                  ? "Nenhum inventário corresponde aos filtros aplicados. Tente limpar a busca ou visualizar todos os registros."
                  : "Abra um inventário para realizar a conferência física de saldos de um depósito."
            }
            action={
              <div className="flex flex-wrap items-center justify-center gap-2">
                {inventories.length > 0 && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setSearch("");
                      setStatusFilter("ALL");
                    }}
                  >
                    <span>Ver Todos</span>
                  </Button>
                )}
                <Button
                  type="button"
                  size="sm"
                  onClick={() => {
                    setDepotId(physicalDepots[0]?.id || "");
                    setCreateOpen(true);
                  }}
                >
                  <IconPlus size={15} />
                  <span>Abrir Inventário</span>
                </Button>
              </div>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-28">Protocolo</th>
                  <th className="py-2.5 px-3 w-28">Data</th>
                  <th className="py-2.5 px-3">Depósito Inventariado</th>
                  <th className="py-2.5 px-3">Solicitante</th>
                  <th className="py-2.5 px-3">Responsável</th>
                  <th className="py-2.5 px-3 w-28 text-center">Itens Contados</th>
                  <th className="py-2.5 px-3 w-28 text-center">Divergências</th>
                  <th className="py-2.5 px-3 w-32">Situação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredInventories.map((inv) => (
                  <tr key={inv.id} className="hover:bg-muted/30 transition-colors">
                    <td className="py-2 px-3 text-center">
                      <ActionMenu align="left">
                        <ActionMenuItem
                          icon={<IconEdit size={14} />}
                          onClick={() => openCountingModal(inv)}
                        >
                          {inv.status === "CLOSED" ? "1. Contagem (Conferência)" : "1. Contagem"}
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconDatabaseImport size={14} />}
                          onClick={() => openRequesterBalanceModal(inv)}
                        >
                          2. Saldo do Solicitante
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconFileSpreadsheet size={14} />}
                          onClick={() => openJustificationsModal(inv)}
                        >
                          3. Justificar Faltas
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconPaperclip size={14} />}
                          onClick={() => setAttachmentInv(inv)}
                        >
                          Anexos & Laudos
                        </ActionMenuItem>
                        <ActionMenuDivider />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          variant="danger"
                          onClick={() => handleDeleteInventory(inv)}
                        >
                          Excluir Inventário
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                    <td className="py-2 px-3 font-mono font-semibold">{inv.protocol}</td>
                    <td className="py-2 px-3 font-mono">{isoToBrDate(inv.inventory_date)}</td>
                    <td className="py-2 px-3 font-medium">
                      {formatPhysicalDepotLabel({
                        code: inv.depot_code,
                        name: inv.depot_name,
                      })}
                    </td>
                    <td className="py-2 px-3 font-medium text-foreground">
                      {inv.requester_person_name || "—"}
                    </td>
                    <td className="py-2 px-3 text-muted-foreground">
                      {inv.responsible_person_name || "—"}
                    </td>
                    <td className="py-2 px-3 text-center font-mono">
                      {inv.material_counted} / {inv.material_total}
                    </td>
                    <td className="py-2 px-3 text-center font-mono font-bold">
                      <span
                        className={
                          inv.divergent_items > 0
                            ? "text-destructive"
                            : "text-emerald-600 dark:text-emerald-400"
                        }
                      >
                        {inv.divergent_items}
                      </span>
                    </td>
                    <td className="py-2 px-3">
                      <span className="inline-flex items-center gap-1.5 font-medium">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            inv.status === "CLOSED" ? "bg-emerald-500" : "bg-amber-500"
                          }`}
                        />
                        {inv.status === "CLOSED" ? "Encerrado" : "Em Contagem"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>

      {/* Modal Abrir Inventário */}
      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        size="md"
        title="Abrir Novo Inventário"
        subtitle="Gera snapshot dos saldos atuais do depósito físico selecionado."
        footer={
          <div className="flex w-full justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setCreateOpen(false)}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="create-inventory-form"
              size="sm"
              disabled={saving}
            >
              {saving ? "Abrindo..." : "Iniciar Contagem"}
            </Button>
          </div>
        }
      >
        <form id="create-inventory-form" onSubmit={handleCreateInventory} className="space-y-3.5">
          <div>
            <label className="text-xs font-normal text-muted-foreground block mb-1">
              Depósito Físico (P3) *
            </label>
            <SearchableSelect
              value={depotId}
              onChange={setDepotId}
              placeholder="Selecione o depósito físico..."
              options={physicalDepots.map((d) => ({
                value: d.id,
                label: d.requester_person_name
                  ? `${formatPhysicalDepotLabel(d)} • ${d.requester_person_name}`
                  : formatPhysicalDepotLabel(d),
              }))}
            />
            {selectedPhysicalDepot?.requester_person_name && (
              <p className="mt-1 text-[11px] text-muted-foreground">
                Solicitante vinculado ao depósito:{" "}
                <strong className="font-semibold text-foreground">
                  {selectedPhysicalDepot.requester_person_name}
                </strong>
              </p>
            )}
          </div>
          <div>
            <label className="text-xs font-normal text-muted-foreground block mb-1">
              Responsável pela Conferência
            </label>
            <SearchableSelect
              value={responsibleId}
              onChange={setResponsibleId}
              placeholder="Opcional..."
              options={[
                { value: "", label: "— Nenhum —" },
                ...persons.map((p) => ({
                  value: p.id,
                  label: `#${p.code} ${p.name}`,
                })),
              ]}
            />
          </div>
          <div>
            <label className="text-xs font-normal text-muted-foreground block mb-1">
              Data do Balanço (DD/MM/AAAA)
            </label>
            <MaskedInput
              mask="date"
              value={invDateBr}
              onChange={(e) => setInvDateBr(e.target.value)}
              placeholder="DD/MM/AAAA"
            />
          </div>
          <div>
            <label className="text-xs font-normal text-muted-foreground block mb-1">
              Observações
            </label>
            <ClearableInput
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              onClear={() => setNotes("")}
              placeholder="Motivo ou escopo do inventário..."
            />
          </div>
        </form>
      </Modal>

      <Modal
        open={Boolean(attachmentInv)}
        onClose={() => setAttachmentInv(null)}
        size="lg"
        closeOnBackdrop
        title={attachmentInv ? `Anexos & Laudos — ${attachmentInv.protocol}` : "Anexos do Inventário"}
        subtitle="Laudos, fotos e termos vinculados a este inventário."
      >
        {attachmentInv && (
          <EntityAttachments
            entityType="suprimentos"
            entityId={attachmentInv.id}
            entityLabel={`Inventário ${attachmentInv.protocol}`}
            contextGroup="inventario"
            targetRoute="/sup/inv"
            defaultCategory="relatorio"
            title="Laudos, Planilhas Assinadas e Evidências do Inventário"
          />
        )}
      </Modal>

      <RequesterBalanceModal
        inventory={reqBalanceInv}
        rows={reqBalanceRows}
        setRows={setReqBalanceRows}
        saving={saving}
        onClose={() => setReqBalanceInv(null)}
        onSave={handleSaveRequesterBalance}
      />

      <InventoryCountModal
        inventory={countingInv}
        rows={countedRows}
        setRows={setCountedRows}
        saving={saving}
        onClose={() => setCountingInv(null)}
        onSave={handleSaveCount}
      />

      <JustificationsModal
        inventory={justifyingInv}
        rows={justRows}
        duplicateSerialKeys={duplicateSerialKeys}
        stats={justificationStats}
        justificationTypeOptions={justificationTypeOptions}
        materialExtraCodesMap={materialExtraCodesMap}
        autosaveState={justAutosaveState}
        autosaveError={justAutosaveError}
        exportingXlsx={exportingXlsx}
        onClose={handleCloseJustificationsModal}
        onExportXlsx={handleExportJustificationsXlsx}
        onAddLine={addJustificationLine}
        onDuplicateLine={duplicateJustificationLine}
        onClearMaterial={clearMaterialJustifications}
        onUpdateLine={updateJustificationLine}
        onRemoveLine={removeJustificationLine}
        onFillRemaining={fillRemainingJustificationLine}
      />
    </div>
  );
}

export default SuprimentosInventarioView;
