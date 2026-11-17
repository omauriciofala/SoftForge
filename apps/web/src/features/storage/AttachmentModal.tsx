import React, { useCallback, useEffect, useRef, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MaskedInput } from "@/components/ui/masked-input";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { useRouter } from "@/core/router";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  IconArrowUpRight,
  IconBoxMultiple,
  IconCheck,
  IconClipboard,
  IconCopy,
  IconCrop,
  IconDeviceFloppy,
  IconDownload,
  IconFileSpreadsheet,
  IconFileText,
  IconLink,
  IconLock,
  IconMaximize,
  IconMinimize,
  IconPhoto,
  IconPlus,
  IconRotate2,
  IconRotateClockwise,
  IconSearch,
  IconTrash,
  IconUpload,
  IconUsers,
  IconX,
  IconZoomIn,
  IconZoomOut,
} from "@tabler/icons-react";
import {
  brDateToIso,
  formatFileAgentReference,
  formatFileSize,
  getFileCode,
  isImageContentType,
  isSpreadsheetFile,
  isoDateToBr,
  PERSON_DOCUMENT_ROLE_OPTIONS,
  type StorageFileModuleLinkItem,
  type StorageFilePersonLinkInput,
  type StorageSpreadsheetPreviewResponse,
  type StoredFileItem,
  toExcelColumnLabel,
  withAuthMediaUrl,
} from "./types";

const OMNICHANNEL_MODULE_PRESETS: Array<{
  value: string;
  label: string;
  moduleKey: string;
  contextGroup: string;
  defaultRoutePrefix: string;
}> = [
  {
    value: "conversa:deals",
    label: "Negócio / Oportunidade (Pipeline)",
    moduleKey: "conversa",
    contextGroup: "deals",
    defaultRoutePrefix: "/crm/funil",
  },
  {
    value: "tickets:chamados",
    label: "Ticket / Chamado",
    moduleKey: "tickets",
    contextGroup: "chamados",
    defaultRoutePrefix: "/tkt/chamados",
  },
  {
    value: "conversa:bookings",
    label: "Agendamento / Reunião",
    moduleKey: "conversa",
    contextGroup: "bookings",
    defaultRoutePrefix: "/crm/agenda",
  },
  {
    value: "projects:entity",
    label: "Projeto",
    moduleKey: "projects",
    contextGroup: "entity",
    defaultRoutePrefix: "/proj",
  },
  {
    value: "whatsapp:instances",
    label: "Motor WhatsApp / Sistema Externo",
    moduleKey: "whatsapp",
    contextGroup: "instances",
    defaultRoutePrefix: "/crm/wpp/whatsapp",
  },
];

interface SimplePersonOption {
  id: string;
  code?: number;
  name: string;
  profile_name?: string | null;
  doc_num?: string | null;
  person_type?: string | null;
}

interface EditablePersonLinkRow {
  person_id: string;
  person_name: string;
  role_label: string;
  expires_at_br: string;
  notes: string;
}

interface AttachmentModalProps {
  open: boolean;
  onClose: () => void;
  workspaceId: string;
  initialFile?: StoredFileItem | null;
  initialPastedFile?: globalThis.File | null;
  defaultEntityType?: string;
  defaultEntityId?: string;
  defaultCategory?: string;
  defaultFolderId?: string | null;
  defaultScope?: string;
  defaultPersonLinks?: StorageFilePersonLinkInput[];
  defaultMetadataJson?: Record<string, unknown>;
  lockEntityBinding?: boolean;
  repoFilePath?: string | null;
  repoUploadFolderPath?: string | null;
  onSaved?: (file: StoredFileItem) => void;
  onDeleted?: (fileId: string) => void;
}

interface CropRect {
  x: number; // % (0..100)
  y: number;
  w: number;
  h: number;
}

const EMPTY_PERSON_LINKS: StorageFilePersonLinkInput[] = [];

export const AttachmentModal: React.FC<AttachmentModalProps> = ({
  open,
  onClose,
  workspaceId,
  initialFile = null,
  initialPastedFile = null,
  defaultEntityType = "",
  defaultEntityId = "",
  defaultCategory = "",
  defaultFolderId = null,
  defaultScope = "shared",
  defaultPersonLinks = EMPTY_PERSON_LINKS,
  defaultMetadataJson,
  repoFilePath = null,
  repoUploadFolderPath = null,
  onSaved,
  onDeleted,
}) => {
  const { navigate } = useRouter();
  const { activeWorkspace } = useWorkspaces();
  const isOwnerRole = activeWorkspace?.role === "owner";
  const isEditExisting = Boolean(initialFile);
  const isRepoMode = Boolean(repoFilePath) || repoUploadFolderPath !== null;

  // Fila de arquivos quando em modo de novo arquivo
  const [selectedFile, setSelectedFile] = useState<globalThis.File | null>(null);
  const [originalBlobBackup, setOriginalBlobBackup] = useState<globalThis.File | null>(null);
  const [fileQueue, setFileQueue] = useState<globalThis.File[]>([]);
  const [previewUrl, setPreviewUrl] = useState<string>("");

  // Estado de visualização / recorte de imagem
  const [zoom, setZoom] = useState<number>(1);
  const [panOffset, setPanOffset] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [isPanningImage, setIsPanningImage] = useState<boolean>(false);
  const panStartRef = useRef<{ startX: number; startY: number; origX: number; origY: number } | null>(null);
  const [rotation, setRotation] = useState<number>(0);
  const [cropMode, setCropMode] = useState<boolean>(false);
  const [cropRect, setCropRect] = useState<CropRect>({ x: 10, y: 10, w: 80, h: 80 });
  const [wasCroppedOrEdited, setWasCroppedOrEdited] = useState<boolean>(false);
  const [editedBlobForExisting, setEditedBlobForExisting] = useState<Blob | null>(null);

  // Metadados do arquivo
  const [filename, setFilename] = useState<string>("");
  const [description, setDescription] = useState<string>("");
  const [tagsInput, setTagsInput] = useState<string>("");
  const [isPublic, setIsPublic] = useState<boolean>(false);

  // Vínculos N:N com Pessoas e Módulos OmniChannel (Zero-Cópia)
  const [availablePersons, setAvailablePersons] = useState<SimplePersonOption[]>([]);
  const [personLinks, setPersonLinks] = useState<EditablePersonLinkRow[]>([]);
  const [selectedPersonToAdd, setSelectedPersonToAdd] = useState<string>("");
  const [localModuleLinks, setLocalModuleLinks] = useState<StorageFileModuleLinkItem[]>([]);
  const [localProtectedVault, setLocalProtectedVault] = useState<boolean>(false);
  const [omniPreset, setOmniPreset] = useState<string>("conversa:deals");
  const [omniContextId, setOmniContextId] = useState<string>("");
  const [omniContextLabel, setOmniContextLabel] = useState<string>("");
  const [linkingModule, setLinkingModule] = useState<boolean>(false);

  const [saving, setSaving] = useState<boolean>(false);
  const [copiedUrl, setCopiedUrl] = useState<boolean>(false);
  const [copiedCode, setCopiedCode] = useState<boolean>(false);
  const [statusMessage, setStatusMessage] = useState<string>("");

  // Estado de Preview Interativo de Planilhas (.xlsx, .xlsm, .ods, .xls)
  const [spreadsheetData, setSpreadsheetData] =
    useState<StorageSpreadsheetPreviewResponse | null>(null);
  const [spreadsheetLoading, setSpreadsheetLoading] = useState<boolean>(false);
  const [spreadsheetError, setSpreadsheetError] = useState<string>("");
  const [activeSheetIndex, setActiveSheetIndex] = useState<number>(0);
  const [sheetSearchQuery, setSheetSearchQuery] = useState<string>("");
  const [copiedSheetSelection, setCopiedSheetSelection] = useState<boolean>(false);
  const [stageExpanded, setStageExpanded] = useState<boolean>(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);
  const cropStageRef = useRef<HTMLDivElement | null>(null);
  const lastInitKeyRef = useRef<string>("");
  const handleSaveRef = useRef<(keepOpenForNext: boolean) => Promise<void>>(async () => {});
  const dragStateRef = useRef<{
    type: "move" | "nw" | "ne" | "sw" | "se" | null;
    startX: number;
    startY: number;
    startRect: CropRect;
  }>({
    type: null,
    startX: 0,
    startY: 0,
    startRect: { x: 10, y: 10, w: 80, h: 80 },
  });

  const loadNewFileIntoStage = useCallback(
    (file: globalThis.File) => {
      setSelectedFile(file);
      setOriginalBlobBackup(file);
      setFilename(file.name);
      setZoom(1);
      setPanOffset({ x: 0, y: 0 });
      setRotation(0);
      setCropMode(false);
      if (isEditExisting) {
        setEditedBlobForExisting(file);
        setWasCroppedOrEdited(true);
      } else {
        setWasCroppedOrEdited(false);
      }
      const objectUrl = isImageContentType(file.type) ? URL.createObjectURL(file) : "";
      setPreviewUrl((prev) => {
        if (prev && prev.startsWith("blob:")) URL.revokeObjectURL(prev);
        return objectUrl;
      });
    },
    [isEditExisting]
  );

  // Carrega lista de Pessoas do Workspace para vínculo N:N
  useEffect(() => {
    if (!open || !workspaceId) return;
    let active = true;
    AXIOS_INSTANCE.get<{ persons?: SimplePersonOption[] } | SimplePersonOption[]>(
      `/api/v1/workspaces/${workspaceId}/pessoas/list`
    )
      .then((res) => {
        if (!active) return;
        const list = Array.isArray(res.data)
          ? res.data
          : Array.isArray((res.data as any)?.persons)
            ? (res.data as any).persons
            : [];
        setAvailablePersons(list);
      })
      .catch(() => {
        if (active) setAvailablePersons([]);
      });
    return () => {
      active = false;
    };
  }, [open, workspaceId]);

  // Inicialização ao abrir o modal (apenas quando a sessão/arquivo alvo muda)
  useEffect(() => {
    if (!open) {
      lastInitKeyRef.current = "";
      return;
    }
    const sessionKey = `${initialFile?.id || "new"}:${
      initialPastedFile ? `${initialPastedFile.name}_${initialPastedFile.size}` : "none"
    }`;
    if (lastInitKeyRef.current === sessionKey) {
      return;
    }
    lastInitKeyRef.current = sessionKey;

    setStatusMessage("");
    setZoom(1);
    setPanOffset({ x: 0, y: 0 });
    setRotation(0);
    setCropMode(false);
    setWasCroppedOrEdited(false);
    setEditedBlobForExisting(null);
    setSelectedPersonToAdd("");
    setSpreadsheetData(null);
    setSpreadsheetError("");
    setActiveSheetIndex(0);
    setSheetSearchQuery("");
    setStageExpanded(false);

    if (initialFile) {
      setSelectedFile(null);
      setOriginalBlobBackup(null);
      setFileQueue([]);
      setFilename(initialFile.filename);
      setDescription(initialFile.description || "");
      setTagsInput(Array.isArray(initialFile.tags) ? initialFile.tags.join(", ") : "");
      setIsPublic(Boolean(initialFile.is_public));
      setLocalModuleLinks(initialFile.module_links || []);
      setLocalProtectedVault(Boolean(initialFile.is_protected_vault));
      setOmniContextId("");
      setOmniContextLabel("");
      setPersonLinks(
        (initialFile.linked_persons || []).map((lp) => ({
          person_id: lp.person_id,
          person_name: lp.person_name || lp.person_id,
          role_label: lp.role_label || "Titular",
          expires_at_br: isoDateToBr(lp.expires_at),
          notes: lp.notes || "",
        }))
      );
      setPreviewUrl(
        isImageContentType(initialFile.content_type)
          ? withAuthMediaUrl(initialFile.download_url)
          : ""
      );
    } else {
      setDescription("");
      setTagsInput("");
      setIsPublic(false);
      setLocalModuleLinks([]);
      setLocalProtectedVault(false);
      setOmniContextId("");
      setOmniContextLabel("");
      setPersonLinks(
        (defaultPersonLinks || []).map((pl) => ({
          person_id: pl.person_id,
          person_name: pl.person_id,
          role_label: pl.role_label || "Titular",
          expires_at_br: isoDateToBr(pl.expires_at),
          notes: pl.notes || "",
        }))
      );
      if (initialPastedFile) {
        loadNewFileIntoStage(initialPastedFile);
      } else {
        setSelectedFile(null);
        setOriginalBlobBackup(null);
        setFileQueue([]);
        setFilename("");
        setPreviewUrl("");
      }
    }
  }, [
    open,
    initialFile,
    initialPastedFile,
    defaultPersonLinks,
    loadNewFileIntoStage,
  ]);

  // Escuta global de Ctrl + V (Clipboard Paste) quando o modal está aberto
  useEffect(() => {
    if (!open) return;
    const handlePaste = (e: ClipboardEvent) => {
      const items = e.clipboardData?.items;
      if (!items) return;
      for (let i = 0; i < items.length; i++) {
        const item = items[i];
        if (item.type.startsWith("image/") || item.kind === "file") {
          const blob = item.getAsFile();
          if (blob) {
            e.preventDefault();
            const ext = blob.type.split("/")[1] || "png";
            const ts = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
            const namedFile = new globalThis.File([blob], `clipboard_${ts}.${ext}`, {
              type: blob.type || "image/png",
            });
            if (isEditExisting) {
              setEditedBlobForExisting(namedFile);
              setWasCroppedOrEdited(true);
              setPreviewUrl(URL.createObjectURL(namedFile));
            } else {
              loadNewFileIntoStage(namedFile);
            }
            setStatusMessage("Imagem colada da área de transferência (Ctrl+V)!");
            break;
          }
        }
      }
    };
    window.addEventListener("paste", handlePaste);
    return () => window.removeEventListener("paste", handlePaste);
  }, [open, isEditExisting, loadNewFileIntoStage]);

  const handleRestoreOriginal = useCallback(() => {
    setCropMode(false);
    setRotation(0);
    setZoom(1);
    setPanOffset({ x: 0, y: 0 });
    setWasCroppedOrEdited(false);
    setEditedBlobForExisting(null);
    if (isEditExisting && initialFile) {
      setPreviewUrl(withAuthMediaUrl(initialFile.download_url));
    } else if (originalBlobBackup) {
      setSelectedFile(originalBlobBackup);
      setPreviewUrl(URL.createObjectURL(originalBlobBackup));
    }
    setStatusMessage("Imagem original restaurada.");
  }, [isEditExisting, initialFile, originalBlobBackup]);

  // Atalhos de teclado no Palco: Ctrl+S (salvar) e ESC (cancelar recorte/rotação/edição)
  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        e.stopPropagation();
        if (saving) return;
        if (isEditExisting) {
          void handleSaveRef.current(false);
        } else if (selectedFile) {
          void handleSaveRef.current(Boolean(e.shiftKey));
        }
        return;
      }

      if (e.key !== "Escape") return;
      if (cropMode) {
        e.preventDefault();
        e.stopPropagation();
        setCropMode(false);
        return;
      }
      if (
        rotation !== 0 ||
        wasCroppedOrEdited ||
        zoom !== 1 ||
        panOffset.x !== 0 ||
        panOffset.y !== 0
      ) {
        e.preventDefault();
        e.stopPropagation();
        handleRestoreOriginal();
        return;
      }
      if (stageExpanded) {
        e.preventDefault();
        e.stopPropagation();
        setStageExpanded(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown, true);
    return () => window.removeEventListener("keydown", handleKeyDown, true);
  }, [
    open,
    saving,
    isEditExisting,
    selectedFile,
    cropMode,
    rotation,
    wasCroppedOrEdited,
    zoom,
    panOffset.x,
    panOffset.y,
    stageExpanded,
    handleRestoreOriginal,
  ]);

  // Interação de arrasto da caixa de Crop
  useEffect(() => {
    if (!cropMode) return;
    const handleMouseMove = (e: MouseEvent) => {
      const state = dragStateRef.current;
      if (!state.type || !cropStageRef.current) return;
      const bounds = cropStageRef.current.getBoundingClientRect();
      if (bounds.width <= 0 || bounds.height <= 0) return;

      const dxPct = ((e.clientX - state.startX) / bounds.width) * 100;
      const dyPct = ((e.clientY - state.startY) / bounds.height) * 100;
      const s = state.startRect;

      if (state.type === "move") {
        const nx = Math.max(0, Math.min(100 - s.w, s.x + dxPct));
        const ny = Math.max(0, Math.min(100 - s.h, s.y + dyPct));
        setCropRect({ ...s, x: nx, y: ny });
      } else if (state.type === "se") {
        const nw = Math.max(10, Math.min(100 - s.x, s.w + dxPct));
        const nh = Math.max(10, Math.min(100 - s.y, s.h + dyPct));
        setCropRect({ ...s, w: nw, h: nh });
      } else if (state.type === "nw") {
        const nx = Math.max(0, Math.min(s.x + s.w - 10, s.x + dxPct));
        const ny = Math.max(0, Math.min(s.y + s.h - 10, s.y + dyPct));
        setCropRect({ x: nx, y: ny, w: s.w - (nx - s.x), h: s.h - (ny - s.y) });
      } else if (state.type === "ne") {
        const ny = Math.max(0, Math.min(s.y + s.h - 10, s.y + dyPct));
        const nw = Math.max(10, Math.min(100 - s.x, s.w + dxPct));
        setCropRect({ x: s.x, y: ny, w: nw, h: s.h - (ny - s.y) });
      } else if (state.type === "sw") {
        const nx = Math.max(0, Math.min(s.x + s.w - 10, s.x + dxPct));
        const nh = Math.max(10, Math.min(100 - s.y, s.h + dyPct));
        setCropRect({ x: nx, y: s.y, w: s.w - (nx - s.x), h: nh });
      }
    };
    const handleMouseUp = () => {
      dragStateRef.current.type = null;
    };
    window.addEventListener("mousemove", handleMouseMove);
    window.addEventListener("mouseup", handleMouseUp);
    return () => {
      window.removeEventListener("mousemove", handleMouseMove);
      window.removeEventListener("mouseup", handleMouseUp);
    };
  }, [cropMode]);

  const activeFilename = selectedFile?.name || filename || initialFile?.filename || "";
  const activeContentType = selectedFile?.type || initialFile?.content_type || "";
  const isSpreadsheet = isSpreadsheetFile(
    activeFilename,
    activeContentType,
    !selectedFile ? initialFile?.is_spreadsheet_previewable : undefined
  );

  // Carrega preview interativo quando o arquivo no palco é uma planilha (.xlsx, .xlsm, .ods, .xls)
  useEffect(() => {
    if (!open || !workspaceId || !isSpreadsheet) {
      setSpreadsheetData(null);
      setSpreadsheetLoading(false);
      setSpreadsheetError("");
      return;
    }

    let active = true;
    setSpreadsheetLoading(true);
    setSpreadsheetError("");

    const loadPreview = async () => {
      try {
        if (selectedFile) {
          const formData = new FormData();
          formData.append("file", selectedFile, selectedFile.name);
          const res = await AXIOS_INSTANCE.post<StorageSpreadsheetPreviewResponse>(
            `/api/v1/workspaces/${workspaceId}/storage/spreadsheet/preview-upload?max_rows=500`,
            formData,
            { headers: { "Content-Type": "multipart/form-data" } }
          );
          if (!active) return;
          setSpreadsheetData(res.data);
          setActiveSheetIndex(0);
          setSheetSearchQuery("");
        } else if (isEditExisting && initialFile) {
          const endpointUrl = repoFilePath
            ? `/api/v1/workspaces/${workspaceId}/storage/repo/spreadsheet?path=${encodeURIComponent(repoFilePath)}&max_rows=500`
            : `/api/v1/workspaces/${workspaceId}/storage/files/${initialFile.id}/spreadsheet?max_rows=500`;
          const res = await AXIOS_INSTANCE.get<StorageSpreadsheetPreviewResponse>(endpointUrl);
          if (!active) return;
          setSpreadsheetData(res.data);
          setActiveSheetIndex(0);
          setSheetSearchQuery("");
        }
      } catch (err: any) {
        if (!active) return;
        const detail =
          err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Não foi possível carregar o preview desta planilha.";
        setSpreadsheetData(null);
        setSpreadsheetError(String(detail));
      } finally {
        if (active) setSpreadsheetLoading(false);
      }
    };

    loadPreview();
    return () => {
      active = false;
    };
  }, [open, workspaceId, isSpreadsheet, selectedFile, isEditExisting, initialFile, repoFilePath]);

  if (!open) return null;

  const currentContentType = isEditExisting
    ? initialFile?.content_type || ""
    : selectedFile?.type || "";
  const isImage = !isSpreadsheet && (isImageContentType(currentContentType) || Boolean(previewUrl));

  const activeSheet =
    spreadsheetData?.sheets?.[activeSheetIndex] || spreadsheetData?.sheets?.[0] || null;
  const normalizedSheetQuery = sheetSearchQuery.trim().toLowerCase();
  const filteredSheetRows: Array<{ origIndex: number; cells: string[] }> = activeSheet
    ? (activeSheet.rows || [])
        .map((cells, origIndex) => ({ origIndex, cells }))
        .filter(({ origIndex, cells }) => {
          if (!normalizedSheetQuery) return true;
          if (origIndex === 0) return true; // Mantém a linha 1 (cabeçalho) fixa para referência
          return cells.some((cell) => String(cell ?? "").toLowerCase().includes(normalizedSheetQuery));
        })
    : [];
  const activeColCount = activeSheet
    ? Math.max(
        activeSheet.total_cols || 0,
        ...(activeSheet.rows || []).map((r) => r.length),
        1
      )
    : 1;

  const handleCopyTableSelection = async () => {
    const sel = window.getSelection()?.toString() || "";
    if (!sel) return;
    try {
      await navigator.clipboard.writeText(sel);
      setCopiedSheetSelection(true);
      window.setTimeout(() => setCopiedSheetSelection(false), 1800);
    } catch {
      // Ignora
    }
  };

  const handleFilesSelected = (filesList: FileList | null) => {
    if (!filesList || filesList.length === 0) return;
    const arr = Array.from(filesList);
    const chosen = arr[0];
    const wasMissingPhysicalBinary = Boolean(isEditExisting && initialFile && spreadsheetError);
    loadNewFileIntoStage(chosen);
    if (arr.length > 1) {
      setFileQueue(arr.slice(1));
      setStatusMessage(`${arr.length} arquivos selecionados (1/${arr.length} no palco).`);
    } else if (wasMissingPhysicalBinary && initialFile && workspaceId) {
      const contentForm = new FormData();
      contentForm.append("file", chosen, chosen.name || initialFile.filename);
      setStatusMessage("Restaurando binário físico da planilha no servidor...");
      AXIOS_INSTANCE.put<StoredFileItem>(
        `/api/v1/workspaces/${workspaceId}/storage/files/${initialFile.id}/content`,
        contentForm,
        { headers: { "Content-Type": "multipart/form-data" } }
      )
        .then((res) => {
          setWasCroppedOrEdited(false);
          setEditedBlobForExisting(null);
          onSaved?.(res.data);
          setStatusMessage(
            `Binário físico de ${getFileCode(initialFile)} restaurado e salvo permanentemente em /var/repo/!`
          );
        })
        .catch(() => {
          setStatusMessage(
            "Planilha carregada no preview! Clique em 'Salvar' para persistir no servidor."
          );
        });
    }
  };

  const applyCropOrRotationToCanvas = async (useCropRect: boolean): Promise<Blob | null> => {
    const imgEl = imgRef.current;
    if (!imgEl || !imgEl.naturalWidth || !imgEl.naturalHeight) return null;

    const natW = imgEl.naturalWidth;
    const natH = imgEl.naturalHeight;

    const sx = useCropRect ? Math.round((cropRect.x / 100) * natW) : 0;
    const sy = useCropRect ? Math.round((cropRect.y / 100) * natH) : 0;
    const sw = useCropRect ? Math.max(1, Math.round((cropRect.w / 100) * natW)) : natW;
    const sh = useCropRect ? Math.max(1, Math.round((cropRect.h / 100) * natH)) : natH;

    const canvas = document.createElement("canvas");
    const rot = ((rotation % 360) + 360) % 360;
    if (rot === 90 || rot === 270) {
      canvas.width = sh;
      canvas.height = sw;
    } else {
      canvas.width = sw;
      canvas.height = sh;
    }

    const ctx = canvas.getContext("2d");
    if (!ctx) return null;

    ctx.save();
    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.rotate((rot * Math.PI) / 180);
    ctx.drawImage(imgEl, sx, sy, sw, sh, -sw / 2, -sh / 2, sw, sh);
    ctx.restore();

    const rawMime = (selectedFile?.type || initialFile?.content_type || "").toLowerCase();
    const outputMime =
      rawMime === "image/jpeg" || rawMime === "image/jpg"
        ? "image/jpeg"
        : rawMime === "image/webp"
          ? "image/webp"
          : "image/png";

    return new Promise((resolve) => {
      canvas.toBlob((blob) => resolve(blob), outputMime, 0.94);
    });
  };

  const handleRotateImage = (deltaDeg: number) => {
    setRotation((prev) => {
      const next = ((prev + deltaDeg) % 360 + 360) % 360;
      setWasCroppedOrEdited(next !== 0 || Boolean(editedBlobForExisting));
      return next;
    });
  };

  const handleStageWheel = (e: React.WheelEvent<HTMLDivElement>) => {
    if (!isImage || !previewUrl || cropMode) return;
    e.preventDefault();
    const step = e.deltaY < 0 ? 0.15 : -0.15;
    setZoom((prev) => {
      const next = Math.min(5, Math.max(0.25, Number((prev + step).toFixed(2))));
      if (next <= 1) {
        setPanOffset({ x: 0, y: 0 });
      }
      return next;
    });
  };

  const handleImagePanMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!isImage || !previewUrl || cropMode || zoom <= 1 || e.button !== 0) return;
    e.preventDefault();
    setIsPanningImage(true);
    panStartRef.current = {
      startX: e.clientX,
      startY: e.clientY,
      origX: panOffset.x,
      origY: panOffset.y,
    };

    const onMove = (moveEv: MouseEvent) => {
      const st = panStartRef.current;
      if (!st) return;
      setPanOffset({
        x: st.origX + (moveEv.clientX - st.startX),
        y: st.origY + (moveEv.clientY - st.startY),
      });
    };

    const onUp = () => {
      setIsPanningImage(false);
      panStartRef.current = null;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };

    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const handleConfirmCrop = async () => {
    const blob = await applyCropOrRotationToCanvas(true);
    if (!blob) return;
    const outMime = blob.type || "image/png";
    const croppedFile = new globalThis.File(
      [blob],
      filename || "imagem_recortada.png",
      { type: outMime }
    );
    const newUrl = URL.createObjectURL(croppedFile);
    setPreviewUrl(newUrl);
    setRotation(0);
    setZoom(1);
    setPanOffset({ x: 0, y: 0 });
    setCropMode(false);
    setWasCroppedOrEdited(true);
    if (isEditExisting) {
      setEditedBlobForExisting(croppedFile);
    } else {
      setSelectedFile(croppedFile);
    }
    setStatusMessage("Recorte aplicado! Clique em Salvar para persistir.");
  };

  const handleSave = async (keepOpenForNext: boolean) => {
    if (!workspaceId) return;
    setSaving(true);
    setStatusMessage("");

    try {
      // Se a caixa de recorte (cropMode) estiver ativa ou a imagem tiver sido girada sem clicar em "Aplicar",
      // renderiza no canvas (com recorte e/ou rotação) e persiste em um único passo
      let finalBlobToUpload: Blob | globalThis.File | null = isEditExisting
        ? editedBlobForExisting
        : selectedFile;

      if (isImage && (cropMode || rotation !== 0)) {
        const processedBlob = await applyCropOrRotationToCanvas(cropMode);
        if (processedBlob) {
          finalBlobToUpload = new globalThis.File(
            [processedBlob],
            filename || initialFile?.filename || "imagem_editada.png",
            { type: processedBlob.type || "image/png" }
          );
          if (cropMode) {
            setCropMode(false);
          }
        }
      }

      if (isEditExisting && initialFile) {
        if (isRepoMode && repoFilePath) {
          let updatedDownloadUrl = initialFile.download_url;
          if (finalBlobToUpload) {
            const contentForm = new FormData();
            contentForm.append("file", finalBlobToUpload, initialFile.filename);
            contentForm.append("path", repoFilePath);
            contentForm.append("filename", initialFile.filename);
            const repoPutRes = await AXIOS_INSTANCE.put<{ download_url?: string }>(
              `/api/v1/workspaces/${workspaceId}/storage/repo/content`,
              contentForm,
              { headers: { "Content-Type": "multipart/form-data" } }
            );
            if (repoPutRes.data?.download_url) {
              updatedDownloadUrl = repoPutRes.data.download_url;
            }
          }
          onSaved?.({
            ...initialFile,
            download_url: updatedDownloadUrl,
          });
          onClose();
          return;
        }

        let latestFile: StoredFileItem = initialFile;

        // 1. Se a imagem foi recortada/girada/substituída, envia PUT .../content
        if (finalBlobToUpload) {
          const contentForm = new FormData();
          contentForm.append("file", finalBlobToUpload, initialFile.filename);
          const contentRes = await AXIOS_INSTANCE.put<StoredFileItem>(
            `/api/v1/workspaces/${workspaceId}/storage/files/${initialFile.id}/content`,
            contentForm,
            { headers: { "Content-Type": "multipart/form-data" } }
          );
          latestFile = contentRes.data;
        }

        // 2. Atualiza metadados via PATCH (sem renomear pelo palco)
        const tagsList = tagsInput
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean);
        const personLinksPayload: StorageFilePersonLinkInput[] = personLinks.map((pl) => ({
          person_id: pl.person_id,
          role_label: pl.role_label.trim() || null,
          expires_at: brDateToIso(pl.expires_at_br),
          notes: pl.notes.trim() || null,
        }));
        const patchRes = await AXIOS_INSTANCE.patch<StoredFileItem>(
          `/api/v1/workspaces/${workspaceId}/storage/files/${initialFile.id}`,
          {
            is_public: isPublic,
            description: description.trim() || null,
            tags: tagsList,
            person_links: personLinksPayload,
          }
        );
        latestFile = patchRes.data;
        onSaved?.(latestFile);
        onClose();
        return;
      }

      // Modo Novo Upload
      if (!finalBlobToUpload) return;

      if (isRepoMode && repoUploadFolderPath !== null) {
        const repoForm = new FormData();
        repoForm.append("file", finalBlobToUpload, filename.trim() || "arquivo");
        repoForm.append("path", repoUploadFolderPath);
        repoForm.append("filename", filename.trim() || "arquivo");
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${workspaceId}/storage/repo/upload`,
          repoForm,
          { headers: { "Content-Type": "multipart/form-data" } }
        );
        onSaved?.({
          id: repoUploadFolderPath || "repo-upload",
          workspace_id: workspaceId,
          uploaded_by_user_id: "",
          folder_id: null,
          scope: "shared",
          entity_type: null,
          entity_id: null,
          category: null,
          filename: filename.trim() || "arquivo",
          storage_backend: "local",
          host_file_path: `/var/repo/${repoUploadFolderPath || ""}`,
          content_type: currentContentType || "application/octet-stream",
          file_size_bytes: finalBlobToUpload.size || 0,
          checksum_sha256: null,
          width: null,
          height: null,
          is_public: false,
          description: null,
          tags: [],
          metadata_json: {},
          download_url: "",
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        });

        if (keepOpenForNext) {
          if (fileQueue.length > 0) {
            const [nextFile, ...rest] = fileQueue;
            setFileQueue(rest);
            loadNewFileIntoStage(nextFile);
            setStatusMessage(`Salvo em /var/repo/! Próximo arquivo da fila carregado (${rest.length} restante(s)).`);
          } else {
            setSelectedFile(null);
            setOriginalBlobBackup(null);
            setPreviewUrl("");
            setFilename("");
            setWasCroppedOrEdited(false);
            setRotation(0);
            setStatusMessage("Salvo em /var/repo/! Pronto para colar o próximo arquivo com Ctrl + V.");
          }
        } else {
          onClose();
        }
        return;
      }
      const formData = new FormData();
      formData.append("file", finalBlobToUpload, filename || "arquivo");
      formData.append("is_public", String(isPublic));
      if (defaultEntityType.trim()) formData.append("entity_type", defaultEntityType.trim());
      if (defaultEntityId.trim()) formData.append("entity_id", defaultEntityId.trim());
      if (defaultCategory.trim()) formData.append("category", defaultCategory.trim());
      if (description.trim()) formData.append("description", description.trim());
      if (tagsInput.trim()) formData.append("tags", tagsInput.trim());
      if (defaultFolderId) formData.append("folder_id", defaultFolderId);
      if (defaultScope) formData.append("scope", defaultScope);
      if (defaultMetadataJson && Object.keys(defaultMetadataJson).length > 0) {
        formData.append("metadata_json", JSON.stringify(defaultMetadataJson));
      }
      if (personLinks.length > 0) {
        const personLinksPayload: StorageFilePersonLinkInput[] = personLinks.map((pl) => ({
          person_id: pl.person_id,
          role_label: pl.role_label.trim() || null,
          expires_at: brDateToIso(pl.expires_at_br),
          notes: pl.notes.trim() || null,
        }));
        formData.append("person_links_json", JSON.stringify(personLinksPayload));
      }

      const uploadRes = await AXIOS_INSTANCE.post<StoredFileItem>(
        `/api/v1/workspaces/${workspaceId}/storage/upload`,
        formData,
        { headers: { "Content-Type": "multipart/form-data" } }
      );
      onSaved?.(uploadRes.data);

      if (keepOpenForNext) {
        setDescription("");
        if (fileQueue.length > 0) {
          const [nextFile, ...rest] = fileQueue;
          setFileQueue(rest);
          loadNewFileIntoStage(nextFile);
          setStatusMessage(`Salvo! Próximo arquivo da fila carregado (${rest.length} restante(s)).`);
        } else {
          setSelectedFile(null);
          setOriginalBlobBackup(null);
          setPreviewUrl("");
          setFilename("");
          setWasCroppedOrEdited(false);
          setRotation(0);
          setStatusMessage("Salvo com sucesso! Pronto para colar o próximo arquivo com Ctrl + V.");
        }
      } else {
        onClose();
      }
    } catch (err) {
      console.error("Erro ao salvar arquivo:", err);
      setStatusMessage("Falha ao salvar o arquivo. Verifique o tamanho ou permissões.");
    } finally {
      setSaving(false);
    }
  };
  handleSaveRef.current = handleSave;

  const handleCopyDownloadUrl = () => {
    if (!initialFile) return;
    const absoluteUrl = `${window.location.origin}${initialFile.download_url}`;
    navigator.clipboard.writeText(absoluteUrl);
    setCopiedUrl(true);
    setTimeout(() => setCopiedUrl(false), 2000);
  };

  const handleCopyFileCode = () => {
    if (!initialFile) return;
    const code = getFileCode(initialFile);
    const formatted = formatFileAgentReference({
      ...initialFile,
      host_file_path:
        initialFile.host_file_path ||
        (isRepoMode && repoFilePath ? `/var/repo/${repoFilePath}` : null),
    });
    navigator.clipboard.writeText(formatted);
    setCopiedCode(true);
    setStatusMessage(`Código ${code} + Link + Caminho no Servidor copiados! Cole direto para o Agente.`);
    setTimeout(() => setCopiedCode(false), 2000);
  };

  const handleAddOmniChannelLink = async () => {
    if (!initialFile || !workspaceId || !omniContextId.trim()) return;
    const preset =
      OMNICHANNEL_MODULE_PRESETS.find((p) => p.value === omniPreset) ||
      OMNICHANNEL_MODULE_PRESETS[0];
    setLinkingModule(true);
    try {
      const res = await AXIOS_INSTANCE.post<StoredFileItem>(
        `/api/v1/workspaces/${workspaceId}/storage/files/${initialFile.id}/module-links`,
        {
          module_key: preset.moduleKey,
          context_group: preset.contextGroup,
          context_id: omniContextId.trim(),
          context_label: omniContextLabel.trim() || omniContextId.trim(),
          target_route: preset.defaultRoutePrefix,
        }
      );
      setLocalModuleLinks(res.data.module_links || []);
      setLocalProtectedVault(Boolean(res.data.is_protected_vault));
      setOmniContextId("");
      setOmniContextLabel("");
      setStatusMessage("Vínculo OmniChannel criado sem cópia física de bytes.");
      onSaved?.(res.data);
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string } } };
      setStatusMessage(
        apiErr.response?.data?.message ||
          "Não foi possível registrar o vínculo OmniChannel."
      );
    } finally {
      setLinkingModule(false);
    }
  };

  const handleDeleteCurrent = async () => {
    if (!initialFile || !workspaceId) return;
    if (!window.confirm("Tem certeza que deseja excluir permanentemente este arquivo?")) return;
    try {
      if (isRepoMode && repoFilePath) {
        await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${workspaceId}/storage/repo/item`, {
          params: { path: repoFilePath },
        });
      } else {
        await AXIOS_INSTANCE.delete(
          `/api/v1/workspaces/${workspaceId}/storage/files/${initialFile.id}`
        );
      }
      onDeleted?.(initialFile.id);
      onClose();
    } catch (err) {
      console.error("Erro ao excluir arquivo:", err);
    }
  };

  return (
    <div
      className={
        stageExpanded
          ? "fixed inset-0 m-0 z-50 h-screen w-screen bg-background"
          : "fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-3 sm:p-6"
      }
    >
      <div
        className={`relative flex flex-col lg:flex-row ${
          stageExpanded
            ? "h-screen w-screen max-w-none bg-background border-0 rounded-none"
            : isSpreadsheet
              ? "w-full max-w-[95vw] h-[92vh] bg-card border border-border rounded-xl shadow-2xl"
              : "w-full max-w-6xl h-[90vh] bg-card border border-border rounded-xl shadow-2xl"
        } overflow-hidden transition-all`}
      >
        {/* COLUNA ESQUERDA: PALCO VISUALIZADOR / DROPZONE CTRL+V / CROP / PLANILHA */}
        <div className="relative flex-1 flex flex-col bg-background text-foreground min-w-0 min-h-0">
          {/* Barra Superior do Visualizador */}
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 bg-muted/40 border-b border-border text-xs">
            <div className="flex items-center gap-2 truncate min-w-0">
              {isSpreadsheet ? (
                <IconFileSpreadsheet className="h-4 w-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
              ) : (
                <IconPhoto className="h-4 w-4 text-primary shrink-0" />
              )}
              <span className="font-medium text-foreground truncate">
                {filename || "Novo Arquivo (Ctrl+V ou Arrastar e Soltar)"}
              </span>
              {isSpreadsheet && spreadsheetData && (
                <span className="font-mono text-[11px] text-emerald-600 dark:text-emerald-400 shrink-0">
                  {spreadsheetData.sheets.length}{" "}
                  {spreadsheetData.sheets.length === 1 ? "aba" : "abas"}
                </span>
              )}
              {initialFile?.width && initialFile?.height && (
                <Badge variant="outline" className="border-border text-muted-foreground font-mono text-[10px]">
                  {initialFile.width}×{initialFile.height}px
                </Badge>
              )}
              {wasCroppedOrEdited && (
                <Badge className="bg-amber-500/15 text-amber-700 dark:text-amber-300 border border-amber-500/30 text-[10px]">
                  {isSpreadsheet ? "Substituída" : "Editada"}
                </Badge>
              )}
            </div>

            {/* Ferramentas de Planilha (.xlsx, .xlsm, .ods, .xls) */}
            {(selectedFile || isEditExisting) && isSpreadsheet && (
              <div className="flex flex-wrap items-center gap-1.5">
                {activeSheet && (
                  <>
                    <div className="relative flex items-center">
                      <IconSearch className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 pointer-events-none" />
                      <input
                        type="text"
                        value={sheetSearchQuery}
                        onChange={(e) => setSheetSearchQuery(e.target.value)}
                        placeholder="Filtrar linhas na aba..."
                        className="h-7 w-44 sm:w-52 rounded-md border border-input bg-background pl-8 pr-6 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                      />
                      {sheetSearchQuery && (
                        <button
                          type="button"
                          onClick={() => setSheetSearchQuery("")}
                          className="absolute right-1.5 text-muted-foreground hover:text-foreground"
                          title="Limpar filtro"
                        >
                          <IconX className="h-3 w-3" />
                        </button>
                      )}
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => void handleCopyTableSelection()}
                      className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
                      title="Copiar texto selecionado"
                      aria-label="Copiar texto selecionado"
                    >
                      {copiedSheetSelection ? (
                        <IconCheck className="h-4 w-4 text-emerald-500" />
                      ) : (
                        <IconCopy className="h-4 w-4" />
                      )}
                    </Button>
                  </>
                )}
                {isEditExisting && initialFile && (
                  <a
                    href={withAuthMediaUrl(initialFile.download_url)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-md border border-input bg-background text-foreground hover:bg-muted text-xs font-medium transition-colors"
                    title="Baixar arquivo original"
                  >
                    <IconDownload className="h-3.5 w-3.5" />
                    Baixar
                  </a>
                )}
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setStageExpanded((prev) => !prev)}
                  className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
                  title={stageExpanded ? "Restaurar tamanho padrão" : "Tela cheia"}
                  aria-label={stageExpanded ? "Restaurar tamanho padrão" : "Tela cheia"}
                >
                  {stageExpanded ? (
                    <IconMinimize className="h-4 w-4 text-primary" />
                  ) : (
                    <IconMaximize className="h-4 w-4" />
                  )}
                </Button>
                {stageExpanded && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={onClose}
                    className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground hover:bg-muted"
                    title="Fechar modal"
                  >
                    <IconX className="h-4 w-4" />
                  </Button>
                )}
              </div>
            )}

            {/* Ferramentas de Imagem */}
            {(selectedFile || isEditExisting) && isImage && (
              <div className="flex flex-wrap items-center gap-1.5">
                {!cropMode ? (
                  <>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() =>
                        setZoom((z) => {
                          const next = Math.max(0.25, Number((z - 0.25).toFixed(2)));
                          if (next <= 1) setPanOffset({ x: 0, y: 0 });
                          return next;
                        })
                      }
                      className="h-7 px-2 text-foreground hover:bg-muted"
                      title="Diminuir Zoom (ou use o scroll do mouse)"
                    >
                      <IconZoomOut className="h-3.5 w-3.5" />
                    </Button>
                    <button
                      type="button"
                      onClick={() => {
                        setZoom(1);
                        setPanOffset({ x: 0, y: 0 });
                      }}
                      className="font-mono text-[11px] text-muted-foreground hover:text-foreground w-12 text-center rounded px-1 py-0.5 hover:bg-muted transition-colors"
                      title="Clique para restaurar o zoom em 100% (ou use o scroll do mouse no palco)"
                    >
                      {Math.round(zoom * 100)}%
                    </button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setZoom((z) => Math.min(5, Number((z + 0.25).toFixed(2))))}
                      className="h-7 px-2 text-foreground hover:bg-muted"
                      title="Aumentar Zoom (ou use o scroll do mouse)"
                    >
                      <IconZoomIn className="h-3.5 w-3.5" />
                    </Button>

                    <div className="h-4 w-px bg-border mx-0.5" />

                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => handleRotateImage(-90)}
                      className="h-7 px-2 text-foreground hover:bg-muted"
                      title="Girar 90° para a esquerda (-90°)"
                    >
                      <IconRotate2 className="h-3.5 w-3.5" />
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => handleRotateImage(90)}
                      className="h-7 px-2.5 gap-1.5 text-xs text-foreground hover:bg-muted"
                      title="Girar 90° para a direita (+90°)"
                    >
                      <IconRotateClockwise className="h-3.5 w-3.5" />
                      <span>Girar</span>
                    </Button>

                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => {
                        setZoom(1);
                        setPanOffset({ x: 0, y: 0 });
                        setCropRect({ x: 10, y: 10, w: 80, h: 80 });
                        setCropMode(true);
                      }}
                      className="h-7 px-2.5 gap-1.5 border-primary/50 bg-primary/10 text-primary hover:bg-primary/20 text-xs"
                    >
                      <IconCrop className="h-3.5 w-3.5" />
                      Recortar
                    </Button>

                    {(wasCroppedOrEdited || rotation !== 0) && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={handleRestoreOriginal}
                        className="h-7 px-2 text-amber-600 dark:text-amber-300 hover:bg-muted gap-1 text-xs"
                        title="Cancelar edição e restaurar estado original (Tecla ESC)"
                      >
                        <IconRotate2 className="h-3.5 w-3.5" />
                        Original
                      </Button>
                    )}

                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onClick={() => setStageExpanded((prev) => !prev)}
                      className="h-7 w-7 p-0 text-muted-foreground hover:bg-muted hover:text-foreground"
                      title={stageExpanded ? "Restaurar tamanho padrão" : "Tela cheia"}
                      aria-label={stageExpanded ? "Restaurar tamanho padrão" : "Tela cheia"}
                    >
                      {stageExpanded ? (
                        <IconMinimize className="h-4 w-4 text-primary" />
                      ) : (
                        <IconMaximize className="h-4 w-4" />
                      )}
                    </Button>
                    {stageExpanded && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={onClose}
                        className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground hover:bg-muted"
                        title="Fechar modal"
                      >
                        <IconX className="h-4 w-4" />
                      </Button>
                    )}
                  </>
                ) : (
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      onClick={handleConfirmCrop}
                      className="h-7 px-3 gap-1 bg-emerald-600 hover:bg-emerald-500 text-white text-xs"
                    >
                      <IconCheck className="h-3.5 w-3.5" />
                      Aplicar
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setCropMode(false)}
                      className="h-7 px-2.5 text-muted-foreground hover:text-foreground hover:bg-muted text-xs"
                    >
                      Cancelar
                    </Button>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Palco Central */}
          <div
            className={`relative flex-1 flex ${
              isSpreadsheet && activeSheet
                ? "flex-col items-stretch justify-between p-0"
                : "items-center justify-center p-6"
            } overflow-auto min-w-0 min-h-0`}
            onWheel={handleStageWheel}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              handleFilesSelected(e.dataTransfer.files);
            }}
          >
            {!selectedFile && !isEditExisting ? (
              /* Dropzone Ctrl+V */
              <div className="w-full max-w-xl border-2 border-dashed border-border hover:border-primary/70 transition-colors rounded-xl p-8 text-center bg-card space-y-4 shadow-sm">
                <div className="mx-auto w-14 h-14 rounded-full bg-primary/15 flex items-center justify-center text-primary">
                  <IconClipboard className="h-7 w-7" />
                </div>
                <div className="space-y-1.5">
                  <h3 className="text-base font-semibold text-foreground">
                    Cole uma imagem com{" "}
                    <kbd className="px-2 py-0.5 text-xs font-mono bg-muted border border-border rounded text-primary">
                      Ctrl + V
                    </kbd>
                  </h3>
                  <p className="text-xs text-muted-foreground">
                    Ou arraste e solte arquivos aqui, ou pesquise diretamente no seu computador (suporta múltiplos arquivos).
                  </p>
                </div>
                <div className="pt-2">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => fileInputRef.current?.click()}
                    className="gap-2"
                  >
                    <IconUpload className="h-4 w-4" />
                    Selecionar
                  </Button>
                </div>
              </div>
            ) : isSpreadsheet ? (
              /* Preview Interativo de Planilhas (.xlsx, .xlsm, .ods, .xls) */
              spreadsheetLoading ? (
                <div className="p-8 rounded-xl bg-card border border-border text-center space-y-3 max-w-md shadow-sm">
                  <IconFileSpreadsheet className="h-12 w-12 text-emerald-600 dark:text-emerald-400 mx-auto animate-pulse" />
                  <p className="font-semibold text-sm text-foreground">
                    Carregando preview da planilha...
                  </p>
                  <p className="text-xs text-muted-foreground break-all">{filename}</p>
                </div>
              ) : activeSheet ? (
                <div className="flex-1 flex flex-col min-w-0 min-h-0 w-full h-full bg-background">
                  {/* Área Rolável da Grade Tabular */}
                  <div className="flex-1 overflow-auto min-w-0 min-h-0">
                    <table className="w-max min-w-full border-collapse text-xs select-text">
                      <thead className="sticky top-0 z-20 bg-muted border-b border-border">
                        <tr>
                          <th className="sticky left-0 z-30 w-12 min-w-[48px] bg-muted border-r border-b border-border px-2 py-1.5 text-center font-mono text-[11px] font-semibold text-muted-foreground select-none">
                            #
                          </th>
                          {Array.from({ length: activeColCount }, (_, colIdx) => (
                            <th
                              key={colIdx}
                              className="min-w-[120px] max-w-[320px] bg-muted border-r border-b border-border px-3 py-1.5 text-center font-mono text-[11px] font-semibold text-foreground select-none"
                            >
                              {toExcelColumnLabel(colIdx)}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {filteredSheetRows.length === 0 ? (
                          <tr>
                            <td
                              colSpan={activeColCount + 1}
                              className="px-6 py-12 text-center text-xs text-muted-foreground"
                            >
                              Nenhuma linha encontrada nesta aba para o filtro informado.
                            </td>
                          </tr>
                        ) : (
                          filteredSheetRows.map(({ origIndex, cells }) => {
                            const isHeaderRow = origIndex === 0;
                            return (
                              <tr
                                key={origIndex}
                                className={
                                  isHeaderRow
                                    ? "bg-muted/70 font-semibold text-foreground"
                                    : "odd:bg-background even:bg-muted/25 text-foreground hover:bg-emerald-500/10"
                                }
                              >
                                <td className="sticky left-0 z-10 w-12 min-w-[48px] bg-muted border-r border-b border-border px-2 py-1.5 text-right font-mono text-[11px] text-muted-foreground select-none">
                                  {origIndex + 1}
                                </td>
                                {Array.from({ length: activeColCount }, (_, colIdx) => {
                                  const val = cells[colIdx] ?? "";
                                  return (
                                    <td
                                      key={colIdx}
                                      title={val ? String(val) : undefined}
                                      className={`max-w-[320px] truncate border-r border-b border-border px-3 py-1.5 whitespace-nowrap ${
                                        isHeaderRow
                                          ? "text-emerald-700 dark:text-emerald-300 font-semibold bg-muted/60"
                                          : "text-foreground"
                                      }`}
                                    >
                                      {val}
                                    </td>
                                  );
                                })}
                              </tr>
                            );
                          })
                        )}
                      </tbody>
                    </table>
                  </div>

                  {/* Barra de Abas (Sheets) Estilo Excel + Resumo de Linhas */}
                  <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 bg-muted/40 border-t border-border text-xs shrink-0">
                    <div className="flex items-center gap-1 overflow-x-auto max-w-full py-0.5">
                      {(spreadsheetData?.sheets || []).map((sheet, idx) => {
                        const isActive = idx === activeSheetIndex;
                        return (
                          <button
                            key={`${sheet.name}-${idx}`}
                            type="button"
                            onClick={() => setActiveSheetIndex(idx)}
                            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-medium transition-colors whitespace-nowrap ${
                              isActive
                                ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/40"
                                : "bg-background text-muted-foreground hover:bg-muted hover:text-foreground border border-border/60"
                            }`}
                          >
                            <IconFileSpreadsheet className="h-3.5 w-3.5 shrink-0" />
                            <span>{sheet.name}</span>
                            <span className="font-mono text-[10px] opacity-75">
                              ({sheet.total_rows}×{sheet.total_cols})
                            </span>
                          </button>
                        );
                      })}
                    </div>

                    <div className="flex items-center gap-3 text-[11px] text-muted-foreground font-mono shrink-0">
                      <span>
                        Exibindo{" "}
                        <strong className="text-foreground">{filteredSheetRows.length}</strong> de{" "}
                        <strong className="text-foreground">{activeSheet.total_rows}</strong> linhas •{" "}
                        <strong className="text-foreground">{activeColCount}</strong> col.
                      </span>
                      {activeSheet.truncated && (
                        <span className="text-amber-600 dark:text-amber-300">
                          (Preview limitado às primeiras {activeSheet.rows.length} linhas)
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              ) : (
                <div className="p-8 rounded-xl bg-card border border-border text-center space-y-3 max-w-lg shadow-sm">
                  <IconFileSpreadsheet className="h-14 w-14 text-emerald-600 dark:text-emerald-400 mx-auto" />
                  <p className="font-semibold text-sm text-foreground break-all">{filename}</p>
                  {spreadsheetError.toLowerCase().includes("físico") ? (
                    <div className="space-y-1.5 text-xs">
                      <p className="text-amber-600 dark:text-amber-300 font-medium">
                        Arquivo físico original ausente no disco do servidor (
                        {initialFile ? getFileCode(initialFile) : "Storage"}).
                      </p>
                      <p className="text-muted-foreground leading-relaxed">
                        Este registro foi salvo antes da montagem persistente de{" "}
                        <code className="text-foreground font-mono">/var/repo/</code>. Selecione ou
                        arraste a planilha{" "}
                        <code className="text-emerald-600 dark:text-emerald-300 font-mono">
                          .xlsx
                        </code>{" "}
                        abaixo para restaurar o binário automaticamente no servidor e abrir o
                        preview na hora.
                      </p>
                    </div>
                  ) : (
                    <p className="text-xs text-amber-600 dark:text-amber-300">
                      {spreadsheetError || "Não foi possível renderizar o preview desta planilha."}
                    </p>
                  )}
                  <div className="flex flex-wrap items-center justify-center gap-2 pt-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => fileInputRef.current?.click()}
                      className="gap-1.5 border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-500/20 text-xs"
                    >
                      <IconUpload className="h-3.5 w-3.5" />
                      {spreadsheetError.toLowerCase().includes("físico")
                        ? "Restaurar"
                        : "Selecionar"}
                    </Button>
                    {isEditExisting &&
                      initialFile &&
                      !spreadsheetError.toLowerCase().includes("físico") && (
                        <a
                          href={withAuthMediaUrl(initialFile.download_url)}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-border bg-muted text-foreground text-xs font-medium hover:bg-muted/80"
                        >
                          <IconDownload className="h-3.5 w-3.5" />
                          Baixar
                        </a>
                      )}
                  </div>
                </div>
              )
            ) : isImage && previewUrl ? (
              /* Visualizador Inteiro (object-contain) + Overlay de Crop */
              <div
                ref={cropStageRef}
                onMouseDown={handleImagePanMouseDown}
                onDoubleClick={() => {
                  if (!cropMode) {
                    setZoom(1);
                    setPanOffset({ x: 0, y: 0 });
                  }
                }}
                className={`relative inline-flex items-center justify-center max-w-full max-h-full min-w-0 min-h-0 ${
                  !cropMode && zoom > 1
                    ? isPanningImage
                      ? "cursor-grabbing"
                      : "cursor-grab"
                    : ""
                }`}
              >
                <img
                  ref={imgRef}
                  src={previewUrl}
                  alt={filename}
                  crossOrigin="anonymous"
                  draggable={false}
                  style={{
                    transform: cropMode
                      ? "none"
                      : `translate(${panOffset.x}px, ${panOffset.y}px) scale(${zoom}) rotate(${rotation}deg)`,
                    transition: cropMode || isPanningImage ? "none" : "transform 120ms ease",
                  }}
                  className="max-w-full max-h-[72vh] w-auto h-auto object-contain select-none rounded shadow-lg"
                />

                {cropMode && (
                  <div className="absolute inset-0 bg-black/55 select-none">
                    <div
                      style={{
                        left: `${cropRect.x}%`,
                        top: `${cropRect.y}%`,
                        width: `${cropRect.w}%`,
                        height: `${cropRect.h}%`,
                      }}
                      onMouseDown={(e) => {
                        e.stopPropagation();
                        dragStateRef.current = {
                          type: "move",
                          startX: e.clientX,
                          startY: e.clientY,
                          startRect: { ...cropRect },
                        };
                      }}
                      className="absolute border-2 border-primary bg-primary/10 cursor-move shadow-[0_0_0_9999px_rgba(0,0,0,0.45)]"
                    >
                      {/* Alças dos 4 cantos */}
                      {(["nw", "ne", "sw", "se"] as const).map((corner) => (
                        <div
                          key={corner}
                          onMouseDown={(e) => {
                            e.stopPropagation();
                            dragStateRef.current = {
                              type: corner,
                              startX: e.clientX,
                              startY: e.clientY,
                              startRect: { ...cropRect },
                            };
                          }}
                          className={`absolute w-3.5 h-3.5 bg-primary border border-white rounded-sm ${
                            corner === "nw"
                              ? "-top-1.5 -left-1.5 cursor-nwse-resize"
                              : corner === "ne"
                              ? "-top-1.5 -right-1.5 cursor-nesw-resize"
                              : corner === "sw"
                              ? "-bottom-1.5 -left-1.5 cursor-nesw-resize"
                              : "-bottom-1.5 -right-1.5 cursor-nwse-resize"
                          }`}
                        />
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              /* Card de Documento Não-Imagem */
              <div className="p-8 rounded-xl bg-card border border-border text-center space-y-3 max-w-md shadow-sm">
                <IconFileText className="h-14 w-14 text-primary mx-auto" />
                <p className="font-semibold text-sm text-foreground break-all">{filename}</p>
                <p className="text-xs text-muted-foreground">
                  {currentContentType || "Documento binário"} •{" "}
                  {formatFileSize(
                    isEditExisting ? initialFile?.file_size_bytes || 0 : selectedFile?.size || 0
                  )}
                </p>
                {isEditExisting && initialFile && (
                  <a
                    href={withAuthMediaUrl(initialFile.download_url)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-primary text-primary-foreground text-xs font-medium hover:bg-primary/90"
                  >
                    <IconDownload className="h-4 w-4" />
                    Baixar
                  </a>
                )}
              </div>
            )}

            <input
              ref={fileInputRef}
              type="file"
              multiple={!isEditExisting}
              onChange={(e) => handleFilesSelected(e.target.files)}
              className="hidden"
            />
          </div>

          {/* Barra Inferior do Palco */}
          {(selectedFile || isEditExisting) && (
            <div className="flex items-center justify-between px-4 py-2 bg-muted/40 border-t border-border text-xs text-muted-foreground">
              <div className="flex items-center gap-3">
                <span>
                  Tamanho:{" "}
                  <strong className="text-foreground">
                    {formatFileSize(
                      selectedFile?.size || (isEditExisting ? initialFile?.file_size_bytes || 0 : 0)
                    )}
                  </strong>
                </span>
                {initialFile?.checksum_sha256 && !selectedFile && (
                  <span className="font-mono text-[11px]">
                    SHA-256: {initialFile.checksum_sha256.slice(0, 12)}…
                  </span>
                )}
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => fileInputRef.current?.click()}
                className="h-7 text-xs text-muted-foreground hover:text-foreground hover:bg-muted gap-1.5"
              >
                <IconUpload className="h-3.5 w-3.5" />
                Substituir
              </Button>
            </div>
          )}
        </div>

        {/* COLUNA DIREITA: CLASSIFICAÇÃO TÉCNICA & AÇÕES (420px) */}
        <div
          className={`${
            stageExpanded ? "hidden" : "w-full lg:w-[420px] flex"
          } flex-col bg-card border-t lg:border-t-0 lg:border-l border-border`}
        >
          {/* Header Lateral */}
          <div className="flex items-center justify-between px-5 py-3.5 border-b border-border">
            <div>
              <h3 className="text-sm font-bold">
                {isEditExisting ? "Detalhes do Arquivo" : "Novo Arquivo"}
              </h3>
              <p className="text-[11px] text-muted-foreground">
                Propriedades, vínculos e permissões de compartilhamento
              </p>
            </div>
            <Button variant="ghost" size="sm" onClick={onClose} className="h-8 w-8 p-0">
              <IconX className="h-4 w-4" />
            </Button>
          </div>

          {/* Formulário de Metadados */}
          <div className="flex-1 overflow-y-auto p-5 space-y-4 text-xs">
            {isEditExisting && initialFile && (
              <div className="rounded-md border border-border bg-muted/30 p-2.5 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <div className="text-[11px] text-muted-foreground">
                      Código para o Agente (MCP)
                    </div>
                    <div className="font-mono text-xs font-bold text-primary">
                      {getFileCode(initialFile)}
                    </div>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={handleCopyFileCode}
                    className="h-7 text-xs gap-1.5"
                    title="Copiar Código + Link + Caminho Absoluto no Servidor"
                  >
                    {copiedCode ? (
                      <IconCheck className="h-3.5 w-3.5 text-emerald-500" />
                    ) : (
                      <IconCopy className="h-3.5 w-3.5" />
                    )}
                    {copiedCode ? "Copiado" : "Copiar"}
                  </Button>
                </div>
                {(initialFile.host_file_path || (isRepoMode && repoFilePath)) && (
                  <div className="pt-1 border-t border-border/60 font-mono text-[10px] text-muted-foreground break-all">
                    {initialFile.host_file_path || `/var/repo/${repoFilePath}`}
                  </div>
                )}
              </div>
            )}

            {isRepoMode ? (
              <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-1.5">
                <div className="text-[11px] text-muted-foreground font-medium">
                  Caminho Físico no Servidor (repo)
                </div>
                <div className="font-mono text-xs text-foreground break-all">
                  /var/repo/{repoFilePath || repoUploadFolderPath || ""}
                </div>
              </div>
            ) : (
              <>
                {isEditExisting &&
                  initialFile &&
                  initialFile.scope !== "personal" && (
                    <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
                          <IconBoxMultiple className="h-3.5 w-3.5 text-primary" />
                          <span>
                            Origens & Vínculos OmniChannel ({localModuleLinks.length})
                          </span>
                        </div>
                        <span className="text-[10px] text-muted-foreground">
                          Zero-cópia · SHA-256
                        </span>
                      </div>

                      {localProtectedVault && (
                        <div className="flex items-start gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-2 text-[11px] text-emerald-800 dark:text-emerald-300">
                          <IconLock className="h-3.5 w-3.5 shrink-0 mt-0.5 text-emerald-600" />
                          <span>
                            <strong>Acervo Protegido OmniChannel:</strong> mídia preservada contra perda acidental. Expurgo físico restrito ao Owner.
                          </span>
                        </div>
                      )}

                      {localModuleLinks.length > 0 && (
                        <div className="space-y-1.5 max-h-40 overflow-y-auto pr-0.5">
                          {localModuleLinks.map((mlk) => (
                            <div
                              key={mlk.id}
                              className="flex items-center justify-between gap-2 rounded-md border border-border bg-card px-2.5 py-1.5"
                            >
                              <div className="min-w-0 flex-1">
                                <div className="text-xs font-semibold text-foreground truncate">
                                  {mlk.module_label} · {mlk.context_group_label}
                                </div>
                                <div className="text-[11px] text-muted-foreground truncate">
                                  {mlk.context_label || mlk.context_id || "Geral"}
                                  {mlk.sender_name ? ` · por ${mlk.sender_name}` : ""}
                                </div>
                              </div>
                              {mlk.target_route && (
                                <Button
                                  type="button"
                                  variant="outline"
                                  size="sm"
                                  className="h-7 px-2 text-[11px] gap-1 shrink-0"
                                  onClick={() => {
                                    onClose();
                                    navigate(mlk.target_route!);
                                  }}
                                >
                                  <IconArrowUpRight className="h-3.5 w-3.5" />
                                  {mlk.module_key === "conversa"
                                    ? "Abrir na Conversa"
                                    : "Abrir"}
                                </Button>
                              )}
                            </div>
                          ))}
                        </div>
                      )}

                      <div className="pt-2 border-t border-border/60 space-y-1.5">
                        <div className="flex items-center gap-1 text-[11px] font-medium text-muted-foreground">
                          <IconLink className="h-3 w-3 text-primary" />
                          <span>Vincular este ARQ sem copiar bytes</span>
                        </div>
                        <SearchableSelect
                          value={omniPreset}
                          onChange={(v) => setOmniPreset(v || "conversa:deals")}
                          options={OMNICHANNEL_MODULE_PRESETS.map((p) => ({
                            value: p.value,
                            label: p.label,
                          }))}
                          placeholder="Módulo de destino..."
                        />
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                          <Input
                            value={omniContextId}
                            onChange={(e) => setOmniContextId(e.target.value)}
                            placeholder="Código/ID (ex: NEG-42, TKT-104)"
                            className="h-7 text-[11px]"
                          />
                          <div className="flex items-center gap-1.5">
                            <Input
                              value={omniContextLabel}
                              onChange={(e) => setOmniContextLabel(e.target.value)}
                              placeholder="Rótulo opcional"
                              className="h-7 text-[11px] flex-1"
                            />
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              disabled={linkingModule || !omniContextId.trim()}
                              onClick={handleAddOmniChannelLink}
                              className="h-7 px-2.5 text-[11px] shrink-0 gap-1"
                            >
                              <IconPlus className="h-3 w-3" />
                              Vincular
                            </Button>
                          </div>
                        </div>
                      </div>
                    </div>
                  )}

                {/* VÍNCULO N:N COM PESSOAS (Meus Arquivos / Compartilhados ↔ Pessoas) */}
                <div className="rounded-lg border border-border bg-muted/20 p-3 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
                      <IconUsers className="h-3.5 w-3.5 text-primary" />
                      <span>Pessoas Vinculadas ({personLinks.length})</span>
                    </div>
                    <span className="text-[10px] text-muted-foreground">Vínculo N:N bidirecional</span>
                  </div>

                  <div className="flex items-center gap-1.5">
                    <div className="flex-1 min-w-0">
                      <SearchableSelect
                        value={selectedPersonToAdd}
                        onChange={(val) => {
                          if (!val) return;
                          if (personLinks.some((pl) => pl.person_id === val)) {
                            setSelectedPersonToAdd("");
                            return;
                          }
                          const found = availablePersons.find((p) => p.id === val);
                          setPersonLinks((prev) => [
                            ...prev,
                            {
                              person_id: val,
                              person_name: found?.name || val,
                              role_label: "Titular",
                              expires_at_br: "",
                              notes: "",
                            },
                          ]);
                          setSelectedPersonToAdd("");
                        }}
                        placeholder="+ Selecionar pessoa para vincular..."
                        options={[
                          { value: "", label: "Selecionar pessoa do diretório..." },
                          ...availablePersons
                            .filter((p) => !personLinks.some((pl) => pl.person_id === p.id))
                            .map((p) => ({
                              value: p.id,
                              label: `${p.name}${p.doc_num ? ` (${p.doc_num})` : ""}`,
                            })),
                        ]}
                      />
                    </div>
                  </div>

                  {personLinks.length > 0 && (
                    <div className="space-y-2 pt-1 max-h-44 overflow-y-auto pr-0.5">
                      {personLinks.map((pl, idx) => {
                        const personObj = availablePersons.find((p) => p.id === pl.person_id);
                        const displayName = personObj?.name || pl.person_name;
                        return (
                          <div
                            key={pl.person_id}
                            className="rounded-md border border-border bg-card p-2 space-y-1.5"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-xs font-semibold text-foreground truncate">
                                {displayName}
                              </span>
                              <button
                                type="button"
                                onClick={() =>
                                  setPersonLinks((prev) =>
                                    prev.filter((item) => item.person_id !== pl.person_id)
                                  )
                                }
                                className="text-muted-foreground hover:text-destructive p-0.5"
                                title="Remover vínculo desta pessoa"
                              >
                                <IconX className="h-3.5 w-3.5" />
                              </button>
                            </div>

                            <div className="grid grid-cols-2 gap-1.5">
                              <div>
                                <select
                                  value={pl.role_label}
                                  onChange={(e) => {
                                    const val = e.target.value;
                                    setPersonLinks((prev) =>
                                      prev.map((item, i) =>
                                        i === idx ? { ...item, role_label: val } : item
                                      )
                                    );
                                  }}
                                  className="w-full h-7 rounded border border-input bg-background px-2 text-[11px]"
                                >
                                  {PERSON_DOCUMENT_ROLE_OPTIONS.map((opt) => (
                                    <option key={opt.value} value={opt.value}>
                                      {opt.label}
                                    </option>
                                  ))}
                                </select>
                              </div>
                              <div>
                                <MaskedInput
                                  mask="date"
                                  value={pl.expires_at_br}
                                  onChange={(e) => {
                                    const val = e.target.value;
                                    setPersonLinks((prev) =>
                                      prev.map((item, i) =>
                                        i === idx ? { ...item, expires_at_br: val } : item
                                      )
                                    );
                                  }}
                                  placeholder="Validade DD/MM/AAAA"
                                  className="h-7 text-[11px]"
                                />
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-normal text-muted-foreground">Descrição / Observação Técnica</label>
                  <textarea
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    rows={3}
                    placeholder="Descreva o contexto deste arquivo, planilha ou documento..."
                    className="w-full rounded-md border border-input bg-background p-2.5 text-xs focus:outline-none focus:ring-1 focus:ring-primary resize-none"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-normal text-muted-foreground">Tags (separadas por vírgula)</label>
                  <Input
                    value={tagsInput}
                    onChange={(e) => setTagsInput(e.target.value)}
                    placeholder="ex: inventario, b2b, contrato, aprovado"
                    className="h-8 text-xs"
                  />
                </div>

                <div className="flex items-center justify-between pt-1">
                  <label className="text-xs font-normal text-muted-foreground flex items-center gap-2 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={isPublic}
                      onChange={(e) => setIsPublic(e.target.checked)}
                      className="rounded border-input text-primary focus:ring-primary"
                    />
                    <span className="font-medium">Acesso Público (dispensa token no link direto)</span>
                  </label>
                </div>
              </>
            )}

            {isEditExisting && initialFile && (
              <div className="pt-2 border-t border-border flex items-center justify-between gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={handleCopyDownloadUrl}
                  className="h-8 text-xs gap-1.5 flex-1"
                  title="Copiar URL direta do arquivo"
                >
                  {copiedUrl ? <IconCheck className="h-3.5 w-3.5 text-emerald-500" /> : <IconCopy className="h-3.5 w-3.5" />}
                  {copiedUrl ? "Copiado" : "Link"}
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={localProtectedVault && !isOwnerRole}
                  onClick={handleDeleteCurrent}
                  title={
                    localProtectedVault && !isOwnerRole
                      ? "Arquivo protegido pelo Acervo OmniChannel — somente o Owner pode expurgar fisicamente"
                      : "Excluir arquivo"
                  }
                  className="h-8 text-xs text-destructive hover:bg-destructive/10 gap-1.5 disabled:opacity-50"
                >
                  {localProtectedVault && !isOwnerRole ? (
                    <IconLock className="h-3.5 w-3.5" />
                  ) : (
                    <IconTrash className="h-3.5 w-3.5" />
                  )}
                  {localProtectedVault && !isOwnerRole ? "Protegido" : "Excluir"}
                </Button>
              </div>
            )}

            {statusMessage && (
              <div className="p-2.5 rounded-md bg-primary/10 border border-primary/30 text-primary text-xs font-medium">
                {statusMessage}
              </div>
            )}
          </div>

          {/* Rodapé Estruturado em Duas Faixas (Zero Transbordo) */}
          <div className="p-4 border-t border-border bg-muted/30 space-y-2.5">
            <div className="flex items-center justify-between">
              <Badge
                variant="outline"
                className={`text-[10px] font-mono uppercase ${
                  selectedFile || isEditExisting
                    ? "border-emerald-500/40 text-emerald-500 bg-emerald-500/10"
                    : "border-amber-500/40 text-amber-500 bg-amber-500/10"
                }`}
              >
                {wasCroppedOrEdited
                  ? "IMAGEM RECORTADA / EDITADA"
                  : selectedFile || isEditExisting
                  ? "ARQUIVO CARREGADO"
                  : "AGUARDANDO ARQUIVO (CTRL+V)"}
              </Badge>
              <Button type="button" variant="ghost" size="sm" onClick={onClose} className="h-7 text-xs">
                Cancelar
              </Button>
            </div>

            {isEditExisting ? (
              <Button
                type="button"
                disabled={saving}
                onClick={() => handleSave(false)}
                title="Salvar (Ctrl + S)"
                className="w-full h-9 text-xs font-semibold gap-2"
              >
                <IconDeviceFloppy className="h-3.5 w-3.5" />
                <span>{saving ? "Salvando..." : "Salvar"}</span>
              </Button>
            ) : (
              <div className="grid grid-cols-2 gap-2">
                <Button
                  type="button"
                  variant="outline"
                  disabled={!selectedFile || saving}
                  onClick={() => handleSave(true)}
                  title="Salvar e continuar no palco (Atalho: Ctrl + Shift + S)"
                  className="h-9 text-xs font-semibold whitespace-nowrap border-primary/40 text-primary hover:bg-primary/10"
                >
                  + Continuar
                </Button>
                <Button
                  type="button"
                  disabled={!selectedFile || saving}
                  onClick={() => handleSave(false)}
                  title="Salvar (Ctrl + S)"
                  className="h-9 text-xs font-semibold whitespace-nowrap gap-1.5"
                >
                  <IconDeviceFloppy className="h-3.5 w-3.5" />
                  <span>{saving ? "Salvando..." : "Salvar"}</span>
                </Button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
