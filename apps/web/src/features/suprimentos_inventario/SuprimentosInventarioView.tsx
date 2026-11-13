import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconAlertTriangle,
  IconArrowsSort,
  IconCheck,
  IconClipboardList,
  IconCopy,
  IconDatabaseImport,
  IconDownload,
  IconEdit,
  IconFileSpreadsheet,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconSortAscending,
  IconSortDescending,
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
import { ColumnSelector, registerTableBaseColumns } from "@/components/ui/column-selector";
import { ConfigurableTable, DataTableCard } from "@/components/ui/data-table-card";
import { EmptyState } from "@/components/ui/empty-state";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import {
  INVENTORY_JUSTIFICATION_TYPE_OPTIONS,
  SuprimentosBootstrapResponse,
  SuprimentosInventory,
  SuprimentosInventoryJustificationLine,
  SuprimentosInventorySnapshotRow,
  brDateToIso,
  fetchSuprimentosBootstrap,
  formatPhysicalDepotLabel,
  formatQty,
  getInventoryRowShortageInitialQty,
  isoToBrDate,
} from "../suprimentos_saldos/suprimentosApi";

export const FEATURE_META = {
  id: "suprimentos_inventario",
  appId: "suprimentos",
  slug: "inventario",
  aliases: ["stock_inventory", "balanco", "inventario-depositos"],
  label: "Inventários",
  icon: IconClipboardList,
  category: "addon" as const,
  order: 30,
  showInSidebar: true,
};

const INV_COUNT_MODAL_TABLE_KEY = "/app/suprimentos/inventario:modal-contagem";
const INV_REQ_MODAL_TABLE_KEY = "/app/suprimentos/inventario:modal-saldo-solicitante";
const INV_JUST_MODAL_TABLE_KEY = "/app/suprimentos/inventario:modal-justificar-faltas";
const INV_JUST_DRAFT_PREFIX = "softforge_inv_just_draft:";
const INV_JUST_REOPEN_PREFIX = "softforge_inv_reopen_just:";

interface InventoryJustificationsLocalDraft {
  updatedAt: number;
  materials: Record<string, SuprimentosInventoryJustificationLine[]>;
}

function getInventoryJustDraftKey(workspaceId: string, inventoryId: string): string {
  return `${INV_JUST_DRAFT_PREFIX}${workspaceId}:${inventoryId}`;
}

function getInventoryJustReopenKey(workspaceId: string): string {
  return `${INV_JUST_REOPEN_PREFIX}${workspaceId}`;
}

function readInventoryJustificationsDraft(
  workspaceId?: string | null,
  inventoryId?: string | null
): InventoryJustificationsLocalDraft | null {
  if (!workspaceId || !inventoryId || typeof localStorage === "undefined") return null;
  try {
    const raw = localStorage.getItem(getInventoryJustDraftKey(workspaceId, inventoryId));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as InventoryJustificationsLocalDraft;
    if (!parsed || typeof parsed !== "object" || !parsed.materials) return null;
    return parsed;
  } catch {
    return null;
  }
}

function createBlankJustificationLine(
  indexHint = 1,
  isSerialized = false,
  defaultJustificationType = "APLICADO EM CAMPO"
): SuprimentosInventoryJustificationLine {
  return {
    id: `just-${Date.now()}-${Math.random().toString(36).slice(2, 6)}-${indexHint}`,
    serial_number: "",
    quantity: isSerialized ? 1 : 0,
    protocol: "",
    work_order_ref: "",
    occurrence_type: defaultJustificationType,
    notes: "",
  };
}

function getSerializedTargetLineCount(row: SuprimentosInventorySnapshotRow): number {
  const shortageAbs = Math.abs(getInventoryRowShortageInitialQty(row));
  return Math.max(1, Math.ceil(Math.round(shortageAbs * 10000) / 10000));
}

function getEffectiveLineJustifiedQty(
  row: SuprimentosInventorySnapshotRow,
  line: SuprimentosInventoryJustificationLine
): number {
  if (row.has_serial_number) {
    return line.serial_number.trim().length > 0 ? 1 : 0;
  }
  return Math.max(0, Number(line.quantity || 0));
}

function isSerializedLineMissingSerial(
  row: SuprimentosInventorySnapshotRow,
  line: SuprimentosInventoryJustificationLine
): boolean {
  if (!row.has_serial_number || line.serial_number.trim().length > 0) {
    return false;
  }
  return (
    Boolean(line.protocol.trim()) ||
    Boolean(line.work_order_ref.trim()) ||
    Boolean(line.notes.trim())
  );
}

function isJustificationLineCompletelyBlank(
  row: SuprimentosInventorySnapshotRow,
  line: SuprimentosInventoryJustificationLine
): boolean {
  const hasText =
    Boolean(line.serial_number.trim()) ||
    Boolean(line.protocol.trim()) ||
    Boolean(line.work_order_ref.trim()) ||
    Boolean(line.notes.trim());
  if (hasText) return false;
  if (!row.has_serial_number && Math.max(0, Number(line.quantity || 0)) > 1e-6) {
    return false;
  }
  return true;
}

function reconcileJustificationLinesForRow(
  row: SuprimentosInventorySnapshotRow,
  rawLines: SuprimentosInventoryJustificationLine[],
  preserveLineIndex?: number,
  defaultJustificationType = "APLICADO EM CAMPO"
): SuprimentosInventoryJustificationLine[] {
  const shortageInitial = getInventoryRowShortageInitialQty(row);
  const next = [...rawLines];
  const justifiedSum = next.reduce(
    (acc, l) => acc + getEffectiveLineJustifiedQty(row, l),
    0
  );
  const remaining = shortageInitial + justifiedSum;

  if (row.has_serial_number) {
    const targetCount = getSerializedTargetLineCount(row);
    if (remaining < -1e-6) {
      while (next.length < targetCount) {
        next.push(
          createBlankJustificationLine(next.length + 1, true, defaultJustificationType)
        );
      }
      if (!next.some((l) => !l.serial_number.trim())) {
        next.push(
          createBlankJustificationLine(next.length + 1, true, defaultJustificationType)
        );
      }
    } else {
      while (
        next.length > targetCount &&
        next.length > 1 &&
        next.length - 1 !== preserveLineIndex &&
        isJustificationLineCompletelyBlank(row, next[next.length - 1])
      ) {
        next.pop();
      }
    }
    return next;
  }

  if (remaining < -1e-6) {
    while (
      next.length > 1 &&
      next.length - 1 !== preserveLineIndex &&
      isJustificationLineCompletelyBlank(row, next[next.length - 1]) &&
      isJustificationLineCompletelyBlank(row, next[next.length - 2])
    ) {
      next.pop();
    }
    const hasLineWaitingForQty = next.some(
      (l) => Math.max(0, Number(l.quantity || 0)) <= 1e-6
    );
    if (!hasLineWaitingForQty) {
      next.push(
        createBlankJustificationLine(next.length + 1, false, defaultJustificationType)
      );
    }
    if (next.length === 0) {
      next.push(createBlankJustificationLine(1, false, defaultJustificationType));
    }
    return next;
  }

  const filtered = next.filter(
    (l, idx) =>
      idx === preserveLineIndex || !isJustificationLineCompletelyBlank(row, l)
  );
  return filtered.length > 0
    ? filtered
    : [createBlankJustificationLine(1, false, defaultJustificationType)];
}

function buildInitialJustificationLines(
  row: SuprimentosInventorySnapshotRow,
  existingLines: SuprimentosInventoryJustificationLine[] = [],
  defaultJustificationType = "APLICADO EM CAMPO"
): SuprimentosInventoryJustificationLine[] {
  if (!row.has_serial_number) {
    return reconcileJustificationLinesForRow(
      row,
      existingLines,
      undefined,
      defaultJustificationType
    );
  }
  const normalized: SuprimentosInventoryJustificationLine[] = existingLines
    .filter((l) => Boolean(l.serial_number.trim()))
    .map((l, idx) => ({
      ...l,
      id: l.id || `just-${idx + 1}`,
      quantity: 1,
    }));
  return reconcileJustificationLinesForRow(
    row,
    normalized,
    undefined,
    defaultJustificationType
  );
}

function extractPersistableLinesForRow(row: SuprimentosInventorySnapshotRow) {
  return (row.justifications || [])
    .filter((l) =>
      row.has_serial_number
        ? Boolean(l.serial_number.trim())
        : Math.max(0, Number(l.quantity || 0)) > 0 ||
          Boolean(l.protocol.trim()) ||
          Boolean(l.work_order_ref.trim()) ||
          Boolean(l.notes.trim())
    )
    .map((l) => ({
      id: l.id,
      serial_number: row.has_serial_number ? l.serial_number.trim() : "",
      quantity: row.has_serial_number ? 1 : Math.max(0, Number(l.quantity || 0)),
      protocol: l.protocol.trim(),
      work_order_ref: l.work_order_ref.trim(),
      occurrence_type: l.occurrence_type,
      notes: l.notes.trim(),
    }));
}

function serializePersistableLinesSignature(row: SuprimentosInventorySnapshotRow): string {
  const lines = extractPersistableLinesForRow(row).map((l) => ({
    serial_number: l.serial_number,
    quantity: l.quantity,
    protocol: l.protocol,
    work_order_ref: l.work_order_ref,
    occurrence_type: l.occurrence_type,
    notes: l.notes,
  }));
  return JSON.stringify(lines);
}

function extractAllNonBlankLinesForDraft(
  row: SuprimentosInventorySnapshotRow
): SuprimentosInventoryJustificationLine[] {
  return (row.justifications || [])
    .filter((l) => !isJustificationLineCompletelyBlank(row, l))
    .map((l) => ({
      serial_number: l.serial_number.trim(),
      quantity: row.has_serial_number ? 1 : Math.max(0, Number(l.quantity || 0)),
      protocol: l.protocol.trim(),
      work_order_ref: l.work_order_ref.trim(),
      occurrence_type: l.occurrence_type.trim() || "APLICADO EM CAMPO",
      notes: l.notes.trim(),
    }));
}

function serializeDraftLinesSignature(row: SuprimentosInventorySnapshotRow): string {
  return JSON.stringify(extractAllNonBlankLinesForDraft(row));
}

function syncInventoryJustificationsDraftToStorage(
  workspaceId: string | null,
  inventoryId: string | null,
  rows: SuprimentosInventorySnapshotRow[],
  serverBaseline: Map<string, string>
): void {
  if (!workspaceId || !inventoryId || typeof localStorage === "undefined") return;
  try {
    const key = getInventoryJustDraftKey(workspaceId, inventoryId);
    const unsavedMaterials: Record<string, SuprimentosInventoryJustificationLine[]> = {};
    for (const row of rows) {
      const draftSig = serializeDraftLinesSignature(row);
      const baselineSig = serverBaseline.get(row.material_id) ?? "[]";
      if (draftSig !== baselineSig) {
        unsavedMaterials[row.material_id] = extractAllNonBlankLinesForDraft(row);
      }
    }
    if (Object.keys(unsavedMaterials).length === 0) {
      localStorage.removeItem(key);
    } else {
      const payload: InventoryJustificationsLocalDraft = {
        updatedAt: Date.now(),
        materials: unsavedMaterials,
      };
      localStorage.setItem(key, JSON.stringify(payload));
    }
  } catch {
    // Ignora falhas de cota do navegador sem interromper a digitação
  }
}

function computeDuplicateSerialKeys(
  rows: SuprimentosInventorySnapshotRow[]
): Set<string> {
  const counts = new Map<string, number>();
  for (const r of rows) {
    if (!r.has_serial_number) continue;
    for (const l of r.justifications || []) {
      const key = l.serial_number.trim().toUpperCase();
      if (!key) continue;
      counts.set(key, (counts.get(key) || 0) + 1);
    }
  }
  const dupes = new Set<string>();
  for (const [key, cnt] of counts.entries()) {
    if (cnt > 1) dupes.add(key);
  }
  return dupes;
}

function isInventoryRowValidForAutosave(
  row: SuprimentosInventorySnapshotRow,
  dupSerialKeys: Set<string>
): boolean {
  if (row.has_serial_number) {
    for (const l of row.justifications || []) {
      if (isSerializedLineMissingSerial(row, l)) return false;
      const key = l.serial_number.trim().toUpperCase();
      if (key && dupSerialKeys.has(key)) return false;
    }
  }
  const initShortage = getInventoryRowShortageInitialQty(row);
  const justSum = (row.justifications || []).reduce(
    (acc, l) => acc + getEffectiveLineJustifiedQty(row, l),
    0
  );
  if (initShortage + justSum > 1e-6) return false;
  return true;
}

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
  const [statusFilter, setStatusFilter] = useState<"ALL" | "IN_PROGRESS" | "CLOSED">("ALL");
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

  // Modal de 2. Saldo do Solicitante (Saldo do Inventário) em Tela Cheia
  const [reqBalanceInv, setReqBalanceInv] = useState<SuprimentosInventory | null>(null);
  const [reqBalanceRows, setReqBalanceRows] = useState<SuprimentosInventorySnapshotRow[]>([]);
  const [reqModalSearch, setReqModalSearch] = useState("");
  const [reqModalItemFilter, setReqModalItemFilter] = useState<"ALL" | "WITH_BALANCE">("ALL");
  const [hideZeroReqBalance, setHideZeroReqBalance] = useState(false);
  const [reqSortField, setReqSortField] = useState<
    "requester_code" | "code" | "name" | "has_serial_number" | "requester_qty"
  >("requester_code");
  const [reqSortDir, setReqSortDir] = useState<"asc" | "desc">("asc");

  // Modal de 1. Contagem e fechamento (Tela Cheia)
  const [countingInv, setCountingInv] = useState<SuprimentosInventory | null>(null);
  const [countedRows, setCountedRows] = useState<SuprimentosInventorySnapshotRow[]>([]);
  const [modalSearch, setModalSearch] = useState("");
  const [modalItemFilter, setModalItemFilter] = useState<"ALL" | "WITH_BALANCE" | "DIVERGENT">(
    "ALL"
  );
  const [countSortField, setCountSortField] = useState<
    | "requester_code"
    | "code"
    | "name"
    | "has_serial_number"
    | "expected_qty"
    | "requester_qty"
    | "counted_qty"
    | "difference_qty"
    | "requester_difference_qty"
  >("requester_code");
  const [countSortDir, setCountSortDir] = useState<"asc" | "desc">("asc");

  // Modal de 3. Justificar Faltas (Tela Cheia) — Salvamento Automático
  const [justifyingInv, setJustifyingInv] = useState<SuprimentosInventory | null>(null);
  const [justRows, setJustRows] = useState<SuprimentosInventorySnapshotRow[]>([]);
  const [justModalSearch, setJustModalSearch] = useState("");
  const [justModalFilter, setJustModalFilter] = useState<"ALL" | "PENDING" | "JUSTIFIED">("ALL");
  const [exportingXlsx, setExportingXlsx] = useState(false);
  const [justAutosaveState, setJustAutosaveState] = useState<
    "idle" | "dirty" | "saving" | "saved" | "error"
  >("idle");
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

  const rowsWithBalanceCount = useMemo(
    () =>
      countedRows.filter(
        (r) =>
          Math.abs(Number(r.expected_qty || 0)) > 1e-6 ||
          Math.abs(Number(r.requester_qty || 0)) > 1e-6 ||
          Math.abs(Number(r.counted_qty || 0)) > 1e-6
      ).length,
    [countedRows]
  );

  const divergentRowsCount = useMemo(
    () =>
      countedRows.filter(
        (r) =>
          Math.abs(Number(r.counted_qty || 0) - Number(r.expected_qty || 0)) > 1e-6 ||
          Math.abs(Number(r.counted_qty || 0) - Number(r.requester_qty || 0)) > 1e-6
      ).length,
    [countedRows]
  );

  const filteredCountedRows = useMemo(() => {
    const q = modalSearch.trim().toLowerCase();
    const filtered = countedRows.filter((r) => {
      const diffSys = Number(r.counted_qty || 0) - Number(r.expected_qty || 0);
      const diffReq = Number(r.counted_qty || 0) - Number(r.requester_qty || 0);
      if (
        modalItemFilter === "WITH_BALANCE" &&
        Math.abs(Number(r.expected_qty || 0)) <= 1e-6 &&
        Math.abs(Number(r.requester_qty || 0)) <= 1e-6 &&
        Math.abs(Number(r.counted_qty || 0)) <= 1e-6
      ) {
        return false;
      }
      if (
        modalItemFilter === "DIVERGENT" &&
        Math.abs(diffSys) <= 1e-6 &&
        Math.abs(diffReq) <= 1e-6
      ) {
        return false;
      }
      if (!q) return true;
      return (
        String(r.code || "")
          .toLowerCase()
          .includes(q) ||
        String(r.requester_code || "")
          .toLowerCase()
          .includes(q) ||
        String(r.name || "")
          .toLowerCase()
          .includes(q)
      );
    });
    const dir = countSortDir === "asc" ? 1 : -1;
    const compareReqCode = (a: SuprimentosInventorySnapshotRow, b: SuprimentosInventorySnapshotRow) => {
      const aCode = String(a.requester_code || "").trim();
      const bCode = String(b.requester_code || "").trim();
      if (!aCode && bCode) return 1;
      if (aCode && !bCode) return -1;
      const cmp = aCode.localeCompare(bCode, "pt-BR", { numeric: true, sensitivity: "base" });
      if (cmp !== 0) return cmp;
      return String(a.code || "").localeCompare(String(b.code || ""), "pt-BR", {
        numeric: true,
        sensitivity: "base",
      });
    };
    return [...filtered].sort((a, b) => {
      if (countSortField === "requester_code") {
        return compareReqCode(a, b) * dir;
      }
      if (countSortField === "code") {
        const cmp = String(a.code || "").localeCompare(String(b.code || ""), "pt-BR", {
          numeric: true,
          sensitivity: "base",
        });
        return cmp !== 0 ? cmp * dir : compareReqCode(a, b);
      }
      if (countSortField === "name") {
        const cmp = String(a.name || "").localeCompare(String(b.name || ""), "pt-BR", {
          numeric: true,
          sensitivity: "base",
        });
        return cmp !== 0 ? cmp * dir : compareReqCode(a, b);
      }
      if (countSortField === "has_serial_number") {
        const cmp = Number(Boolean(a.has_serial_number)) - Number(Boolean(b.has_serial_number));
        return cmp !== 0 ? cmp * dir : compareReqCode(a, b);
      }
      const getNum = (row: SuprimentosInventorySnapshotRow) => {
        if (countSortField === "expected_qty") return Number(row.expected_qty || 0);
        if (countSortField === "requester_qty") return Number(row.requester_qty || 0);
        if (countSortField === "counted_qty") return Number(row.counted_qty || 0);
        if (countSortField === "difference_qty") {
          return Number(row.counted_qty || 0) - Number(row.expected_qty || 0);
        }
        return Number(row.counted_qty || 0) - Number(row.requester_qty || 0);
      };
      const diff = getNum(a) - getNum(b);
      return Math.abs(diff) > 1e-6 ? diff * dir : compareReqCode(a, b);
    });
  }, [countedRows, modalSearch, modalItemFilter, countSortField, countSortDir]);

  const reqRowsWithBalanceCount = useMemo(
    () =>
      reqBalanceRows.filter((r) => Math.abs(Number(r.requester_qty || 0)) > 1e-6).length,
    [reqBalanceRows]
  );

  const filteredReqBalanceRows = useMemo(() => {
    const q = reqModalSearch.trim().toLowerCase();
    const filtered = reqBalanceRows.filter((r) => {
      if (
        (hideZeroReqBalance || reqModalItemFilter === "WITH_BALANCE") &&
        Math.abs(Number(r.requester_qty || 0)) <= 1e-6
      ) {
        return false;
      }
      if (!q) return true;
      return (
        String(r.code || "")
          .toLowerCase()
          .includes(q) ||
        String(r.requester_code || "")
          .toLowerCase()
          .includes(q) ||
        String(r.name || "")
          .toLowerCase()
          .includes(q)
      );
    });
    const dir = reqSortDir === "asc" ? 1 : -1;
    const compareReqCode = (a: SuprimentosInventorySnapshotRow, b: SuprimentosInventorySnapshotRow) => {
      const aCode = String(a.requester_code || "").trim();
      const bCode = String(b.requester_code || "").trim();
      if (!aCode && bCode) return 1;
      if (aCode && !bCode) return -1;
      const cmp = aCode.localeCompare(bCode, "pt-BR", { numeric: true, sensitivity: "base" });
      if (cmp !== 0) return cmp;
      return String(a.code || "").localeCompare(String(b.code || ""), "pt-BR", {
        numeric: true,
        sensitivity: "base",
      });
    };
    return [...filtered].sort((a, b) => {
      if (reqSortField === "requester_code") {
        return compareReqCode(a, b) * dir;
      }
      if (reqSortField === "code") {
        const cmp = String(a.code || "").localeCompare(String(b.code || ""), "pt-BR", {
          numeric: true,
          sensitivity: "base",
        });
        return cmp !== 0 ? cmp * dir : compareReqCode(a, b);
      }
      if (reqSortField === "name") {
        const cmp = String(a.name || "").localeCompare(String(b.name || ""), "pt-BR", {
          numeric: true,
          sensitivity: "base",
        });
        return cmp !== 0 ? cmp * dir : compareReqCode(a, b);
      }
      if (reqSortField === "has_serial_number") {
        const cmp = Number(Boolean(a.has_serial_number)) - Number(Boolean(b.has_serial_number));
        return cmp !== 0 ? cmp * dir : compareReqCode(a, b);
      }
      const diff = Number(a.requester_qty || 0) - Number(b.requester_qty || 0);
      return Math.abs(diff) > 1e-6 ? diff * dir : compareReqCode(a, b);
    });
  }, [reqBalanceRows, reqModalSearch, reqModalItemFilter, hideZeroReqBalance, reqSortField, reqSortDir]);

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
    setReqModalSearch("");
    setReqModalItemFilter("ALL");
    setHideZeroReqBalance(false);
    setReqSortField("requester_code");
    setReqSortDir("asc");
  };

  const openCountingModal = (inv: SuprimentosInventory) => {
    setCountingInv(inv);
    setCountedRows(inv.items_snapshot || []);
    setModalSearch("");
    setModalItemFilter("ALL");
    setCountSortField("requester_code");
    setCountSortDir("asc");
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

      // Restaura rascunho local pendente (se houver queda anterior de rede ou relogin após 7 dias)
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
      setJustModalSearch("");
      setJustModalFilter("ALL");
    },
    [activeWorkspace?.id, defaultJustificationType]
  );

  // Reabre automaticamente o modal de justificativas e restaura o rascunho se o operador acabou de relogar após expiração de 7 dias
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
        if (typeof afterIndex === "number" && afterIndex >= 0 && afterIndex < currentLines.length) {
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
        const nextLines = (row.justifications || []).filter(
          (_, idx) => idx !== lineIndex
        );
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

    // Persiste rascunho local imediatamente a cada edição antes mesmo do envio de rede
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

  // Retoma autosave automaticamente ao restabelecer internet, foco ou renovação de sessão; protege rascunho se expirar após 7 dias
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

  const justificationStats = useMemo(() => {
    let totalShortage = 0;
    let totalJustified = 0;
    let pendingMaterials = 0;
    let justifiedMaterials = 0;
    let exceededMaterials = 0;
    let missingSerialLinesCount = 0;
    let duplicateSerialLinesCount = 0;
    for (const r of justRows) {
      const initShortage = getInventoryRowShortageInitialQty(r);
      const lines = r.justifications || [];
      const justSum = lines.reduce(
        (acc, l) => acc + getEffectiveLineJustifiedQty(r, l),
        0
      );
      if (r.has_serial_number) {
        for (const l of lines) {
          if (isSerializedLineMissingSerial(r, l)) {
            missingSerialLinesCount += 1;
          }
          const sKey = l.serial_number.trim().toUpperCase();
          if (sKey && duplicateSerialKeys.has(sKey)) {
            duplicateSerialLinesCount += 1;
          }
        }
      }
      totalShortage += initShortage;
      totalJustified += justSum;
      const rem = initShortage + justSum;
      if (rem < -1e-6) {
        pendingMaterials += 1;
      } else if (rem > 1e-6) {
        exceededMaterials += 1;
        pendingMaterials += 1;
      } else {
        justifiedMaterials += 1;
      }
    }
    return {
      totalShortage,
      totalJustified,
      totalRemaining: totalShortage + totalJustified,
      pendingMaterials,
      justifiedMaterials,
      exceededMaterials,
      missingSerialLinesCount,
      duplicateSerialLinesCount,
      hasBlockingErrors:
        exceededMaterials > 0 ||
        missingSerialLinesCount > 0 ||
        duplicateSerialLinesCount > 0,
    };
  }, [justRows, duplicateSerialKeys]);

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

  const filteredJustRows = useMemo(() => {
    const q = justModalSearch.trim().toLowerCase();
    return justRows.filter((r) => {
      const initShortage = getInventoryRowShortageInitialQty(r);
      const justSum = (r.justifications || []).reduce(
        (acc, l) => acc + getEffectiveLineJustifiedQty(r, l),
        0
      );
      const rem = initShortage + justSum;
      if (justModalFilter === "PENDING" && Math.abs(rem) <= 1e-6) return false;
      if (justModalFilter === "JUSTIFIED" && Math.abs(rem) > 1e-6) return false;
      if (!q) return true;
      const extraCodes = materialExtraCodesMap.get(r.material_id) || [];
      const matchMat =
        String(r.requester_code || "")
          .toLowerCase()
          .includes(q) ||
        String(r.code || "")
          .toLowerCase()
          .includes(q) ||
        extraCodes.some((c) => c.includes(q)) ||
        String(r.name || "")
          .toLowerCase()
          .includes(q);
      if (matchMat) return true;
      return (r.justifications || []).some(
        (l) =>
          l.serial_number.toLowerCase().includes(q) ||
          l.protocol.toLowerCase().includes(q) ||
          l.work_order_ref.toLowerCase().includes(q) ||
          l.occurrence_type.toLowerCase().includes(q) ||
          l.notes.toLowerCase().includes(q)
      );
    });
  }, [justRows, justModalSearch, justModalFilter, materialExtraCodesMap]);

  const toggleReqSort = (
    field: "requester_code" | "code" | "name" | "has_serial_number" | "requester_qty"
  ) => {
    if (reqSortField === field) {
      setReqSortDir((prev) => (prev === "asc" ? "desc" : "asc"));
    } else {
      setReqSortField(field);
      setReqSortDir("asc");
    }
  };

  const toggleCountSort = (
    field:
      | "requester_code"
      | "code"
      | "name"
      | "has_serial_number"
      | "expected_qty"
      | "requester_qty"
      | "counted_qty"
      | "difference_qty"
      | "requester_difference_qty"
  ) => {
    if (countSortField === field) {
      setCountSortDir((prev) => (prev === "asc" ? "desc" : "asc"));
    } else {
      setCountSortField(field);
      setCountSortDir("asc");
    }
  };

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
          setStatusFilter("ALL");
        }}
      >
        <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
          {[
            { id: "ALL", label: "Todos" },
            { id: "IN_PROGRESS", label: "Em Andamento" },
            { id: "CLOSED", label: "Encerrados" },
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
            title="Nenhum inventário encontrado"
            description="Abra um inventário para realizar a conferência física de saldos de um depósito."
            action={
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

      {/* Modal de Saldo do Inventário (Solicitante) em Tela Cheia (100vw × 100vh) */}
      <Modal
        open={Boolean(reqBalanceInv)}
        onClose={() => setReqBalanceInv(null)}
        size="full"
        allowFullscreenToggle
        icon={<IconDatabaseImport size={18} />}
        title={
          reqBalanceInv
            ? `Saldo do Inventário (Solicitante) — ${reqBalanceInv.protocol}`
            : ""
        }
        subtitle={
          reqBalanceInv
            ? `${formatPhysicalDepotLabel({
                code: reqBalanceInv.depot_code,
                name: reqBalanceInv.depot_name,
              })}${
                reqBalanceInv.requester_person_name
                  ? ` • Solicitante: ${reqBalanceInv.requester_person_name}`
                  : ""
              } • Data: ${isoToBrDate(
                reqBalanceInv.inventory_date
              )} • Alimente o saldo isolado informado pelo Solicitante`
            : ""
        }
        subHeader={
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <div className="w-72 sm:w-80">
                <ClearableInput
                  value={reqModalSearch}
                  onChange={(e) => setReqModalSearch(e.target.value)}
                  onClear={() => setReqModalSearch("")}
                  leftIcon={<IconSearch size={14} />}
                  placeholder="Buscar por SKU, Cód. Solicitante ou nome..."
                  className="h-8 text-xs"
                />
              </div>

              <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
                {[
                  { id: "ALL", label: `Todos (${reqBalanceRows.length})` },
                  { id: "WITH_BALANCE", label: `Com Saldo (${reqRowsWithBalanceCount})` },
                ].map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => {
                      const nextTab = tab.id as "ALL" | "WITH_BALANCE";
                      setReqModalItemFilter(nextTab);
                      if (nextTab === "ALL") {
                        setHideZeroReqBalance(false);
                      }
                    }}
                    className={`px-2.5 py-1 rounded font-medium transition-colors ${
                      reqModalItemFilter === tab.id && !hideZeroReqBalance
                        ? "bg-background text-primary shadow-2xs"
                        : reqModalItemFilter === tab.id && tab.id === "WITH_BALANCE"
                          ? "bg-background text-primary shadow-2xs"
                          : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              <Switch
                size="sm"
                checked={hideZeroReqBalance}
                onCheckedChange={(checked) => {
                  setHideZeroReqBalance(checked);
                }}
                label="Ocultar saldo 0"
                className="items-center rounded-md border border-border bg-muted/20 px-2.5 py-1.5"
              />
            </div>

            <div className="flex flex-wrap items-center gap-4 text-xs">
              <div className="flex items-center gap-1.5 text-muted-foreground">
                <span>Catálogo:</span>
                <strong className="font-mono text-foreground">{reqBalanceRows.length}</strong>
              </div>
              <div className="flex items-center gap-1.5 text-muted-foreground">
                <span>Com Saldo:</span>
                <strong className="font-mono text-foreground">{reqRowsWithBalanceCount}</strong>
              </div>
              <ColumnSelector tableKey={INV_REQ_MODAL_TABLE_KEY} />
            </div>
          </div>
        }
        bodyClassName="p-0"
        footer={
          reqBalanceInv ? (
            <>
              <div className="text-xs text-muted-foreground">
                Exibindo{" "}
                <strong className="font-mono text-foreground">
                  {filteredReqBalanceRows.length}
                </strong>{" "}
                de{" "}
                <strong className="font-mono text-foreground">
                  {reqBalanceRows.length}
                </strong>{" "}
                materiais •{" "}
                <strong className="font-mono text-foreground">
                  {reqRowsWithBalanceCount}
                </strong>{" "}
                item(ns) com saldo informado pelo Solicitante
              </div>

              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setReqBalanceInv(null)}
                >
                  Fechar
                </Button>
                <Button
                  type="button"
                  size="sm"
                  disabled={saving}
                  onClick={handleSaveRequesterBalance}
                >
                  <IconCheck size={15} />
                  <span>{saving ? "Salvando..." : "Salvar"}</span>
                </Button>
              </div>
            </>
          ) : null
        }
      >
        {reqBalanceRows.length === 0 ? (
          <div className="p-10 text-center text-muted-foreground">
            Nenhum material ativo encontrado no catálogo no momento da abertura.
          </div>
        ) : filteredReqBalanceRows.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <p className="text-muted-foreground">
              Nenhum material corresponde ao filtro ou busca atual.
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                setReqModalSearch("");
                setReqModalItemFilter("ALL");
                setHideZeroReqBalance(false);
              }}
            >
              Limpar Filtro
            </Button>
          </div>
        ) : (
          <ConfigurableTable tableKey={INV_REQ_MODAL_TABLE_KEY}>
            <table className="w-full text-xs border-collapse sf-canonical-table">
            <thead className="sticky top-0 z-10 bg-muted/95 backdrop-blur border-b border-border text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="py-2.5 px-4 text-left w-28 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleReqSort("code")}
                    className="inline-flex items-center gap-1 uppercase hover:text-foreground transition-colors"
                  >
                    <span>SKU</span>
                    {reqSortField === "code" ? (
                      reqSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-left w-36 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleReqSort("requester_code")}
                    className="inline-flex items-center gap-1 uppercase hover:text-foreground transition-colors"
                  >
                    <span>Cód. Solicitante</span>
                    {reqSortField === "requester_code" ? (
                      reqSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-left whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleReqSort("name")}
                    className="inline-flex items-center gap-1 uppercase hover:text-foreground transition-colors"
                  >
                    <span>Material</span>
                    {reqSortField === "name" ? (
                      reqSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-center w-32 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleReqSort("has_serial_number")}
                    className="inline-flex items-center gap-1 uppercase hover:text-foreground transition-colors"
                  >
                    <span>Controle</span>
                    {reqSortField === "has_serial_number" ? (
                      reqSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-right w-44 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleReqSort("requester_qty")}
                    className="inline-flex items-center justify-end gap-1 uppercase hover:text-foreground transition-colors ml-auto"
                  >
                    <span>Saldo Solicitante</span>
                    {reqSortField === "requester_qty" ? (
                      reqSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filteredReqBalanceRows.map((r) => (
                <tr
                  key={r.material_id}
                  className="hover:bg-muted/40 transition-colors"
                >
                  <td className="py-2 px-4 font-mono font-semibold text-primary whitespace-nowrap">
                    {r.code}
                  </td>
                  <td className="py-2 px-4 font-mono text-muted-foreground whitespace-nowrap">
                    {r.requester_code || "—"}
                  </td>
                  <td className="py-2 px-4 font-medium text-foreground whitespace-nowrap">
                    {r.name}
                  </td>
                  <td className="py-2 px-4 text-center text-muted-foreground whitespace-nowrap">
                    {r.has_serial_number ? "Serializado" : "Quantidade"}
                  </td>
                  <td className="py-2 px-4 text-right whitespace-nowrap">
                    <div className="inline-block w-36">
                      <ClearableInput
                        type="number"
                        step="0.01"
                        value={String(r.requester_qty ?? 0)}
                        onChange={(e) => {
                          const val = Number(e.target.value || 0);
                          setReqBalanceRows((prev) =>
                            prev.map((item) =>
                              item.material_id === r.material_id
                                ? {
                                    ...item,
                                    requester_qty: val,
                                    requester_difference_qty:
                                      Number(item.counted_qty || 0) - val,
                                  }
                                : item
                            )
                          );
                        }}
                        className="h-7 text-right font-mono"
                      />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </ConfigurableTable>
        )}
      </Modal>

      {/* Modal de 1. Contagem Física em Tela Cheia (100vw × 100vh) */}
      <Modal
        open={Boolean(countingInv)}
        onClose={() => setCountingInv(null)}
        size="full"
        allowFullscreenToggle
        icon={<IconClipboardList size={18} />}
        title={
          countingInv
            ? `${
                countingInv.status === "CLOSED"
                  ? "1. Contagem (Conferência)"
                  : "1. Contagem de Inventário"
              } — ${countingInv.protocol}`
            : ""
        }
        subtitle={
          countingInv
            ? `${formatPhysicalDepotLabel({
                code: countingInv.depot_code,
                name: countingInv.depot_name,
              })}${
                countingInv.requester_person_name
                  ? ` • Solicitante: ${countingInv.requester_person_name}`
                  : ""
              } • Data: ${isoToBrDate(countingInv.inventory_date)}${
                countingInv.responsible_person_name
                  ? ` • Responsável: ${countingInv.responsible_person_name}`
                  : ""
              }`
            : ""
        }
        subHeader={
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <div className="w-72 sm:w-80">
                <ClearableInput
                  value={modalSearch}
                  onChange={(e) => setModalSearch(e.target.value)}
                  onClear={() => setModalSearch("")}
                  leftIcon={<IconSearch size={14} />}
                  placeholder="Buscar por código, Cód. Solicitante ou nome..."
                  className="h-8 text-xs"
                />
              </div>

              <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
                {[
                  { id: "ALL", label: `Todos (${countedRows.length})` },
                  { id: "WITH_BALANCE", label: `Com Saldo (${rowsWithBalanceCount})` },
                  { id: "DIVERGENT", label: `Divergentes (${divergentRowsCount})` },
                ].map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() =>
                      setModalItemFilter(tab.id as "ALL" | "WITH_BALANCE" | "DIVERGENT")
                    }
                    className={`px-2.5 py-1 rounded font-medium transition-colors ${
                      modalItemFilter === tab.id
                        ? "bg-background text-primary shadow-2xs"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-4 text-xs">
              <div className="flex items-center gap-1.5 text-muted-foreground">
                <span>Catálogo:</span>
                <strong className="font-mono text-foreground">{countedRows.length}</strong>
              </div>
              <div className="flex items-center gap-1.5 text-muted-foreground">
                <span>Com Saldo:</span>
                <strong className="font-mono text-foreground">{rowsWithBalanceCount}</strong>
              </div>
              <div className="flex items-center gap-1.5 text-muted-foreground">
                <span>Divergências:</span>
                <strong
                  className={`font-mono ${
                    divergentRowsCount > 0
                      ? "text-destructive"
                      : "text-emerald-600 dark:text-emerald-400"
                  }`}
                >
                  {divergentRowsCount}
                </strong>
              </div>
              <ColumnSelector tableKey={INV_COUNT_MODAL_TABLE_KEY} />
            </div>
          </div>
        }
        bodyClassName="p-0"
        footer={
          countingInv ? (
            <>
              <div className="text-xs text-muted-foreground">
                Exibindo <strong className="font-mono text-foreground">{filteredCountedRows.length}</strong> de{" "}
                <strong className="font-mono text-foreground">{countedRows.length}</strong> materiais
                {divergentRowsCount > 0 ? (
                  <span className="ml-2 text-destructive font-medium">
                    • {divergentRowsCount} item(ns) com divergência de saldo
                  </span>
                ) : (
                  <span className="ml-2 text-emerald-600 dark:text-emerald-400 font-medium">
                    • Sem divergências pendentes
                  </span>
                )}
              </div>

              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setCountingInv(null)}
                >
                  Fechar
                </Button>
                {countingInv.status !== "CLOSED" && (
                  <>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={saving}
                      onClick={() => handleSaveCount(false)}
                    >
                      {saving ? "Salvando..." : "Salvar"}
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      disabled={saving}
                      onClick={() => handleSaveCount(true)}
                    >
                      <IconCheck size={15} />
                      <span>Concluir Contagem</span>
                    </Button>
                  </>
                )}
              </div>
            </>
          ) : null
        }
      >
        {countedRows.length === 0 ? (
          <div className="p-10 text-center text-muted-foreground">
            Nenhum material ativo encontrado no catálogo no momento da abertura.
          </div>
        ) : filteredCountedRows.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <p className="text-muted-foreground">
              Nenhum material corresponde ao filtro ou busca atual.
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                setModalSearch("");
                setModalItemFilter("ALL");
              }}
            >
              Limpar Filtro
            </Button>
          </div>
        ) : (
          <ConfigurableTable tableKey={INV_COUNT_MODAL_TABLE_KEY}>
            <table className="w-full text-xs border-collapse sf-canonical-table">
            <thead className="sticky top-0 z-10 bg-muted/95 backdrop-blur border-b border-border text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="py-2.5 px-4 text-left w-28 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleCountSort("code")}
                    className="inline-flex items-center gap-1 uppercase hover:text-foreground transition-colors"
                  >
                    <span>SKU</span>
                    {countSortField === "code" ? (
                      countSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-left w-36 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleCountSort("requester_code")}
                    className="inline-flex items-center gap-1 uppercase hover:text-foreground transition-colors"
                  >
                    <span>Cód. Solicitante</span>
                    {countSortField === "requester_code" ? (
                      countSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-left whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleCountSort("name")}
                    className="inline-flex items-center gap-1 uppercase hover:text-foreground transition-colors"
                  >
                    <span>Material</span>
                    {countSortField === "name" ? (
                      countSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-center w-32 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleCountSort("has_serial_number")}
                    className="inline-flex items-center gap-1 uppercase hover:text-foreground transition-colors"
                  >
                    <span>Controle</span>
                    {countSortField === "has_serial_number" ? (
                      countSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-right w-32 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleCountSort("expected_qty")}
                    className="inline-flex items-center justify-end gap-1 uppercase hover:text-foreground transition-colors ml-auto"
                  >
                    <span>Saldo Sistema</span>
                    {countSortField === "expected_qty" ? (
                      countSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-right w-36 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleCountSort("requester_qty")}
                    className="inline-flex items-center justify-end gap-1 uppercase hover:text-foreground transition-colors ml-auto"
                  >
                    <span>Saldo Solicitante</span>
                    {countSortField === "requester_qty" ? (
                      countSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-right w-44 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleCountSort("counted_qty")}
                    className="inline-flex items-center justify-end gap-1 uppercase hover:text-foreground transition-colors ml-auto"
                  >
                    <span>Contagem Física</span>
                    {countSortField === "counted_qty" ? (
                      countSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-right w-32 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleCountSort("difference_qty")}
                    className="inline-flex items-center justify-end gap-1 uppercase hover:text-foreground transition-colors ml-auto"
                  >
                    <span>Dif. Sistema</span>
                    {countSortField === "difference_qty" ? (
                      countSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
                <th className="py-2.5 px-4 text-right w-36 whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleCountSort("requester_difference_qty")}
                    className="inline-flex items-center justify-end gap-1 uppercase hover:text-foreground transition-colors ml-auto"
                  >
                    <span>Dif. Solicitante</span>
                    {countSortField === "requester_difference_qty" ? (
                      countSortDir === "asc" ? (
                        <IconSortAscending size={13} className="text-primary" />
                      ) : (
                        <IconSortDescending size={13} className="text-primary" />
                      )
                    ) : (
                      <IconArrowsSort size={12} className="opacity-50" />
                    )}
                  </button>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filteredCountedRows.map((r) => {
                const reqQty = Number(r.requester_qty || 0);
                const diffSys = Number(r.counted_qty || 0) - Number(r.expected_qty || 0);
                const diffReq = Number(r.counted_qty || 0) - reqQty;
                return (
                  <tr
                    key={r.material_id}
                    className="hover:bg-muted/40 transition-colors"
                  >
                    <td className="py-2 px-4 font-mono font-semibold text-primary whitespace-nowrap">
                      {r.code}
                    </td>
                    <td className="py-2 px-4 font-mono text-muted-foreground whitespace-nowrap">
                      {r.requester_code || "—"}
                    </td>
                    <td className="py-2 px-4 font-medium text-foreground whitespace-nowrap">
                      {r.name}
                    </td>
                    <td className="py-2 px-4 text-center text-muted-foreground whitespace-nowrap">
                      {r.has_serial_number ? "Serializado" : "Quantidade"}
                    </td>
                    <td className="py-2 px-4 text-right font-mono whitespace-nowrap">
                      {formatQty(r.expected_qty)}
                    </td>
                    <td className="py-2 px-4 text-right font-mono whitespace-nowrap">
                      {formatQty(reqQty)}
                    </td>
                    <td className="py-2 px-4 text-right whitespace-nowrap">
                      <div className="inline-block w-36">
                        <ClearableInput
                          type="number"
                          step="0.01"
                          disabled={countingInv?.status === "CLOSED"}
                          value={String(r.counted_qty)}
                          onChange={(e) => {
                            const val = Number(e.target.value || 0);
                            setCountedRows((prev) =>
                              prev.map((item) =>
                                item.material_id === r.material_id
                                  ? {
                                      ...item,
                                      counted_qty: val,
                                      difference_qty: val - item.expected_qty,
                                      requester_difference_qty:
                                        val - Number(item.requester_qty || 0),
                                    }
                                  : item
                              )
                            );
                          }}
                          className="h-7 text-right font-mono"
                        />
                      </div>
                    </td>
                    <td
                      className={`py-2 px-4 text-right font-mono font-bold whitespace-nowrap ${
                        Math.abs(diffSys) <= 1e-6
                          ? "text-muted-foreground"
                          : diffSys > 0
                            ? "text-emerald-600 dark:text-emerald-400"
                            : "text-destructive"
                      }`}
                    >
                      {diffSys > 0 ? `+${formatQty(diffSys)}` : formatQty(diffSys)}
                    </td>
                    <td
                      className={`py-2 px-4 text-right font-mono font-bold whitespace-nowrap ${
                        Math.abs(diffReq) <= 1e-6
                          ? "text-muted-foreground"
                          : diffReq > 0
                            ? "text-emerald-600 dark:text-emerald-400"
                            : "text-destructive"
                      }`}
                    >
                      {diffReq > 0 ? `+${formatQty(diffReq)}` : formatQty(diffReq)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          </ConfigurableTable>
        )}
      </Modal>

      {/* Modal de 3. Justificar Faltas em Tela Cheia (100vw × 100vh) — Salvamento Automático */}
      <Modal
        open={Boolean(justifyingInv)}
        onClose={handleCloseJustificationsModal}
        size="full"
        allowFullscreenToggle
        icon={<IconFileSpreadsheet size={18} />}
        title={
          justifyingInv ? `3. Justificar Faltas — ${justifyingInv.protocol}` : ""
        }
        subtitle={
          justifyingInv
            ? `${formatPhysicalDepotLabel({
                code: justifyingInv.depot_code,
                name: justifyingInv.depot_name,
              })}${
                justifyingInv.requester_person_name
                  ? ` • Solicitante: ${justifyingInv.requester_person_name}`
                  : ""
              } • Data: ${isoToBrDate(
                justifyingInv.inventory_date
              )} • Salvamento automático ao digitar`
            : ""
        }
        subHeader={
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <div className="w-72 sm:w-80">
                <ClearableInput
                  value={justModalSearch}
                  onChange={(e) => setJustModalSearch(e.target.value)}
                  onClear={() => setJustModalSearch("")}
                  leftIcon={<IconSearch size={14} />}
                  placeholder="Buscar por código, material, serial, protocolo ou OS..."
                  className="h-8 text-xs"
                />
              </div>

              <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
                {[
                  { id: "ALL", label: `Todos c/ Falta (${justRows.length})` },
                  {
                    id: "PENDING",
                    label: `Pendentes (${justificationStats.pendingMaterials})`,
                  },
                  {
                    id: "JUSTIFIED",
                    label: `Justificados (${justificationStats.justifiedMaterials})`,
                  },
                ].map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() =>
                      setJustModalFilter(tab.id as "ALL" | "PENDING" | "JUSTIFIED")
                    }
                    className={`px-2.5 py-1 rounded font-medium transition-colors ${
                      justModalFilter === tab.id
                        ? "bg-background text-primary shadow-2xs"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-4 text-xs">
              <div className="flex items-center gap-1.5 text-muted-foreground">
                <span>Materiais c/ Falta:</span>
                <strong className="font-mono text-foreground">{justRows.length}</strong>
              </div>
              <div className="flex items-center gap-1.5 text-muted-foreground">
                <span>Falta Original:</span>
                <strong className="font-mono text-destructive">
                  {formatQty(justificationStats.totalShortage)}
                </strong>
              </div>
              <div className="flex items-center gap-1.5 text-muted-foreground">
                <span>Justificado:</span>
                <strong className="font-mono text-emerald-600 dark:text-emerald-400">
                  +{formatQty(justificationStats.totalJustified)}
                </strong>
              </div>
              <div className="flex items-center gap-1.5 text-muted-foreground">
                <span>Restante:</span>
                <strong
                  className={`font-mono ${
                    justificationStats.totalRemaining < -1e-6
                      ? "text-destructive"
                      : "text-emerald-600 dark:text-emerald-400"
                  }`}
                >
                  {formatQty(justificationStats.totalRemaining)}
                </strong>
              </div>
              <ColumnSelector tableKey={INV_JUST_MODAL_TABLE_KEY} />
            </div>
          </div>
        }
        bodyClassName="p-0"
        footer={
          justifyingInv ? (
            <>
              <div className="text-xs text-muted-foreground">
                Exibindo{" "}
                <strong className="font-mono text-foreground">
                  {filteredJustRows.length}
                </strong>{" "}
                de{" "}
                <strong className="font-mono text-foreground">
                  {justRows.length}
                </strong>{" "}
                materiais com falta •{" "}
                <strong className="font-mono text-emerald-600 dark:text-emerald-400">
                  +{formatQty(justificationStats.totalJustified)}
                </strong>{" "}
                justificado(s) • Restante a justificar:{" "}
                <strong
                  className={`font-mono ${
                    justificationStats.totalRemaining < -1e-6 ||
                    justificationStats.exceededMaterials > 0
                      ? "text-destructive"
                      : "text-emerald-600 dark:text-emerald-400"
                  }`}
                >
                  {formatQty(justificationStats.totalRemaining)}
                </strong>
                {justificationStats.exceededMaterials > 0 && (
                  <span className="ml-2 font-semibold text-destructive">
                    • {justificationStats.exceededMaterials} material(is) passaram de 0
                    (ajuste para gravar)
                  </span>
                )}
                {justificationStats.duplicateSerialLinesCount > 0 && (
                  <span className="ml-2 font-semibold text-destructive">
                    • Serial duplicado detectado (ajuste para gravar)
                  </span>
                )}
                {justificationStats.missingSerialLinesCount > 0 && (
                  <span className="ml-2 font-semibold text-destructive">
                    • {justificationStats.missingSerialLinesCount} linha(s) sem Serial
                    obrigatório
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-3">
                {justificationStats.hasBlockingErrors ? (
                  <span
                    data-testid="just-autosave-status"
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-destructive"
                  >
                    <IconAlertTriangle size={14} />
                    <span>Aguardando correção</span>
                  </span>
                ) : justAutosaveState === "saving" || justAutosaveState === "dirty" ? (
                  <span
                    data-testid="just-autosave-status"
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground"
                  >
                    <IconRefresh size={14} className="animate-spin" />
                    <span>Salvando...</span>
                  </span>
                ) : justAutosaveState === "error" ? (
                  <span
                    data-testid="just-autosave-status"
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-destructive"
                  >
                    <IconAlertTriangle size={14} />
                    <span>{justAutosaveError || "Falha ao gravar"}</span>
                  </span>
                ) : justAutosaveState === "saved" ? (
                  <span
                    data-testid="just-autosave-status"
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-600 dark:text-emerald-400"
                  >
                    <IconCheck size={14} />
                    <span>Salvo automaticamente</span>
                  </span>
                ) : (
                  <span
                    data-testid="just-autosave-status"
                    className="inline-flex items-center gap-1.5 text-xs text-muted-foreground"
                  >
                    <IconCheck
                      size={14}
                      className="text-emerald-600 dark:text-emerald-400"
                    />
                    <span>Salvamento automático</span>
                  </span>
                )}

                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={
                    justAutosaveState === "saving" ||
                    exportingXlsx ||
                    justRows.length === 0 ||
                    justificationStats.hasBlockingErrors
                  }
                  onClick={handleExportJustificationsXlsx}
                >
                  <IconDownload size={15} />
                  <span>
                    {exportingXlsx ? "Exportando..." : "Exportar Planilha (.xlsx)"}
                  </span>
                </Button>

                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={handleCloseJustificationsModal}
                >
                  Fechar
                </Button>
              </div>
            </>
          ) : null
        }
      >
        {justRows.length === 0 ? (
          <div className="p-10 text-center text-muted-foreground">
            Nenhum material com quantidade negativa a justificar neste inventário.
            Alimente primeiro o <strong>2. Saldo do Solicitante</strong>.
          </div>
        ) : filteredJustRows.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <p className="text-muted-foreground">
              Nenhum material corresponde ao filtro ou busca atual.
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                setJustModalSearch("");
                setJustModalFilter("ALL");
              }}
            >
              Limpar Filtro
            </Button>
          </div>
        ) : (
          <ConfigurableTable tableKey={INV_JUST_MODAL_TABLE_KEY}>
            <table className="w-full text-xs border-collapse sf-canonical-table">
              <thead className="sticky top-0 z-10 bg-muted/95 backdrop-blur border-b border-border text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="py-2.5 px-3 text-left w-36 whitespace-nowrap">
                    CÓDIGO
                  </th>
                  <th className="py-2.5 px-3 text-left min-w-[260px]">
                    Descrição de Material
                  </th>
                  <th className="py-2.5 px-3 text-left w-44 whitespace-nowrap">
                    Serial
                  </th>
                  <th className="py-2.5 px-3 text-center w-36 whitespace-nowrap">
                    QTD
                  </th>
                  <th className="py-2.5 px-3 text-left w-44 whitespace-nowrap">
                    Protocolo
                  </th>
                  <th className="py-2.5 px-3 text-left w-40 whitespace-nowrap">
                    OS
                  </th>
                  <th className="py-2.5 px-3 text-left w-64 whitespace-nowrap">
                    Tipo de Justificativa
                  </th>
                  <th className="py-2.5 px-3 text-left min-w-[240px]">
                    Observação
                  </th>
                  <th
                    data-col-locked={true}
                    className="py-2.5 px-3 text-center w-16 whitespace-nowrap"
                  >
                    Ação
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredJustRows.map((r) => {
                  const shortageInitial = getInventoryRowShortageInitialQty(r);
                  const lines = r.justifications || [];
                  const justifiedSum = lines.reduce(
                    (acc, l) => acc + getEffectiveLineJustifiedQty(r, l),
                    0
                  );
                  const remaining = shortageInitial + justifiedSum;
                  const isZeroed = Math.abs(remaining) <= 1e-6;
                  const isExceeded = remaining > 1e-6;
                  const displayCode = r.requester_code || r.code;
                  const activeLinesCount = lines.filter((l) =>
                    r.has_serial_number
                      ? Boolean(l.serial_number.trim())
                      : Math.max(0, Number(l.quantity || 0)) > 0 ||
                        Boolean(l.protocol.trim()) ||
                        Boolean(l.work_order_ref.trim()) ||
                        Boolean(l.notes.trim())
                  ).length;
                  const rowHasDuplicateSerial =
                    r.has_serial_number &&
                    lines.some((l) => {
                      const sKey = l.serial_number.trim().toUpperCase();
                      return Boolean(sKey) && duplicateSerialKeys.has(sKey);
                    });
                  const rowMissingSerialCount = r.has_serial_number
                    ? lines.filter((l) => isSerializedLineMissingSerial(r, l)).length
                    : 0;
                  const rowHasError =
                    isExceeded || rowHasDuplicateSerial || rowMissingSerialCount > 0;

                  return (
                    <React.Fragment key={r.material_id}>
                      {/* Linha-Mestre do Material (Amarelo quando pendente, Verde quando zerado, Vermelho se houver erro/excesso) */}
                      <tr
                        data-row-role={
                          rowHasError
                            ? "master-error"
                            : isZeroed
                              ? "master-ok"
                              : "master"
                        }
                        className={`transition-colors border-t-2 ${
                          rowHasError
                            ? "border-destructive/50"
                            : isZeroed
                              ? "border-emerald-300/60 dark:border-emerald-800/50"
                              : "border-amber-200/50 dark:border-amber-800/40"
                        }`}
                      >
                        <td className="py-2 px-3 font-mono font-bold text-foreground whitespace-nowrap">
                          <span className="inline-flex items-center gap-1.5">
                            {isZeroed && !rowHasError && (
                              <IconCheck
                                size={14}
                                className="text-emerald-600 dark:text-emerald-400 shrink-0"
                                aria-label="Falta zerada"
                              />
                            )}
                            <span>{displayCode}</span>
                          </span>
                        </td>
                        <td className="py-2 px-3 font-semibold text-foreground">
                          {r.name}
                        </td>
                        <td className="py-2 px-3 text-muted-foreground text-[11px] whitespace-nowrap">
                          {r.has_serial_number ? "Serializado" : "—"}
                        </td>
                        <td className="py-2 px-3 text-center whitespace-nowrap">
                          <span
                            className={`inline-flex items-center justify-center gap-1 font-mono font-bold ${
                              isZeroed && !rowHasError
                                ? "text-emerald-600 dark:text-emerald-400"
                                : "text-destructive"
                            }`}
                          >
                            {isZeroed && !rowHasError && (
                              <IconCheck
                                size={14}
                                className="shrink-0"
                                aria-label="Saldo zerado"
                              />
                            )}
                            <span>
                              {isZeroed
                                ? formatQty(0)
                                : isExceeded
                                  ? `+${formatQty(remaining)}`
                                  : formatQty(remaining)}
                            </span>
                          </span>
                        </td>
                        <td className="py-2 px-3 text-muted-foreground text-center">
                          —
                        </td>
                        <td className="py-2 px-3 text-muted-foreground text-center">
                          —
                        </td>
                        <td className="py-2 px-3 text-muted-foreground text-center">
                          —
                        </td>
                        <td
                          className={`py-2 px-3 text-[11px] ${
                            rowHasError
                              ? "text-destructive font-semibold"
                              : "text-muted-foreground"
                          }`}
                        >
                          {isExceeded
                            ? `Excedeu em +${formatQty(remaining)} (máx. permitido: ${formatQty(
                                Math.abs(shortageInitial)
                              )}) — a justificativa não pode passar de 0`
                            : rowHasDuplicateSerial
                              ? "Serial duplicado informado — informe seriais únicos para gravar automaticamente"
                              : rowMissingSerialCount > 0
                                ? `Informe o Serial obrigatório em ${rowMissingSerialCount} linha(s) preenchida(s) para contabilizar (+1)`
                                : activeLinesCount > 0
                                  ? `Falta inicial: ${formatQty(shortageInitial)} • Justificado: +${formatQty(
                                      justifiedSum
                                    )} (${activeLinesCount} lançamento(s))`
                                  : r.has_serial_number
                                    ? `Falta inicial: ${formatQty(shortageInitial)} — informe o serial nas linhas abaixo para abater`
                                    : `Falta inicial: ${formatQty(shortageInitial)} — preencha a linha abaixo para abater`}
                        </td>
                        <td className="py-2 px-3 text-center whitespace-nowrap">
                          <ActionMenu>
                            <ActionMenuItem
                              icon={<IconPlus size={14} />}
                              onClick={() => addJustificationLine(r.material_id)}
                            >
                              Adicionar Linha
                            </ActionMenuItem>
                            <ActionMenuDivider />
                            <ActionMenuItem
                              icon={<IconTrash size={14} />}
                              variant="danger"
                              onClick={() => clearMaterialJustifications(r.material_id)}
                            >
                              Limpar Justificativas
                            </ActionMenuItem>
                          </ActionMenu>
                        </td>
                      </tr>

                      {/* Linhas Filhas de Justificativa (Zebradas por material) */}
                      {lines.map((line, idx) => {
                        const serialClean = line.serial_number.trim();
                        const hasSerial = Boolean(serialClean);
                        const isDupSerial =
                          r.has_serial_number &&
                          hasSerial &&
                          duplicateSerialKeys.has(serialClean.toUpperCase());
                        const isMissingSerial = isSerializedLineMissingSerial(r, line);

                        return (
                          <tr
                            key={line.id || `${r.material_id}-just-${idx}`}
                            data-row-role={idx % 2 === 0 ? "child-odd" : "child-even"}
                            className="transition-colors"
                          >
                            <td className="py-1.5 px-3 font-mono text-[11px] text-muted-foreground whitespace-nowrap pl-6">
                              ↳ #{idx + 1}
                            </td>
                            <td className="py-1.5 px-3 text-[11px] text-muted-foreground truncate max-w-[260px]">
                              {displayCode} • {r.name}
                            </td>
                            <td className="py-1.5 px-3 whitespace-nowrap">
                              {r.has_serial_number ? (
                                <ClearableInput
                                  value={line.serial_number}
                                  onChange={(e) =>
                                    updateJustificationLine(r.material_id, idx, {
                                      serial_number: e.target.value,
                                    })
                                  }
                                  onClear={() =>
                                    updateJustificationLine(r.material_id, idx, {
                                      serial_number: "",
                                    })
                                  }
                                  placeholder={
                                    isMissingSerial ? "Serial obrigatório..." : "Serial..."
                                  }
                                  className={`h-7 text-xs font-mono ${
                                    isDupSerial || isMissingSerial
                                      ? "border-destructive text-destructive focus-visible:ring-destructive"
                                      : ""
                                  }`}
                                />
                              ) : (
                                <span className="block text-center text-muted-foreground/50 select-none">
                                  —
                                </span>
                              )}
                            </td>
                            <td className="py-1.5 px-3 whitespace-nowrap">
                              {r.has_serial_number ? (
                                <span
                                  className={`block text-center font-mono text-xs select-none ${
                                    hasSerial
                                      ? isExceeded
                                        ? "font-bold text-destructive"
                                        : "font-semibold text-foreground"
                                      : "text-muted-foreground/50"
                                  }`}
                                  title="Item serializado: quantidade imutável em 1"
                                >
                                  1
                                </span>
                              ) : (
                                <ClearableInput
                                  type="number"
                                  min="0"
                                  max={Math.max(
                                    0,
                                    Math.round(
                                      (Math.abs(shortageInitial) -
                                        lines.reduce(
                                          (acc, l, i) =>
                                            i === idx
                                              ? acc
                                              : acc + Math.max(0, Number(l.quantity || 0)),
                                          0
                                        )) *
                                        10000
                                    ) / 10000
                                  )}
                                  step="0.01"
                                  placeholder="0"
                                  value={
                                    Number(line.quantity || 0) > 0
                                      ? String(line.quantity)
                                      : ""
                                  }
                                  onChange={(e) =>
                                    updateJustificationLine(r.material_id, idx, {
                                      quantity: Math.max(0, Number(e.target.value || 0)),
                                    })
                                  }
                                  onClear={() =>
                                    updateJustificationLine(r.material_id, idx, {
                                      quantity: 0,
                                    })
                                  }
                                  className={`h-7 text-xs font-mono text-center ${
                                    isExceeded
                                      ? "border-destructive text-destructive focus-visible:ring-destructive"
                                      : ""
                                  }`}
                                />
                              )}
                            </td>
                            <td className="py-1.5 px-3 whitespace-nowrap">
                              <ClearableInput
                                value={line.protocol}
                                onChange={(e) =>
                                  updateJustificationLine(r.material_id, idx, {
                                    protocol: e.target.value,
                                  })
                                }
                                onClear={() =>
                                  updateJustificationLine(r.material_id, idx, {
                                    protocol: "",
                                  })
                                }
                                placeholder="Ex.: 26032026-75905"
                                className="h-7 text-xs font-mono"
                              />
                            </td>
                            <td className="py-1.5 px-3 whitespace-nowrap">
                              <ClearableInput
                                value={line.work_order_ref}
                                onChange={(e) =>
                                  updateJustificationLine(r.material_id, idx, {
                                    work_order_ref: e.target.value,
                                  })
                                }
                                onClear={() =>
                                  updateJustificationLine(r.material_id, idx, {
                                    work_order_ref: "",
                                  })
                                }
                                placeholder="Ex.: ATRIX-264251"
                                className="h-7 text-xs font-mono"
                              />
                            </td>
                            <td className="py-1.5 px-3 whitespace-nowrap">
                              <select
                                value={line.occurrence_type}
                                onChange={(e) =>
                                  updateJustificationLine(r.material_id, idx, {
                                    occurrence_type: e.target.value,
                                  })
                                }
                                aria-label="Tipo de Justificativa"
                                className="h-7 w-full rounded-md border border-input bg-background px-2 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                              >
                                {justificationTypeOptions.map((opt) => (
                                  <option key={opt.value} value={opt.value}>
                                    {opt.label}
                                  </option>
                                ))}
                                {Boolean(line.occurrence_type.trim()) &&
                                  !justificationTypeOptions.some(
                                    (opt) => opt.value === line.occurrence_type
                                  ) && (
                                    <option value={line.occurrence_type}>
                                      {line.occurrence_type}
                                    </option>
                                  )}
                              </select>
                            </td>
                            <td className="py-1.5 px-3">
                              <ClearableInput
                                value={line.notes}
                                onChange={(e) =>
                                  updateJustificationLine(r.material_id, idx, {
                                    notes: e.target.value,
                                  })
                                }
                                onClear={() =>
                                  updateJustificationLine(r.material_id, idx, {
                                    notes: "",
                                  })
                                }
                                placeholder="Link RFO (https://...) ou observação..."
                                className="h-7 text-xs"
                              />
                            </td>
                            <td className="py-1.5 px-3 text-center whitespace-nowrap">
                              <ActionMenu>
                                {!r.has_serial_number && (
                                  <ActionMenuItem
                                    icon={<IconCheck size={14} />}
                                    onClick={() =>
                                      fillRemainingJustificationLine(r.material_id, idx)
                                    }
                                  >
                                    Preencher
                                  </ActionMenuItem>
                                )}
                                <ActionMenuItem
                                  icon={<IconPlus size={14} />}
                                  onClick={() => addJustificationLine(r.material_id, idx)}
                                >
                                  Adicionar Linha
                                </ActionMenuItem>
                                <ActionMenuItem
                                  icon={<IconCopy size={14} />}
                                  onClick={() =>
                                    duplicateJustificationLine(r.material_id, idx)
                                  }
                                >
                                  Duplicar Linha
                                </ActionMenuItem>
                                <ActionMenuDivider />
                                <ActionMenuItem
                                  icon={<IconTrash size={14} />}
                                  variant="danger"
                                  onClick={() =>
                                    removeJustificationLine(r.material_id, idx)
                                  }
                                >
                                  Excluir Linha
                                </ActionMenuItem>
                              </ActionMenu>
                            </td>
                          </tr>
                        );
                      })}
                    </React.Fragment>
                  );
                })}
              </tbody>
          </table>
          </ConfigurableTable>
        )}
      </Modal>
    </div>
  );
}

export default SuprimentosInventarioView;
