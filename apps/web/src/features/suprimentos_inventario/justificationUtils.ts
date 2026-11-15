import {
  SuprimentosInventoryJustificationLine,
  SuprimentosInventorySnapshotRow,
  getInventoryRowShortageInitialQty,
} from "../suprimentos_saldos/suprimentosApi";

export const INV_COUNT_MODAL_TABLE_KEY = "/app/suprimentos/inventario:modal-contagem";
export const INV_REQ_MODAL_TABLE_KEY = "/app/suprimentos/inventario:modal-saldo-solicitante";
export const INV_JUST_MODAL_TABLE_KEY = "/app/suprimentos/inventario:modal-justificar-faltas";
export const INV_JUST_DRAFT_PREFIX = "softforge_inv_just_draft:";
export const INV_JUST_REOPEN_PREFIX = "softforge_inv_reopen_just:";

export type ReqSortField =
  | "requester_code"
  | "code"
  | "name"
  | "has_serial_number"
  | "requester_qty";

export type CountSortField =
  | "requester_code"
  | "code"
  | "name"
  | "has_serial_number"
  | "expected_qty"
  | "requester_qty"
  | "counted_qty"
  | "difference_qty"
  | "requester_difference_qty";

export type JustificationAutosaveState = "idle" | "dirty" | "saving" | "saved" | "error";

export interface JustificationStats {
  totalShortage: number;
  totalJustified: number;
  totalRemaining: number;
  pendingMaterials: number;
  justifiedMaterials: number;
  exceededMaterials: number;
  missingSerialLinesCount: number;
  duplicateSerialLinesCount: number;
  hasBlockingErrors: boolean;
}

export interface InventoryJustificationsLocalDraft {
  updatedAt: number;
  materials: Record<string, SuprimentosInventoryJustificationLine[]>;
}

export function getInventoryJustDraftKey(workspaceId: string, inventoryId: string): string {
  return `${INV_JUST_DRAFT_PREFIX}${workspaceId}:${inventoryId}`;
}

export function getInventoryJustReopenKey(workspaceId: string): string {
  return `${INV_JUST_REOPEN_PREFIX}${workspaceId}`;
}

export function readInventoryJustificationsDraft(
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

export function createBlankJustificationLine(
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

export function getSerializedTargetLineCount(row: SuprimentosInventorySnapshotRow): number {
  const shortageAbs = Math.abs(getInventoryRowShortageInitialQty(row));
  return Math.max(1, Math.ceil(Math.round(shortageAbs * 10000) / 10000));
}

export function getEffectiveLineJustifiedQty(
  row: SuprimentosInventorySnapshotRow,
  line: SuprimentosInventoryJustificationLine
): number {
  if (row.has_serial_number) {
    return line.serial_number.trim().length > 0 ? 1 : 0;
  }
  return Math.max(0, Number(line.quantity || 0));
}

export function isSerializedLineMissingSerial(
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

export function isJustificationLineCompletelyBlank(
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

export function reconcileJustificationLinesForRow(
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

export function buildInitialJustificationLines(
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

export function extractPersistableLinesForRow(row: SuprimentosInventorySnapshotRow) {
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

export function serializePersistableLinesSignature(row: SuprimentosInventorySnapshotRow): string {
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

export function extractAllNonBlankLinesForDraft(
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

export function serializeDraftLinesSignature(row: SuprimentosInventorySnapshotRow): string {
  return JSON.stringify(extractAllNonBlankLinesForDraft(row));
}

export function syncInventoryJustificationsDraftToStorage(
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

export function computeDuplicateSerialKeys(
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

export function isInventoryRowValidForAutosave(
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

export function computeJustificationStats(
  rows: SuprimentosInventorySnapshotRow[],
  duplicateSerialKeys: Set<string>
): JustificationStats {
  let totalShortage = 0;
  let totalJustified = 0;
  let pendingMaterials = 0;
  let justifiedMaterials = 0;
  let exceededMaterials = 0;
  let missingSerialLinesCount = 0;
  let duplicateSerialLinesCount = 0;

  for (const r of rows) {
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
}
