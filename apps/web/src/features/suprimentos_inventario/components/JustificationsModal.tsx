import React, { useEffect, useMemo, useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconCopy,
  IconDownload,
  IconFileSpreadsheet,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconTrash,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ColumnSelector } from "@/components/ui/column-selector";
import { ConfigurableTable } from "@/components/ui/data-table-card";
import { Modal } from "@/components/ui/modal";
import {
  SuprimentosInventory,
  SuprimentosInventoryJustificationLine,
  SuprimentosInventorySnapshotRow,
  formatPhysicalDepotLabel,
  formatQty,
  getInventoryRowShortageInitialQty,
  isoToBrDate,
} from "../../suprimentos_saldos/suprimentosApi";
import {
  INV_JUST_MODAL_TABLE_KEY,
  type JustificationAutosaveState,
  type JustificationStats,
  getEffectiveLineJustifiedQty,
  isSerializedLineMissingSerial,
} from "../justificationUtils";

interface JustificationsModalProps {
  inventory: SuprimentosInventory | null;
  rows: SuprimentosInventorySnapshotRow[];
  duplicateSerialKeys: Set<string>;
  stats: JustificationStats;
  justificationTypeOptions: Array<{ value: string; label: string }>;
  materialExtraCodesMap: Map<string, string[]>;
  autosaveState: JustificationAutosaveState;
  autosaveError: string | null;
  exportingXlsx: boolean;
  onClose: () => void;
  onExportXlsx: () => void;
  onAddLine: (materialId: string, afterIndex?: number) => void;
  onDuplicateLine: (materialId: string, lineIndex: number) => void;
  onClearMaterial: (materialId: string) => void;
  onUpdateLine: (
    materialId: string,
    lineIndex: number,
    patch: Partial<SuprimentosInventoryJustificationLine>
  ) => void;
  onRemoveLine: (materialId: string, lineIndex: number) => void;
  onFillRemaining: (materialId: string, lineIndex: number) => void;
}

export function JustificationsModal({
  inventory,
  rows,
  duplicateSerialKeys,
  stats,
  justificationTypeOptions,
  materialExtraCodesMap,
  autosaveState,
  autosaveError,
  exportingXlsx,
  onClose,
  onExportXlsx,
  onAddLine,
  onDuplicateLine,
  onClearMaterial,
  onUpdateLine,
  onRemoveLine,
  onFillRemaining,
}: JustificationsModalProps) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<"ALL" | "PENDING" | "JUSTIFIED">("ALL");

  useEffect(() => {
    if (inventory?.id) {
      setSearch("");
      setFilter("ALL");
    }
  }, [inventory?.id]);

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((r) => {
      const initShortage = getInventoryRowShortageInitialQty(r);
      const justSum = (r.justifications || []).reduce(
        (acc, l) => acc + getEffectiveLineJustifiedQty(r, l),
        0
      );
      const rem = initShortage + justSum;
      if (filter === "PENDING" && Math.abs(rem) <= 1e-6) return false;
      if (filter === "JUSTIFIED" && Math.abs(rem) > 1e-6) return false;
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
  }, [rows, search, filter, materialExtraCodesMap]);

  return (
    <Modal
      open={Boolean(inventory)}
      onClose={onClose}
      size="full"
      allowFullscreenToggle
      icon={<IconFileSpreadsheet size={18} />}
      title={inventory ? `3. Justificar Faltas — ${inventory.protocol}` : ""}
      subtitle={
        inventory
          ? `${formatPhysicalDepotLabel({
              code: inventory.depot_code,
              name: inventory.depot_name,
            })}${
              inventory.requester_person_name
                ? ` • Solicitante: ${inventory.requester_person_name}`
                : ""
            } • Data: ${isoToBrDate(
              inventory.inventory_date
            )} • Salvamento automático ao digitar`
          : ""
      }
      subHeader={
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="w-72 sm:w-80">
              <ClearableInput
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onClear={() => setSearch("")}
                leftIcon={<IconSearch size={14} />}
                placeholder="Buscar por código, material, serial, protocolo ou OS..."
                className="h-8 text-xs"
              />
            </div>

            <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
              {[
                { id: "ALL", label: `Todos c/ Falta (${rows.length})` },
                {
                  id: "PENDING",
                  label: `Pendentes (${stats.pendingMaterials})`,
                },
                {
                  id: "JUSTIFIED",
                  label: `Justificados (${stats.justifiedMaterials})`,
                },
              ].map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setFilter(tab.id as "ALL" | "PENDING" | "JUSTIFIED")}
                  className={`px-2.5 py-1 rounded font-medium transition-colors ${
                    filter === tab.id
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
              <strong className="font-mono text-foreground">{rows.length}</strong>
            </div>
            <div className="flex items-center gap-1.5 text-muted-foreground">
              <span>Falta Original:</span>
              <strong className="font-mono text-destructive">
                {formatQty(stats.totalShortage)}
              </strong>
            </div>
            <div className="flex items-center gap-1.5 text-muted-foreground">
              <span>Justificado:</span>
              <strong className="font-mono text-emerald-600 dark:text-emerald-400">
                +{formatQty(stats.totalJustified)}
              </strong>
            </div>
            <div className="flex items-center gap-1.5 text-muted-foreground">
              <span>Restante:</span>
              <strong
                className={`font-mono ${
                  stats.totalRemaining < -1e-6
                    ? "text-destructive"
                    : "text-emerald-600 dark:text-emerald-400"
                }`}
              >
                {formatQty(stats.totalRemaining)}
              </strong>
            </div>
            <ColumnSelector tableKey={INV_JUST_MODAL_TABLE_KEY} />
          </div>
        </div>
      }
      bodyClassName="p-0"
      footer={
        inventory ? (
          <>
            <div className="text-xs text-muted-foreground">
              Exibindo{" "}
              <strong className="font-mono text-foreground">{filteredRows.length}</strong> de{" "}
              <strong className="font-mono text-foreground">{rows.length}</strong> materiais com
              falta •{" "}
              <strong className="font-mono text-emerald-600 dark:text-emerald-400">
                +{formatQty(stats.totalJustified)}
              </strong>{" "}
              justificado(s) • Restante a justificar:{" "}
              <strong
                className={`font-mono ${
                  stats.totalRemaining < -1e-6 || stats.exceededMaterials > 0
                    ? "text-destructive"
                    : "text-emerald-600 dark:text-emerald-400"
                }`}
              >
                {formatQty(stats.totalRemaining)}
              </strong>
              {stats.exceededMaterials > 0 && (
                <span className="ml-2 font-semibold text-destructive">
                  • {stats.exceededMaterials} material(is) passaram de 0 (ajuste para gravar)
                </span>
              )}
              {stats.duplicateSerialLinesCount > 0 && (
                <span className="ml-2 font-semibold text-destructive">
                  • Serial duplicado detectado (ajuste para gravar)
                </span>
              )}
              {stats.missingSerialLinesCount > 0 && (
                <span className="ml-2 font-semibold text-destructive">
                  • {stats.missingSerialLinesCount} linha(s) sem Serial obrigatório
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-3">
              {stats.hasBlockingErrors ? (
                <span
                  data-testid="just-autosave-status"
                  className="inline-flex items-center gap-1.5 text-xs font-medium text-destructive"
                >
                  <IconAlertTriangle size={14} />
                  <span>Aguardando correção</span>
                </span>
              ) : autosaveState === "saving" || autosaveState === "dirty" ? (
                <span
                  data-testid="just-autosave-status"
                  className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground"
                >
                  <IconRefresh size={14} className="animate-spin" />
                  <span>Salvando...</span>
                </span>
              ) : autosaveState === "error" ? (
                <span
                  data-testid="just-autosave-status"
                  className="inline-flex items-center gap-1.5 text-xs font-medium text-destructive"
                >
                  <IconAlertTriangle size={14} />
                  <span>{autosaveError || "Falha ao gravar"}</span>
                </span>
              ) : autosaveState === "saved" ? (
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
                  <IconCheck size={14} className="text-emerald-600 dark:text-emerald-400" />
                  <span>Salvamento automático</span>
                </span>
              )}

              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={
                  autosaveState === "saving" ||
                  exportingXlsx ||
                  rows.length === 0 ||
                  stats.hasBlockingErrors
                }
                onClick={onExportXlsx}
              >
                <IconDownload size={15} />
                <span>
                  {exportingXlsx ? "Exportando..." : "Exportar Planilha (.xlsx)"}
                </span>
              </Button>

              <Button type="button" variant="outline" size="sm" onClick={onClose}>
                Fechar
              </Button>
            </div>
          </>
        ) : null
      }
    >
      {rows.length === 0 ? (
        <div className="p-10 text-center text-muted-foreground">
          Nenhum material com quantidade negativa a justificar neste inventário. Alimente
          primeiro o <strong>2. Saldo do Solicitante</strong>.
        </div>
      ) : filteredRows.length === 0 ? (
        <div className="p-10 text-center space-y-2">
          <p className="text-muted-foreground">
            Nenhum material corresponde ao filtro ou busca atual.
          </p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              setSearch("");
              setFilter("ALL");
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
                <th className="py-2.5 px-3 text-left w-36 whitespace-nowrap">CÓDIGO</th>
                <th className="py-2.5 px-3 text-left min-w-[260px]">
                  Descrição de Material
                </th>
                <th className="py-2.5 px-3 text-left w-44 whitespace-nowrap">Serial</th>
                <th className="py-2.5 px-3 text-center w-36 whitespace-nowrap">QTD</th>
                <th className="py-2.5 px-3 text-left w-44 whitespace-nowrap">Protocolo</th>
                <th className="py-2.5 px-3 text-left w-40 whitespace-nowrap">OS</th>
                <th className="py-2.5 px-3 text-left w-64 whitespace-nowrap">
                  Tipo de Justificativa
                </th>
                <th className="py-2.5 px-3 text-left min-w-[240px]">Observação</th>
                <th
                  data-col-locked={true}
                  className="py-2.5 px-3 text-center w-16 whitespace-nowrap"
                >
                  Ação
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filteredRows.map((r) => {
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
                    <tr
                      data-row-role={
                        rowHasError ? "master-error" : isZeroed ? "master-ok" : "master"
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
                      <td className="py-2 px-3 font-semibold text-foreground">{r.name}</td>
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
                      <td className="py-2 px-3 text-muted-foreground text-center">—</td>
                      <td className="py-2 px-3 text-muted-foreground text-center">—</td>
                      <td className="py-2 px-3 text-muted-foreground text-center">—</td>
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
                            onClick={() => onAddLine(r.material_id)}
                          >
                            Adicionar Linha
                          </ActionMenuItem>
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => onClearMaterial(r.material_id)}
                          >
                            Limpar Justificativas
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                    </tr>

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
                                  onUpdateLine(r.material_id, idx, {
                                    serial_number: e.target.value,
                                  })
                                }
                                onClear={() =>
                                  onUpdateLine(r.material_id, idx, {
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
                                  Number(line.quantity || 0) > 0 ? String(line.quantity) : ""
                                }
                                onChange={(e) =>
                                  onUpdateLine(r.material_id, idx, {
                                    quantity: Math.max(0, Number(e.target.value || 0)),
                                  })
                                }
                                onClear={() =>
                                  onUpdateLine(r.material_id, idx, {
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
                                onUpdateLine(r.material_id, idx, {
                                  protocol: e.target.value,
                                })
                              }
                              onClear={() =>
                                onUpdateLine(r.material_id, idx, {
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
                                onUpdateLine(r.material_id, idx, {
                                  work_order_ref: e.target.value,
                                })
                              }
                              onClear={() =>
                                onUpdateLine(r.material_id, idx, {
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
                                onUpdateLine(r.material_id, idx, {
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
                                onUpdateLine(r.material_id, idx, {
                                  notes: e.target.value,
                                })
                              }
                              onClear={() =>
                                onUpdateLine(r.material_id, idx, {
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
                                  onClick={() => onFillRemaining(r.material_id, idx)}
                                >
                                  Preencher
                                </ActionMenuItem>
                              )}
                              <ActionMenuItem
                                icon={<IconPlus size={14} />}
                                onClick={() => onAddLine(r.material_id, idx)}
                              >
                                Adicionar Linha
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconCopy size={14} />}
                                onClick={() => onDuplicateLine(r.material_id, idx)}
                              >
                                Duplicar Linha
                              </ActionMenuItem>
                              <ActionMenuDivider />
                              <ActionMenuItem
                                icon={<IconTrash size={14} />}
                                variant="danger"
                                onClick={() => onRemoveLine(r.material_id, idx)}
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
  );
}
