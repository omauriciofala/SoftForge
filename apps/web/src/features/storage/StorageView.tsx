import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconArchive,
  IconArrowUpRight,
  IconBoxMultiple,
  IconChevronRight,
  IconFileCode,
  IconFolderPlus,
  IconFolderShare,
  IconFolders,
  IconLayoutGrid,
  IconLink,
  IconList,
  IconLock,
  IconPhoto,
  IconRefresh,
  IconRestore,
  IconServer,
  IconShieldLock,
  IconTrash,
  IconUpload,
  IconUser,
  IconUsersGroup,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ColumnSelector } from "@/components/ui/column-selector";
import { ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { useRouter } from "@/core/router";
import { parseAppRouteSegments } from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AttachmentModal } from "./AttachmentModal";
import { RepoExplorerSection } from "./components/RepoExplorerSection";
import { ShareLinksSection } from "./components/ShareLinksSection";
import {
  FolderAclModal,
  FolderFormModal,
  MoveBatchModal,
  PersonLinksModal,
  ShareLinkCreateModal,
  TextFileEditorModal,
} from "./components/StorageModals";
import { StorageTreeSidebar } from "./components/StorageTreeSidebar";
import { WorkspaceExplorerSection } from "./components/WorkspaceExplorerSection";
import {
  type EditablePersonLinkRow,
  type ExplorerSection,
  type FileMimeVisualMeta,
  getFileMimeMeta,
  type HomeRecentTab,
  matchesHomeTabFilter,
  type WorkspacePersonSummary,
} from "./storageMimeUtils";
import {
  brDateToIso,
  type FileAgentReferenceInput,
  type FolderAclGrant,
  type FolderAclRules,
  formatFileAgentReference,
  formatFileSize,
  getFileCode,
  isoDateToBr,
  type StorageExplorerResponse,
  type StorageFilePersonLinkInput,
  type StorageFolderItem,
  type StorageFolderTreeNode,
  type StorageRepoExplorerResponse,
  type StorageRepoFileItem,
  type StorageRepoTextResponse,
  type StorageShareLinkItem,
  type StorageTextFileContentResponse,
  type StoredFileItem,
} from "./types";

export { getFileMimeMeta, type FileMimeVisualMeta };

const UUID_LIKE_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function isUuidLike(value: string | null | undefined): boolean {
  return Boolean(value && UUID_LIKE_RE.test(value.trim()));
}

function decodeSegmentSafe(raw: string | undefined): string | null {
  const cleaned = raw?.trim();
  if (!cleaned) return null;
  try {
    return decodeURIComponent(cleaned);
  } catch {
    return cleaned;
  }
}

function isFolderUrlSection(
  section: ExplorerSection
): section is "meus-arquivos" | "compartilhados" {
  return section === "meus-arquivos" || section === "compartilhados";
}

function buildStorageFolderPath(
  section: ExplorerSection,
  folderRef: string | null | undefined
): string {
  const prefix = section === "meus-arquivos" ? "/arq/meus" : "/arq/rede";
  const cleanRef = folderRef?.trim();
  if (!cleanRef) return prefix;
  return `${prefix}/${encodeURIComponent(cleanRef)}`;
}

export const StorageView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { segments, search, navigate } = useRouter();

  // Determina a seção ativa pela URL (/arq/<secao>[/<pasta-slug>] ou /app/arquivos/<secao>)
  const routeSliceSlug = useMemo<ExplorerSection>(() => {
    const seg = parseAppRouteSegments(segments).sliceSegment?.toLowerCase() || "inicio";
    if (seg === "inicio" || seg === "home" || seg === "painel" || seg === "recentes" || seg === "arquivos_inicio") {
      return "inicio";
    }
    if (seg === "meus" || seg === "meus-arquivos" || seg === "pessoais" || seg === "personal" || seg === "arquivos_pessoais") {
      return "meus-arquivos";
    }
    if (seg === "rede" || seg === "compartilhados" || seg === "explorador" || seg === "shared" || seg === "storage") {
      return "compartilhados";
    }
    if (seg === "repo" || seg === "servidor" || seg === "arquivos_repo") return "repo";
    if (seg === "modulos" || seg === "arquivos_modulos") return "modulos";
    if (seg === "links" || seg === "arquivos_links") return "links";
    if (seg === "lixo" || seg === "lixeira" || seg === "arquivos_lixeira") return "lixeira";
    return "inicio";
  }, [segments]);

  const routeFolderSegment = useMemo(() => {
    if (!isFolderUrlSection(routeSliceSlug)) return null;
    return decodeSegmentSafe(parseAppRouteSegments(segments).subSegment);
  }, [routeSliceSlug, segments]);

  const [activeSection, setActiveSection] = useState<ExplorerSection>(routeSliceSlug);
  const [currentFolderId, setCurrentFolderId] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    if (routeFolderSegment) return routeFolderSegment;
    const params = new URLSearchParams(search || "");
    const folderParam = params.get("folder")?.trim();
    if (folderParam) return folderParam;
    if (routeSliceSlug === "meus-arquivos") {
      return window.localStorage.getItem("softforge_storage_last_personal_folder") || null;
    }
    if (routeSliceSlug === "compartilhados") {
      return window.localStorage.getItem("softforge_storage_last_shared_folder") || null;
    }
    return null;
  });
  const [selectedModuleKey, setSelectedModuleKey] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    return new URLSearchParams(search || "").get("modulo") || null;
  });
  const [selectedContextGroup, setSelectedContextGroup] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    return new URLSearchParams(search || "").get("grupo") || null;
  });
  const [selectedContextId, setSelectedContextId] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    return new URLSearchParams(search || "").get("origem") || null;
  });

  const handleSelectModulePath = useCallback(
    (
      moduleKey: string | null,
      contextGroup: string | null = null,
      contextId: string | null = null
    ) => {
      setSelectedModuleKey(moduleKey);
      setSelectedContextGroup(contextGroup);
      setSelectedContextId(contextId);
      setSelectedFileIds(new Set());
      const nextParams = new URLSearchParams();
      if (moduleKey) nextParams.set("modulo", moduleKey);
      if (contextGroup) nextParams.set("grupo", contextGroup);
      if (contextId) nextParams.set("origem", contextId);
      const qs = nextParams.toString();
      navigate(qs ? `/arq/modulos?${qs}` : "/arq/modulos");
    },
    [navigate]
  );

  // Estado do Servidor (repo) — /var/repo/ (persistido entre trocas de abas/apps)
  const [repoPath, setRepoPath] = useState<string>(() => {
    if (typeof window === "undefined") return "";
    const params = new URLSearchParams(search || "");
    const repoPathParam = params.get("path");
    if (repoPathParam !== null) return repoPathParam;
    return window.localStorage.getItem("softforge_storage_last_repo_path") || "";
  });
  const [repoExplorer, setRepoExplorer] = useState<StorageRepoExplorerResponse | null>(null);
  const [repoRootExpanded, setRepoRootExpanded] = useState<boolean>(true);
  const [expandedRepoPaths, setExpandedRepoPaths] = useState<Set<string>>(() => {
    if (typeof window === "undefined") return new Set();
    const initialSet = new Set<string>();
    try {
      const raw = window.localStorage.getItem("softforge_storage_expanded_repo_paths");
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          for (const item of parsed) {
            if (typeof item === "string" && item) initialSet.add(item);
          }
        }
      }
      const savedPath = window.localStorage.getItem("softforge_storage_last_repo_path") || "";
      if (savedPath) {
        const parts = savedPath.split("/").filter(Boolean);
        let acc = "";
        for (const p of parts) {
          acc = acc ? `${acc}/${p}` : p;
          initialSet.add(acc);
        }
      }
    } catch {
      // ignore
    }
    return initialSet;
  });
  const [selectedRepoPaths, setSelectedRepoPaths] = useState<Set<string>>(new Set());
  const [activeRepoFilePathForModal, setActiveRepoFilePathForModal] = useState<string | null>(null);
  const [editingRepoTextPath, setEditingRepoTextPath] = useState<string | null>(null);
  const [renamingRepoItem, setRenamingRepoItem] = useState<{ path: string; name: string } | null>(null);

  // Estado da Página Inicial (/app/arquivos/inicio)
  const [homeTargetFolderId, setHomeTargetFolderId] = useState<string>("__personal_root__");
  const [homeRecentTab, setHomeRecentTab] = useState<HomeRecentTab>("all");

  // Estado da Sub-Sidebar de Pastas em Árvore (estilo Obsidian)
  const [folderSearchQuery, setFolderSearchQuery] = useState<string>("");
  const [sharedRootExpanded, setSharedRootExpanded] = useState<boolean>(true);
  const [personalRootExpanded, setPersonalRootExpanded] = useState<boolean>(true);
  const [expandedFolderIds, setExpandedFolderIds] = useState<Set<string>>(() => {
    if (typeof window === "undefined") return new Set();
    try {
      const raw = window.localStorage.getItem("softforge_storage_expanded_folder_ids");
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          return new Set(parsed.filter((x): x is string => typeof x === "string" && Boolean(x)));
        }
      }
    } catch {
      // ignore
    }
    return new Set();
  });

  // Persiste o diretório atual de /var/repo/ e os nós expandidos no localStorage
  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      window.localStorage.setItem("softforge_storage_last_repo_path", repoPath);
    } catch {
      // ignore
    }
  }, [repoPath]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      window.localStorage.setItem(
        "softforge_storage_expanded_repo_paths",
        JSON.stringify(Array.from(expandedRepoPaths))
      );
    } catch {
      // ignore
    }
  }, [expandedRepoPaths]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      window.localStorage.setItem(
        "softforge_storage_expanded_folder_ids",
        JSON.stringify(Array.from(expandedFolderIds))
      );
    } catch {
      // ignore
    }
  }, [expandedFolderIds]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      if (activeSection === "meus-arquivos") {
        window.localStorage.setItem(
          "softforge_storage_last_personal_folder",
          currentFolderId || ""
        );
      } else if (activeSection === "compartilhados") {
        window.localStorage.setItem(
          "softforge_storage_last_shared_folder",
          currentFolderId || ""
        );
      }
    } catch {
      // ignore
    }
  }, [activeSection, currentFolderId]);

  // sincroniza quando o usuário navega em /arq/{meus,rede}[/<pasta-slug>] ou legado ?folder=<id|slug>
  useEffect(() => {
    const params = new URLSearchParams(search || "");
    const folderParam = params.get("folder")?.trim() || null;
    const repoPathParam = params.get("path");
    const nextFolderRef = routeFolderSegment || folderParam;
    setActiveSection(routeSliceSlug);
    if (nextFolderRef) {
      setCurrentFolderId(nextFolderRef);
    } else if (routeSliceSlug === "meus-arquivos") {
      const savedPersonal =
        typeof window !== "undefined"
          ? window.localStorage.getItem("softforge_storage_last_personal_folder")
          : null;
      setCurrentFolderId(savedPersonal || null);
    } else if (routeSliceSlug === "compartilhados") {
      const savedShared =
        typeof window !== "undefined"
          ? window.localStorage.getItem("softforge_storage_last_shared_folder")
          : null;
      setCurrentFolderId(savedShared || null);
    } else {
      setCurrentFolderId(null);
    }
    if (routeSliceSlug === "repo" && repoPathParam !== null) {
      setRepoPath(repoPathParam);
    }
    if (nextFolderRef && isUuidLike(nextFolderRef)) {
      setExpandedFolderIds((prev) => {
        const next = new Set(prev);
        next.add(nextFolderRef);
        return next;
      });
    }
    if (routeSliceSlug === "modulos") {
      setSelectedModuleKey(params.get("modulo") || null);
      setSelectedContextGroup(params.get("grupo") || null);
      setSelectedContextId(params.get("origem") || null);
    } else {
      setSelectedModuleKey(null);
      setSelectedContextGroup(null);
      setSelectedContextId(null);
    }
    setSelectedFileIds(new Set());
    setSelectedFolderIds(new Set());
    setSelectedRepoPaths(new Set());
  }, [routeSliceSlug, routeFolderSegment, search]);

  const effectiveScope = useMemo(() => {
    if (activeSection === "inicio") return "home";
    if (activeSection === "modulos") return "module";
    if (activeSection === "lixeira") return "trash";
    if (activeSection === "meus-arquivos") return "personal";
    return "shared";
  }, [activeSection]);

  // Estado principal do Explorer
  const [explorer, setExplorer] = useState<StorageExplorerResponse | null>(null);

  const resolvedFolderUuid = useMemo<string | null>(() => {
    const activeRef = (currentFolderId || "").trim().toLowerCase();
    if (!activeRef) return null;
    const cur = explorer?.current_folder;
    if (cur?.id) {
      const curId = cur.id.toLowerCase();
      const curSlug = (cur.slug || "").toLowerCase();
      if (activeRef === curId || (curSlug && activeRef === curSlug)) {
        return cur.id;
      }
    }
    return isUuidLike(currentFolderId) ? currentFolderId : null;
  }, [explorer?.current_folder, currentFolderId]);

  const selectRootFolderAndResetUrl = useCallback(
    (targetSection: ExplorerSection = activeSection, replaceUrl = false) => {
      try {
        if (typeof window !== "undefined") {
          if (targetSection === "meus-arquivos") {
            window.localStorage.removeItem("softforge_storage_last_personal_folder");
          } else if (targetSection === "compartilhados") {
            window.localStorage.removeItem("softforge_storage_last_shared_folder");
          }
        }
      } catch {
        // ignore
      }
      setCurrentFolderId(null);
      setSelectedFileIds(new Set());
      if (isFolderUrlSection(targetSection)) {
        navigate(buildStorageFolderPath(targetSection, null), { replace: replaceUrl });
      }
    },
    [activeSection, navigate]
  );

  // Normaliza URLs legadas (?folder=<uuid|slug>, /arq/{meus,rede}/<uuid>) para /arq/{meus,rede}/<slug> e expande árvore
  useEffect(() => {
    const cur = explorer?.current_folder;
    if (!cur || !currentFolderId) return;
    const curIdLower = cur.id.toLowerCase();
    const curSlug = (cur.slug || "").trim();
    const curSlugLower = curSlug.toLowerCase();
    const refLower = currentFolderId.trim().toLowerCase();
    if (refLower !== curIdLower && (!curSlugLower || refLower !== curSlugLower)) {
      return;
    }

    const bcIds = (explorer?.breadcrumbs || []).map((b) => b.id).filter(Boolean);
    if (bcIds.length > 0 || cur.id) {
      setExpandedFolderIds((prev) => {
        let changed = !prev.has(cur.id);
        for (const id of bcIds) {
          if (!prev.has(id)) changed = true;
        }
        if (!changed) return prev;
        const next = new Set(prev);
        next.add(cur.id);
        for (const id of bcIds) next.add(id);
        return next;
      });
    }

    const canonicalRef = curSlug || cur.id;
    const canonicalSection: "meus-arquivos" | "compartilhados" =
      cur.scope === "personal" ? "meus-arquivos" : "compartilhados";
    if (canonicalRef && currentFolderId !== canonicalRef) {
      setCurrentFolderId(canonicalRef);
    }

    const params = new URLSearchParams(search || "");
    const hasLegacyFolderParam = params.has("folder");
    if (hasLegacyFolderParam || routeFolderSegment !== null) {
      const shouldReplace =
        hasLegacyFolderParam ||
        routeFolderSegment !== canonicalRef ||
        routeSliceSlug !== canonicalSection;
      if (shouldReplace) {
        params.delete("folder");
        const qs = params.toString();
        const canonicalPath =
          buildStorageFolderPath(canonicalSection, canonicalRef) + (qs ? `?${qs}` : "");
        navigate(canonicalPath, { replace: true });
      }
    }
  }, [
    explorer?.current_folder,
    explorer?.breadcrumbs,
    currentFolderId,
    routeFolderSegment,
    routeSliceSlug,
    search,
    navigate,
  ]);
  const [shareLinks, setShareLinks] = useState<StorageShareLinkItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadedExplorerContextKey, setLoadedExplorerContextKey] = useState<string | null>(null);
  const [loadedRepoContextKey, setLoadedRepoContextKey] = useState<string | null>(null);
  const [loadedSharesWorkspaceId, setLoadedSharesWorkspaceId] = useState<string | null>(null);
  const fetchSeqRef = useRef<number>(0);
  const [statusBanner, setStatusBanner] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const targetExplorerContextKey = useMemo(
    () =>
      `${activeWorkspace?.id || ""}:${effectiveScope}:${currentFolderId || "root"}:${selectedModuleKey || ""}:${selectedContextGroup || ""}:${selectedContextId || ""}`,
    [
      activeWorkspace?.id,
      effectiveScope,
      currentFolderId,
      selectedModuleKey,
      selectedContextGroup,
      selectedContextId,
    ]
  );

  const targetRepoContextKey = useMemo(
    () => `${activeWorkspace?.id || ""}:${repoPath}`,
    [activeWorkspace?.id, repoPath]
  );

  // Filtros e modo de exibição (persistido entre trocas de abas)
  const [viewMode, setViewMode] = useState<"grid" | "table">(() => {
    if (typeof window === "undefined") return "grid";
    const saved = window.localStorage.getItem("softforge_storage_view_mode");
    return saved === "table" ? "table" : "grid";
  });

  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      window.localStorage.setItem("softforge_storage_view_mode", viewMode);
    } catch {
      // ignore
    }
  }, [viewMode]);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [mediaGroupFilter, setMediaGroupFilter] = useState<string>("");
  const [personFilter, setPersonFilter] = useState<string>("");
  const [workspacePersons, setWorkspacePersons] = useState<WorkspacePersonSummary[]>([]);

  // Modal Vincular Pessoas ao Documento (N:N)
  const [personLinkModalOpen, setPersonLinkModalOpen] = useState<boolean>(false);
  const [personLinkTargetFile, setPersonLinkTargetFile] = useState<StoredFileItem | null>(null);
  const [personLinkRows, setPersonLinkRows] = useState<EditablePersonLinkRow[]>([]);
  const [personLinkAddSelect, setPersonLinkAddSelect] = useState<string>("");
  const [savingPersonLinks, setSavingPersonLinks] = useState<boolean>(false);

  // Seleção múltipla
  const [selectedFileIds, setSelectedFileIds] = useState<Set<string>>(new Set());
  const [selectedFolderIds, setSelectedFolderIds] = useState<Set<string>>(new Set());
  const [isDraggingOver, setIsDraggingOver] = useState<boolean>(false);
  const quickUploadInputRef = useRef<HTMLInputElement | null>(null);

  // Largura redimensionável da Sub-Sidebar de pastas (arrastar borda direita)
  const SUB_SIDEBAR_STORAGE_KEY = "softforge_storage_subsidebar_width";
  const SUB_SIDEBAR_DEFAULT_WIDTH = 240;
  const SUB_SIDEBAR_MIN_WIDTH = 192;
  const SUB_SIDEBAR_MAX_WIDTH = 600;
  const subSidebarRef = useRef<HTMLElement | null>(null);
  const [subSidebarWidth, setSubSidebarWidth] = useState<number>(() => {
    if (typeof window === "undefined") return SUB_SIDEBAR_DEFAULT_WIDTH;
    const saved = Number(window.localStorage.getItem(SUB_SIDEBAR_STORAGE_KEY));
    if (Number.isFinite(saved) && saved >= SUB_SIDEBAR_MIN_WIDTH && saved <= SUB_SIDEBAR_MAX_WIDTH) {
      return saved;
    }
    return SUB_SIDEBAR_DEFAULT_WIDTH;
  });
  const [isResizingSubSidebar, setIsResizingSubSidebar] = useState<boolean>(false);

  const handleStartResizeSubSidebar = useCallback(
    (e: React.MouseEvent<HTMLDivElement>) => {
      e.preventDefault();
      e.stopPropagation();
      const sidebarEl = subSidebarRef.current;
      if (!sidebarEl) return;

      const startLeft = sidebarEl.getBoundingClientRect().left;
      setIsResizingSubSidebar(true);
      const prevUserSelect = document.body.style.userSelect;
      const prevCursor = document.body.style.cursor;
      document.body.style.userSelect = "none";
      document.body.style.cursor = "col-resize";

      const onMouseMove = (moveEvent: MouseEvent) => {
        const nextWidth = Math.min(
          SUB_SIDEBAR_MAX_WIDTH,
          Math.max(SUB_SIDEBAR_MIN_WIDTH, Math.round(moveEvent.clientX - startLeft))
        );
        setSubSidebarWidth(nextWidth);
        try {
          window.localStorage.setItem(SUB_SIDEBAR_STORAGE_KEY, String(nextWidth));
        } catch {
          // ignore
        }
      };

      const onMouseUp = () => {
        setIsResizingSubSidebar(false);
        document.body.style.userSelect = prevUserSelect;
        document.body.style.cursor = prevCursor;
        window.removeEventListener("mousemove", onMouseMove);
        window.removeEventListener("mouseup", onMouseUp);
      };

      window.addEventListener("mousemove", onMouseMove);
      window.addEventListener("mouseup", onMouseUp);
    },
    []
  );

  const handleResetSubSidebarWidth = useCallback(() => {
    setSubSidebarWidth(SUB_SIDEBAR_DEFAULT_WIDTH);
    try {
      window.localStorage.removeItem(SUB_SIDEBAR_STORAGE_KEY);
    } catch {
      // ignore
    }
  }, []);

  // Modal de Imagem/Upload/Crop existente (AttachmentModal)
  const [attachmentModalOpen, setAttachmentModalOpen] = useState<boolean>(false);
  const [activeFileForModal, setActiveFileForModal] = useState<StoredFileItem | null>(null);
  const [pastedFileForModal, setPastedFileForModal] = useState<globalThis.File | null>(null);

  // Modal Criar / Editar Pasta ou Renomear Arquivo
  const [folderModalOpen, setFolderModalOpen] = useState<boolean>(false);
  const [editingFolder, setEditingFolder] = useState<StorageFolderItem | null>(null);
  const [renamingStoredFile, setRenamingStoredFile] = useState<StoredFileItem | null>(null);
  const [folderNameInput, setFolderNameInput] = useState<string>("");
  const [folderColorInput, setFolderColorInput] = useState<string>("sky");
  const [folderScopeInput, setFolderScopeInput] = useState<"shared" | "personal">("shared");
  const [folderDescInput, setFolderDescInput] = useState<string>("");
  const [folderParentOverride, setFolderParentOverride] = useState<string | null>(null);
  const [savingFolder, setSavingFolder] = useState<boolean>(false);

  // Modal de Permissões Granulares (ACL) da Pasta
  const [aclModalOpen, setAclModalOpen] = useState<boolean>(false);
  const [aclTargetFolder, setAclTargetFolder] = useState<StorageFolderItem | null>(null);
  const [aclInherit, setAclInherit] = useState<boolean>(true);
  const [aclRoles, setAclRoles] = useState<Record<string, FolderAclGrant>>({});
  const [savingAcl, setSavingAcl] = useState<boolean>(false);

  // Modal Editor Integrado de Texto / Markdown / Código
  const [textModalOpen, setTextModalOpen] = useState<boolean>(false);
  const [editingTextFileId, setEditingTextFileId] = useState<string | null>(null);
  const [editingTextFileCode, setEditingTextFileCode] = useState<string>("");
  const [editingTextFileHostPath, setEditingTextFileHostPath] = useState<string>("");
  const [editingTextFileDownloadUrl, setEditingTextFileDownloadUrl] = useState<string>("");
  const [textFilename, setTextFilename] = useState<string>("documento.md");
  const [textContent, setTextContent] = useState<string>("");
  const [textPreviewMd, setTextPreviewMd] = useState<boolean>(false);
  const [savingTextFile, setSavingTextFile] = useState<boolean>(false);
  const [textLastSavedAt, setTextLastSavedAt] = useState<string | null>(null);
  const [copiedCodeFileId, setCopiedCodeFileId] = useState<string | null>(null);
  const saveTextFileRef = useRef<(keepOpen: boolean) => Promise<void>>(async () => {});

  // Modal Criar Link de Compartilhamento
  const [shareModalOpen, setShareModalOpen] = useState<boolean>(false);
  const [shareTargetFile, setShareTargetFile] = useState<StoredFileItem | null>(null);
  const [shareTargetFolder, setShareTargetFolder] = useState<StorageFolderItem | null>(null);
  const [shareTitle, setShareTitle] = useState<string>("");
  const [sharePassword, setSharePassword] = useState<string>("");
  const [shareExpiresHours, setShareExpiresHours] = useState<string>("168");
  const [shareMaxDownloads, setShareMaxDownloads] = useState<string>("");
  const [createdShareLink, setCreatedShareLink] = useState<StorageShareLinkItem | null>(null);
  const [savingShare, setSavingShare] = useState<boolean>(false);
  const [copiedTokenId, setCopiedTokenId] = useState<string | null>(null);

  // Modal Mover em Lote
  const [moveModalOpen, setMoveModalOpen] = useState<boolean>(false);
  const [moveTargetFolderId, setMoveTargetFolderId] = useState<string>("");
  const [savingMove, setSavingMove] = useState<boolean>(false);

  const notifyStatus = useCallback((type: "ok" | "err", text: string) => {
    setStatusBanner({ type, text });
    window.setTimeout(() => {
      setStatusBanner((prev) => (prev?.text === text ? null : prev));
    }, 4500);
  }, []);

  const fetchExplorer = useCallback(async (overrides?: { folderRefOverride?: string | null }) => {
    if (!activeWorkspace) return;
    const seq = ++fetchSeqRef.current;
    const folderRefToUse =
      overrides?.folderRefOverride !== undefined ? overrides.folderRefOverride : currentFolderId;
    setLoading(true);
    try {
      if (activeSection === "repo") {
        const repoParams: Record<string, string> = { path: repoPath };
        if (searchQuery.trim()) repoParams.search = searchQuery.trim();
        if (mediaGroupFilter) repoParams.media_group = mediaGroupFilter;
        const repoRes = await AXIOS_INSTANCE.get<StorageRepoExplorerResponse>(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/repo/explorer`,
          { params: repoParams }
        );
        if (seq !== fetchSeqRef.current) return;
        setRepoExplorer(repoRes.data);
        setLoadedRepoContextKey(targetRepoContextKey);
        return;
      }

      const params: Record<string, string> = { scope: effectiveScope };
      if (folderRefToUse) params.folder_id = folderRefToUse;
      if (selectedModuleKey) params.module_key = selectedModuleKey;
      if (selectedContextGroup) params.context_group = selectedContextGroup;
      if (selectedContextId) params.context_id = selectedContextId;
      if (searchQuery.trim()) params.search = searchQuery.trim();
      if (mediaGroupFilter) params.media_group = mediaGroupFilter;
      if (personFilter) params.person_id = personFilter;

      const [expRes, sharesRes] = await Promise.all([
        AXIOS_INSTANCE.get<StorageExplorerResponse>(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/explorer`,
          { params }
        ),
        activeSection === "links"
          ? AXIOS_INSTANCE.get<StorageShareLinkItem[]>(
              `/api/v1/workspaces/${activeWorkspace.id}/storage/shares`
            )
          : Promise.resolve({ data: [] as StorageShareLinkItem[] }),
      ]);

      if (seq !== fetchSeqRef.current) return;
      setExplorer(expRes.data);
      setLoadedExplorerContextKey(targetExplorerContextKey);
      if (activeSection === "links") {
        setShareLinks(Array.isArray(sharesRes.data) ? sharesRes.data : []);
        setLoadedSharesWorkspaceId(activeWorkspace.id);
      }
    } catch (err: any) {
      if (seq !== fetchSeqRef.current) return;
      const status = err?.response?.status;
      if (activeSection === "repo" && repoPath && (status === 404 || status === 400)) {
        setRepoPath("");
        return;
      }
      if (
        (activeSection === "meus-arquivos" || activeSection === "compartilhados") &&
        folderRefToUse &&
        status === 404
      ) {
        selectRootFolderAndResetUrl(activeSection, true);
        return;
      }
      setLoadedExplorerContextKey(targetExplorerContextKey);
      setLoadedRepoContextKey(targetRepoContextKey);
      const detail = err?.response?.data?.message || err?.response?.data?.detail || "Falha ao carregar arquivos.";
      notifyStatus("err", String(detail));
    } finally {
      if (seq === fetchSeqRef.current) {
        setLoading(false);
      }
    }
  }, [
    activeWorkspace,
    effectiveScope,
    currentFolderId,
    selectedModuleKey,
    selectedContextGroup,
    selectedContextId,
    searchQuery,
    mediaGroupFilter,
    personFilter,
    activeSection,
    repoPath,
    targetExplorerContextKey,
    targetRepoContextKey,
    notifyStatus,
    selectRootFolderAndResetUrl,
  ]);

  useEffect(() => {
    void fetchExplorer();
  }, [fetchExplorer]);

  // Carrega diretório de Pessoas do Workspace para o filtro e modal de vínculo N:N
  useEffect(() => {
    if (!activeWorkspace) return;
    let active = true;
    AXIOS_INSTANCE.get<{ persons?: WorkspacePersonSummary[] } | WorkspacePersonSummary[]>(
      `/api/v1/workspaces/${activeWorkspace.id}/pessoas/list`
    )
      .then((res) => {
        if (!active) return;
        const list = Array.isArray(res.data)
          ? res.data
          : Array.isArray((res.data as any)?.persons)
            ? (res.data as any).persons
            : [];
        setWorkspacePersons(list);
      })
      .catch(() => {
        if (active) setWorkspacePersons([]);
      });
    return () => {
      active = false;
    };
  }, [activeWorkspace]);

  const openPersonLinkModal = (file: StoredFileItem, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    setPersonLinkTargetFile(file);
    setPersonLinkAddSelect("");
    setPersonLinkRows(
      (file.linked_persons || []).map((lp) => ({
        person_id: lp.person_id,
        person_name: lp.person_name || lp.person_id,
        role_label: lp.role_label || "Titular",
        expires_at_br: isoDateToBr(lp.expires_at),
        notes: lp.notes || "",
      }))
    );
    setPersonLinkModalOpen(true);
  };

  const handleSavePersonLinks = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !personLinkTargetFile) return;
    setSavingPersonLinks(true);
    try {
      const payloadLinks: StorageFilePersonLinkInput[] = personLinkRows.map((r) => ({
        person_id: r.person_id,
        role_label: r.role_label.trim() || null,
        expires_at: brDateToIso(r.expires_at_br),
        notes: r.notes.trim() || null,
      }));
      await AXIOS_INSTANCE.put<StoredFileItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/files/${personLinkTargetFile.id}/persons`,
        { links: payloadLinks }
      );
      notifyStatus(
        "ok",
        payloadLinks.length > 0
          ? `Documento "${personLinkTargetFile.filename}" vinculado a ${payloadLinks.length} pessoa(s).`
          : `Vínculos de pessoas removidos de "${personLinkTargetFile.filename}".`
      );
      setPersonLinkModalOpen(false);
      await fetchExplorer();
    } catch (err: any) {
      notifyStatus(
        "err",
        err?.response?.data?.message ||
          err?.response?.data?.detail ||
          "Falha ao salvar vínculos de pessoas."
      );
    } finally {
      setSavingPersonLinks(false);
    }
  };

  // Atalho Global Ctrl+V direto no Explorador
  useEffect(() => {
    const handleGlobalPaste = (e: ClipboardEvent) => {
      if (attachmentModalOpen || folderModalOpen || textModalOpen || aclModalOpen || shareModalOpen) return;
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA")) return;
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
            const file = new globalThis.File([blob], `colado_${ts}.${ext}`, {
              type: blob.type || "image/png",
            });
            setActiveFileForModal(null);
            setActiveRepoFilePathForModal(null);
            setPastedFileForModal(file);
            setAttachmentModalOpen(true);
            break;
          }
        }
      }
    };
    window.addEventListener("paste", handleGlobalPaste);
    return () => window.removeEventListener("paste", handleGlobalPaste);
  }, [attachmentModalOpen, folderModalOpen, textModalOpen, aclModalOpen, shareModalOpen]);

  const toggleFolderExpanded = (folderId: string) => {
    setExpandedFolderIds((prev) => {
      const next = new Set(prev);
      if (next.has(folderId)) next.delete(folderId);
      else next.add(folderId);
      return next;
    });
  };

  const openFolder = (folder: StorageFolderItem | StorageFolderTreeNode) => {
    const nextRef = folder.slug || folder.id;
    const nextSection: ExplorerSection =
      folder.scope === "personal" ? "meus-arquivos" : "compartilhados";
    setActiveSection(nextSection);
    setCurrentFolderId(nextRef);
    setExpandedFolderIds((prev) => {
      const next = new Set(prev);
      next.add(folder.id);
      return next;
    });
    setSelectedFileIds(new Set());
    setSelectedFolderIds(new Set());
    navigate(buildStorageFolderPath(nextSection, nextRef));
  };

  const navigateToFolder = (folder: { id: string; slug?: string; scope?: string }) => {
    const nextSection: ExplorerSection =
      folder.scope === "personal" ? "meus-arquivos" : "compartilhados";
    const nextRef = folder.slug || folder.id;
    navigate(buildStorageFolderPath(nextSection, nextRef));
  };

  const toggleRepoFolderExpanded = (path: string) => {
    setExpandedRepoPaths((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  };

  const openRepoFolder = (path: string) => {
    setRepoPath(path);
    if (path) {
      setExpandedRepoPaths((prev) => {
        const next = new Set(prev);
        const parts = path.split("/").filter(Boolean);
        let acc = "";
        for (const p of parts) {
          acc = acc ? `${acc}/${p}` : p;
          next.add(acc);
        }
        return next;
      });
    }
    setSelectedRepoPaths(new Set());
  };

  const toggleRepoPathSelect = (path: string) => {
    setSelectedRepoPaths((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  };

  const resolveUploadDestination = useCallback((): {
    folderId: string | null;
    scope: "personal" | "shared";
    label: string;
  } => {
    if (activeSection === "repo") {
      return {
        folderId: null,
        scope: "shared",
        label: `/var/repo/${repoPath}`,
      };
    }
    if (activeSection === "inicio") {
      if (!homeTargetFolderId || homeTargetFolderId === "__personal_root__") {
        return { folderId: null, scope: "personal", label: "Meus Arquivos (Raiz)" };
      }
      if (homeTargetFolderId === "__shared_root__") {
        return { folderId: null, scope: "shared", label: "Compartilhados (Raiz)" };
      }
      const found = (explorer?.folder_tree || []).find((f) => f.id === homeTargetFolderId);
      if (found) {
        return {
          folderId: found.id,
          scope: found.scope === "personal" ? "personal" : "shared",
          label: `${found.scope === "personal" ? "Meus Arquivos" : "Compartilhados"} / ${found.name}`,
        };
      }
      return { folderId: null, scope: "personal", label: "Meus Arquivos (Raiz)" };
    }
    return {
      folderId: resolvedFolderUuid,
      scope: effectiveScope === "personal" ? "personal" : "shared",
      label:
        explorer?.current_folder?.name ||
        (effectiveScope === "personal" ? "Meus Arquivos (Raiz)" : "Compartilhados (Raiz)"),
    };
  }, [activeSection, repoPath, homeTargetFolderId, explorer, resolvedFolderUuid, effectiveScope]);

  // Upload direto (Drag & Drop ou seletor rápido de múltiplos arquivos)
  const handleDirectUploadFiles = async (fileList: FileList | globalThis.File[]) => {
    if (!activeWorkspace) return;
    const arr = Array.from(fileList);
    if (arr.length === 0) return;

    const dest = resolveUploadDestination();
    setLoading(true);
    let uploadedCount = 0;
    try {
      if (activeSection === "repo") {
        for (const f of arr) {
          const formData = new FormData();
          formData.append("file", f, f.name);
          formData.append("path", repoPath);
          formData.append("filename", f.name);
          await AXIOS_INSTANCE.post(
            `/api/v1/workspaces/${activeWorkspace.id}/storage/repo/upload`,
            formData,
            { headers: { "Content-Type": "multipart/form-data" } }
          );
          uploadedCount += 1;
        }
        notifyStatus("ok", `${uploadedCount} arquivo(s) enviado(s) para /var/repo/${repoPath}.`);
        await fetchExplorer();
        return;
      }

      for (const f of arr) {
        const formData = new FormData();
        formData.append("file", f, f.name);
        formData.append("is_public", "false");
        if (dest.folderId) formData.append("folder_id", dest.folderId);
        formData.append("scope", dest.scope);
        if (effectiveScope === "module" && selectedModuleKey) {
          formData.append("entity_type", selectedModuleKey);
          if (selectedContextId) formData.append("entity_id", selectedContextId);
          if (selectedContextGroup) {
            formData.append(
              "metadata_json",
              JSON.stringify({ context_group: selectedContextGroup })
            );
          }
        }
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/upload`,
          formData,
          { headers: { "Content-Type": "multipart/form-data" } }
        );
        uploadedCount += 1;
      }
      notifyStatus("ok", `${uploadedCount} arquivo(s) enviado(s) para ${dest.label}.`);
      await fetchExplorer();
    } catch (err: any) {
      const msg = err?.response?.data?.message || "Erro ao fazer upload dos arquivos.";
      notifyStatus("err", String(msg));
    } finally {
      setLoading(false);
    }
  };

  // Abrir Modal de Nova Pasta ou Renomear Pasta / Arquivo
  const openCreateFolderModal = (
    parentOverride: string | null = resolvedFolderUuid,
    scopeOverride?: "shared" | "personal"
  ) => {
    setEditingFolder(null);
    setRenamingStoredFile(null);
    setRenamingRepoItem(null);
    setFolderNameInput("");
    setFolderColorInput(
      (scopeOverride || (activeSection === "inicio" || effectiveScope === "personal" ? "personal" : "shared")) ===
        "personal"
        ? "emerald"
        : "sky"
    );
    setFolderScopeInput(
      scopeOverride || (activeSection === "inicio" || effectiveScope === "personal" ? "personal" : "shared")
    );
    setFolderDescInput("");
    setFolderParentOverride(parentOverride);
    setFolderModalOpen(true);
  };

  const openCreateRepoFolderModal = (parentPath: string = repoPath) => {
    setEditingFolder(null);
    setRenamingStoredFile(null);
    setRenamingRepoItem(null);
    setFolderNameInput("");
    setFolderParentOverride(parentPath);
    setFolderModalOpen(true);
  };

  const openRenameRepoItemModal = (item: { path: string; name: string }) => {
    setEditingFolder(null);
    setRenamingStoredFile(null);
    setRenamingRepoItem(item);
    setFolderNameInput(item.name);
    setFolderParentOverride(null);
    setFolderModalOpen(true);
  };

  const openRenameStoredFileModal = (file: StoredFileItem) => {
    setEditingFolder(null);
    setRenamingRepoItem(null);
    setRenamingStoredFile(file);
    setFolderNameInput(file.filename);
    setFolderParentOverride(null);
    setFolderModalOpen(true);
  };

  const openEditFolderModal = (folder: StorageFolderItem) => {
    setEditingFolder(folder);
    setRenamingStoredFile(null);
    setRenamingRepoItem(null);
    setFolderNameInput(folder.name);
    setFolderColorInput(folder.color || "sky");
    setFolderScopeInput(folder.scope === "personal" ? "personal" : "shared");
    setFolderDescInput(folder.description || "");
    setFolderParentOverride(folder.parent_id || null);
    setFolderModalOpen(true);
  };

  const handleSaveFolder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !folderNameInput.trim()) return;
    setSavingFolder(true);
    try {
      if (renamingStoredFile) {
        await AXIOS_INSTANCE.patch(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/files/${renamingStoredFile.id}`,
          {
            filename: folderNameInput.trim(),
          }
        );
        notifyStatus("ok", `Arquivo renomeado para "${folderNameInput.trim()}".`);
        setRenamingStoredFile(null);
        setFolderModalOpen(false);
        await fetchExplorer();
        return;
      }

      if (activeSection === "repo") {
        if (renamingRepoItem) {
          await AXIOS_INSTANCE.patch(
            `/api/v1/workspaces/${activeWorkspace.id}/storage/repo/item`,
            {
              path: renamingRepoItem.path,
              new_name: folderNameInput.trim(),
            }
          );
          notifyStatus("ok", `Item renomeado para "${folderNameInput.trim()}".`);
        } else {
          const parentPath = folderParentOverride ?? repoPath;
          const res = await AXIOS_INSTANCE.post<{ path: string; name: string }>(
            `/api/v1/workspaces/${activeWorkspace.id}/storage/repo/folders`,
            {
              parent_path: parentPath,
              name: folderNameInput.trim(),
            }
          );
          if (parentPath) {
            setExpandedRepoPaths((prev) => {
              const next = new Set(prev);
              next.add(parentPath);
              return next;
            });
          }
          if (res.data?.path) {
            setRepoPath(res.data.path);
          }
          notifyStatus("ok", `Pasta "${folderNameInput.trim()}" criada em /var/repo/.`);
        }
        setRenamingRepoItem(null);
        setFolderModalOpen(false);
        await fetchExplorer();
        return;
      }

      let nextFolderRefOverride: string | null | undefined;
      if (editingFolder) {
        const patchRes = await AXIOS_INSTANCE.patch<StorageFolderItem>(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/folders/${editingFolder.id}`,
          {
            name: folderNameInput.trim(),
            color: folderColorInput,
            description: folderDescInput.trim() || null,
          }
        );
        const renamedFolder = patchRes?.data;
        const isEditingActiveFolder =
          resolvedFolderUuid === editingFolder.id ||
          currentFolderId === editingFolder.id ||
          (Boolean(editingFolder.slug) && currentFolderId === editingFolder.slug);
        if (isEditingActiveFolder && renamedFolder) {
          const updatedRef = renamedFolder.slug || renamedFolder.id;
          const targetSection: ExplorerSection =
            renamedFolder.scope === "personal" ? "meus-arquivos" : "compartilhados";
          nextFolderRefOverride = updatedRef;
          setCurrentFolderId(updatedRef);
          if (isFolderUrlSection(activeSection) || isFolderUrlSection(targetSection)) {
            const nextParams = new URLSearchParams(search || "");
            nextParams.delete("folder");
            const qs = nextParams.toString();
            const nextUrl =
              buildStorageFolderPath(targetSection, updatedRef) + (qs ? `?${qs}` : "");
            navigate(nextUrl, { replace: true });
          }
        }
        notifyStatus("ok", `Pasta "${folderNameInput.trim()}" atualizada.`);
      } else {
        const res = await AXIOS_INSTANCE.post<StorageFolderItem>(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/folders`,
          {
            name: folderNameInput.trim(),
            parent_id: folderParentOverride,
            scope: folderScopeInput,
            color: folderColorInput,
            description: folderDescInput.trim() || null,
          }
        );
        if (folderParentOverride) {
          setExpandedFolderIds((prev) => {
            const next = new Set(prev);
            next.add(folderParentOverride);
            return next;
          });
        }
        if (folderScopeInput === "personal") {
          setPersonalRootExpanded(true);
        } else {
          setSharedRootExpanded(true);
        }
        if (res.data?.id) {
          if (activeSection === "inicio") {
            setHomeTargetFolderId(res.data.id);
          } else {
            const createdRef = res.data.slug || res.data.id;
            const targetSection: ExplorerSection =
              res.data.scope === "personal" ? "meus-arquivos" : "compartilhados";
            nextFolderRefOverride = createdRef;
            setActiveSection(targetSection);
            setCurrentFolderId(createdRef);
            navigate(buildStorageFolderPath(targetSection, createdRef));
          }
        }
        notifyStatus("ok", `Pasta "${folderNameInput.trim()}" criada com sucesso.`);
      }
      setFolderModalOpen(false);
      await fetchExplorer(
        nextFolderRefOverride !== undefined ? { folderRefOverride: nextFolderRefOverride } : undefined
      );
    } catch (err: any) {
      notifyStatus("err", err?.response?.data?.message || "Não foi possível salvar a pasta.");
    } finally {
      setSavingFolder(false);
    }
  };

  // Modal de Permissões Granulares (ACL) da Pasta
  const openAclModal = (folder: StorageFolderItem) => {
    setAclTargetFolder(folder);
    const rules: FolderAclRules = folder.acl_rules || {};
    setAclInherit(rules.inherit !== false);
    const existingRoles = rules.roles || {};
    setAclRoles({
      admin: existingRoles.admin || {
        can_view: true,
        can_upload: true,
        can_edit: true,
        can_delete: true,
        can_share: true,
      },
      member: existingRoles.member || {
        can_view: true,
        can_upload: true,
        can_edit: true,
        can_delete: false,
        can_share: true,
      },
      viewer: existingRoles.viewer || {
        can_view: true,
        can_upload: false,
        can_edit: false,
        can_delete: false,
        can_share: false,
      },
    });
    setAclModalOpen(true);
  };

  const toggleRolePerm = (roleKey: string, permKey: keyof FolderAclGrant, value: boolean) => {
    setAclRoles((prev) => ({
      ...prev,
      [roleKey]: {
        ...(prev[roleKey] || {}),
        [permKey]: value,
      },
    }));
  };

  const handleSaveAcl = async () => {
    if (!activeWorkspace || !aclTargetFolder) return;
    setSavingAcl(true);
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/folders/${aclTargetFolder.id}`,
        {
          acl_rules: {
            inherit: aclInherit,
            roles: aclRoles,
            users: aclTargetFolder.acl_rules?.users || {},
          },
        }
      );
      notifyStatus("ok", `Permissões de acesso (ACL) da pasta "${aclTargetFolder.name}" salvas.`);
      setAclModalOpen(false);
      await fetchExplorer();
    } catch (err: any) {
      notifyStatus("err", err?.response?.data?.message || "Erro ao salvar permissões da pasta.");
    } finally {
      setSavingAcl(false);
    }
  };

  // Editor Integrado de Texto / Markdown / Código
  const openCreateTextModal = () => {
    setEditingTextFileId(null);
    setEditingRepoTextPath(null);
    setEditingTextFileCode("");
    setTextFilename("notas.md");
    setTextContent("# Novo Documento\n\nEscreva seu conteúdo aqui...\n");
    setTextPreviewMd(false);
    setTextLastSavedAt(null);
    setTextModalOpen(true);
  };

  const openEditTextModal = async (file: StoredFileItem) => {
    if (!activeWorkspace) return;
    try {
      const res = await AXIOS_INSTANCE.get<StorageTextFileContentResponse>(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/files/${file.id}/text`
      );
      setEditingTextFileId(file.id);
      setEditingRepoTextPath(null);
      setEditingTextFileCode(res.data.code || getFileCode(file));
      setEditingTextFileHostPath(res.data.host_file_path || file.host_file_path || "");
      setEditingTextFileDownloadUrl(file.download_url || "");
      setTextFilename(res.data.filename);
      setTextContent(res.data.content);
      setTextPreviewMd(false);
      setTextLastSavedAt(null);
      setTextModalOpen(true);
    } catch (err: any) {
      notifyStatus("err", err?.response?.data?.message || "Não foi possível abrir o arquivo para edição.");
    }
  };

  const openEditRepoTextModal = async (rf: StorageRepoFileItem) => {
    if (!activeWorkspace) return;
    try {
      const res = await AXIOS_INSTANCE.get<StorageRepoTextResponse>(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/repo/text`,
        { params: { path: rf.path } }
      );
      setEditingTextFileId(null);
      setEditingRepoTextPath(rf.path);
      setEditingTextFileCode(rf.code);
      setEditingTextFileHostPath(res.data.host_path || rf.host_path || `/var/repo/${rf.path}`);
      setEditingTextFileDownloadUrl(rf.download_url || "");
      setTextFilename(res.data.name);
      setTextContent(res.data.content);
      setTextPreviewMd(false);
      setTextLastSavedAt(null);
      setTextModalOpen(true);
    } catch (err: any) {
      notifyStatus("err", err?.response?.data?.message || "Não foi possível abrir o arquivo para edição.");
    }
  };

  const copyFileCode = async (file: FileAgentReferenceInput, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    const code = getFileCode(file);
    const formatted = formatFileAgentReference(file);
    try {
      await navigator.clipboard.writeText(formatted);
      setCopiedCodeFileId(file.id);
      notifyStatus(
        "ok",
        `Código ${code} + Link + Caminho no Servidor copiados! Cole direto para o Agente.`
      );
      window.setTimeout(() => {
        setCopiedCodeFileId((prev) => (prev === file.id ? null : prev));
      }, 2000);
    } catch {
      notifyStatus("err", "Não foi possível copiar o código.");
    }
  };

  const performSaveTextFile = async (keepOpen: boolean) => {
    if (!activeWorkspace || !textFilename.trim() || savingTextFile) return;
    setSavingTextFile(true);
    try {
      const nowTime = new Date().toLocaleTimeString("pt-BR");
      if (activeSection === "repo" || editingRepoTextPath !== null) {
        const targetRelPath =
          editingRepoTextPath ||
          (repoPath ? `${repoPath}/${textFilename.trim()}` : textFilename.trim());
        const repoRes = await AXIOS_INSTANCE.put<StorageRepoTextResponse>(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/repo/text`,
          {
            path: targetRelPath,
            content: textContent,
            new_name: textFilename.trim(),
          }
        );
        notifyStatus("ok", `Arquivo "${textFilename.trim()}" salvo em /var/repo/.`);
        if (keepOpen) {
          setEditingRepoTextPath(repoRes.data?.path || targetRelPath);
          if (repoRes.data?.code) setEditingTextFileCode(repoRes.data.code);
          if (repoRes.data?.host_path) setEditingTextFileHostPath(repoRes.data.host_path);
          if (repoRes.data?.name) setTextFilename(repoRes.data.name);
          setTextLastSavedAt(nowTime);
        } else {
          setEditingRepoTextPath(null);
          setTextModalOpen(false);
        }
        await fetchExplorer();
        return;
      }

      if (editingTextFileId) {
        const updatedRes = await AXIOS_INSTANCE.put<StoredFileItem>(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/files/${editingTextFileId}/text`,
          {
            filename: textFilename.trim(),
            content: textContent,
          }
        );
        notifyStatus("ok", `Arquivo "${textFilename.trim()}" salvo.`);
        if (keepOpen) {
          if (updatedRes.data?.filename) setTextFilename(updatedRes.data.filename);
          if (updatedRes.data?.host_file_path) {
            setEditingTextFileHostPath(updatedRes.data.host_file_path);
          }
          if (updatedRes.data?.download_url) {
            setEditingTextFileDownloadUrl(updatedRes.data.download_url);
          }
          setTextLastSavedAt(nowTime);
        }
      } else {
        const dest = resolveUploadDestination();
        const createdRes = await AXIOS_INSTANCE.post<StoredFileItem>(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/files/text`,
          {
            filename: textFilename.trim(),
            content: textContent,
            folder_id: dest.folderId,
            scope: dest.scope,
          }
        );
        notifyStatus("ok", `Arquivo "${textFilename.trim()}" criado em ${dest.label}.`);
        if (keepOpen && createdRes.data?.id) {
          setEditingTextFileId(createdRes.data.id);
          setEditingTextFileCode(getFileCode(createdRes.data));
          setEditingTextFileHostPath(createdRes.data.host_file_path || "");
          setEditingTextFileDownloadUrl(createdRes.data.download_url || "");
          if (createdRes.data.filename) setTextFilename(createdRes.data.filename);
          setTextLastSavedAt(nowTime);
        }
      }
      if (!keepOpen) {
        setTextModalOpen(false);
      }
      await fetchExplorer();
    } catch (err: any) {
      notifyStatus("err", err?.response?.data?.message || "Falha ao salvar arquivo de texto.");
    } finally {
      setSavingTextFile(false);
    }
  };
  saveTextFileRef.current = performSaveTextFile;

  const handleSaveTextFile = async (e: React.FormEvent) => {
    e.preventDefault();
    await performSaveTextFile(false);
  };

  // Atalho Ctrl+S / Cmd+S no Editor Integrado de Texto / Markdown (salva e mantém aberto)
  useEffect(() => {
    if (!textModalOpen) return;
    const handleTextEditorKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        e.stopPropagation();
        void saveTextFileRef.current(true);
      }
    };
    window.addEventListener("keydown", handleTextEditorKeyDown, true);
    return () => window.removeEventListener("keydown", handleTextEditorKeyDown, true);
  }, [textModalOpen]);

  const handleDeleteRepoItems = async (paths: string[]) => {
    if (!activeWorkspace || paths.length === 0) return;
    if (
      !window.confirm(
        `Tem certeza que deseja excluir permanentemente ${paths.length} item(ns) do servidor (/var/repo/)?`
      )
    ) {
      return;
    }
    try {
      for (const p of paths) {
        await AXIOS_INSTANCE.delete(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/repo/item`,
          { params: { path: p } }
        );
      }
      setSelectedRepoPaths(new Set());
      notifyStatus("ok", `${paths.length} item(ns) excluído(s) de /var/repo/.`);
      await fetchExplorer();
    } catch (err: any) {
      notifyStatus("err", err?.response?.data?.message || "Erro ao excluir item de /var/repo/.");
    }
  };

  const handleDownloadRepoZip = async (
    paths: string[] = Array.from(selectedRepoPaths),
    customName?: string
  ) => {
    if (!activeWorkspace || paths.length === 0) return;
    try {
      const archiveName = customName || "repo-agy1.zip";
      const res = await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/repo/zip`,
        {
          paths,
          archive_name: archiveName,
        },
        { responseType: "blob" }
      );
      const blobUrl = window.URL.createObjectURL(new Blob([res.data], { type: "application/zip" }));
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = archiveName.endsWith(".zip") ? archiveName : `${archiveName}.zip`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(blobUrl);
    } catch {
      notifyStatus("err", "Falha ao gerar pacote .ZIP do servidor.");
    }
  };

  // Duplicar Arquivo
  const handleCopyFile = async (file: StoredFileItem) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/files/${file.id}/copy`
      );
      notifyStatus("ok", `Cópia de "${file.filename}" criada.`);
      await fetchExplorer();
    } catch (err: any) {
      notifyStatus("err", err?.response?.data?.message || "Erro ao duplicar arquivo.");
    }
  };

  // Ações em Lote (Lixeira, Restaurar, Excluir Permanente, Mover)
  const executeBatchAction = async (
    action: "trash" | "restore" | "delete_permanent" | "move",
    fileIds: string[] = Array.from(selectedFileIds),
    folderIds: string[] = Array.from(selectedFolderIds),
    targetFolderId?: string | null
  ) => {
    if (!activeWorkspace) return;
    if (fileIds.length === 0 && folderIds.length === 0) return;

    if (action === "delete_permanent") {
      if (!window.confirm("Tem certeza que deseja excluir permanentemente os itens selecionados?")) {
        return;
      }
    }

    try {
      await AXIOS_INSTANCE.post(`/api/v1/workspaces/${activeWorkspace.id}/storage/batch`, {
        action,
        file_ids: fileIds,
        folder_ids: folderIds,
        target_folder_id: targetFolderId ?? null,
      });
      setSelectedFileIds(new Set());
      setSelectedFolderIds(new Set());
      const labelMap = {
        trash: "Itens movidos para a lixeira.",
        restore: "Itens restaurados com sucesso.",
        delete_permanent: "Itens excluídos permanentemente.",
        move: "Itens movidos para a pasta de destino.",
      };
      notifyStatus("ok", labelMap[action]);
      await fetchExplorer();
    } catch (err: any) {
      notifyStatus("err", err?.response?.data?.message || "Falha ao executar operação em lote.");
    }
  };

  const handleEmptyTrash = async () => {
    if (!activeWorkspace) return;
    if (!window.confirm("Esvaziar toda a lixeira permanentemente? Esta ação não pode ser desfeita.")) {
      return;
    }
    try {
      await AXIOS_INSTANCE.post(`/api/v1/workspaces/${activeWorkspace.id}/storage/trash/empty`);
      notifyStatus("ok", "Lixeira esvaziada com sucesso.");
      await fetchExplorer();
    } catch (err: any) {
      notifyStatus("err", err?.response?.data?.message || "Não foi possível esvaziar a lixeira.");
    }
  };

  // Download .ZIP (arquivos e pastas selecionadas ou pasta única)
  const handleDownloadZip = async (
    fileIds: string[] = Array.from(selectedFileIds),
    folderIds: string[] = Array.from(selectedFolderIds),
    customName?: string
  ) => {
    if (!activeWorkspace) return;
    if (fileIds.length === 0 && folderIds.length === 0) return;
    try {
      const archiveName = customName || "arquivos-softforge.zip";
      const res = await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/zip`,
        {
          file_ids: fileIds,
          folder_ids: folderIds,
          archive_name: archiveName,
        },
        { responseType: "blob" }
      );
      const blobUrl = window.URL.createObjectURL(new Blob([res.data], { type: "application/zip" }));
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = archiveName.endsWith(".zip") ? archiveName : `${archiveName}.zip`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(blobUrl);
    } catch {
      notifyStatus("err", "Falha ao gerar pacote .ZIP.");
    }
  };

  // Links Externos de Compartilhamento
  const openCreateShareModal = (opts: { file?: StoredFileItem; folder?: StorageFolderItem }) => {
    setShareTargetFile(opts.file || null);
    setShareTargetFolder(opts.folder || null);
    setShareTitle(opts.file?.filename || opts.folder?.name || "");
    setSharePassword("");
    setShareExpiresHours("168");
    setShareMaxDownloads("");
    setCreatedShareLink(null);
    setShareModalOpen(true);
  };

  const handleCreateShareLink = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace) return;
    setSavingShare(true);
    try {
      const res = await AXIOS_INSTANCE.post<StorageShareLinkItem>(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/shares`,
        {
          file_id: shareTargetFile?.id || null,
          folder_id: shareTargetFolder?.id || null,
          title: shareTitle.trim() || null,
          password: sharePassword.trim() || null,
          expires_in_hours: shareExpiresHours ? Number(shareExpiresHours) : null,
          max_downloads: shareMaxDownloads ? Number(shareMaxDownloads) : null,
        }
      );
      setCreatedShareLink(res.data);
      notifyStatus("ok", "Link externo de compartilhamento gerado.");
      await fetchExplorer();
    } catch (err: any) {
      notifyStatus("err", err?.response?.data?.message || "Erro ao criar link de compartilhamento.");
    } finally {
      setSavingShare(false);
    }
  };

  const handleRevokeShareLink = async (shareId: string) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/shares/${shareId}`
      );
      notifyStatus("ok", "Link de compartilhamento revogado.");
      await fetchExplorer();
    } catch {
      notifyStatus("err", "Erro ao revogar link.");
    }
  };

  const copyShareUrl = async (url: string, id: string) => {
    try {
      await navigator.clipboard.writeText(url);
      setCopiedTokenId(id);
      window.setTimeout(() => setCopiedTokenId(null), 2000);
    } catch {
      // ignore
    }
  };

  // Seleção de itens
  const toggleFileSelect = (id: string) => {
    setSelectedFileIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleFolderSelect = (id: string) => {
    setSelectedFolderIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const totalSelectedCount = selectedFileIds.size + (activeSection === "lixeira" ? selectedFolderIds.size : 0);
  const folders = activeSection === "lixeira" ? explorer?.folders || [] : [];
  const files = explorer?.files || [];
  const allTreeNodes = explorer?.folder_tree || [];
  const effectivePerms = explorer?.effective_permissions || {
    can_view: true,
    can_upload: true,
    can_edit: true,
    can_delete: false,
    can_share: true,
    can_manage_acl: false,
  };

  const folderByIdMap = useMemo(() => {
    const map = new Map<string, StorageFolderTreeNode>();
    for (const node of allTreeNodes) {
      map.set(node.id, node);
    }
    return map;
  }, [allTreeNodes]);

  const personalFolders = useMemo(
    () => (explorer?.folders || []).filter((f) => f.scope === "personal"),
    [explorer]
  );

  const personalRecentFiles = useMemo(
    () => files.filter((f) => (f.scope || "shared") === "personal").slice(0, 8),
    [files]
  );

  const displayedFiles = useMemo(() => {
    if (activeSection !== "inicio") return files;
    return files.filter((f) => matchesHomeTabFilter(f, homeRecentTab));
  }, [activeSection, files, homeRecentTab]);

  const homeCategoryCounts = useMemo(() => {
    let docs = 0;
    let sheets = 0;
    let images = 0;
    let code = 0;
    for (const f of files) {
      if (matchesHomeTabFilter(f, "docs")) docs += 1;
      if (matchesHomeTabFilter(f, "sheets")) sheets += 1;
      if (matchesHomeTabFilter(f, "images")) images += 1;
      if (matchesHomeTabFilter(f, "code")) code += 1;
    }
    return { docs, sheets, images, code };
  }, [files]);

  const currentUploadDest = resolveUploadDestination();

  const isExplorerContextLoading =
    activeSection !== routeSliceSlug ||
    !explorer ||
    loadedExplorerContextKey !== targetExplorerContextKey ||
    (loading && folders.length === 0 && displayedFiles.length === 0);

  const isRepoContextLoading =
    activeSection !== routeSliceSlug ||
    !repoExplorer ||
    loadedRepoContextKey !== targetRepoContextKey ||
    (loading &&
      (repoExplorer?.folders?.length || 0) === 0 &&
      (repoExplorer?.files?.length || 0) === 0);

  const isLinksContextLoading =
    activeSection !== routeSliceSlug ||
    loadedSharesWorkspaceId !== activeWorkspace?.id ||
    (loading && shareLinks.length === 0);

  const activeModuleBucket = useMemo(
    () =>
      selectedModuleKey
        ? (explorer?.module_buckets || []).find((b) => b.module_key === selectedModuleKey) || null
        : null,
    [explorer?.module_buckets, selectedModuleKey]
  );

  const activeModuleGroup = useMemo(
    () =>
      activeModuleBucket && selectedContextGroup
        ? (activeModuleBucket.groups || []).find(
            (g) => g.context_group === selectedContextGroup
          ) || null
        : null,
    [activeModuleBucket, selectedContextGroup]
  );

  const activeModuleContextItem = useMemo(
    () =>
      activeModuleGroup && selectedContextId
        ? activeModuleGroup.items.find((it) => it.context_id === selectedContextId) || null
        : null,
    [activeModuleGroup, selectedContextId]
  );

  if (!activeWorkspace) {
    return (
      <div className="p-6 text-sm text-muted-foreground">
        Selecione um Workspace ativo para acessar o Gerenciador de Arquivos.
      </div>
    );
  }

  return (
    <div
      className="flex-1 flex min-w-0 w-full"
      onDragOver={(e) => {
        e.preventDefault();
        if (effectivePerms.can_upload && activeSection !== "links" && activeSection !== "lixeira") {
          setIsDraggingOver(true);
        }
      }}
      onDragLeave={() => setIsDraggingOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setIsDraggingOver(false);
        if (
          effectivePerms.can_upload &&
          activeSection !== "links" &&
          activeSection !== "lixeira" &&
          e.dataTransfer?.files?.length
        ) {
          void handleDirectUploadFiles(e.dataTransfer.files);
        }
      }}
    >
      {/* SUB-SIDEBAR CANÔNICA DE PASTAS EM ÁRVORE (Estilo Obsidian — ativa em Compartilhados, Meus Arquivos, Módulos e Servidor repo) */}
      {(activeSection === "compartilhados" ||
        activeSection === "meus-arquivos" ||
        activeSection === "modulos" ||
        activeSection === "repo") && (
        <StorageTreeSidebar
          activeSection={activeSection}
          workspaceId={activeWorkspace.id}
          subSidebarRef={subSidebarRef}
          subSidebarWidth={subSidebarWidth}
          isResizingSubSidebar={isResizingSubSidebar}
          onStartResizeSubSidebar={handleStartResizeSubSidebar}
          onResetSubSidebarWidth={handleResetSubSidebarWidth}
          folderSearchQuery={folderSearchQuery}
          onFolderSearchQueryChange={setFolderSearchQuery}
          explorer={explorer}
          repoExplorer={repoExplorer}
          currentFolderId={resolvedFolderUuid}
          onSelectRootFolder={() => selectRootFolderAndResetUrl()}
          repoPath={repoPath}
          onSelectRootRepo={() => {
            setRepoPath("");
            setSelectedRepoPaths(new Set());
          }}
          sharedRootExpanded={sharedRootExpanded}
          onToggleSharedRoot={() => setSharedRootExpanded((p) => !p)}
          personalRootExpanded={personalRootExpanded}
          onTogglePersonalRoot={() => setPersonalRootExpanded((p) => !p)}
          repoRootExpanded={repoRootExpanded}
          onToggleRepoRoot={() => setRepoRootExpanded((p) => !p)}
          expandedFolderIds={expandedFolderIds}
          onToggleFolderExpanded={toggleFolderExpanded}
          expandedRepoPaths={expandedRepoPaths}
          onToggleRepoFolderExpanded={toggleRepoFolderExpanded}
          onOpenFolder={openFolder}
          onOpenRepoFolder={openRepoFolder}
          onOpenCreateFolderModal={openCreateFolderModal}
          onOpenEditFolderModal={openEditFolderModal}
          onOpenAclModal={openAclModal}
          onOpenCreateShareModal={openCreateShareModal}
          onDownloadFolderZip={(folderId, archiveName) => {
            void handleDownloadZip([], [folderId], archiveName);
          }}
          onTrashFolder={(folderId) => {
            if (resolvedFolderUuid === folderId || currentFolderId === folderId) {
              selectRootFolderAndResetUrl();
            }
            void executeBatchAction("trash", [], [folderId]);
          }}
          onOpenCreateRepoFolderModal={openCreateRepoFolderModal}
          onOpenRenameRepoItemModal={openRenameRepoItemModal}
          onDownloadRepoFolderZip={(path, archiveName) => {
            void handleDownloadRepoZip([path], archiveName);
          }}
          onDeleteRepoFolder={(path) => {
            if (repoPath === path) setRepoPath("");
            void handleDeleteRepoItems([path]);
          }}
          selectedModuleKey={selectedModuleKey}
          selectedContextGroup={selectedContextGroup}
          selectedContextId={selectedContextId}
          onSelectModulePath={handleSelectModulePath}
        />
      )}

      {/* ÁREA DE CONTEÚDO À DIREITA (Apenas lista de arquivos da pasta selecionada) */}
      <main className="relative flex-1 px-6 pt-4 pb-6 bg-background min-w-0">
        <div className="w-full max-w-none space-y-4">
          {/* Input oculto para Upload Rápido de Múltiplos Arquivos */}
          <input
            ref={quickUploadInputRef}
            type="file"
            multiple
            className="hidden"
            onChange={(e) => {
              if (e.target.files?.length) {
                void handleDirectUploadFiles(e.target.files);
                e.target.value = "";
              }
            }}
          />

          <ListingHeader
            title={
              activeSection === "inicio"
                ? "Gestão de Arquivos"
                : activeSection === "repo"
                  ? repoExplorer?.current_name || "Servidor (repo)"
                  : activeSection === "compartilhados" || activeSection === "meus-arquivos"
                    ? explorer?.current_folder?.name ||
                      (activeSection === "meus-arquivos" ? "Meus Arquivos" : "Compartilhados")
                    : activeSection === "modulos"
                      ? "Anexos de Módulos"
                      : activeSection === "links"
                        ? "Links Externos"
                        : "Lixeira"
            }
            subtitle={
              activeSection === "inicio"
                ? "Painel inicial do gerenciador de arquivos com protagonismo para Meus Arquivos, criação rápida e itens recentes."
                : activeSection === "repo"
                  ? "Acesso direto aos diretórios e acervos físicos de /var/repo/ no servidor agy1."
                  : "Gerenciador de pastas, arquivos, permissões ACL e links."
            }
            actions={
              <div className="flex flex-wrap items-center gap-2">
                {activeSection === "lixeira" ? (
                  <Button
                    type="button"
                    variant="destructive"
                    size="sm"
                    onClick={() => void handleEmptyTrash()}
                    disabled={folders.length === 0 && files.length === 0}
                  >
                    <IconTrash size={15} className="mr-1.5" />
                    Esvaziar
                  </Button>
                ) : (
                  <>
                    {activeSection === "inicio" && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => openCreateFolderModal(null, "personal")}
                      >
                        <IconFolderPlus size={15} className="mr-1.5" />
                        Pasta
                      </Button>
                    )}
                    {effectivePerms.can_upload && activeSection !== "links" && (
                      <>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={openCreateTextModal}
                        >
                          <IconFileCode size={15} className="mr-1.5" />
                          Texto
                        </Button>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => quickUploadInputRef.current?.click()}
                        >
                          <IconUpload size={15} className="mr-1.5" />
                          Upload
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          onClick={() => {
                            setActiveFileForModal(null);
                            setActiveRepoFilePathForModal(null);
                            setPastedFileForModal(null);
                            setAttachmentModalOpen(true);
                          }}
                        >
                          <IconPhoto size={15} className="mr-1.5" />
                          Colar
                        </Button>
                      </>
                    )}
                  </>
                )}
              </div>
            }
          />

          {statusBanner && (
            <div
              className={`flex items-center justify-between rounded-md border px-3.5 py-2 text-xs font-medium ${
                statusBanner.type === "ok"
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                  : "border-destructive/30 bg-destructive/10 text-destructive"
              }`}
            >
              <span>{statusBanner.text}</span>
              <button type="button" onClick={() => setStatusBanner(null)}>
                <IconX size={14} />
              </button>
            </div>
          )}

          {isDraggingOver && (
            <div className="rounded-lg border-2 border-dashed border-primary bg-primary/5 p-6 text-center text-sm font-medium text-primary">
              Solte os arquivos aqui para enviar diretamente para{" "}
              <strong>{currentUploadDest.label}</strong>
            </div>
          )}

          {/* PAINEL DE USO & NAVEGAÇÃO RÁPIDA POR ESCOPO (/arq/inicio) */}
          {activeSection === "inicio" && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                <Card
                  onClick={() => navigate("/arq/meus")}
                  className="cursor-pointer hover:border-primary/60 transition-colors"
                >
                  <CardContent className="p-3.5 flex items-center justify-between">
                    <div className="space-y-0.5">
                      <div className="text-xs font-medium text-muted-foreground">Meus Arquivos</div>
                      <div className="text-base font-bold text-foreground">
                        {formatFileSize(explorer?.stats?.personal_bytes || 0)}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {explorer?.stats?.personal_files_count ?? personalRecentFiles.length} arq ·{" "}
                        {explorer?.stats?.personal_folders_count ?? personalFolders.length} pasta(s)
                      </div>
                    </div>
                    <div className="h-9 w-9 rounded-lg bg-emerald-500/12 text-emerald-600 dark:text-emerald-400 flex items-center justify-center">
                      <IconUser size={20} />
                    </div>
                  </CardContent>
                </Card>

                <Card
                  onClick={() => navigate("/arq/rede")}
                  className="cursor-pointer hover:border-primary/60 transition-colors"
                >
                  <CardContent className="p-3.5 flex items-center justify-between">
                    <div className="space-y-0.5">
                      <div className="text-xs font-medium text-muted-foreground">Compartilhados</div>
                      <div className="text-base font-bold text-foreground">
                        {formatFileSize(explorer?.stats?.shared_bytes || 0)}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {explorer?.stats?.shared_files_count ?? 0} arq ·{" "}
                        {explorer?.stats?.shared_folders_count ?? 0} pasta(s) da equipe
                      </div>
                    </div>
                    <div className="h-9 w-9 rounded-lg bg-sky-500/12 text-sky-600 dark:text-sky-400 flex items-center justify-center">
                      <IconUsersGroup size={20} />
                    </div>
                  </CardContent>
                </Card>

                <Card
                  onClick={() => navigate("/arq/modulos")}
                  className="cursor-pointer hover:border-primary/60 transition-colors"
                >
                  <CardContent className="p-3.5 flex items-center justify-between">
                    <div className="space-y-0.5">
                      <div className="text-xs font-medium text-muted-foreground">Anexos de Módulos</div>
                      <div className="text-base font-bold text-foreground">
                        {formatFileSize(explorer?.stats?.module_bytes || 0)}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {explorer?.stats?.module_files_count ?? 0} arq em{" "}
                        {explorer?.module_buckets?.length || 0} módulo(s)
                      </div>
                    </div>
                    <div className="h-9 w-9 rounded-lg bg-violet-500/12 text-violet-600 dark:text-violet-400 flex items-center justify-center">
                      <IconBoxMultiple size={20} />
                    </div>
                  </CardContent>
                </Card>

                <Card
                  onClick={() => navigate("/arq/links")}
                  className="cursor-pointer hover:border-primary/60 transition-colors"
                >
                  <CardContent className="p-3.5 flex items-center justify-between">
                    <div className="space-y-0.5">
                      <div className="text-xs font-medium text-muted-foreground">
                        Links Externos & Lixeira
                      </div>
                      <div className="text-base font-bold text-foreground">
                        {explorer?.stats?.active_shares || 0} link(s) ativo(s)
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        Lixeira: {formatFileSize(explorer?.stats?.trash_bytes || 0)} (
                        {explorer?.stats?.trash_files_count ?? 0} arq)
                      </div>
                    </div>
                    <div className="h-9 w-9 rounded-lg bg-amber-500/12 text-amber-600 dark:text-amber-400 flex items-center justify-center">
                      <IconLink size={20} />
                    </div>
                  </CardContent>
                </Card>
            </div>
          )}

          {/* Barra de Breadcrumbs / Abas de Recentes + Filtros de Arquivos */}
          <div className="space-y-3">
            <Card className="border-border/80">
              <CardContent className="p-3 space-y-3">
                {activeSection === "inicio" ? (
                  /* Linha 1 no Início: Abas de Filtro Rápido para "Arquivos Recentes & Novos" */
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 pb-2.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {(
                        [
                          { id: "all", label: `Todos Recentes (${files.length})` },
                          {
                            id: "personal",
                            label: `Meus Arquivos (${
                              files.filter((f) => (f.scope || "shared") === "personal").length
                            })`,
                          },
                          {
                            id: "shared",
                            label: `Compartilhados (${
                              files.filter((f) => (f.scope || "shared") === "shared" && !f.entity_type).length
                            })`,
                          },
                          { id: "docs", label: `Documentos & PDF (${homeCategoryCounts.docs})` },
                          { id: "sheets", label: `Planilhas & CSV (${homeCategoryCounts.sheets})` },
                          { id: "images", label: `Imagens & Mídia (${homeCategoryCounts.images})` },
                          { id: "code", label: `Código & MD (${homeCategoryCounts.code})` },
                        ] as Array<{ id: HomeRecentTab; label: string }>
                      ).map((tab) => (
                        <button
                          key={tab.id}
                          type="button"
                          onClick={() => setHomeRecentTab(tab.id)}
                          className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors ${
                            homeRecentTab === tab.id
                              ? "bg-primary text-primary-foreground font-semibold"
                              : "bg-muted/50 text-muted-foreground hover:bg-muted hover:text-foreground"
                          }`}
                        >
                          {tab.label}
                        </button>
                      ))}
                    </div>

                    <span className="text-[11px] text-muted-foreground">
                      Exibindo <strong>{displayedFiles.length}</strong> arquivo(s)
                    </span>
                  </div>
                ) : activeSection === "repo" ? (
                  /* Linha 1 no Servidor (repo): Breadcrumbs de /var/repo/ */
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 pb-2.5">
                    <div className="flex flex-wrap items-center gap-1 text-xs">
                      <button
                        type="button"
                        onClick={() => openRepoFolder("")}
                        className="font-semibold text-amber-600 dark:text-amber-400 hover:underline flex items-center gap-1"
                      >
                        <IconServer size={15} />
                        <span>/var/repo</span>
                      </button>

                      {repoExplorer?.breadcrumbs?.map((bc) => (
                        <React.Fragment key={bc.path}>
                          <IconChevronRight size={13} className="text-muted-foreground" />
                          <button
                            type="button"
                            onClick={() => openRepoFolder(bc.path)}
                            className={`hover:underline ${
                              bc.path === repoPath
                                ? "font-semibold text-foreground"
                                : "text-muted-foreground"
                            }`}
                          >
                            {bc.name}
                          </button>
                        </React.Fragment>
                      ))}
                    </div>

                    <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
                      <span>
                        {(repoExplorer?.folders?.length || 0)} pasta(s) ·{" "}
                        {(repoExplorer?.files?.length || 0)} arquivo(s)
                      </span>
                      <span className="hidden sm:inline-flex items-center gap-1 rounded border border-amber-500/30 px-2 py-0.5 bg-amber-500/10 text-amber-700 dark:text-amber-300 font-medium">
                        <IconServer size={12} />
                        Admin · Disco Físico (/var/repo)
                      </span>
                    </div>
                  </div>
                ) : (
                  /* Linha 1 nas demais seções: Breadcrumbs + Indicador de ACL da Pasta Atual */
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 pb-2.5">
                    <div className="flex flex-wrap items-center gap-1 text-xs">
                      <button
                        type="button"
                        onClick={() => {
                          selectRootFolderAndResetUrl();
                          if (activeSection === "modulos") {
                            handleSelectModulePath(null, null, null);
                          } else {
                            setSelectedModuleKey(null);
                          }
                        }}
                        className="font-semibold text-primary hover:underline flex items-center gap-1"
                      >
                        <IconFolders size={15} />
                        {activeSection === "meus-arquivos"
                          ? "Meus Arquivos"
                          : activeSection === "compartilhados"
                            ? "Compartilhados"
                            : activeSection === "modulos"
                              ? "Anexos de Módulos"
                              : activeSection === "links"
                                ? "Links Externos"
                                : "Lixeira"}
                      </button>

                      {selectedModuleKey && activeSection === "modulos" && (
                        <>
                          <IconChevronRight size={13} className="text-muted-foreground" />
                          <button
                            type="button"
                            onClick={() =>
                              handleSelectModulePath(selectedModuleKey, null, null)
                            }
                            className={`hover:underline ${
                              !selectedContextGroup
                                ? "font-semibold text-foreground"
                                : "text-muted-foreground"
                            }`}
                          >
                            {activeModuleBucket?.module_label || selectedModuleKey}
                          </button>
                        </>
                      )}

                      {selectedModuleKey &&
                        selectedContextGroup &&
                        activeSection === "modulos" && (
                          <>
                            <IconChevronRight size={13} className="text-muted-foreground" />
                            <button
                              type="button"
                              onClick={() =>
                                handleSelectModulePath(
                                  selectedModuleKey,
                                  selectedContextGroup,
                                  null
                                )
                              }
                              className={`hover:underline ${
                                !selectedContextId
                                  ? "font-semibold text-foreground"
                                  : "text-muted-foreground"
                              }`}
                            >
                              {activeModuleGroup?.context_group_label || selectedContextGroup}
                            </button>
                          </>
                        )}

                      {selectedModuleKey &&
                        selectedContextGroup &&
                        selectedContextId &&
                        activeSection === "modulos" && (
                          <>
                            <IconChevronRight size={13} className="text-muted-foreground" />
                            <span className="font-semibold text-foreground">
                              {activeModuleContextItem?.context_label || selectedContextId}
                            </span>
                          </>
                        )}

                      {explorer?.breadcrumbs?.map((bc) => {
                        const bcRef = bc.slug || bc.id;
                        const bcSection: ExplorerSection =
                          bc.scope === "personal" ? "meus-arquivos" : "compartilhados";
                        const isBcActive =
                          bc.id === resolvedFolderUuid ||
                          Boolean(currentFolderId && bcRef === currentFolderId);
                        return (
                          <React.Fragment key={bc.id}>
                            <IconChevronRight size={13} className="text-muted-foreground" />
                            <button
                              type="button"
                              onClick={() => {
                                setActiveSection(bcSection);
                                setCurrentFolderId(bcRef);
                                navigate(buildStorageFolderPath(bcSection, bcRef));
                              }}
                              className={`hover:underline ${
                                isBcActive
                                  ? "font-semibold text-foreground"
                                  : "text-muted-foreground"
                              }`}
                            >
                              {bc.name}
                            </button>
                          </React.Fragment>
                        );
                      })}
                    </div>

                    {/* Ações rápidas da pasta selecionada + Resumo de Permissões Efetivas */}
                    <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
                      {activeSection === "modulos" &&
                        activeModuleContextItem?.target_route && (
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="h-7 text-xs"
                            onClick={() => navigate(activeModuleContextItem.target_route!)}
                          >
                            <IconArrowUpRight size={14} className="mr-1" />
                            {selectedModuleKey === "conversa"
                              ? "Abrir na Conversa"
                              : "Abrir no Módulo"}
                          </Button>
                        )}
                      {explorer?.current_folder && (
                        <>
                          {effectivePerms.can_manage_acl && (
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-7 text-xs"
                              onClick={() => openAclModal(explorer.current_folder!)}
                            >
                              <IconShieldLock size={14} className="mr-1" />
                              Permissões
                            </Button>
                          )}
                          {effectivePerms.can_share && (
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-7 text-xs"
                              onClick={() => openCreateShareModal({ folder: explorer.current_folder! })}
                            >
                              <IconFolderShare size={14} className="mr-1" />
                              Compartilhar
                            </Button>
                          )}
                        </>
                      )}
                      <span className="hidden md:inline-flex items-center gap-1.5 text-muted-foreground">
                        <span>{displayedFiles.length} arquivo(s)</span>
                      </span>
                      <span className="hidden sm:inline-flex items-center gap-1 rounded border border-border px-2 py-0.5 bg-muted/40">
                        <IconLock size={12} />
                        {[
                          effectivePerms.can_view ? "Ler" : null,
                          effectivePerms.can_upload ? "Criar/Upload" : null,
                          effectivePerms.can_edit ? "Editar" : null,
                          effectivePerms.can_delete ? "Excluir" : null,
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </div>
                  </div>
                )}

                {/* Linha 2: Busca de Arquivos, Filtro de Tipo de Mídia, Seleção em Lote e Alternador Grade/Lista */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 flex-1 min-w-[240px]">
                    <div className="w-full sm:w-64">
                      <ClearableInput
                        placeholder={
                          activeSection === "repo"
                            ? "Filtrar por código (REPO-...) ou nome..."
                            : "Filtrar por código (ARQ-...) ou nome..."
                        }
                        value={searchQuery}
                        onChange={(e) => setSearchQuery(e.target.value)}
                        onClear={() => setSearchQuery("")}
                      />
                    </div>
                    {activeSection !== "links" && (
                      <>
                        <div className="w-full sm:w-48">
                          <SearchableSelect
                            value={mediaGroupFilter}
                            onChange={(val) => setMediaGroupFilter(val)}
                            placeholder="Todos os tipos"
                            options={[
                              { value: "", label: "Todos os formatos" },
                              { value: "image", label: "Imagens (PNG/JPG/WebP)" },
                              { value: "document", label: "Documentos, Código & MD" },
                              { value: "video", label: "Vídeos" },
                              { value: "audio", label: "Áudios" },
                            ]}
                          />
                        </div>
                        {activeSection !== "repo" && (
                          <div className="w-full sm:w-56">
                            <SearchableSelect
                              value={personFilter}
                              onChange={(val) => setPersonFilter(val)}
                              placeholder="Filtrar por Pessoa..."
                              options={[
                                { value: "", label: "Todas as pessoas" },
                                ...workspacePersons.map((p) => ({
                                  value: p.id,
                                  label: `${p.name}${p.doc_num ? ` (${p.doc_num})` : ""}`,
                                })),
                              ]}
                            />
                          </div>
                        )}
                      </>
                    )}
                  </div>

                  <div className="flex items-center gap-1.5">
                    {activeSection === "repo" && selectedRepoPaths.size > 0 && (
                      <div className="flex items-center gap-1.5 mr-2 bg-primary/10 border border-primary/20 rounded-md px-2 py-1">
                        <span className="text-xs font-semibold text-primary">
                          {selectedRepoPaths.size} selecionado(s)
                        </span>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          className="h-7 text-xs"
                          onClick={() => void handleDownloadRepoZip()}
                        >
                          <IconArchive size={14} className="mr-1" />
                          Baixar
                        </Button>
                        <Button
                          type="button"
                          variant="destructive"
                          size="sm"
                          className="h-7 text-xs"
                          onClick={() =>
                            void handleDeleteRepoItems(Array.from(selectedRepoPaths))
                          }
                        >
                          <IconTrash size={14} className="mr-1" />
                          Excluir
                        </Button>
                        <button
                          type="button"
                          onClick={() => setSelectedRepoPaths(new Set())}
                          className="text-muted-foreground hover:text-foreground ml-1"
                          title="Limpar seleção"
                        >
                          <IconX size={14} />
                        </button>
                      </div>
                    )}

                    {activeSection !== "repo" && totalSelectedCount > 0 && (
                      <div className="flex items-center gap-1.5 mr-2 bg-primary/10 border border-primary/20 rounded-md px-2 py-1">
                        <span className="text-xs font-semibold text-primary">
                          {totalSelectedCount} selecionado(s)
                        </span>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          className="h-7 text-xs"
                          onClick={() => void handleDownloadZip()}
                        >
                          <IconArchive size={14} className="mr-1" />
                          Baixar
                        </Button>
                        {activeSection !== "lixeira" ? (
                          <>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-7 text-xs"
                              onClick={() => {
                                setMoveTargetFolderId(resolvedFolderUuid || "");
                                setMoveModalOpen(true);
                              }}
                            >
                              Mover
                            </Button>
                            <Button
                              type="button"
                              variant="destructive"
                              size="sm"
                              className="h-7 text-xs"
                              onClick={() => void executeBatchAction("trash")}
                            >
                              <IconTrash size={14} className="mr-1" />
                              Lixeira
                            </Button>
                          </>
                        ) : (
                          <>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-7 text-xs"
                              onClick={() => void executeBatchAction("restore")}
                            >
                              <IconRestore size={14} className="mr-1" />
                              Restaurar
                            </Button>
                            <Button
                              type="button"
                              variant="destructive"
                              size="sm"
                              className="h-7 text-xs"
                              onClick={() => void executeBatchAction("delete_permanent")}
                            >
                              Excluir
                            </Button>
                          </>
                        )}
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedFileIds(new Set());
                            setSelectedFolderIds(new Set());
                          }}
                          className="text-muted-foreground hover:text-foreground ml-1"
                          title="Limpar seleção"
                        >
                          <IconX size={14} />
                        </button>
                      </div>
                    )}

                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="h-8 w-8 p-0"
                      onClick={() => void fetchExplorer()}
                      title="Atualizar"
                    >
                      <IconRefresh size={15} className={loading ? "animate-spin" : ""} />
                    </Button>

                    {activeSection !== "links" && (
                      <div className="flex rounded-md border border-border overflow-hidden">
                        <button
                          type="button"
                          onClick={() => setViewMode("grid")}
                          className={`p-1.5 ${
                            viewMode === "grid"
                              ? "bg-primary text-primary-foreground"
                              : "bg-background text-muted-foreground hover:text-foreground"
                          }`}
                          title="Visualização em Grade"
                        >
                          <IconLayoutGrid size={15} />
                        </button>
                        <button
                          type="button"
                          onClick={() => setViewMode("table")}
                          className={`p-1.5 ${
                            viewMode === "table"
                              ? "bg-primary text-primary-foreground"
                              : "bg-background text-muted-foreground hover:text-foreground"
                          }`}
                          title="Visualização em Lista"
                        >
                          <IconList size={15} />
                        </button>
                      </div>
                    )}

                    <ColumnSelector />
                  </div>
                </div>
              </CardContent>
            </Card>

            {activeSection === "repo" ? (
              <RepoExplorerSection
                workspaceId={activeWorkspace.id}
                isRepoContextLoading={isRepoContextLoading}
                repoExplorer={repoExplorer}
                repoPath={repoPath}
                viewMode={viewMode}
                selectedRepoPaths={selectedRepoPaths}
                onSetSelectedRepoPaths={setSelectedRepoPaths}
                onToggleRepoPathSelect={toggleRepoPathSelect}
                copiedCodeFileId={copiedCodeFileId}
                onCopyFileCode={(f, e) => void copyFileCode(f, e)}
                onOpenRepoFolder={openRepoFolder}
                onOpenCreateRepoFolderModal={openCreateRepoFolderModal}
                onOpenCreateTextModal={openCreateTextModal}
                onTriggerUpload={() => quickUploadInputRef.current?.click()}
                onOpenRenameRepoItemModal={openRenameRepoItemModal}
                onDownloadRepoZip={(paths, customName) =>
                  void handleDownloadRepoZip(paths, customName)
                }
                onDeleteRepoItems={(paths) => void handleDeleteRepoItems(paths)}
                onOpenEditRepoTextModal={(rf) => void openEditRepoTextModal(rf)}
                onPreviewRepoFile={(storedEquivalent, rfPath) => {
                  setActiveFileForModal(storedEquivalent);
                  setActiveRepoFilePathForModal(rfPath);
                  setPastedFileForModal(null);
                  setAttachmentModalOpen(true);
                }}
              />
            ) : activeSection === "links" ? (
              <ShareLinksSection
                isLinksContextLoading={isLinksContextLoading}
                shareLinks={shareLinks}
                copiedTokenId={copiedTokenId}
                onCopyShareUrl={(url, id) => void copyShareUrl(url, id)}
                onRevokeShareLink={(id) => void handleRevokeShareLink(id)}
              />
            ) : (
              <WorkspaceExplorerSection
                activeSection={activeSection}
                selectedModuleKey={selectedModuleKey}
                selectedContextGroup={selectedContextGroup}
                selectedContextId={selectedContextId}
                onSelectModuleKey={handleSelectModulePath}
                onNavigateToModuleRoute={(targetRoute) => navigate(targetRoute)}
                explorer={explorer}
                isExplorerContextLoading={isExplorerContextLoading}
                folders={folders}
                displayedFiles={displayedFiles}
                effectivePerms={effectivePerms}
                viewMode={viewMode}
                selectedFileIds={selectedFileIds}
                selectedFolderIds={selectedFolderIds}
                totalSelectedCount={totalSelectedCount}
                onToggleFileSelect={toggleFileSelect}
                onToggleFolderSelect={toggleFolderSelect}
                onSelectAllItems={(checked) => {
                  if (checked) {
                    if (activeSection === "lixeira") {
                      setSelectedFolderIds(new Set(folders.map((f) => f.id)));
                    }
                    setSelectedFileIds(new Set(displayedFiles.map((f) => f.id)));
                  } else {
                    setSelectedFolderIds(new Set());
                    setSelectedFileIds(new Set());
                  }
                }}
                folderByIdMap={folderByIdMap}
                copiedCodeFileId={copiedCodeFileId}
                onCopyFileCode={(f, e) => void copyFileCode(f, e)}
                onNavigateToFolder={navigateToFolder}
                onOpenCreateTextModal={openCreateTextModal}
                onTriggerUpload={() => quickUploadInputRef.current?.click()}
                onOpenEditTextModal={(f) => void openEditTextModal(f)}
                onPreviewStoredFile={(f) => {
                  setActiveFileForModal(f);
                  setPastedFileForModal(null);
                  setAttachmentModalOpen(true);
                }}
                onOpenPersonLinkModal={openPersonLinkModal}
                onOpenRenameStoredFileModal={openRenameStoredFileModal}
                onOpenCreateShareModal={openCreateShareModal}
                onCopyFile={(f) => void handleCopyFile(f)}
                onOpenMoveSingleFile={(fileId) => {
                  setSelectedFileIds(new Set([fileId]));
                  setSelectedFolderIds(new Set());
                  setMoveTargetFolderId(resolvedFolderUuid || "");
                  setMoveModalOpen(true);
                }}
                onExecuteBatchAction={(action, fileIds, folderIds, targetFolderId) =>
                  void executeBatchAction(action, fileIds, folderIds, targetFolderId)
                }
              />
            )}
          </div>
        </div>
      </main>

      <FolderFormModal
        open={folderModalOpen}
        activeSection={activeSection}
        repoPath={repoPath}
        editingFolder={editingFolder}
        renamingStoredFile={renamingStoredFile}
        renamingRepoItem={renamingRepoItem}
        folderParentOverride={folderParentOverride}
        folderNameInput={folderNameInput}
        onFolderNameInputChange={setFolderNameInput}
        folderScopeInput={folderScopeInput}
        onFolderScopeInputChange={setFolderScopeInput}
        folderColorInput={folderColorInput}
        onFolderColorInputChange={setFolderColorInput}
        folderDescInput={folderDescInput}
        onFolderDescInputChange={setFolderDescInput}
        savingFolder={savingFolder}
        onClose={() => {
          setRenamingStoredFile(null);
          setRenamingRepoItem(null);
          setFolderModalOpen(false);
        }}
        onSubmit={handleSaveFolder}
      />

      <FolderAclModal
        open={aclModalOpen}
        aclTargetFolder={aclTargetFolder}
        aclInherit={aclInherit}
        onAclInheritChange={setAclInherit}
        aclRoles={aclRoles}
        onToggleRolePerm={toggleRolePerm}
        savingAcl={savingAcl}
        onClose={() => setAclModalOpen(false)}
        onSave={() => void handleSaveAcl()}
      />

      <TextFileEditorModal
        open={textModalOpen}
        editingTextFileId={editingTextFileId}
        editingRepoTextPath={editingRepoTextPath}
        editingTextFileCode={editingTextFileCode}
        editingTextFileHostPath={editingTextFileHostPath}
        editingTextFileDownloadUrl={editingTextFileDownloadUrl}
        textFilename={textFilename}
        onTextFilenameChange={setTextFilename}
        textContent={textContent}
        onTextContentChange={setTextContent}
        textPreviewMd={textPreviewMd}
        onTogglePreviewMd={() => setTextPreviewMd((p) => !p)}
        textLastSavedAt={textLastSavedAt}
        copiedCodeFileId={copiedCodeFileId}
        onCopyFileCode={(f, e) => void copyFileCode(f, e)}
        savingTextFile={savingTextFile}
        onClose={() => setTextModalOpen(false)}
        onSubmit={handleSaveTextFile}
      />

      <ShareLinkCreateModal
        open={shareModalOpen}
        shareTargetFile={shareTargetFile}
        shareTargetFolder={shareTargetFolder}
        createdShareLink={createdShareLink}
        copiedTokenId={copiedTokenId}
        shareTitle={shareTitle}
        onShareTitleChange={setShareTitle}
        shareExpiresHours={shareExpiresHours}
        onShareExpiresHoursChange={setShareExpiresHours}
        sharePassword={sharePassword}
        onSharePasswordChange={setSharePassword}
        shareMaxDownloads={shareMaxDownloads}
        onShareMaxDownloadsChange={setShareMaxDownloads}
        savingShare={savingShare}
        onCopyShareUrl={(url, id) => void copyShareUrl(url, id)}
        onClose={() => setShareModalOpen(false)}
        onSubmit={handleCreateShareLink}
      />

      <MoveBatchModal
        open={moveModalOpen}
        totalSelectedCount={totalSelectedCount}
        folderTree={explorer?.folder_tree || []}
        moveTargetFolderId={moveTargetFolderId}
        onMoveTargetFolderIdChange={setMoveTargetFolderId}
        savingMove={savingMove}
        onClose={() => setMoveModalOpen(false)}
        onConfirmMove={async () => {
          setSavingMove(true);
          await executeBatchAction(
            "move",
            Array.from(selectedFileIds),
            Array.from(selectedFolderIds),
            moveTargetFolderId || null
          );
          setSavingMove(false);
          setMoveModalOpen(false);
        }}
      />

      <PersonLinksModal
        open={personLinkModalOpen}
        personLinkTargetFile={personLinkTargetFile}
        workspacePersons={workspacePersons}
        personLinkRows={personLinkRows}
        onSetPersonLinkRows={setPersonLinkRows}
        personLinkAddSelect={personLinkAddSelect}
        onSetPersonLinkAddSelect={setPersonLinkAddSelect}
        savingPersonLinks={savingPersonLinks}
        onClose={() => setPersonLinkModalOpen(false)}
        onSubmit={handleSavePersonLinks}
      />

      {/* MODAL 7: ESTÚDIO DE IMAGEM / UPLOAD / CROP / LIGHTBOX (AttachmentModal) */}
      <AttachmentModal
        open={attachmentModalOpen}
        onClose={() => {
          setAttachmentModalOpen(false);
          setActiveFileForModal(null);
          setActiveRepoFilePathForModal(null);
          setPastedFileForModal(null);
        }}
        workspaceId={activeWorkspace.id}
        initialFile={activeFileForModal}
        initialPastedFile={pastedFileForModal}
        defaultEntityType={selectedModuleKey || ""}
        defaultFolderId={currentUploadDest.folderId}
        defaultScope={currentUploadDest.scope}
        repoFilePath={activeRepoFilePathForModal}
        repoUploadFolderPath={activeSection === "repo" ? repoPath : null}
        onSaved={(savedFile) => {
          if (activeFileForModal) {
            notifyStatus(
              "ok",
              `Alterações em "${savedFile?.filename || activeFileForModal.filename}" salvas com sucesso.`
            );
          }
          void fetchExplorer();
        }}
        onDeleted={() => {
          void fetchExplorer();
        }}
      />
    </div>
  );
};

export default StorageView;
