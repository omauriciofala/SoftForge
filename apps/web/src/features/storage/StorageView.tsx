import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconArchive,
  IconBoxMultiple,
  IconBrandPython,
  IconCheck,
  IconChevronDown,
  IconChevronRight,
  IconCode,
  IconCopy,
  IconDownload,
  IconEdit,
  IconExternalLink,
  IconEye,
  IconFile,
  IconFileCode,
  IconFileSpreadsheet,
  IconFileTypeCss,
  IconFileTypeCsv,
  IconFileTypeDocx,
  IconFileTypeHtml,
  IconFileTypeJpg,
  IconFileTypeJs,
  IconFileTypeJsx,
  IconFileTypePdf,
  IconFileTypePhp,
  IconFileTypePng,
  IconFileTypePpt,
  IconFileTypeRs,
  IconFileTypeSql,
  IconFileTypeSvg,
  IconFileTypeTs,
  IconFileTypeTsx,
  IconFileTypeTxt,
  IconFileTypeVue,
  IconFileTypeXls,
  IconFileTypeXml,
  IconFileTypeZip,
  IconFolder,
  IconFolderOpen,
  IconFolderPlus,
  IconFolderShare,
  IconFolders,
  IconHeadphones,
  IconJson,
  IconLayoutGrid,
  IconLink,
  IconList,
  IconLock,
  IconMarkdown,
  IconMovie,
  IconPhoto,
  IconPlus,
  IconRefresh,
  IconRestore,
  IconServer,
  IconShieldLock,
  IconTerminal2,
  IconTrash,
  IconUpload,
  IconUser,
  IconUsersGroup,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ColumnSelector } from "@/components/ui/column-selector";
import { DataTableCard } from "@/components/ui/data-table-card";
import { Input } from "@/components/ui/input";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { MaskedInput } from "@/components/ui/masked-input";
import { ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { useRouter } from "@/core/router";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AttachmentModal } from "./AttachmentModal";
import {
  brDateToIso,
  type FileAgentReferenceInput,
  type FolderAclGrant,
  type FolderAclRules,
  formatFileAgentReference,
  formatFileSize,
  getFileCode,
  isImageContentType,
  isoDateToBr,
  PERSON_DOCUMENT_ROLE_OPTIONS,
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
  withAuthMediaUrl,
} from "./types";

interface WorkspacePersonSummary {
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

type ExplorerSection =
  | "inicio"
  | "explorador"
  | "meus-arquivos"
  | "compartilhados"
  | "repo"
  | "modulos"
  | "links"
  | "lixeira";
type HomeRecentTab = "all" | "personal" | "shared" | "docs" | "sheets" | "images" | "code";

const FOLDER_COLORS: Array<{ value: string; label: string; dotClass: string; iconClass: string }> = [
  { value: "sky", label: "Azul (Padrão)", dotClass: "bg-sky-500", iconClass: "text-sky-500" },
  { value: "emerald", label: "Verde", dotClass: "bg-emerald-500", iconClass: "text-emerald-500" },
  { value: "amber", label: "Âmbar", dotClass: "bg-amber-500", iconClass: "text-amber-500" },
  { value: "violet", label: "Violeta", dotClass: "bg-violet-500", iconClass: "text-violet-500" },
  { value: "rose", label: "Rosa", dotClass: "bg-rose-500", iconClass: "text-rose-500" },
  { value: "slate", label: "Cinza", dotClass: "bg-slate-500", iconClass: "text-slate-500" },
];

function getFolderIconColor(color?: string | null): string {
  const found = FOLDER_COLORS.find((c) => c.value === color);
  return found ? found.iconClass : "text-sky-500";
}

export interface FileMimeVisualMeta {
  Icon: React.ComponentType<{ size?: number | string; className?: string; stroke?: number | string }>;
  extLabel: string;
  categoryLabel: string;
  iconColorClass: string;
  badgeContainerClass: string;
}

export function getFileMimeMeta(file: {
  filename?: string | null;
  name?: string | null;
  content_type?: string | null;
  is_text_editable?: boolean;
}): FileMimeVisualMeta {
  const ct = (file.content_type || "").toLowerCase();
  const name = (file.filename || file.name || "").toLowerCase().trim();
  const ext = name.includes(".") ? name.split(".").pop() || "" : "";

  // 1. PDF
  if (ext === "pdf" || ct.includes("application/pdf")) {
    return {
      Icon: IconFileTypePdf,
      extLabel: "PDF",
      categoryLabel: "Documento PDF",
      iconColorClass: "text-rose-600 dark:text-rose-400",
      badgeContainerClass: "bg-rose-500/12 border-rose-500/25 text-rose-600 dark:text-rose-400",
    };
  }

  // 2. CSV / TSV
  if (ext === "csv" || ext === "tsv" || ct.includes("text/csv") || ct.includes("tab-separated")) {
    return {
      Icon: IconFileTypeCsv,
      extLabel: ext === "tsv" ? "TSV" : "CSV",
      categoryLabel: "Dados Tabulares",
      iconColorClass: "text-teal-600 dark:text-teal-400",
      badgeContainerClass: "bg-teal-500/12 border-teal-500/25 text-teal-600 dark:text-teal-400",
    };
  }

  // 3. Excel / Planilhas (.xls, .xlsx, .ods, .numbers)
  if (
    ext === "xls" ||
    ext === "xlsx" ||
    ext === "xlsm" ||
    ext === "ods" ||
    ct.includes("spreadsheet") ||
    ct.includes("ms-excel") ||
    ct.includes("oasis.opendocument.spreadsheet")
  ) {
    return {
      Icon: ext === "ods" ? IconFileSpreadsheet : IconFileTypeXls,
      extLabel: (ext || "XLSX").toUpperCase(),
      categoryLabel: "Planilha",
      iconColorClass: "text-emerald-600 dark:text-emerald-400",
      badgeContainerClass: "bg-emerald-500/12 border-emerald-500/25 text-emerald-600 dark:text-emerald-400",
    };
  }

  // 4. Word / Documentos de Texto Rico (.doc, .docx, .odt, .rtf)
  if (
    ext === "doc" ||
    ext === "docx" ||
    ext === "odt" ||
    ext === "rtf" ||
    ct.includes("msword") ||
    ct.includes("wordprocessingml") ||
    ct.includes("opendocument.text")
  ) {
    return {
      Icon: IconFileTypeDocx,
      extLabel: (ext || "DOCX").toUpperCase(),
      categoryLabel: "Documento Word",
      iconColorClass: "text-blue-600 dark:text-blue-400",
      badgeContainerClass: "bg-blue-500/12 border-blue-500/25 text-blue-600 dark:text-blue-400",
    };
  }

  // 5. PowerPoint / Apresentações (.ppt, .pptx, .odp)
  if (
    ext === "ppt" ||
    ext === "pptx" ||
    ext === "odp" ||
    ct.includes("presentationml") ||
    ct.includes("ms-powerpoint") ||
    ct.includes("opendocument.presentation")
  ) {
    return {
      Icon: IconFileTypePpt,
      extLabel: (ext || "PPTX").toUpperCase(),
      categoryLabel: "Apresentação",
      iconColorClass: "text-orange-600 dark:text-orange-400",
      badgeContainerClass: "bg-orange-500/12 border-orange-500/25 text-orange-600 dark:text-orange-400",
    };
  }

  // 6. Markdown (.md, .markdown, .mdx)
  if (ext === "md" || ext === "markdown" || ext === "mdx" || ct.includes("markdown")) {
    return {
      Icon: IconMarkdown,
      extLabel: "MD",
      categoryLabel: "Markdown",
      iconColorClass: "text-violet-600 dark:text-violet-400",
      badgeContainerClass: "bg-violet-500/12 border-violet-500/25 text-violet-600 dark:text-violet-400",
    };
  }

  // 7. JSON / YAML / TOML
  if (ext === "json" || ext === "jsonl" || ct.includes("application/json")) {
    return {
      Icon: IconJson,
      extLabel: ext === "jsonl" ? "JSONL" : "JSON",
      categoryLabel: "Dados JSON",
      iconColorClass: "text-amber-600 dark:text-amber-400",
      badgeContainerClass: "bg-amber-500/12 border-amber-500/25 text-amber-600 dark:text-amber-400",
    };
  }
  if (ext === "yaml" || ext === "yml" || ext === "toml" || ct.includes("yaml")) {
    return {
      Icon: IconFileCode,
      extLabel: ext.toUpperCase() || "YAML",
      categoryLabel: "Configuração",
      iconColorClass: "text-amber-600 dark:text-amber-400",
      badgeContainerClass: "bg-amber-500/12 border-amber-500/25 text-amber-600 dark:text-amber-400",
    };
  }

  // 8. SQL / Database
  if (ext === "sql" || ext === "db" || ext === "sqlite" || ct.includes("sql")) {
    return {
      Icon: IconFileTypeSql,
      extLabel: (ext || "SQL").toUpperCase(),
      categoryLabel: "Script SQL",
      iconColorClass: "text-cyan-600 dark:text-cyan-400",
      badgeContainerClass: "bg-cyan-500/12 border-cyan-500/25 text-cyan-600 dark:text-cyan-400",
    };
  }

  // 9. Python
  if (ext === "py" || ext === "ipynb") {
    return {
      Icon: IconBrandPython,
      extLabel: ext.toUpperCase(),
      categoryLabel: "Python",
      iconColorClass: "text-sky-600 dark:text-sky-400",
      badgeContainerClass: "bg-sky-500/12 border-sky-500/25 text-sky-600 dark:text-sky-400",
    };
  }

  // 10. TypeScript / JavaScript / Web / Rust / PHP / Vue
  if (ext === "ts" || ext === "tsx") {
    return {
      Icon: ext === "tsx" ? IconFileTypeTsx : IconFileTypeTs,
      extLabel: ext.toUpperCase(),
      categoryLabel: "TypeScript",
      iconColorClass: "text-blue-600 dark:text-blue-400",
      badgeContainerClass: "bg-blue-500/12 border-blue-500/25 text-blue-600 dark:text-blue-400",
    };
  }
  if (ext === "js" || ext === "jsx" || ext === "mjs" || ct.includes("javascript")) {
    return {
      Icon: ext === "jsx" ? IconFileTypeJsx : IconFileTypeJs,
      extLabel: ext.toUpperCase() || "JS",
      categoryLabel: "JavaScript",
      iconColorClass: "text-amber-600 dark:text-amber-400",
      badgeContainerClass: "bg-amber-500/12 border-amber-500/25 text-amber-600 dark:text-amber-400",
    };
  }
  if (ext === "html" || ext === "htm" || ct.includes("text/html")) {
    return {
      Icon: IconFileTypeHtml,
      extLabel: "HTML",
      categoryLabel: "Página Web",
      iconColorClass: "text-orange-600 dark:text-orange-400",
      badgeContainerClass: "bg-orange-500/12 border-orange-500/25 text-orange-600 dark:text-orange-400",
    };
  }
  if (ext === "css" || ext === "scss" || ct.includes("text/css")) {
    return {
      Icon: IconFileTypeCss,
      extLabel: ext.toUpperCase() || "CSS",
      categoryLabel: "Folha de Estilo",
      iconColorClass: "text-indigo-600 dark:text-indigo-400",
      badgeContainerClass: "bg-indigo-500/12 border-indigo-500/25 text-indigo-600 dark:text-indigo-400",
    };
  }
  if (ext === "rs") {
    return {
      Icon: IconFileTypeRs,
      extLabel: "RS",
      categoryLabel: "Rust",
      iconColorClass: "text-orange-600 dark:text-orange-400",
      badgeContainerClass: "bg-orange-500/12 border-orange-500/25 text-orange-600 dark:text-orange-400",
    };
  }
  if (ext === "php") {
    return {
      Icon: IconFileTypePhp,
      extLabel: "PHP",
      categoryLabel: "PHP",
      iconColorClass: "text-indigo-600 dark:text-indigo-400",
      badgeContainerClass: "bg-indigo-500/12 border-indigo-500/25 text-indigo-600 dark:text-indigo-400",
    };
  }
  if (ext === "vue") {
    return {
      Icon: IconFileTypeVue,
      extLabel: "VUE",
      categoryLabel: "Vue",
      iconColorClass: "text-emerald-600 dark:text-emerald-400",
      badgeContainerClass: "bg-emerald-500/12 border-emerald-500/25 text-emerald-600 dark:text-emerald-400",
    };
  }

  // 11. XML
  if (ext === "xml" || ct.includes("xml")) {
    return {
      Icon: IconFileTypeXml,
      extLabel: "XML",
      categoryLabel: "Documento XML",
      iconColorClass: "text-orange-600 dark:text-orange-400",
      badgeContainerClass: "bg-orange-500/12 border-orange-500/25 text-orange-600 dark:text-orange-400",
    };
  }

  // 12. Shell / Conf / Log / Env
  if (
    ext === "sh" ||
    ext === "bash" ||
    ext === "zsh" ||
    ext === "env" ||
    ext === "ini" ||
    ext === "conf" ||
    ext === "log"
  ) {
    return {
      Icon: IconTerminal2,
      extLabel: ext.toUpperCase(),
      categoryLabel: "Script / Log",
      iconColorClass: "text-slate-600 dark:text-slate-300",
      badgeContainerClass: "bg-slate-500/12 border-slate-500/25 text-slate-700 dark:text-slate-300",
    };
  }

  // 13. Compactados (.zip, .rar, .7z, .tar, .gz)
  if (
    ext === "zip" ||
    ext === "rar" ||
    ext === "7z" ||
    ext === "tar" ||
    ext === "gz" ||
    ext === "tgz" ||
    ct.includes("zip") ||
    ct.includes("compressed") ||
    ct.includes("tar")
  ) {
    return {
      Icon: IconFileTypeZip,
      extLabel: (ext || "ZIP").toUpperCase(),
      categoryLabel: "Arquivo Compactado",
      iconColorClass: "text-amber-600 dark:text-amber-400",
      badgeContainerClass: "bg-amber-500/12 border-amber-500/25 text-amber-600 dark:text-amber-400",
    };
  }

  // 14. Imagens (SVG, PNG, JPG, WebP, GIF)
  if (ext === "svg" || ct.includes("image/svg")) {
    return {
      Icon: IconFileTypeSvg,
      extLabel: "SVG",
      categoryLabel: "Vetor SVG",
      iconColorClass: "text-fuchsia-600 dark:text-fuchsia-400",
      badgeContainerClass: "bg-fuchsia-500/12 border-fuchsia-500/25 text-fuchsia-600 dark:text-fuchsia-400",
    };
  }
  if (ext === "png" || ct.includes("image/png")) {
    return {
      Icon: IconFileTypePng,
      extLabel: "PNG",
      categoryLabel: "Imagem PNG",
      iconColorClass: "text-emerald-600 dark:text-emerald-400",
      badgeContainerClass: "bg-emerald-500/12 border-emerald-500/25 text-emerald-600 dark:text-emerald-400",
    };
  }
  if (ext === "jpg" || ext === "jpeg" || ct.includes("image/jpeg")) {
    return {
      Icon: IconFileTypeJpg,
      extLabel: "JPG",
      categoryLabel: "Imagem JPEG",
      iconColorClass: "text-emerald-600 dark:text-emerald-400",
      badgeContainerClass: "bg-emerald-500/12 border-emerald-500/25 text-emerald-600 dark:text-emerald-400",
    };
  }
  if (ct.startsWith("image/")) {
    return {
      Icon: IconPhoto,
      extLabel: (ext || "IMG").toUpperCase(),
      categoryLabel: "Imagem",
      iconColorClass: "text-emerald-600 dark:text-emerald-400",
      badgeContainerClass: "bg-emerald-500/12 border-emerald-500/25 text-emerald-600 dark:text-emerald-400",
    };
  }

  // 15. Vídeo
  if (
    ct.startsWith("video/") ||
    ext === "mp4" ||
    ext === "webm" ||
    ext === "mov" ||
    ext === "mkv" ||
    ext === "avi"
  ) {
    return {
      Icon: IconMovie,
      extLabel: (ext || "MP4").toUpperCase(),
      categoryLabel: "Vídeo",
      iconColorClass: "text-purple-600 dark:text-purple-400",
      badgeContainerClass: "bg-purple-500/12 border-purple-500/25 text-purple-600 dark:text-purple-400",
    };
  }

  // 16. Áudio
  if (
    ct.startsWith("audio/") ||
    ext === "mp3" ||
    ext === "wav" ||
    ext === "ogg" ||
    ext === "m4a" ||
    ext === "flac"
  ) {
    return {
      Icon: IconHeadphones,
      extLabel: (ext || "MP3").toUpperCase(),
      categoryLabel: "Áudio",
      iconColorClass: "text-pink-600 dark:text-pink-400",
      badgeContainerClass: "bg-pink-500/12 border-pink-500/25 text-pink-600 dark:text-pink-400",
    };
  }

  // 17. Texto Puro (.txt)
  if (ext === "txt" || ct.startsWith("text/plain")) {
    return {
      Icon: IconFileTypeTxt,
      extLabel: "TXT",
      categoryLabel: "Texto",
      iconColorClass: "text-slate-600 dark:text-slate-300",
      badgeContainerClass: "bg-slate-500/12 border-slate-500/25 text-slate-600 dark:text-slate-300",
    };
  }

  // 18. Outros arquivos editáveis de código
  if (file.is_text_editable || ct.startsWith("text/")) {
    return {
      Icon: IconFileCode,
      extLabel: (ext || "TXT").toUpperCase(),
      categoryLabel: "Código / Texto",
      iconColorClass: "text-sky-600 dark:text-sky-400",
      badgeContainerClass: "bg-sky-500/12 border-sky-500/25 text-sky-600 dark:text-sky-400",
    };
  }

  return {
    Icon: IconFile,
    extLabel: (ext || "ARQ").slice(0, 6).toUpperCase(),
    categoryLabel: "Arquivo",
    iconColorClass: "text-muted-foreground",
    badgeContainerClass: "bg-muted border-border text-muted-foreground",
  };
}

export const StorageView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { segments, search, navigate } = useRouter();

  // Determina a seção ativa pela URL (/app/arquivos/<secao>)
  const routeSliceSlug = useMemo<ExplorerSection>(() => {
    const seg = (segments[0] === "app" ? segments[2] : segments[0])?.toLowerCase() || "inicio";
    if (seg === "inicio" || seg === "home" || seg === "painel" || seg === "recentes" || seg === "arquivos_inicio") {
      return "inicio";
    }
    if (seg === "meus-arquivos" || seg === "pessoais" || seg === "personal" || seg === "arquivos_pessoais") {
      return "meus-arquivos";
    }
    if (seg === "compartilhados" || seg === "explorador" || seg === "shared" || seg === "storage") {
      return "compartilhados";
    }
    if (seg === "repo" || seg === "servidor" || seg === "arquivos_repo") return "repo";
    if (seg === "modulos" || seg === "arquivos_modulos") return "modulos";
    if (seg === "links" || seg === "arquivos_links") return "links";
    if (seg === "lixeira" || seg === "arquivos_lixeira") return "lixeira";
    return "inicio";
  }, [segments]);

  const [activeSection, setActiveSection] = useState<ExplorerSection>(routeSliceSlug);
  const [currentFolderId, setCurrentFolderId] = useState<string | null>(() => {
    if (typeof window === "undefined") return null;
    const params = new URLSearchParams(search || "");
    const folderParam = params.get("folder");
    if (folderParam) return folderParam;
    if (routeSliceSlug === "meus-arquivos") {
      return window.localStorage.getItem("softforge_storage_last_personal_folder") || null;
    }
    if (routeSliceSlug === "compartilhados") {
      return window.localStorage.getItem("softforge_storage_last_shared_folder") || null;
    }
    return null;
  });
  const [selectedModuleKey, setSelectedModuleKey] = useState<string | null>(null);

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

  // sincroniza quando o usuário clica na sidebar principal do App `Arquivos` ou navega com ?folder=<id>
  useEffect(() => {
    const params = new URLSearchParams(search || "");
    const folderParam = params.get("folder");
    const repoPathParam = params.get("path");
    setActiveSection(routeSliceSlug);
    if (folderParam) {
      setCurrentFolderId(folderParam);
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
    if (folderParam) {
      setExpandedFolderIds((prev) => {
        const next = new Set(prev);
        next.add(folderParam);
        return next;
      });
    }
    setSelectedModuleKey(null);
    setSelectedFileIds(new Set());
    setSelectedFolderIds(new Set());
    setSelectedRepoPaths(new Set());
  }, [routeSliceSlug, search]);

  const effectiveScope = useMemo(() => {
    if (activeSection === "inicio") return "home";
    if (activeSection === "modulos") return "module";
    if (activeSection === "lixeira") return "trash";
    if (activeSection === "meus-arquivos") return "personal";
    return "shared";
  }, [activeSection]);

  // Estado principal do Explorer
  const [explorer, setExplorer] = useState<StorageExplorerResponse | null>(null);
  const [shareLinks, setShareLinks] = useState<StorageShareLinkItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadedExplorerContextKey, setLoadedExplorerContextKey] = useState<string | null>(null);
  const [loadedRepoContextKey, setLoadedRepoContextKey] = useState<string | null>(null);
  const [loadedSharesWorkspaceId, setLoadedSharesWorkspaceId] = useState<string | null>(null);
  const fetchSeqRef = useRef<number>(0);
  const [statusBanner, setStatusBanner] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const targetExplorerContextKey = useMemo(
    () =>
      `${activeWorkspace?.id || ""}:${effectiveScope}:${currentFolderId || "root"}:${selectedModuleKey || ""}`,
    [activeWorkspace?.id, effectiveScope, currentFolderId, selectedModuleKey]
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

  const fetchExplorer = useCallback(async () => {
    if (!activeWorkspace) return;
    const seq = ++fetchSeqRef.current;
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
      if (currentFolderId) params.folder_id = currentFolderId;
      if (selectedModuleKey) params.module_key = selectedModuleKey;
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
        currentFolderId &&
        status === 404
      ) {
        setCurrentFolderId(null);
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
    searchQuery,
    mediaGroupFilter,
    personFilter,
    activeSection,
    repoPath,
    targetExplorerContextKey,
    targetRepoContextKey,
    notifyStatus,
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

  const treeNodeToFolderItem = (node: StorageFolderTreeNode): StorageFolderItem => ({
    id: node.id,
    workspace_id: activeWorkspace?.id || "",
    parent_id: node.parent_id || null,
    scope: node.scope,
    owner_user_id: "",
    name: node.name,
    color: node.color || "sky",
    description: node.description || null,
    acl_rules: node.acl_rules || {},
    is_trashed: false,
    subfolders_count: node.subfolders_count,
    files_count: node.files_count,
    total_bytes: 0,
    effective_permissions: node.effective_permissions || {
      can_view: true,
      can_upload: true,
      can_edit: true,
      can_delete: true,
      can_share: true,
      can_manage_acl: true,
    },
    created_at: new Date().toISOString(),
  });

  const openFolder = (folder: StorageFolderItem | StorageFolderTreeNode) => {
    setCurrentFolderId(folder.id);
    setExpandedFolderIds((prev) => {
      const next = new Set(prev);
      next.add(folder.id);
      return next;
    });
    setSelectedFileIds(new Set());
    setSelectedFolderIds(new Set());
  };

  const navigateToFolder = (folder: { id: string; scope?: string }) => {
    const targetSection = folder.scope === "personal" ? "meus-arquivos" : "compartilhados";
    navigate(`/app/arquivos/${targetSection}?folder=${folder.id}`);
  };

  const repoFileToStoredFileItem = useCallback(
    (rf: StorageRepoFileItem): StoredFileItem => ({
      id: rf.path,
      code: rf.code,
      workspace_id: activeWorkspace?.id || "",
      uploaded_by_user_id: "",
      folder_id: null,
      scope: "shared",
      entity_type: null,
      entity_id: null,
      category: null,
      filename: rf.name,
      storage_backend: "local",
      host_file_path: rf.host_path || `/var/repo/${rf.path}`,
      content_type: rf.content_type,
      file_size_bytes: rf.file_size_bytes,
      checksum_sha256: null,
      width: null,
      height: null,
      is_public: false,
      description: null,
      tags: [],
      metadata_json: {},
      download_url: rf.download_url,
      is_text_editable: rf.is_text_editable,
      is_spreadsheet_previewable: rf.is_spreadsheet_previewable,
      created_at: rf.updated_at || new Date().toISOString(),
      updated_at: rf.updated_at || new Date().toISOString(),
    }),
    [activeWorkspace?.id]
  );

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
      folderId: currentFolderId,
      scope: effectiveScope === "personal" ? "personal" : "shared",
      label:
        explorer?.current_folder?.name ||
        (effectiveScope === "personal" ? "Meus Arquivos (Raiz)" : "Compartilhados (Raiz)"),
    };
  }, [activeSection, repoPath, homeTargetFolderId, explorer, currentFolderId, effectiveScope]);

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
    parentOverride: string | null = currentFolderId,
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

      if (editingFolder) {
        await AXIOS_INSTANCE.patch(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/folders/${editingFolder.id}`,
          {
            name: folderNameInput.trim(),
            color: folderColorInput,
            description: folderDescInput.trim() || null,
          }
        );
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
            setCurrentFolderId(res.data.id);
          }
        }
        notifyStatus("ok", `Pasta "${folderNameInput.trim()}" criada com sucesso.`);
      }
      setFolderModalOpen(false);
      await fetchExplorer();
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

  const matchesHomeTabFilter = useCallback((file: StoredFileItem, tab: HomeRecentTab): boolean => {
    if (tab === "all") return true;
    const fScope = file.scope || (file.entity_type ? "module" : "shared");
    if (tab === "personal") return fScope === "personal";
    if (tab === "shared") return fScope === "shared" && !file.entity_type;
    const ext = (file.filename || "").split(".").pop()?.toLowerCase() || "";
    const ct = (file.content_type || "").toLowerCase();
    if (tab === "docs") {
      return (
        ["pdf", "doc", "docx", "odt", "rtf", "ppt", "pptx", "odp"].includes(ext) ||
        ct.includes("pdf") ||
        ct.includes("word") ||
        ct.includes("presentation")
      );
    }
    if (tab === "sheets") {
      return (
        ["xlsx", "xls", "ods", "csv", "tsv"].includes(ext) ||
        ct.includes("spreadsheet") ||
        ct.includes("excel") ||
        ct.includes("csv")
      );
    }
    if (tab === "images") {
      return ct.startsWith("image/") || ct.startsWith("video/") || ct.startsWith("audio/");
    }
    if (tab === "code") {
      return (
        Boolean(file.is_text_editable) ||
        [
          "md",
          "mdx",
          "txt",
          "json",
          "yaml",
          "yml",
          "sql",
          "py",
          "ts",
          "tsx",
          "js",
          "jsx",
          "html",
          "css",
          "xml",
          "sh",
        ].includes(ext)
      );
    }
    return true;
  }, []);

  const displayedFiles = useMemo(() => {
    if (activeSection !== "inicio") return files;
    return files.filter((f) => matchesHomeTabFilter(f, homeRecentTab));
  }, [activeSection, files, homeRecentTab, matchesHomeTabFilter]);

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
  }, [files, matchesHomeTabFilter]);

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

  // Renderizador recursivo da árvore de pastas na Sub-Sidebar (estilo Obsidian)
  const renderFolderTreeNodes = (
    parentId: string | null,
    scope: "shared" | "personal",
    depth: number = 0
  ): React.ReactNode => {
    const q = folderSearchQuery.trim().toLowerCase();
    const nodes = allTreeNodes.filter((n) => {
      if (n.scope !== scope) return false;
      if (q) {
        return depth === 0 && n.name.toLowerCase().includes(q);
      }
      return (n.parent_id || null) === parentId;
    });

    if (nodes.length === 0) {
      if (depth === 0) {
        if (!explorer) {
          return (
            <div className="px-3 py-1.5 flex items-center gap-1.5 text-[11px] text-muted-foreground">
              <IconRefresh size={12} className="animate-spin text-primary shrink-0" />
              <span>Carregando pastas...</span>
            </div>
          );
        }
        return (
          <div className="px-3 py-1.5 text-[11px] text-muted-foreground italic">
            {q ? "Nenhuma pasta encontrada." : "Nenhuma pasta criada."}
          </div>
        );
      }
      return null;
    }

    return (
      <div className="space-y-0.5">
        {nodes.map((node) => {
          const childrenCount = allTreeNodes.filter(
            (c) => c.scope === scope && c.parent_id === node.id
          ).length;
          const isExpanded = expandedFolderIds.has(node.id) || Boolean(q);
          const isSelected = currentFolderId === node.id;
          const hasCustomAcl =
            node.acl_rules?.roles && Object.keys(node.acl_rules.roles).length > 0;
          const folderItem = treeNodeToFolderItem(node);

          return (
            <div key={node.id}>
              <div
                style={{ paddingLeft: `${depth * 12 + 6}px` }}
                className={`group flex items-center justify-between gap-1 pr-1.5 py-1 rounded-md text-xs transition-colors ${
                  isSelected
                    ? "bg-primary/15 text-primary font-semibold"
                    : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                }`}
              >
                <div className="flex items-center gap-1 min-w-0 flex-1">
                  {childrenCount > 0 && !q ? (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        toggleFolderExpanded(node.id);
                      }}
                      className="h-4 w-4 flex items-center justify-center rounded hover:bg-muted text-muted-foreground shrink-0"
                      title={isExpanded ? "Recolher subpastas" : "Expandir subpastas"}
                    >
                      {isExpanded ? <IconChevronDown size={12} /> : <IconChevronRight size={12} />}
                    </button>
                  ) : (
                    <span className="w-4 shrink-0" />
                  )}

                  <button
                    type="button"
                    onClick={() => openFolder(node)}
                    className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
                    title={node.name}
                  >
                    {isSelected || isExpanded ? (
                      <IconFolderOpen
                        size={15}
                        className={`shrink-0 ${getFolderIconColor(node.color)}`}
                      />
                    ) : (
                      <IconFolder
                        size={15}
                        className={`shrink-0 ${getFolderIconColor(node.color)}`}
                      />
                    )}
                    <span className="truncate">{node.name}</span>
                    {hasCustomAcl && (
                      <IconShieldLock
                        size={11}
                        className="text-amber-500 shrink-0"
                        title="Possui regras de ACL personalizadas"
                      />
                    )}
                  </button>
                </div>

                <div className="flex items-center gap-0.5 shrink-0">
                  {node.files_count > 0 && (
                    <span className="text-[10px] text-muted-foreground px-1 group-hover:hidden">
                      {node.files_count}
                    </span>
                  )}
                  <div
                    onClick={(e) => e.stopPropagation()}
                    className="opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition-opacity"
                  >
                    <ActionMenu>
                      <ActionMenuItem
                        icon={<IconFolderPlus size={14} />}
                        onClick={() =>
                          openCreateFolderModal(
                            node.id,
                            node.scope === "personal" ? "personal" : "shared"
                          )
                        }
                      >
                        Subpasta
                      </ActionMenuItem>
                      <ActionMenuItem
                        icon={<IconEdit size={14} />}
                        onClick={() => openEditFolderModal(folderItem)}
                      >
                        Editar
                      </ActionMenuItem>
                      {folderItem.effective_permissions.can_manage_acl && (
                        <ActionMenuItem
                          icon={<IconShieldLock size={14} />}
                          onClick={() => openAclModal(folderItem)}
                        >
                          Permissões
                        </ActionMenuItem>
                      )}
                      <ActionMenuItem
                        icon={<IconLink size={14} />}
                        onClick={() => openCreateShareModal({ folder: folderItem })}
                      >
                        Compartilhar
                      </ActionMenuItem>
                      <ActionMenuItem
                        icon={<IconDownload size={14} />}
                        onClick={() =>
                          void handleDownloadZip([], [node.id], `${node.name}.zip`)
                        }
                      >
                        Baixar
                      </ActionMenuItem>
                      <ActionMenuSeparator />
                      <ActionMenuItem
                        variant="danger"
                        icon={<IconTrash size={14} />}
                        onClick={() => {
                          if (currentFolderId === node.id) setCurrentFolderId(null);
                          void executeBatchAction("trash", [], [node.id]);
                        }}
                      >
                        Lixeira
                      </ActionMenuItem>
                    </ActionMenu>
                  </div>
                </div>
              </div>

              {childrenCount > 0 && isExpanded && !q && (
                <div>{renderFolderTreeNodes(node.id, scope, depth + 1)}</div>
              )}
            </div>
          );
        })}
      </div>
    );
  };

  const repoTreeNodes = repoExplorer?.folder_tree || [];

  const renderRepoTreeNodes = (
    parentPath: string | null,
    depth: number = 0
  ): React.ReactNode => {
    const q = folderSearchQuery.trim().toLowerCase();
    const nodes = repoTreeNodes.filter((n) => {
      if (q) {
        return depth === 0 && n.name.toLowerCase().includes(q);
      }
      return (n.parent_path || null) === parentPath;
    });

    if (nodes.length === 0) {
      if (depth === 0) {
        if (!repoExplorer) {
          return (
            <div className="px-3 py-1.5 flex items-center gap-1.5 text-[11px] text-muted-foreground">
              <IconRefresh size={12} className="animate-spin text-amber-500 shrink-0" />
              <span>Carregando pastas...</span>
            </div>
          );
        }
        return (
          <div className="px-3 py-1.5 text-[11px] text-muted-foreground italic">
            {q ? "Nenhuma pasta encontrada." : "Nenhuma subpasta em /var/repo/."}
          </div>
        );
      }
      return null;
    }

    return (
      <div className="space-y-0.5">
        {nodes.map((node) => {
          const childrenCount = repoTreeNodes.filter(
            (c) => (c.parent_path || null) === node.path
          ).length;
          const isExpanded = expandedRepoPaths.has(node.path) || Boolean(q);
          const isSelected = repoPath === node.path;

          return (
            <div key={node.path}>
              <div
                style={{ paddingLeft: `${depth * 12 + 6}px` }}
                className={`group flex items-center justify-between gap-1 pr-1.5 py-1 rounded-md text-xs transition-colors ${
                  isSelected
                    ? "bg-primary/15 text-primary font-semibold"
                    : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                }`}
              >
                <div className="flex items-center gap-1 min-w-0 flex-1">
                  {childrenCount > 0 && !q ? (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        toggleRepoFolderExpanded(node.path);
                      }}
                      className="h-4 w-4 flex items-center justify-center rounded hover:bg-muted text-muted-foreground shrink-0"
                      title={isExpanded ? "Recolher subpastas" : "Expandir subpastas"}
                    >
                      {isExpanded ? <IconChevronDown size={12} /> : <IconChevronRight size={12} />}
                    </button>
                  ) : (
                    <span className="w-4 shrink-0" />
                  )}

                  <button
                    type="button"
                    onClick={() => openRepoFolder(node.path)}
                    className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
                    title={`/var/repo/${node.path}`}
                  >
                    {isSelected || isExpanded ? (
                      <IconFolderOpen size={15} className="shrink-0 text-amber-500" />
                    ) : (
                      <IconFolder size={15} className="shrink-0 text-amber-500" />
                    )}
                    <span className="truncate">{node.name}</span>
                  </button>
                </div>

                <div className="flex items-center gap-0.5 shrink-0">
                  {node.files_count > 0 && (
                    <span className="text-[10px] text-muted-foreground px-1 group-hover:hidden">
                      {node.files_count}
                    </span>
                  )}
                  <div
                    onClick={(e) => e.stopPropagation()}
                    className="opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition-opacity"
                  >
                    <ActionMenu>
                      <ActionMenuItem
                        icon={<IconFolderPlus size={14} />}
                        onClick={() => openCreateRepoFolderModal(node.path)}
                      >
                        Subpasta
                      </ActionMenuItem>
                      <ActionMenuItem
                        icon={<IconEdit size={14} />}
                        onClick={() =>
                          openRenameRepoItemModal({ path: node.path, name: node.name })
                        }
                      >
                        Renomear
                      </ActionMenuItem>
                      <ActionMenuItem
                        icon={<IconDownload size={14} />}
                        onClick={() =>
                          void handleDownloadRepoZip([node.path], `${node.name}.zip`)
                        }
                      >
                        Baixar
                      </ActionMenuItem>
                      <ActionMenuSeparator />
                      <ActionMenuItem
                        variant="danger"
                        icon={<IconTrash size={14} />}
                        onClick={() => {
                          if (repoPath === node.path) setRepoPath("");
                          void handleDeleteRepoItems([node.path]);
                        }}
                      >
                        Excluir
                      </ActionMenuItem>
                    </ActionMenu>
                  </div>
                </div>
              </div>

              {childrenCount > 0 && isExpanded && !q && (
                <div>{renderRepoTreeNodes(node.path, depth + 1)}</div>
              )}
            </div>
          );
        })}
      </div>
    );
  };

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
      {/* SUB-SIDEBAR CANÔNICA DE PASTAS EM ÁRVORE (Estilo Obsidian — ativa em Compartilhados, Meus Arquivos e Servidor repo) */}
      {(activeSection === "compartilhados" ||
        activeSection === "meus-arquivos" ||
        activeSection === "repo") && (
        <aside
          ref={subSidebarRef}
          style={{ width: `${subSidebarWidth}px` }}
          className="relative sticky top-[var(--sf-shell-top-offset,56px)] h-[calc(100vh-var(--sf-shell-top-offset,56px))] border-r border-border bg-muted/20 dark:bg-card/40 flex flex-col shrink-0 z-10"
        >
          {/* Topo da Sub-Sidebar: Filtro rápido de pastas + Botão Nova Pasta */}
          <div className="h-11 px-2.5 flex items-center gap-1.5 border-b border-border bg-card/40 shrink-0">
            <div className="flex-1 min-w-0">
              <ClearableInput
                placeholder="Filtrar pastas..."
                value={folderSearchQuery}
                onChange={(e) => setFolderSearchQuery(e.target.value)}
                onClear={() => setFolderSearchQuery("")}
                className="h-7 text-xs bg-background/80"
              />
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-7 px-2 text-xs shrink-0"
              onClick={() => {
                if (activeSection === "repo") {
                  openCreateRepoFolderModal(repoPath);
                } else {
                  openCreateFolderModal(
                    currentFolderId,
                    activeSection === "meus-arquivos" ? "personal" : "shared"
                  );
                }
              }}
              title={
                activeSection === "repo"
                  ? "Criar Subpasta em /var/repo/"
                  : currentFolderId
                    ? "Criar Subpasta na pasta selecionada"
                    : "Criar Nova Pasta Raiz"
              }
            >
              <IconFolderPlus size={14} className="mr-1" />
              Pasta
            </Button>
          </div>

          {/* Árvore Hierárquica de Pastas e Subpastas do Menu Selecionado */}
          <nav className="flex-1 overflow-y-auto px-2 py-2.5 space-y-2">
            {activeSection === "repo" ? (
              <div className="space-y-1">
                <div
                  className={`flex items-center justify-between px-1.5 py-1 rounded-md text-xs transition-colors ${
                    !repoPath
                      ? "bg-primary/15 text-primary font-semibold"
                      : "text-foreground/85 hover:bg-muted/70 font-medium"
                  }`}
                >
                  <div className="flex items-center gap-1 min-w-0 flex-1">
                    <button
                      type="button"
                      onClick={() => setRepoRootExpanded((p) => !p)}
                      className="h-4 w-4 flex items-center justify-center rounded hover:bg-muted text-muted-foreground shrink-0"
                    >
                      {repoRootExpanded ? (
                        <IconChevronDown size={12} />
                      ) : (
                        <IconChevronRight size={12} />
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setRepoPath("");
                        setSelectedRepoPaths(new Set());
                      }}
                      className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
                    >
                      <IconServer size={14} className="text-amber-500 shrink-0" />
                      <span className="truncate">Servidor (/var/repo)</span>
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() => openCreateRepoFolderModal("")}
                    className="h-5 w-5 flex items-center justify-center rounded hover:bg-muted text-muted-foreground hover:text-foreground shrink-0"
                    title="Nova pasta na raiz de /var/repo/"
                  >
                    <IconPlus size={13} />
                  </button>
                </div>

                {repoRootExpanded && renderRepoTreeNodes(null, 0)}
              </div>
            ) : activeSection === "compartilhados" ? (
              <div className="space-y-1">
                <div
                  className={`flex items-center justify-between px-1.5 py-1 rounded-md text-xs transition-colors ${
                    !currentFolderId
                      ? "bg-primary/15 text-primary font-semibold"
                      : "text-foreground/85 hover:bg-muted/70 font-medium"
                  }`}
                >
                  <div className="flex items-center gap-1 min-w-0 flex-1">
                    <button
                      type="button"
                      onClick={() => setSharedRootExpanded((p) => !p)}
                      className="h-4 w-4 flex items-center justify-center rounded hover:bg-muted text-muted-foreground shrink-0"
                    >
                      {sharedRootExpanded ? (
                        <IconChevronDown size={12} />
                      ) : (
                        <IconChevronRight size={12} />
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setCurrentFolderId(null);
                        setSelectedFileIds(new Set());
                      }}
                      className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
                    >
                      <IconUsersGroup size={14} className="text-sky-500 shrink-0" />
                      <span className="truncate">Compartilhados (Raiz)</span>
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() => openCreateFolderModal(null, "shared")}
                    className="h-5 w-5 flex items-center justify-center rounded hover:bg-muted text-muted-foreground hover:text-foreground shrink-0"
                    title="Nova pasta compartilhada na raiz"
                  >
                    <IconPlus size={13} />
                  </button>
                </div>

                {sharedRootExpanded && renderFolderTreeNodes(null, "shared", 0)}
              </div>
            ) : (
              <div className="space-y-1">
                <div
                  className={`flex items-center justify-between px-1.5 py-1 rounded-md text-xs transition-colors ${
                    !currentFolderId
                      ? "bg-primary/15 text-primary font-semibold"
                      : "text-foreground/85 hover:bg-muted/70 font-medium"
                  }`}
                >
                  <div className="flex items-center gap-1 min-w-0 flex-1">
                    <button
                      type="button"
                      onClick={() => setPersonalRootExpanded((p) => !p)}
                      className="h-4 w-4 flex items-center justify-center rounded hover:bg-muted text-muted-foreground shrink-0"
                    >
                      {personalRootExpanded ? (
                        <IconChevronDown size={12} />
                      ) : (
                        <IconChevronRight size={12} />
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setCurrentFolderId(null);
                        setSelectedFileIds(new Set());
                      }}
                      className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
                    >
                      <IconUser size={14} className="text-emerald-500 shrink-0" />
                      <span className="truncate">Meus Arquivos (Raiz)</span>
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() => openCreateFolderModal(null, "personal")}
                    className="h-5 w-5 flex items-center justify-center rounded hover:bg-muted text-muted-foreground hover:text-foreground shrink-0"
                    title="Nova pasta pessoal na raiz"
                  >
                    <IconPlus size={13} />
                  </button>
                </div>

                {personalRootExpanded && renderFolderTreeNodes(null, "personal", 0)}
              </div>
            )}
          </nav>

          {/* Rodapé da Sub-Sidebar: Resumo de Uso de Armazenamento */}
          {activeSection === "repo" && repoExplorer?.stats ? (
            <div className="border-t border-border p-2.5 bg-card/30 text-[11px] text-muted-foreground space-y-1 shrink-0">
              <div className="flex items-center justify-between">
                <span>Diretórios (/var/repo)</span>
                <span className="font-semibold text-amber-500">
                  {repoExplorer.stats.top_folders_count}
                </span>
              </div>
              <div className="flex items-center justify-between pt-1 border-t border-border/50">
                <span>Nesta Pasta</span>
                <span className="font-medium text-foreground">
                  {formatFileSize(repoExplorer.stats.current_total_bytes)}
                </span>
              </div>
            </div>
          ) : (
            explorer?.stats && (
              <div className="border-t border-border p-2.5 bg-card/30 text-[11px] text-muted-foreground space-y-1 shrink-0">
                {activeSection === "compartilhados" ? (
                  <div className="flex items-center justify-between">
                    <span>Compartilhados</span>
                    <span className="font-semibold text-primary">
                      {formatFileSize(explorer.stats.shared_bytes)}
                    </span>
                  </div>
                ) : (
                  <div className="flex items-center justify-between">
                    <span>Meus Arquivos</span>
                    <span className="font-semibold text-primary">
                      {formatFileSize(explorer.stats.personal_bytes)}
                    </span>
                  </div>
                )}
                <div className="flex items-center justify-between pt-1 border-t border-border/50">
                  <span>Total no Workspace</span>
                  <span className="font-medium text-foreground">
                    {formatFileSize(
                      explorer.stats.shared_bytes +
                        explorer.stats.personal_bytes +
                        explorer.stats.module_bytes
                    )}
                  </span>
                </div>
              </div>
            )
          )}

          {/* Alça de Redimensionamento na Borda Direita (Drag Handle) */}
          <div
            role="separator"
            aria-orientation="vertical"
            aria-label="Arraste para redimensionar a largura da sub-sidebar (duplo clique para restaurar)"
            title="Arraste para ajustar a largura da barra de pastas (duplo clique para restaurar)"
            onMouseDown={handleStartResizeSubSidebar}
            onDoubleClick={handleResetSubSidebarWidth}
            className={`absolute top-0 -right-1 bottom-0 w-2 cursor-col-resize z-30 group flex items-center justify-center transition-colors ${
              isResizingSubSidebar ? "bg-primary/25" : "hover:bg-primary/15"
            }`}
          >
            <div
              className={`h-full w-[2px] transition-colors ${
                isResizingSubSidebar
                  ? "bg-primary"
                  : "bg-transparent group-hover:bg-primary/70"
              }`}
            />
          </div>
        </aside>
      )}

      {/* ÁREA DE CONTEÚDO À DIREITA (Apenas lista de arquivos da pasta selecionada) */}
      <main className="relative flex-1 px-6 pt-4 pb-6 bg-background min-w-0">
        <div className="max-w-6xl mx-auto space-y-4">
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

          {/* BLOCOS EXCLUSIVOS DA PÁGINA INICIAL (/app/arquivos/inicio) */}
          {activeSection === "inicio" && (
            <div className="space-y-4">
              {/* BLOCO 1: BARRA "NOVOS ARQUIVOS & CRIAÇÃO RÁPIDA" (FOCO EM MEUS ARQUIVOS) */}
              <Card className="border-primary/25 bg-card">
                <CardContent className="p-4 space-y-3">
                  <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
                    <div className="flex items-start sm:items-center gap-3">
                      <div className="h-10 w-10 rounded-lg bg-primary/10 text-primary flex items-center justify-center shrink-0">
                        <IconUpload size={20} />
                      </div>
                      <div>
                        <div className="text-sm font-semibold text-foreground">
                          Novos Arquivos & Criação Rápida
                        </div>
                        <div className="text-xs text-muted-foreground">
                          Arraste arquivos para qualquer lugar da tela, cole imagens com{" "}
                          <span className="font-mono font-semibold text-foreground">Ctrl+V</span> ou crie documentos Markdown. Todo arquivo recebe um código{" "}
                          <span className="font-mono font-semibold text-primary">ARQ-XXXX</span> para o Agente.
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      <div className="w-full sm:w-64">
                        <SearchableSelect
                          value={homeTargetFolderId}
                          onChange={(val) => setHomeTargetFolderId(val || "__personal_root__")}
                          placeholder="Destino: Meus Arquivos (Raiz)"
                          options={[
                            { value: "__personal_root__", label: "Destino: Meus Arquivos (Raiz)" },
                            ...allTreeNodes
                              .filter((fl) => fl.scope === "personal")
                              .map((fl) => ({
                                value: fl.id,
                                label: `Meus Arquivos / ${fl.name}`,
                              })),
                            { value: "__shared_root__", label: "Destino: Compartilhados (Raiz)" },
                            ...allTreeNodes
                              .filter((fl) => fl.scope === "shared")
                              .map((fl) => ({
                                value: fl.id,
                                label: `Compartilhados / ${fl.name}`,
                              })),
                          ]}
                        />
                      </div>
                      <Button
                        type="button"
                        size="sm"
                        onClick={() => quickUploadInputRef.current?.click()}
                      >
                        <IconUpload size={15} className="mr-1.5" />
                        Upload
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={openCreateTextModal}
                      >
                        <IconMarkdown size={15} className="mr-1.5" />
                        Texto
                      </Button>
                    </div>
                  </div>
                </CardContent>
              </Card>

              {/* BLOCO 2: PROTAGONISMO "MEUS ARQUIVOS" (PASTAS PESSOAIS + ÚLTIMOS ARQUIVOS PESSOAIS) */}
              <Card className="border-emerald-500/30 bg-emerald-500/[0.02]">
                <CardHeader className="pb-3 border-b border-border/60">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2.5">
                      <div className="h-9 w-9 rounded-lg bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 flex items-center justify-center shrink-0">
                        <IconUser size={19} />
                      </div>
                      <div>
                        <CardTitle className="text-base flex items-center gap-2">
                          <span>Meus Arquivos</span>
                          <span className="text-xs font-normal text-muted-foreground">
                            · Espaço Pessoal Privado ({formatFileSize(explorer?.stats?.personal_bytes || 0)})
                          </span>
                        </CardTitle>
                        <CardDescription>
                          Suas pastas privadas e arquivos pessoais recentes visíveis apenas para você.
                        </CardDescription>
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="h-8 text-xs"
                        onClick={() => openCreateFolderModal(null, "personal")}
                      >
                        <IconFolderPlus size={14} className="mr-1.5" />
                        Pasta
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        className="h-8 text-xs"
                        onClick={() => navigate("/app/arquivos/meus-arquivos")}
                      >
                        <IconFolders size={14} className="mr-1.5" />
                        Abrir
                      </Button>
                    </div>
                  </div>
                </CardHeader>

                <CardContent className="p-4 space-y-4">
                  {/* Subseção 2A: Minhas Pastas Pessoais */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
                        Minhas Pastas Pessoais ({personalFolders.length})
                      </span>
                      <button
                        type="button"
                        onClick={() => navigate("/app/arquivos/meus-arquivos")}
                        className="text-xs font-medium text-primary hover:underline"
                      >
                        Ver árvore completa →
                      </button>
                    </div>

                    {isExplorerContextLoading && personalFolders.length === 0 ? (
                      <div className="rounded-lg border border-border/60 p-3.5 flex items-center justify-center gap-2 bg-background/60 text-xs text-muted-foreground">
                        <IconRefresh size={14} className="animate-spin text-primary shrink-0" />
                        <span>Carregando pastas...</span>
                      </div>
                    ) : personalFolders.length === 0 ? (
                      <div className="rounded-lg border border-dashed border-border p-3.5 flex flex-wrap items-center justify-between gap-2 bg-background/60">
                        <div className="text-xs text-muted-foreground">
                          Você ainda não criou pastas em <strong>Meus Arquivos</strong>. Organize seus documentos privados em pastas e subpastas.
                        </div>
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          className="h-7 text-xs"
                          onClick={() => openCreateFolderModal(null, "personal")}
                        >
                          <IconFolderPlus size={14} className="mr-1" />
                          Criar
                        </Button>
                      </div>
                    ) : (
                      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-2.5">
                        {personalFolders.slice(0, 8).map((folder) => (
                          <div
                            key={folder.id}
                            onClick={() => navigateToFolder(folder)}
                            className="group rounded-lg border border-border bg-card hover:border-primary/60 p-2.5 flex items-center justify-between gap-2 cursor-pointer transition-all"
                          >
                            <div className="flex items-center gap-2.5 min-w-0 flex-1">
                              <IconFolder
                                size={22}
                                className={`shrink-0 ${getFolderIconColor(folder.color)}`}
                              />
                              <div className="min-w-0 flex-1">
                                <div className="text-xs font-semibold text-foreground truncate group-hover:text-primary transition-colors">
                                  {folder.name}
                                </div>
                                <div className="text-[11px] text-muted-foreground truncate">
                                  {folder.files_count} arq · {formatFileSize(folder.total_bytes)}
                                </div>
                              </div>
                            </div>
                            <IconChevronRight
                              size={15}
                              className="text-muted-foreground group-hover:text-primary shrink-0"
                            />
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Subseção 2B: Últimos Arquivos em Meus Arquivos */}
                  <div className="space-y-2 pt-1">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
                        Recentes em Meus Arquivos ({personalRecentFiles.length})
                      </span>
                      {personalRecentFiles.length > 0 && (
                        <button
                          type="button"
                          onClick={() => navigate("/app/arquivos/meus-arquivos")}
                          className="text-xs font-medium text-primary hover:underline"
                        >
                          Gerenciar todos os meus arquivos →
                        </button>
                      )}
                    </div>

                    {isExplorerContextLoading && personalRecentFiles.length === 0 ? (
                      <div className="rounded-lg border border-border/60 p-4 flex items-center justify-center gap-2 bg-background/60 text-xs text-muted-foreground">
                        <IconRefresh size={14} className="animate-spin text-primary shrink-0" />
                        <span>Carregando arquivos...</span>
                      </div>
                    ) : personalRecentFiles.length === 0 ? (
                      <div className="rounded-lg border border-dashed border-border p-4 text-center space-y-2 bg-background/60">
                        <div className="text-xs text-muted-foreground">
                          Nenhum arquivo pessoal enviado ainda. Selecione arquivos ou arraste para cá para guardar direto em <strong>Meus Arquivos</strong>.
                        </div>
                        <div className="flex items-center justify-center gap-2">
                          <Button
                            type="button"
                            size="sm"
                            className="h-7 text-xs"
                            onClick={() => {
                              setHomeTargetFolderId("__personal_root__");
                              quickUploadInputRef.current?.click();
                            }}
                          >
                            <IconUpload size={13} className="mr-1" />
                            Upload
                          </Button>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="h-7 text-xs"
                            onClick={() => {
                              setHomeTargetFolderId("__personal_root__");
                              openCreateTextModal();
                            }}
                          >
                            <IconFileCode size={13} className="mr-1" />
                            Texto
                          </Button>
                        </div>
                      </div>
                    ) : (
                      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
                        {personalRecentFiles.slice(0, 4).map((file) => {
                          const mimeMeta = getFileMimeMeta(file);
                          const MimeIcon = mimeMeta.Icon;
                          const folderNode = file.folder_id ? folderByIdMap.get(file.folder_id) : null;
                          return (
                            <div
                              key={`pers-${file.id}`}
                              onClick={() => {
                                if (file.is_text_editable) {
                                  void openEditTextModal(file);
                                } else {
                                  setActiveFileForModal(file);
                                  setPastedFileForModal(null);
                                  setAttachmentModalOpen(true);
                                }
                              }}
                              className="rounded-lg border border-border bg-card hover:border-primary/60 p-2.5 flex items-center justify-between gap-2.5 cursor-pointer transition-all"
                            >
                              <div className="flex items-center gap-2.5 min-w-0 flex-1">
                                <div
                                  className={`h-9 w-9 rounded-lg border flex items-center justify-center shrink-0 ${mimeMeta.badgeContainerClass}`}
                                >
                                  <MimeIcon size={20} stroke={1.7} />
                                </div>
                                <div className="min-w-0 flex-1">
                                  <div
                                    className="text-xs font-semibold text-foreground truncate"
                                    title={file.filename}
                                  >
                                    {file.filename}
                                  </div>
                                  <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground truncate">
                                    <button
                                      type="button"
                                      onClick={(e) => void copyFileCode(file, e)}
                                      className="inline-flex items-center gap-1 font-mono font-semibold text-primary hover:underline shrink-0"
                                      title="Copiar código para o Agente"
                                    >
                                      {copiedCodeFileId === file.id ? (
                                        <>
                                          <IconCheck size={11} className="text-emerald-500" />
                                          <span>Copiado</span>
                                        </>
                                      ) : (
                                        <>
                                          <span>{getFileCode(file)}</span>
                                          <IconCopy size={11} className="opacity-75" />
                                        </>
                                      )}
                                    </button>
                                    <span>·</span>
                                    <span className="truncate">
                                      {folderNode ? folderNode.name : "Raiz"}
                                    </span>
                                  </div>
                                </div>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </CardContent>
              </Card>

              {/* BLOCO 3: PAINEL DE USO & NAVEGAÇÃO RÁPIDA POR ESCOPO */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                <Card
                  onClick={() => navigate("/app/arquivos/meus-arquivos")}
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
                  onClick={() => navigate("/app/arquivos/compartilhados")}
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
                  onClick={() => navigate("/app/arquivos/modulos")}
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
                  onClick={() => navigate("/app/arquivos/links")}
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
                          setCurrentFolderId(null);
                          setSelectedModuleKey(null);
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
                          <span className="font-semibold text-foreground">{selectedModuleKey}</span>
                        </>
                      )}

                      {explorer?.breadcrumbs?.map((bc) => (
                        <React.Fragment key={bc.id}>
                          <IconChevronRight size={13} className="text-muted-foreground" />
                          <button
                            type="button"
                            onClick={() => setCurrentFolderId(bc.id)}
                            className={`hover:underline ${
                              bc.id === currentFolderId
                                ? "font-semibold text-foreground"
                                : "text-muted-foreground"
                            }`}
                          >
                            {bc.name}
                          </button>
                        </React.Fragment>
                      ))}
                    </div>

                    {/* Ações rápidas da pasta selecionada + Resumo de Permissões Efetivas */}
                    <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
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
                                setMoveTargetFolderId(currentFolderId || "");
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

            {/* VISÃO 0: SERVIDOR (REPO) — /var/repo/ */}
            {activeSection === "repo" ? (
              isRepoContextLoading ? (
                <Card className="border-border/60">
                  <CardContent className="py-14 flex flex-col items-center justify-center gap-2.5 text-center">
                    <IconRefresh size={20} className="animate-spin text-amber-500" />
                    <p className="text-xs font-medium text-muted-foreground">
                      Carregando arquivos...
                    </p>
                  </CardContent>
                </Card>
              ) : (repoExplorer?.folders?.length || 0) === 0 &&
              (repoExplorer?.files?.length || 0) === 0 ? (
                <Card className="border-dashed">
                  <CardContent className="py-12 text-center space-y-3">
                    <div className="mx-auto h-11 w-11 rounded-full bg-muted flex items-center justify-center text-muted-foreground">
                      <IconServer size={22} />
                    </div>
                    <div className="space-y-1">
                      <p className="text-sm font-semibold text-foreground">
                        Esta pasta em /var/repo/{repoPath} está vazia
                      </p>
                      <p className="text-xs text-muted-foreground max-w-md mx-auto">
                        Crie subpastas, envie arquivos ou crie documentos de texto/código diretamente no disco do servidor.
                      </p>
                    </div>
                    <div className="flex items-center justify-center gap-2 pt-1">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => openCreateRepoFolderModal(repoPath)}
                      >
                        <IconFolderPlus size={15} className="mr-1.5" />
                        Pasta
                      </Button>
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
                        size="sm"
                        onClick={() => quickUploadInputRef.current?.click()}
                      >
                        <IconUpload size={15} className="mr-1.5" />
                        Upload
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              ) : viewMode === "grid" ? (
                <div className="space-y-4">
                  {/* Subpastas de /var/repo/ */}
                  {(repoExplorer?.folders?.length || 0) > 0 && (
                    <div className="space-y-2">
                      <div className="text-xs font-semibold text-muted-foreground px-1">
                        Pastas em /var/repo/{repoPath} ({repoExplorer!.folders.length})
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
                        {repoExplorer!.folders.map((folder) => {
                          const isSelected = selectedRepoPaths.has(folder.path);
                          return (
                            <Card
                              key={folder.path}
                              onClick={() => openRepoFolder(folder.path)}
                              className={`group cursor-pointer transition-all hover:border-primary/60 ${
                                isSelected ? "ring-2 ring-primary border-primary" : ""
                              }`}
                            >
                              <CardContent className="p-3 flex items-center justify-between gap-2">
                                <div className="flex items-center gap-2.5 min-w-0 flex-1">
                                  <input
                                    type="checkbox"
                                    checked={isSelected}
                                    onClick={(e) => e.stopPropagation()}
                                    onChange={() => toggleRepoPathSelect(folder.path)}
                                    className="h-3.5 w-3.5 rounded border-border"
                                  />
                                  <IconFolder size={22} className="shrink-0 text-amber-500" />
                                  <div className="min-w-0 flex-1">
                                    <div
                                      className="text-xs font-semibold text-foreground truncate group-hover:text-primary transition-colors"
                                      title={folder.name}
                                    >
                                      {folder.name}
                                    </div>
                                    <div className="text-[11px] text-muted-foreground truncate">
                                      {folder.subfolders_count} pasta(s) · {folder.files_count} arq
                                    </div>
                                  </div>
                                </div>
                                <div onClick={(e) => e.stopPropagation()}>
                                  <ActionMenu>
                                    <ActionMenuItem
                                      icon={<IconFolderOpen size={14} />}
                                      onClick={() => openRepoFolder(folder.path)}
                                    >
                                      Abrir
                                    </ActionMenuItem>
                                    <ActionMenuItem
                                      icon={<IconFolderPlus size={14} />}
                                      onClick={() => openCreateRepoFolderModal(folder.path)}
                                    >
                                      Subpasta
                                    </ActionMenuItem>
                                    <ActionMenuItem
                                      icon={<IconEdit size={14} />}
                                      onClick={() =>
                                        openRenameRepoItemModal({
                                          path: folder.path,
                                          name: folder.name,
                                        })
                                      }
                                    >
                                      Renomear
                                    </ActionMenuItem>
                                    <ActionMenuItem
                                      icon={<IconDownload size={14} />}
                                      onClick={() =>
                                        void handleDownloadRepoZip(
                                          [folder.path],
                                          `${folder.name}.zip`
                                        )
                                      }
                                    >
                                      Baixar
                                    </ActionMenuItem>
                                    <ActionMenuSeparator />
                                    <ActionMenuItem
                                      variant="danger"
                                      icon={<IconTrash size={14} />}
                                      onClick={() => void handleDeleteRepoItems([folder.path])}
                                    >
                                      Excluir
                                    </ActionMenuItem>
                                  </ActionMenu>
                                </div>
                              </CardContent>
                            </Card>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {/* Arquivos de /var/repo/ em modo Grade */}
                  {(repoExplorer?.files?.length || 0) > 0 && (
                    <div className="space-y-2">
                      {(repoExplorer?.folders?.length || 0) > 0 && (
                        <div className="text-xs font-semibold text-muted-foreground px-1">
                          Arquivos ({repoExplorer!.files.length})
                        </div>
                      )}
                      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-3">
                        {repoExplorer!.files.map((rf) => {
                          const isSelected = selectedRepoPaths.has(rf.path);
                          const isImg = isImageContentType(rf.content_type);
                          const thumbSrc = withAuthMediaUrl(rf.download_url);
                          const storedEquivalent = repoFileToStoredFileItem(rf);

                          return (
                            <Card
                              key={rf.path}
                              className={`overflow-hidden transition-all hover:border-primary/60 ${
                                isSelected ? "ring-2 ring-primary border-primary" : ""
                              }`}
                            >
                              <div
                                onClick={() => {
                                  if (rf.is_text_editable) {
                                    void openEditRepoTextModal(rf);
                                  } else {
                                    setActiveFileForModal(storedEquivalent);
                                    setActiveRepoFilePathForModal(rf.path);
                                    setPastedFileForModal(null);
                                    setAttachmentModalOpen(true);
                                  }
                                }}
                                className="relative h-32 bg-muted/50 flex items-center justify-center cursor-pointer overflow-hidden border-b border-border/60"
                              >
                                <div
                                  className="absolute top-2 left-2 z-10 bg-background/90 rounded p-0.5 shadow-2xs"
                                  onClick={(e) => e.stopPropagation()}
                                >
                                  <input
                                    type="checkbox"
                                    checked={isSelected}
                                    onChange={() => toggleRepoPathSelect(rf.path)}
                                    className="h-3.5 w-3.5 rounded border-border block"
                                  />
                                </div>

                                {isImg ? (
                                  <img
                                    src={thumbSrc}
                                    alt={rf.name}
                                    className="h-full w-full object-cover"
                                    loading="lazy"
                                  />
                                ) : (
                                  (() => {
                                    const mimeMeta = getFileMimeMeta(rf);
                                    const MimeIcon = mimeMeta.Icon;
                                    return (
                                      <div className="flex flex-col items-center gap-1.5">
                                        <div
                                          className={`h-14 w-14 rounded-xl border flex items-center justify-center shadow-2xs ${mimeMeta.badgeContainerClass}`}
                                        >
                                          <MimeIcon size={32} stroke={1.6} />
                                        </div>
                                        <span className="text-[10px] font-mono font-semibold uppercase tracking-wider text-muted-foreground">
                                          {mimeMeta.extLabel} · {mimeMeta.categoryLabel}
                                        </span>
                                      </div>
                                    );
                                  })()
                                )}
                              </div>

                              <CardContent className="p-2.5 flex items-center justify-between gap-2">
                                <div className="min-w-0 flex-1 space-y-0.5">
                                  <div
                                    className="text-xs font-semibold text-foreground truncate"
                                    title={rf.name}
                                  >
                                    {rf.name}
                                  </div>
                                  <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground truncate">
                                    <button
                                      type="button"
                                      onClick={(e) =>
                                        void copyFileCode(storedEquivalent, e)
                                      }
                                      className="inline-flex items-center gap-1 font-mono font-semibold text-primary hover:underline shrink-0"
                                      title="Clique para copiar Código + Link + Caminho no Servidor"
                                    >
                                      {copiedCodeFileId === rf.path ? (
                                        <>
                                          <IconCheck size={11} className="text-emerald-500" />
                                          <span>Copiado</span>
                                        </>
                                      ) : (
                                        <>
                                          <span>{rf.code}</span>
                                          <IconCopy size={11} className="opacity-75" />
                                        </>
                                      )}
                                    </button>
                                    <span>·</span>
                                    <span>{formatFileSize(rf.file_size_bytes)}</span>
                                  </div>
                                </div>

                                <ActionMenu>
                                  <ActionMenuItem
                                    icon={<IconCopy size={14} />}
                                    onClick={() =>
                                      void copyFileCode(storedEquivalent)
                                    }
                                  >
                                    Copiar
                                  </ActionMenuItem>
                                  {rf.is_text_editable && (
                                    <ActionMenuItem
                                      icon={<IconCode size={14} />}
                                      onClick={() => void openEditRepoTextModal(rf)}
                                    >
                                      Editar
                                    </ActionMenuItem>
                                  )}
                                  <ActionMenuItem
                                    icon={<IconEye size={14} />}
                                    onClick={() => {
                                      setActiveFileForModal(storedEquivalent);
                                      setActiveRepoFilePathForModal(rf.path);
                                      setPastedFileForModal(null);
                                      setAttachmentModalOpen(true);
                                    }}
                                  >
                                    Visualizar
                                  </ActionMenuItem>
                                  <ActionMenuItem
                                    icon={<IconEdit size={14} />}
                                    onClick={() =>
                                      openRenameRepoItemModal({
                                        path: rf.path,
                                        name: rf.name,
                                      })
                                    }
                                  >
                                    Renomear
                                  </ActionMenuItem>
                                  <ActionMenuItem
                                    icon={<IconDownload size={14} />}
                                    onClick={() => {
                                      window.open(withAuthMediaUrl(rf.download_url), "_blank");
                                    }}
                                  >
                                    Baixar
                                  </ActionMenuItem>
                                  <ActionMenuSeparator />
                                  <ActionMenuItem
                                    variant="danger"
                                    icon={<IconTrash size={14} />}
                                    onClick={() => void handleDeleteRepoItems([rf.path])}
                                  >
                                    Excluir
                                  </ActionMenuItem>
                                </ActionMenu>
                              </CardContent>
                            </Card>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                /* Visualização em Tabela de /var/repo/ */
                <DataTableCard>
                  <table className="w-full text-left text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-border bg-muted/40 text-muted-foreground">
                        <th
                          data-col-id="selecao"
                          data-col-label="Seleção"
                          data-col-locked={true}
                          className="py-2.5 px-3 w-8"
                        >
                          <input
                            type="checkbox"
                            checked={
                              selectedRepoPaths.size > 0 &&
                              selectedRepoPaths.size ===
                                (repoExplorer?.folders?.length || 0) +
                                  (repoExplorer?.files?.length || 0)
                            }
                            onChange={(e) => {
                              if (e.target.checked) {
                                const allPaths = [
                                  ...(repoExplorer?.folders || []).map((f) => f.path),
                                  ...(repoExplorer?.files || []).map((f) => f.path),
                                ];
                                setSelectedRepoPaths(new Set(allPaths));
                              } else {
                                setSelectedRepoPaths(new Set());
                              }
                            }}
                            className="h-3.5 w-3.5 rounded border-border"
                          />
                        </th>
                        <th className="py-2.5 px-3 font-semibold w-28">Código</th>
                        <th className="py-2.5 px-3 font-semibold">Arquivo</th>
                        <th className="py-2.5 px-3 font-semibold">Caminho (/var/repo)</th>
                        <th className="py-2.5 px-3 font-semibold">Tamanho</th>
                        <th className="py-2.5 px-3 font-semibold">Atualizado em</th>
                        <th className="py-2.5 px-3 font-semibold text-right">Ações</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/60">
                      {(repoExplorer?.folders || []).map((folder) => (
                        <tr key={`rfl-${folder.path}`} className="hover:bg-muted/40">
                          <td className="py-2 px-3">
                            <input
                              type="checkbox"
                              checked={selectedRepoPaths.has(folder.path)}
                              onChange={() => toggleRepoPathSelect(folder.path)}
                              className="h-3.5 w-3.5 rounded border-border"
                            />
                          </td>
                          <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                            —
                          </td>
                          <td
                            className="py-2 px-3 font-semibold text-foreground cursor-pointer"
                            onClick={() => openRepoFolder(folder.path)}
                          >
                            <div className="flex items-center gap-2">
                              <IconFolder size={17} className="text-amber-500" />
                              <span>{folder.name}</span>
                            </div>
                          </td>
                          <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                            /var/repo/{folder.path}
                          </td>
                          <td className="py-2 px-3 text-muted-foreground">
                            {folder.subfolders_count} pasta(s) · {folder.files_count} arq
                          </td>
                          <td className="py-2 px-3 text-muted-foreground">
                            {folder.updated_at ? new Date(folder.updated_at).toLocaleDateString("pt-BR") : "—"}
                          </td>
                          <td className="py-2 px-3 text-right">
                            <ActionMenu>
                              <ActionMenuItem
                                icon={<IconFolderOpen size={14} />}
                                onClick={() => openRepoFolder(folder.path)}
                              >
                                Abrir
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconEdit size={14} />}
                                onClick={() =>
                                  openRenameRepoItemModal({
                                    path: folder.path,
                                    name: folder.name,
                                  })
                                }
                              >
                                Renomear
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconDownload size={14} />}
                                onClick={() =>
                                  void handleDownloadRepoZip([folder.path], `${folder.name}.zip`)
                                }
                              >
                                Baixar
                              </ActionMenuItem>
                              <ActionMenuSeparator />
                              <ActionMenuItem
                                variant="danger"
                                icon={<IconTrash size={14} />}
                                onClick={() => void handleDeleteRepoItems([folder.path])}
                              >
                                Excluir
                              </ActionMenuItem>
                            </ActionMenu>
                          </td>
                        </tr>
                      ))}

                      {(repoExplorer?.files || []).map((rf) => {
                        const storedEquivalent = repoFileToStoredFileItem(rf);
                        const mimeMeta = getFileMimeMeta(rf);
                        const MimeIcon = mimeMeta.Icon;
                        return (
                          <tr key={`rfi-${rf.path}`} className="hover:bg-muted/40">
                            <td className="py-2 px-3">
                              <input
                                type="checkbox"
                                checked={selectedRepoPaths.has(rf.path)}
                                onChange={() => toggleRepoPathSelect(rf.path)}
                                className="h-3.5 w-3.5 rounded border-border"
                              />
                            </td>
                            <td className="py-2 px-3">
                              <button
                                type="button"
                                onClick={(e) =>
                                  void copyFileCode(storedEquivalent, e)
                                }
                                title="Clique para copiar Código + Link + Caminho no Servidor"
                                className="inline-flex items-center gap-1 rounded border border-border bg-muted/40 hover:bg-primary/10 hover:border-primary/40 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-primary transition-colors"
                              >
                                {copiedCodeFileId === rf.path ? (
                                  <>
                                    <IconCheck size={12} className="text-emerald-500" />
                                    <span>Copiado</span>
                                  </>
                                ) : (
                                  <>
                                    <span>{rf.code}</span>
                                    <IconCopy size={11} className="opacity-70" />
                                  </>
                                )}
                              </button>
                            </td>
                            <td
                              className="py-2 px-3 font-medium text-foreground cursor-pointer"
                              onClick={() => {
                                if (rf.is_text_editable) {
                                  void openEditRepoTextModal(rf);
                                } else {
                                  setActiveFileForModal(storedEquivalent);
                                  setActiveRepoFilePathForModal(rf.path);
                                  setPastedFileForModal(null);
                                  setAttachmentModalOpen(true);
                                }
                              }}
                            >
                              <div className="flex items-center gap-2.5 min-w-0">
                                <span
                                  className={`h-7 w-7 rounded-md border flex items-center justify-center shrink-0 ${mimeMeta.badgeContainerClass}`}
                                  title={mimeMeta.categoryLabel}
                                >
                                  <MimeIcon size={16} stroke={1.75} />
                                </span>
                                <div className="min-w-0">
                                  <div className="truncate max-w-xs font-semibold text-foreground">
                                    {rf.name}
                                  </div>
                                  <div className="text-[10px] text-muted-foreground">
                                    {mimeMeta.categoryLabel}
                                  </div>
                                </div>
                              </div>
                            </td>
                            <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground truncate max-w-[240px]">
                              /var/repo/{rf.path}
                            </td>
                            <td className="py-2 px-3 text-muted-foreground">
                              {formatFileSize(rf.file_size_bytes)}
                            </td>
                            <td className="py-2 px-3 text-muted-foreground">
                              {rf.updated_at ? new Date(rf.updated_at).toLocaleDateString("pt-BR") : "—"}
                            </td>
                            <td className="py-2 px-3 text-right">
                              <ActionMenu>
                                <ActionMenuItem
                                  icon={<IconCopy size={14} />}
                                  onClick={() =>
                                    void copyFileCode({ id: rf.path, code: rf.code })
                                  }
                                >
                                  Copiar
                                </ActionMenuItem>
                                {rf.is_text_editable && (
                                  <ActionMenuItem
                                    icon={<IconCode size={14} />}
                                    onClick={() => void openEditRepoTextModal(rf)}
                                  >
                                    Editar
                                  </ActionMenuItem>
                                )}
                                <ActionMenuItem
                                  icon={<IconEye size={14} />}
                                  onClick={() => {
                                    setActiveFileForModal(storedEquivalent);
                                    setActiveRepoFilePathForModal(rf.path);
                                    setPastedFileForModal(null);
                                    setAttachmentModalOpen(true);
                                  }}
                                >
                                  Visualizar
                                </ActionMenuItem>
                                <ActionMenuItem
                                  icon={<IconEdit size={14} />}
                                  onClick={() =>
                                    openRenameRepoItemModal({
                                      path: rf.path,
                                      name: rf.name,
                                    })
                                  }
                                >
                                  Renomear
                                </ActionMenuItem>
                                <ActionMenuItem
                                  icon={<IconDownload size={14} />}
                                  onClick={() => {
                                    window.open(withAuthMediaUrl(rf.download_url), "_blank");
                                  }}
                                >
                                  Baixar
                                </ActionMenuItem>
                                <ActionMenuSeparator />
                                <ActionMenuItem
                                  variant="danger"
                                  icon={<IconTrash size={14} />}
                                  onClick={() => void handleDeleteRepoItems([rf.path])}
                                >
                                  Excluir
                                </ActionMenuItem>
                              </ActionMenu>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </DataTableCard>
              )
            ) : activeSection === "links" ? (
              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="text-base">Links Externos de Compartilhamento</CardTitle>
                  <CardDescription>
                    Links públicos temporários com senha opcional e limite de downloads para arquivos ou pastas (.ZIP).
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  {isLinksContextLoading ? (
                    <div className="py-12 flex flex-col items-center justify-center gap-2 text-center text-xs text-muted-foreground">
                      <IconRefresh size={18} className="animate-spin text-primary" />
                      <span>Carregando links compartilhados...</span>
                    </div>
                  ) : shareLinks.length === 0 ? (
                    <div className="py-10 text-center text-sm text-muted-foreground">
                      Nenhum link externo criado ainda. No Explorador, abra o menu de qualquer pasta ou arquivo e clique em{" "}
                      <strong>Compartilhar Link</strong>.
                    </div>
                  ) : (
                    <DataTableCard>
                      <table className="w-full text-left text-xs border-collapse">
                        <thead>
                          <tr className="border-b border-border text-muted-foreground">
                            <th className="py-2 px-3 font-semibold">Item Compartilhado</th>
                            <th className="py-2 px-3 font-semibold">Proteção</th>
                            <th className="py-2 px-3 font-semibold">Downloads</th>
                            <th className="py-2 px-3 font-semibold">Expira em</th>
                            <th className="py-2 px-3 font-semibold text-right">Ações</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border/60">
                          {shareLinks.map((lk) => (
                            <tr key={lk.id} className="hover:bg-muted/40">
                              <td className="py-2.5 px-3">
                                <div className="font-semibold text-foreground flex items-center gap-1.5">
                                  {lk.target_type === "folder" ? (
                                    <IconFolder size={15} className="text-sky-500" />
                                  ) : (
                                    <IconFile size={15} className="text-emerald-500" />
                                  )}
                                  <span>{lk.title || lk.target_name}</span>
                                </div>
                                <div className="text-[11px] text-muted-foreground truncate max-w-xs">
                                  {lk.share_url}
                                </div>
                              </td>
                              <td className="py-2.5 px-3">
                                {lk.has_password ? (
                                  <span className="inline-flex items-center gap-1 text-amber-600 dark:text-amber-400 font-medium">
                                    <IconLock size={13} /> Com Senha
                                  </span>
                                ) : (
                                  <span className="text-muted-foreground">Público Direto</span>
                                )}
                              </td>
                              <td className="py-2.5 px-3">
                                {lk.download_count}
                                {lk.max_downloads ? ` / ${lk.max_downloads}` : " (ilimitado)"}
                              </td>
                              <td className="py-2.5 px-3">
                                {lk.is_expired ? (
                                  <span className="text-destructive font-semibold">Expirado</span>
                                ) : lk.expires_at ? (
                                  new Date(lk.expires_at).toLocaleString("pt-BR")
                                ) : (
                                  "Sem expiração"
                                )}
                              </td>
                              <td className="py-2.5 px-3 text-right">
                                <div className="inline-flex items-center gap-1.5">
                                  <Button
                                    type="button"
                                    variant="outline"
                                    size="sm"
                                    className="h-7 text-xs"
                                    onClick={() => void copyShareUrl(lk.share_url, lk.id)}
                                  >
                                    {copiedTokenId === lk.id ? (
                                      <>
                                        <IconCheck size={13} className="mr-1 text-emerald-500" />
                                        Copiado
                                      </>
                                    ) : (
                                      <>
                                        <IconCopy size={13} className="mr-1" />
                                        Copiar
                                      </>
                                    )}
                                  </Button>
                                  <a
                                    href={lk.share_url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-border hover:bg-muted"
                                    title="Testar download público"
                                  >
                                    <IconExternalLink size={13} />
                                  </a>
                                  <Button
                                    type="button"
                                    variant="ghost"
                                    size="sm"
                                    className="h-7 w-7 p-0 text-destructive"
                                    onClick={() => void handleRevokeShareLink(lk.id)}
                                    title="Revogar Link"
                                  >
                                    <IconTrash size={14} />
                                  </Button>
                                </div>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </DataTableCard>
                  )}
                </CardContent>
              </Card>
            ) : (
              <>
                {/* VISÃO 2: PASTAS VIRTUAIS DE MÓDULOS (Quando em Anexos de Módulos na raiz) */}
                {activeSection === "modulos" && !selectedModuleKey && (explorer?.module_buckets?.length || 0) > 0 && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
                    {explorer!.module_buckets.map((b) => (
                      <Card
                        key={b.module_key}
                        onClick={() => setSelectedModuleKey(b.module_key)}
                        className="cursor-pointer hover:border-primary/60 transition-colors"
                      >
                        <CardContent className="p-3.5 flex items-center justify-between">
                          <div className="flex items-center gap-3 min-w-0">
                            <div className="h-9 w-9 rounded-lg bg-primary/10 text-primary flex items-center justify-center shrink-0">
                              <IconBoxMultiple size={20} />
                            </div>
                            <div className="min-w-0">
                              <div className="text-sm font-semibold truncate">{b.module_label}</div>
                              <div className="text-xs text-muted-foreground">
                                {b.files_count} arquivo(s) · {formatFileSize(b.total_bytes)}
                              </div>
                            </div>
                          </div>
                          <IconChevronRight size={16} className="text-muted-foreground" />
                        </CardContent>
                      </Card>
                    ))}
                  </div>
                )}

                {/* VISÃO 3: LISTA DE ARQUIVOS NA ÁREA DE CONTEÚDO (GRADE OU TABELA) */}
                {isExplorerContextLoading ? (
                  <Card className="border-border/60">
                    <CardContent className="py-14 flex flex-col items-center justify-center gap-2.5 text-center">
                      <IconRefresh size={20} className="animate-spin text-primary" />
                      <p className="text-xs font-medium text-muted-foreground">
                        Carregando arquivos...
                      </p>
                    </CardContent>
                  </Card>
                ) : folders.length === 0 &&
                displayedFiles.length === 0 &&
                !(activeSection === "modulos" && !selectedModuleKey && (explorer?.module_buckets?.length || 0) > 0) ? (
                  <Card className="border-dashed">
                    <CardContent className="py-12 text-center space-y-3">
                      <div className="mx-auto h-11 w-11 rounded-full bg-muted flex items-center justify-center text-muted-foreground">
                        <IconFile size={22} />
                      </div>
                      <div className="space-y-1">
                        <p className="text-sm font-semibold text-foreground">
                          {activeSection === "inicio"
                            ? "Nenhum arquivo encontrado para o filtro selecionado"
                            : "Nenhum arquivo nesta pasta"}
                        </p>
                        <p className="text-xs text-muted-foreground max-w-md mx-auto">
                          Arraste e solte arquivos aqui, cole prints com <strong>Ctrl + V</strong> ou crie um documento Markdown/Texto.
                        </p>
                      </div>
                      {effectivePerms.can_upload && activeSection !== "lixeira" && (
                        <div className="flex items-center justify-center gap-2 pt-1">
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
                            size="sm"
                            onClick={() => quickUploadInputRef.current?.click()}
                          >
                            <IconUpload size={15} className="mr-1.5" />
                            Upload
                          </Button>
                        </div>
                      )}
                    </CardContent>
                  </Card>
                ) : viewMode === "grid" ? (
                  <div className="space-y-4">
                    {/* Pastas na Lixeira (exibidas apenas em /app/arquivos/lixeira para restauração) */}
                    {folders.length > 0 && (
                      <div className="space-y-2">
                        <div className="text-xs font-semibold text-muted-foreground px-1">
                          Pastas na Lixeira ({folders.length})
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
                          {folders.map((folder) => {
                            const isSelected = selectedFolderIds.has(folder.id);
                            return (
                              <Card
                                key={folder.id}
                                className={`group transition-all hover:border-primary/60 ${
                                  isSelected ? "ring-2 ring-primary border-primary" : ""
                                }`}
                              >
                                <CardContent className="p-3 flex items-center justify-between gap-2">
                                  <div className="flex items-center gap-2.5 min-w-0 flex-1">
                                    <input
                                      type="checkbox"
                                      checked={isSelected}
                                      onChange={() => toggleFolderSelect(folder.id)}
                                      className="h-3.5 w-3.5 rounded border-border"
                                    />
                                    <IconFolder
                                      size={24}
                                      className={`shrink-0 ${getFolderIconColor(folder.color)}`}
                                    />
                                    <div className="min-w-0 flex-1">
                                      <div className="text-xs font-semibold text-foreground truncate">
                                        {folder.name}
                                      </div>
                                      <div className="text-[11px] text-muted-foreground truncate">
                                        {folder.files_count} arq · {formatFileSize(folder.total_bytes)}
                                      </div>
                                    </div>
                                  </div>
                                  <ActionMenu>
                                    <ActionMenuItem
                                      icon={<IconRestore size={14} />}
                                      onClick={() =>
                                        void executeBatchAction("restore", [], [folder.id])
                                      }
                                    >
                                      Restaurar
                                    </ActionMenuItem>
                                    <ActionMenuItem
                                      variant="danger"
                                      icon={<IconTrash size={14} />}
                                      onClick={() =>
                                        void executeBatchAction("delete_permanent", [], [folder.id])
                                      }
                                    >
                                      Excluir
                                    </ActionMenuItem>
                                  </ActionMenu>
                                </CardContent>
                              </Card>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    {/* Grade de Arquivos */}
                    {displayedFiles.length > 0 && (
                      <div className="space-y-2">
                        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-3">
                          {displayedFiles.map((file) => {
                            const isSelected = selectedFileIds.has(file.id);
                            const isImg = isImageContentType(file.content_type);
                            const thumbSrc = withAuthMediaUrl(file.thumbnail_url || file.download_url);
                            const folderNode = file.folder_id ? folderByIdMap.get(file.folder_id) : null;
                            const isPersonalFile = (file.scope || "shared") === "personal";

                            return (
                              <Card
                                key={file.id}
                                className={`overflow-hidden transition-all hover:border-primary/60 ${
                                  isSelected ? "ring-2 ring-primary border-primary" : ""
                                }`}
                              >
                                <div
                                  onClick={() => {
                                    if (file.is_text_editable) {
                                      void openEditTextModal(file);
                                    } else {
                                      setActiveFileForModal(file);
                                      setPastedFileForModal(null);
                                      setAttachmentModalOpen(true);
                                    }
                                  }}
                                  className="relative h-32 bg-muted/50 flex items-center justify-center cursor-pointer overflow-hidden border-b border-border/60"
                                >
                                  <div
                                    className="absolute top-2 left-2 z-10 bg-background/90 rounded p-0.5 shadow-2xs"
                                    onClick={(e) => e.stopPropagation()}
                                  >
                                    <input
                                      type="checkbox"
                                      checked={isSelected}
                                      onChange={() => toggleFileSelect(file.id)}
                                      className="h-3.5 w-3.5 rounded border-border block"
                                    />
                                  </div>

                                  {isImg ? (
                                    <img
                                      src={thumbSrc}
                                      alt={file.filename}
                                      className="h-full w-full object-cover"
                                      loading="lazy"
                                    />
                                  ) : (
                                    (() => {
                                      const mimeMeta = getFileMimeMeta(file);
                                      const MimeIcon = mimeMeta.Icon;
                                      return (
                                        <div className="flex flex-col items-center gap-1.5">
                                          <div
                                            className={`h-14 w-14 rounded-xl border flex items-center justify-center shadow-2xs ${mimeMeta.badgeContainerClass}`}
                                          >
                                            <MimeIcon size={32} stroke={1.6} />
                                          </div>
                                          <span className="text-[10px] font-mono font-semibold uppercase tracking-wider text-muted-foreground">
                                            {mimeMeta.extLabel} · {mimeMeta.categoryLabel}
                                          </span>
                                        </div>
                                      );
                                    })()
                                  )}
                                </div>

                                <CardContent className="p-2.5 flex items-center justify-between gap-2">
                                  <div className="min-w-0 flex-1 space-y-0.5">
                                    <div
                                      className="text-xs font-semibold text-foreground truncate"
                                      title={file.filename}
                                    >
                                      {file.filename}
                                    </div>
                                    <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground truncate">
                                      <button
                                        type="button"
                                        onClick={(e) => void copyFileCode(file, e)}
                                        className="inline-flex items-center gap-1 font-mono font-semibold text-primary hover:underline shrink-0"
                                        title="Clique para copiar o código deste arquivo e usar com o Agente"
                                      >
                                        {copiedCodeFileId === file.id ? (
                                          <>
                                            <IconCheck size={11} className="text-emerald-500" />
                                            <span>Copiado</span>
                                          </>
                                        ) : (
                                          <>
                                            <span>{getFileCode(file)}</span>
                                            <IconCopy size={11} className="opacity-75" />
                                          </>
                                        )}
                                      </button>
                                      <span>·</span>
                                      <span>{formatFileSize(file.file_size_bytes)}</span>
                                      {activeSection === "inicio" && (
                                        <>
                                          <span>·</span>
                                          {folderNode ? (
                                            <button
                                              type="button"
                                              onClick={(e) => {
                                                e.stopPropagation();
                                                navigateToFolder(folderNode);
                                              }}
                                              className="hover:underline text-foreground/85 truncate"
                                              title={`Abrir pasta ${folderNode.name}`}
                                            >
                                              {folderNode.name}
                                            </button>
                                          ) : (
                                            <span
                                              className={
                                                isPersonalFile
                                                  ? "text-emerald-600 dark:text-emerald-400 font-medium"
                                                  : "text-muted-foreground"
                                              }
                                            >
                                              {isPersonalFile
                                                ? "Meus Arquivos"
                                                : file.entity_type || "Compartilhados"}
                                            </span>
                                          )}
                                        </>
                                      )}
                                    </div>
                                    {!file.is_trashed && (
                                      <div className="pt-1 flex items-center gap-1 flex-wrap">
                                        {file.linked_persons && file.linked_persons.length > 0 ? (
                                          <button
                                            type="button"
                                            onClick={(e) => openPersonLinkModal(file, e)}
                                            className="inline-flex items-center gap-1 rounded border border-primary/30 bg-primary/8 hover:bg-primary/15 px-1.5 py-0.5 text-[10px] font-medium text-primary max-w-full truncate transition-colors"
                                            title={file.linked_persons
                                              .map(
                                                (lp) =>
                                                  `${lp.person_name}${lp.role_label ? ` (${lp.role_label})` : ""}${lp.expires_at ? ` · Val: ${isoDateToBr(lp.expires_at)}` : ""}`
                                              )
                                              .join(" | ")}
                                          >
                                            <IconUser size={11} className="shrink-0" />
                                            <span className="truncate">
                                              {file.linked_persons[0].person_name}
                                            </span>
                                            {file.linked_persons.length > 1 && (
                                              <span className="font-bold shrink-0">
                                                +{file.linked_persons.length - 1}
                                              </span>
                                            )}
                                          </button>
                                        ) : (
                                          <button
                                            type="button"
                                            onClick={(e) => openPersonLinkModal(file, e)}
                                            className="inline-flex items-center gap-1 rounded border border-dashed border-border hover:border-primary/50 hover:text-primary px-1.5 py-0.5 text-[10px] text-muted-foreground transition-colors"
                                            title="Vincular este documento a uma ou mais Pessoas"
                                          >
                                            <IconUser size={11} className="shrink-0" />
                                            <span>+ Vincular</span>
                                          </button>
                                        )}
                                      </div>
                                    )}
                                  </div>

                                  <ActionMenu>
                                    {!file.is_trashed ? (
                                      <>
                                        <ActionMenuItem
                                          icon={<IconUser size={14} />}
                                          onClick={() => openPersonLinkModal(file)}
                                        >
                                          Vincular
                                        </ActionMenuItem>
                                        <ActionMenuItem
                                          icon={<IconCopy size={14} />}
                                          onClick={() => void copyFileCode(file)}
                                        >
                                          Copiar
                                        </ActionMenuItem>
                                        {file.is_text_editable && (
                                          <ActionMenuItem
                                            icon={<IconCode size={14} />}
                                            onClick={() => void openEditTextModal(file)}
                                          >
                                            Editar
                                          </ActionMenuItem>
                                        )}
                                        <ActionMenuItem
                                          icon={<IconEye size={14} />}
                                          onClick={() => {
                                            setActiveFileForModal(file);
                                            setPastedFileForModal(null);
                                            setAttachmentModalOpen(true);
                                          }}
                                        >
                                          Visualizar
                                        </ActionMenuItem>
                                        <ActionMenuItem
                                          icon={<IconEdit size={14} />}
                                          onClick={() => openRenameStoredFileModal(file)}
                                        >
                                          Renomear
                                        </ActionMenuItem>
                                        <ActionMenuItem
                                          icon={<IconDownload size={14} />}
                                          onClick={() => {
                                            window.open(withAuthMediaUrl(file.download_url), "_blank");
                                          }}
                                        >
                                          Baixar
                                        </ActionMenuItem>
                                        <ActionMenuItem
                                          icon={<IconLink size={14} />}
                                          onClick={() => openCreateShareModal({ file })}
                                        >
                                          Compartilhar
                                        </ActionMenuItem>
                                        <ActionMenuItem
                                          icon={<IconCopy size={14} />}
                                          onClick={() => void handleCopyFile(file)}
                                        >
                                          Duplicar
                                        </ActionMenuItem>
                                        <ActionMenuItem
                                          icon={<IconFolderOpen size={14} />}
                                          onClick={() => {
                                            setSelectedFileIds(new Set([file.id]));
                                            setSelectedFolderIds(new Set());
                                            setMoveTargetFolderId(currentFolderId || "");
                                            setMoveModalOpen(true);
                                          }}
                                        >
                                          Mover
                                        </ActionMenuItem>
                                        <ActionMenuSeparator />
                                        <ActionMenuItem
                                          variant="danger"
                                          icon={<IconTrash size={14} />}
                                          onClick={() => void executeBatchAction("trash", [file.id], [])}
                                        >
                                          Lixeira
                                        </ActionMenuItem>
                                      </>
                                    ) : (
                                      <>
                                        <ActionMenuItem
                                          icon={<IconRestore size={14} />}
                                          onClick={() =>
                                            void executeBatchAction("restore", [file.id], [])
                                          }
                                        >
                                          Restaurar
                                        </ActionMenuItem>
                                        <ActionMenuItem
                                          variant="danger"
                                          icon={<IconTrash size={14} />}
                                          onClick={() =>
                                            void executeBatchAction("delete_permanent", [file.id], [])
                                          }
                                        >
                                          Excluir
                                        </ActionMenuItem>
                                      </>
                                    )}
                                  </ActionMenu>
                                </CardContent>
                              </Card>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                ) : (
                  /* Visualização em Tabela (Lista Densa de Arquivos) */
                  <DataTableCard>
                    <table className="w-full text-left text-xs border-collapse">
                      <thead>
                        <tr className="border-b border-border bg-muted/40 text-muted-foreground">
                          <th
                            data-col-id="selecao"
                            data-col-label="Seleção"
                            data-col-locked={true}
                            className="py-2.5 px-3 w-8"
                          >
                            <input
                              type="checkbox"
                              checked={
                                totalSelectedCount > 0 &&
                                totalSelectedCount === folders.length + displayedFiles.length
                              }
                              onChange={(e) => {
                                if (e.target.checked) {
                                  if (activeSection === "lixeira") {
                                    setSelectedFolderIds(new Set(folders.map((f) => f.id)));
                                  }
                                  setSelectedFileIds(new Set(displayedFiles.map((f) => f.id)));
                                } else {
                                  setSelectedFolderIds(new Set());
                                  setSelectedFileIds(new Set());
                                }
                              }}
                              className="h-3.5 w-3.5 rounded border-border"
                            />
                          </th>
                          <th className="py-2.5 px-3 font-semibold w-28">Código</th>
                          <th className="py-2.5 px-3 font-semibold">Arquivo</th>
                          <th className="py-2.5 px-3 font-semibold">Pessoas</th>
                          <th className="py-2.5 px-3 font-semibold">Tamanho</th>
                          <th className="py-2.5 px-3 font-semibold">Atualizado em</th>
                          <th className="py-2.5 px-3 font-semibold text-right">Ações</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/60">
                        {folders.map((folder) => (
                          <tr
                            key={`fl-${folder.id}`}
                            className="hover:bg-muted/40"
                          >
                            <td className="py-2 px-3">
                              <input
                                type="checkbox"
                                checked={selectedFolderIds.has(folder.id)}
                                onChange={() => toggleFolderSelect(folder.id)}
                                className="h-3.5 w-3.5 rounded border-border"
                              />
                            </td>
                            <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                              —
                            </td>
                            <td className="py-2 px-3 font-semibold text-foreground">
                              <div className="flex items-center gap-2">
                                <IconFolder size={17} className={getFolderIconColor(folder.color)} />
                                <span>{folder.name}</span>
                              </div>
                            </td>
                            <td className="py-2 px-3 text-muted-foreground">—</td>
                            <td className="py-2 px-3 text-muted-foreground">
                              {formatFileSize(folder.total_bytes)} ({folder.files_count} arq)
                            </td>
                            <td className="py-2 px-3 text-muted-foreground">
                              {new Date(folder.created_at).toLocaleDateString("pt-BR")}
                            </td>
                            <td className="py-2 px-3 text-right">
                              <ActionMenu>
                                <ActionMenuItem
                                  icon={<IconRestore size={14} />}
                                  onClick={() => void executeBatchAction("restore", [], [folder.id])}
                                >
                                  Restaurar
                                </ActionMenuItem>
                                <ActionMenuItem
                                  variant="danger"
                                  icon={<IconTrash size={14} />}
                                  onClick={() => void executeBatchAction("delete_permanent", [], [folder.id])}
                                >
                                  Excluir
                                </ActionMenuItem>
                              </ActionMenu>
                            </td>
                          </tr>
                        ))}

                        {displayedFiles.map((file) => (
                          <tr key={`fi-${file.id}`} className="hover:bg-muted/40">
                            <td className="py-2 px-3">
                              <input
                                type="checkbox"
                                checked={selectedFileIds.has(file.id)}
                                onChange={() => toggleFileSelect(file.id)}
                                className="h-3.5 w-3.5 rounded border-border"
                              />
                            </td>
                            <td className="py-2 px-3">
                              <button
                                type="button"
                                onClick={(e) => void copyFileCode(file, e)}
                                title="Clique para copiar o código deste arquivo e usar com o Agente"
                                className="inline-flex items-center gap-1 rounded border border-border bg-muted/40 hover:bg-primary/10 hover:border-primary/40 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-primary transition-colors"
                              >
                                {copiedCodeFileId === file.id ? (
                                  <>
                                    <IconCheck size={12} className="text-emerald-500" />
                                    <span>Copiado</span>
                                  </>
                                ) : (
                                  <>
                                    <span>{getFileCode(file)}</span>
                                    <IconCopy size={11} className="opacity-70" />
                                  </>
                                )}
                              </button>
                            </td>
                            <td
                              className="py-2 px-3 font-medium text-foreground cursor-pointer"
                              onClick={() => {
                                if (file.is_text_editable) {
                                  void openEditTextModal(file);
                                } else {
                                  setActiveFileForModal(file);
                                  setPastedFileForModal(null);
                                  setAttachmentModalOpen(true);
                                }
                              }}
                            >
                              <div className="flex items-center gap-2.5 min-w-0">
                                {(() => {
                                  const mimeMeta = getFileMimeMeta(file);
                                  const MimeIcon = mimeMeta.Icon;
                                  return (
                                    <span
                                      className={`h-7 w-7 rounded-md border flex items-center justify-center shrink-0 ${mimeMeta.badgeContainerClass}`}
                                      title={mimeMeta.categoryLabel}
                                    >
                                      <MimeIcon size={16} stroke={1.75} />
                                    </span>
                                  );
                                })()}
                                <div className="min-w-0">
                                  <div className="truncate max-w-xs font-semibold text-foreground">
                                    {file.filename}
                                  </div>
                                  <div className="text-[10px] text-muted-foreground">
                                    {getFileMimeMeta(file).categoryLabel}
                                  </div>
                                </div>
                              </div>
                            </td>
                            <td className="py-2 px-3">
                              {file.linked_persons && file.linked_persons.length > 0 ? (
                                <button
                                  type="button"
                                  onClick={(e) => openPersonLinkModal(file, e)}
                                  className="inline-flex items-center gap-1 rounded border border-primary/30 bg-primary/8 hover:bg-primary/15 px-2 py-0.5 text-[11px] font-medium text-primary max-w-[200px] truncate transition-colors"
                                  title={file.linked_persons
                                    .map(
                                      (lp) =>
                                        `${lp.person_name}${lp.role_label ? ` (${lp.role_label})` : ""}${lp.expires_at ? ` · Val: ${isoDateToBr(lp.expires_at)}` : ""}`
                                    )
                                    .join(" | ")}
                                >
                                  <IconUser size={12} className="shrink-0" />
                                  <span className="truncate">
                                    {file.linked_persons[0].person_name}
                                  </span>
                                  {file.linked_persons.length > 1 && (
                                    <span className="font-bold shrink-0">
                                      +{file.linked_persons.length - 1}
                                    </span>
                                  )}
                                </button>
                              ) : (
                                <button
                                  type="button"
                                  onClick={(e) => openPersonLinkModal(file, e)}
                                  className="inline-flex items-center gap-1 rounded border border-dashed border-border hover:border-primary/50 hover:text-primary px-2 py-0.5 text-[11px] text-muted-foreground transition-colors"
                                >
                                  <IconUser size={12} className="shrink-0" />
                                  <span>+ Vincular</span>
                                </button>
                              )}
                            </td>
                            <td className="py-2 px-3 text-muted-foreground">
                              {formatFileSize(file.file_size_bytes)}
                            </td>
                            <td className="py-2 px-3 text-muted-foreground">
                              {new Date(file.updated_at || file.created_at).toLocaleDateString("pt-BR")}
                            </td>
                            <td className="py-2 px-3 text-right">
                              <ActionMenu>
                                <ActionMenuItem
                                  icon={<IconUser size={14} />}
                                  onClick={() => openPersonLinkModal(file)}
                                >
                                  Vincular
                                </ActionMenuItem>
                                <ActionMenuItem
                                  icon={<IconCopy size={14} />}
                                  onClick={() => void copyFileCode(file)}
                                >
                                  Copiar
                                </ActionMenuItem>
                                {file.is_text_editable && (
                                  <ActionMenuItem
                                    icon={<IconCode size={14} />}
                                    onClick={() => void openEditTextModal(file)}
                                  >
                                    Editar
                                  </ActionMenuItem>
                                )}
                                <ActionMenuItem
                                  icon={<IconEye size={14} />}
                                  onClick={() => {
                                    setActiveFileForModal(file);
                                    setPastedFileForModal(null);
                                    setAttachmentModalOpen(true);
                                  }}
                                >
                                  Visualizar
                                </ActionMenuItem>
                                <ActionMenuItem
                                  icon={<IconEdit size={14} />}
                                  onClick={() => openRenameStoredFileModal(file)}
                                >
                                  Renomear
                                </ActionMenuItem>
                                <ActionMenuItem
                                  icon={<IconDownload size={14} />}
                                  onClick={() => {
                                    window.open(withAuthMediaUrl(file.download_url), "_blank");
                                  }}
                                >
                                  Baixar
                                </ActionMenuItem>
                                <ActionMenuItem
                                  icon={<IconLink size={14} />}
                                  onClick={() => openCreateShareModal({ file })}
                                >
                                  Compartilhar
                                </ActionMenuItem>
                                <ActionMenuItem
                                  icon={<IconCopy size={14} />}
                                  onClick={() => void handleCopyFile(file)}
                                >
                                  Duplicar
                                </ActionMenuItem>
                                <ActionMenuItem
                                  icon={<IconFolderOpen size={14} />}
                                  onClick={() => {
                                    setSelectedFileIds(new Set([file.id]));
                                    setSelectedFolderIds(new Set());
                                    setMoveTargetFolderId(currentFolderId || "");
                                    setMoveModalOpen(true);
                                  }}
                                >
                                  Mover
                                </ActionMenuItem>
                                <ActionMenuSeparator />
                                <ActionMenuItem
                                  variant="danger"
                                  icon={<IconTrash size={14} />}
                                  onClick={() => void executeBatchAction("trash", [file.id], [])}
                                >
                                  Lixeira
                                </ActionMenuItem>
                              </ActionMenu>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </DataTableCard>
                )}
              </>
            )}
          </div>
        </div>
      </main>

      {/* MODAL 1: CRIAR / EDITAR PASTA OU RENOMEAR ARQUIVO */}
      {folderModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <Card className="w-full max-w-md shadow-xl">
            <CardHeader className="pb-3 flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-base">
                  {renamingStoredFile
                    ? "Renomear Arquivo"
                    : activeSection === "repo"
                      ? renamingRepoItem
                        ? "Renomear Item em /var/repo/"
                        : "Nova Pasta em /var/repo/"
                      : editingFolder
                        ? "Editar Pasta"
                        : "Nova Pasta"}
                </CardTitle>
                <CardDescription>
                  {renamingStoredFile
                    ? `Arquivo atual: ${renamingStoredFile.filename}`
                    : activeSection === "repo"
                      ? renamingRepoItem
                        ? `Caminho atual: /var/repo/${renamingRepoItem.path}`
                        : `Destino: /var/repo/${folderParentOverride ?? repoPath}`
                      : "Organize arquivos por departamento, projeto ou diretório pessoal."}
                </CardDescription>
              </div>
              <button
                type="button"
                onClick={() => {
                  setRenamingStoredFile(null);
                  setRenamingRepoItem(null);
                  setFolderModalOpen(false);
                }}
              >
                <IconX size={18} />
              </button>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSaveFolder} className="space-y-3">
                <div className="space-y-1">
                  <label className="text-xs font-semibold">
                    {renamingStoredFile || (activeSection === "repo" && renamingRepoItem)
                      ? "Novo Nome"
                      : "Nome da Pasta"}
                  </label>
                  <Input
                    value={folderNameInput}
                    onChange={(e) => setFolderNameInput(e.target.value)}
                    placeholder="Ex: Contratos 2026, Engenharia, Manuais..."
                    autoFocus
                    required
                  />
                </div>

                {activeSection !== "repo" && !renamingStoredFile && (
                  <>
                    {!editingFolder && !folderParentOverride && (
                      <div className="space-y-1">
                        <label className="text-xs font-semibold">Escopo de Visibilidade</label>
                        <SearchableSelect
                          value={folderScopeInput}
                          onChange={(val) =>
                            setFolderScopeInput((val as "shared" | "personal") || "shared")
                          }
                          options={[
                            {
                              value: "shared",
                              label: "Compartilhado no Workspace (Com controle ACL)",
                            },
                            { value: "personal", label: "Meus Arquivos (Privado ao meu usuário)" },
                          ]}
                        />
                      </div>
                    )}

                    <div className="space-y-1">
                      <label className="text-xs font-semibold">Cor do Ícone</label>
                      <div className="flex flex-wrap gap-2 pt-1">
                        {FOLDER_COLORS.map((c) => (
                          <button
                            key={c.value}
                            type="button"
                            onClick={() => setFolderColorInput(c.value)}
                            className={`flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs ${
                              folderColorInput === c.value
                                ? "border-primary bg-primary/10 font-semibold"
                                : "border-border hover:bg-muted"
                            }`}
                          >
                            <span className={`h-2.5 w-2.5 rounded-full ${c.dotClass}`} />
                            {c.label.split(" ")[0]}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="space-y-1">
                      <label className="text-xs font-semibold">Descrição (Opcional)</label>
                      <Input
                        value={folderDescInput}
                        onChange={(e) => setFolderDescInput(e.target.value)}
                        placeholder="Finalidade ou observações sobre esta pasta"
                      />
                    </div>
                  </>
                )}

                <div className="flex justify-end gap-2 pt-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setRenamingStoredFile(null);
                      setRenamingRepoItem(null);
                      setFolderModalOpen(false);
                    }}
                  >
                    Cancelar
                  </Button>
                  <Button type="submit" size="sm" disabled={savingFolder}>
                    {savingFolder
                      ? "Salvando..."
                      : editingFolder || renamingRepoItem || renamingStoredFile
                        ? "Salvar"
                        : "Criar"}
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>
        </div>
      )}

      {/* MODAL 2: PERMISSÕES GRANULARES DE ACESSO DA PASTA (ACL) */}
      {aclModalOpen && aclTargetFolder && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <Card className="w-full max-w-xl shadow-xl">
            <CardHeader className="pb-3 flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-base flex items-center gap-2">
                  <IconShieldLock size={18} className="text-primary" />
                  Permissões da Pasta: {aclTargetFolder.name}
                </CardTitle>
                <CardDescription>
                  Defina o que cada perfil de usuário pode fazer dentro desta pasta e subpastas.
                </CardDescription>
              </div>
              <button type="button" onClick={() => setAclModalOpen(false)}>
                <IconX size={18} />
              </button>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex items-center justify-between rounded-md border border-border p-3 bg-muted/30">
                <div>
                  <div className="text-xs font-semibold">Herdar permissões da pasta pai</div>
                  <div className="text-[11px] text-muted-foreground">
                    Quando ativo, combina as permissões da árvore superior com as regras abaixo.
                  </div>
                </div>
                <Switch checked={aclInherit} onCheckedChange={setAclInherit} />
              </div>

              <div className="overflow-x-auto border border-border rounded-md">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-border bg-muted/50">
                      <th className="py-2 px-3 font-semibold">Perfil (Role)</th>
                      <th className="py-2 px-2 text-center font-semibold">Ver / Baixar</th>
                      <th className="py-2 px-2 text-center font-semibold">Upload / Criar</th>
                      <th className="py-2 px-2 text-center font-semibold">Editar</th>
                      <th className="py-2 px-2 text-center font-semibold">Excluir</th>
                      <th className="py-2 px-2 text-center font-semibold">Compartilhar</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {(
                      [
                        { key: "admin", label: "Administrador (admin)" },
                        { key: "member", label: "Membro Operacional (member)" },
                        { key: "viewer", label: "Visualizador / Leitor (viewer)" },
                      ] as const
                    ).map((r) => {
                      const grant = aclRoles[r.key] || {};
                      return (
                        <tr key={r.key}>
                          <td className="py-2.5 px-3 font-medium">{r.label}</td>
                          {(
                            [
                              "can_view",
                              "can_upload",
                              "can_edit",
                              "can_delete",
                              "can_share",
                            ] as Array<keyof FolderAclGrant>
                          ).map((permKey) => (
                            <td key={permKey} className="py-2.5 px-2 text-center">
                              <input
                                type="checkbox"
                                checked={Boolean(grant[permKey])}
                                onChange={(e) => toggleRolePerm(r.key, permKey, e.target.checked)}
                                className="h-4 w-4 rounded border-border"
                              />
                            </td>
                          ))}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <div className="flex justify-end gap-2 pt-1">
                <Button type="button" variant="outline" size="sm" onClick={() => setAclModalOpen(false)}>
                  Cancelar
                </Button>
                <Button type="button" size="sm" onClick={() => void handleSaveAcl()} disabled={savingAcl}>
                  {savingAcl ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* MODAL 3: EDITOR INTEGRADO DE TEXTO, MARKDOWN, JSON E CÓDIGO */}
      {textModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <Card className="w-full max-w-4xl shadow-xl">
            <CardHeader className="pb-3 flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-base flex flex-wrap items-center gap-2">
                  <IconFileCode size={18} className="text-primary" />
                  <span>
                    {editingTextFileId || editingRepoTextPath
                      ? `Editor Integrado: ${textFilename}`
                      : "Novo Arquivo de Texto / Markdown / Código"}
                  </span>
                  {(editingTextFileId || editingRepoTextPath) && editingTextFileCode && (
                    <button
                      type="button"
                      onClick={(e) =>
                        void copyFileCode(
                          {
                            id: editingTextFileId || editingRepoTextPath || "",
                            code: editingTextFileCode,
                            filename: textFilename,
                            download_url: editingTextFileDownloadUrl,
                            host_file_path: editingTextFileHostPath,
                          },
                          e
                        )
                      }
                      title="Copiar Código + Link + Caminho no Servidor para o Agente"
                      className="inline-flex items-center gap-1 rounded border border-border bg-muted/60 hover:bg-primary/10 px-2 py-0.5 font-mono text-xs font-semibold text-primary"
                    >
                      {copiedCodeFileId === (editingTextFileId || editingRepoTextPath) ? (
                        <>
                          <IconCheck size={12} className="text-emerald-500" />
                          <span>Copiado</span>
                        </>
                      ) : (
                        <>
                          <span>{editingTextFileCode}</span>
                          <IconCopy size={12} />
                        </>
                      )}
                    </button>
                  )}
                </CardTitle>
                <CardDescription>
                  Edite arquivos `.md`, `.txt`, `.json`, `.yaml`, `.csv`, `.py`, `.ts` ou `.sql` diretamente no navegador.
                </CardDescription>
              </div>
              <button type="button" onClick={() => setTextModalOpen(false)}>
                <IconX size={18} />
              </button>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSaveTextFile} className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="w-full sm:w-80">
                    <Input
                      value={textFilename}
                      onChange={(e) => setTextFilename(e.target.value)}
                      placeholder="nome-do-arquivo.md"
                      required
                    />
                  </div>
                  {textFilename.toLowerCase().endsWith(".md") && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setTextPreviewMd((p) => !p)}
                    >
                      <IconEye size={14} className="mr-1.5" />
                      {textPreviewMd ? "Código" : "Visualizar"}
                    </Button>
                  )}
                </div>

                {textPreviewMd ? (
                  <div className="min-h-[360px] max-h-[60vh] overflow-y-auto rounded-md border border-border p-4 bg-background">
                    <MarkdownRenderer content={textContent} />
                  </div>
                ) : (
                  <textarea
                    value={textContent}
                    onChange={(e) => setTextContent(e.target.value)}
                    rows={16}
                    className="w-full rounded-md border border-border bg-muted/20 p-3 font-mono text-xs focus:outline-none focus:ring-1 focus:ring-primary"
                    placeholder="Digite o conteúdo do arquivo..."
                  />
                )}

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-[11px] text-muted-foreground flex items-center gap-2">
                    <span>
                      Atalho: pressione <kbd className="px-1.5 py-0.5 rounded border border-border bg-muted font-mono text-[10px] text-foreground">Ctrl + S</kbd> para salvar mantendo o editor aberto.
                    </span>
                    {textLastSavedAt && (
                      <span className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300">
                        <IconCheck size={12} />
                        Salvo às {textLastSavedAt}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <Button type="button" variant="outline" size="sm" onClick={() => setTextModalOpen(false)}>
                      Cancelar
                    </Button>
                    <Button
                      type="submit"
                      size="sm"
                      disabled={savingTextFile}
                      title="Salvar e fechar (ou pressione Ctrl + S para salvar mantendo o editor aberto)"
                    >
                      {savingTextFile ? "Salvando..." : "Salvar"}
                    </Button>
                  </div>
                </div>
              </form>
            </CardContent>
          </Card>
        </div>
      )}

      {/* MODAL 4: GERAR LINK PÚBLICO DE COMPARTILHAMENTO */}
      {shareModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <Card className="w-full max-w-md shadow-xl">
            <CardHeader className="pb-3 flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-base flex items-center gap-2">
                  <IconLink size={18} className="text-primary" />
                  Compartilhar Link Externo
                </CardTitle>
                <CardDescription>
                  Item: <strong>{shareTargetFile?.filename || shareTargetFolder?.name}</strong>
                </CardDescription>
              </div>
              <button type="button" onClick={() => setShareModalOpen(false)}>
                <IconX size={18} />
              </button>
            </CardHeader>
            <CardContent>
              {createdShareLink ? (
                <div className="space-y-3">
                  <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs space-y-2">
                    <div className="font-semibold text-emerald-700 dark:text-emerald-300">
                      Link público gerado com sucesso!
                    </div>
                    <Input value={createdShareLink.share_url} readOnly className="text-xs font-mono" />
                  </div>
                  <div className="flex justify-end gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => void copyShareUrl(createdShareLink.share_url, createdShareLink.id)}
                    >
                      <IconCopy size={14} className="mr-1.5" />
                      {copiedTokenId === createdShareLink.id ? "Copiado" : "Copiar"}
                    </Button>
                    <Button type="button" size="sm" onClick={() => setShareModalOpen(false)}>
                      Concluir
                    </Button>
                  </div>
                </div>
              ) : (
                <form onSubmit={handleCreateShareLink} className="space-y-3">
                  <div className="space-y-1">
                    <label className="text-xs font-semibold">Título Amigável</label>
                    <Input
                      value={shareTitle}
                      onChange={(e) => setShareTitle(e.target.value)}
                      placeholder="Nome exibido no link"
                    />
                  </div>

                  <div className="space-y-1">
                    <label className="text-xs font-semibold">Validade do Link</label>
                    <SearchableSelect
                      value={shareExpiresHours}
                      onChange={(val) => setShareExpiresHours(val)}
                      options={[
                        { value: "24", label: "24 horas (1 dia)" },
                        { value: "168", label: "7 dias (1 semana)" },
                        { value: "720", label: "30 dias (1 mês)" },
                        { value: "", label: "Sem data de expiração" },
                      ]}
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    <div className="space-y-1">
                      <label className="text-xs font-semibold">Senha Opcional</label>
                      <Input
                        type="password"
                        value={sharePassword}
                        onChange={(e) => setSharePassword(e.target.value)}
                        placeholder="Em branco = livre"
                      />
                    </div>
                    <div className="space-y-1">
                      <label className="text-xs font-semibold">Máx. Downloads</label>
                      <Input
                        type="number"
                        min={1}
                        value={shareMaxDownloads}
                        onChange={(e) => setShareMaxDownloads(e.target.value)}
                        placeholder="Ilimitado"
                      />
                    </div>
                  </div>

                  <div className="flex justify-end gap-2 pt-2">
                    <Button type="button" variant="outline" size="sm" onClick={() => setShareModalOpen(false)}>
                      Cancelar
                    </Button>
                    <Button type="submit" size="sm" disabled={savingShare}>
                      {savingShare ? "Gerando..." : "Gerar"}
                    </Button>
                  </div>
                </form>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* MODAL 5: MOVER ITENS SELECIONADOS PARA OUTRA PASTA */}
      {moveModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <Card className="w-full max-w-md shadow-xl">
            <CardHeader className="pb-3 flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-base">Mover {totalSelectedCount} item(ns)</CardTitle>
                <CardDescription>Selecione a pasta de destino no workspace.</CardDescription>
              </div>
              <button type="button" onClick={() => setMoveModalOpen(false)}>
                <IconX size={18} />
              </button>
            </CardHeader>
            <CardContent className="space-y-3">
              <SearchableSelect
                value={moveTargetFolderId}
                onChange={(val) => setMoveTargetFolderId(val)}
                options={[
                  { value: "", label: "Raiz do Escopo Atual" },
                  ...(explorer?.folder_tree || []).map((fl) => ({
                    value: fl.id,
                    label: `${fl.scope === "personal" ? "[Pessoal]" : "[Compartilhado]"} ${fl.name}`,
                  })),
                ]}
              />
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" size="sm" onClick={() => setMoveModalOpen(false)}>
                  Cancelar
                </Button>
                <Button
                  type="button"
                  size="sm"
                  disabled={savingMove}
                  onClick={async () => {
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
                >
                  Mover
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* MODAL 6: VINCULAR PESSOAS AO DOCUMENTO (N:N Bidirecional) */}
      {personLinkModalOpen && personLinkTargetFile && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <Card className="w-full max-w-xl shadow-xl">
            <CardHeader className="pb-3 flex flex-row items-center justify-between border-b border-border/60">
              <div>
                <CardTitle className="text-base flex items-center gap-2">
                  <IconUser size={18} className="text-primary" />
                  <span>Vincular Pessoas ao Documento</span>
                </CardTitle>
                <CardDescription>
                  Arquivo: <strong>{personLinkTargetFile.filename}</strong> ({getFileCode(personLinkTargetFile)}) ·{" "}
                  {(personLinkTargetFile.scope || "shared") === "personal"
                    ? "Meus Arquivos (Privado ao seu usuário)"
                    : "Compartilhado com a equipe"}
                </CardDescription>
              </div>
              <button type="button" onClick={() => setPersonLinkModalOpen(false)}>
                <IconX size={18} />
              </button>
            </CardHeader>
            <CardContent className="pt-4">
              <form onSubmit={handleSavePersonLinks} className="space-y-4">
                <div className="space-y-1.5">
                  <label className="text-xs font-normal text-muted-foreground">
                    Adicionar Pessoa ao Documento (Vínculo N:N)
                  </label>
                  <SearchableSelect
                    value={personLinkAddSelect}
                    onChange={(val) => {
                      if (!val) return;
                      if (personLinkRows.some((r) => r.person_id === val)) {
                        setPersonLinkAddSelect("");
                        return;
                      }
                      const found = workspacePersons.find((p) => p.id === val);
                      setPersonLinkRows((prev) => [
                        ...prev,
                        {
                          person_id: val,
                          person_name: found?.name || val,
                          role_label: "Titular",
                          expires_at_br: "",
                          notes: "",
                        },
                      ]);
                      setPersonLinkAddSelect("");
                    }}
                    placeholder="+ Pesquisar e selecionar pessoa (PF ou PJ)..."
                    options={[
                      { value: "", label: "Selecionar pessoa do diretório..." },
                      ...workspacePersons
                        .filter((p) => !personLinkRows.some((r) => r.person_id === p.id))
                        .map((p) => ({
                          value: p.id,
                          label: `${p.name}${p.doc_num ? ` (${p.doc_num})` : ""}`,
                        })),
                    ]}
                  />
                </div>

                {personLinkRows.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-border p-5 text-center text-xs text-muted-foreground">
                    Nenhuma pessoa vinculada a este documento. Selecione uma ou mais pessoas acima (ex.: Titular, Contratante, Contratada, Sócio).
                  </div>
                ) : (
                  <div className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
                    {personLinkRows.map((row, idx) => {
                      const pInfo = workspacePersons.find((p) => p.id === row.person_id);
                      return (
                        <div
                          key={row.person_id}
                          className="rounded-lg border border-border bg-muted/20 p-3 space-y-2"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2 min-w-0">
                              <IconUser size={15} className="text-primary shrink-0" />
                              <span className="text-xs font-semibold text-foreground truncate">
                                {pInfo?.name || row.person_name}
                              </span>
                              {pInfo?.doc_num && (
                                <span className="text-[11px] font-mono text-muted-foreground shrink-0">
                                  ({pInfo.doc_num})
                                </span>
                              )}
                            </div>
                            <button
                              type="button"
                              onClick={() =>
                                setPersonLinkRows((prev) =>
                                  prev.filter((item) => item.person_id !== row.person_id)
                                )
                              }
                              className="text-muted-foreground hover:text-destructive p-1"
                              title="Desvincular pessoa"
                            >
                              <IconTrash size={14} />
                            </button>
                          </div>

                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                            <div>
                              <label className="block text-[11px] font-normal text-muted-foreground mb-1">
                                Papel da Pessoa no Documento
                              </label>
                              <SearchableSelect
                                value={row.role_label}
                                onChange={(val) =>
                                  setPersonLinkRows((prev) =>
                                    prev.map((item, i) =>
                                      i === idx ? { ...item, role_label: val || "Titular" } : item
                                    )
                                  )
                                }
                                options={PERSON_DOCUMENT_ROLE_OPTIONS}
                              />
                            </div>
                            <div>
                              <label className="block text-[11px] font-normal text-muted-foreground mb-1">
                                Validade / Vencimento (Opcional)
                              </label>
                              <MaskedInput
                                mask="date"
                                value={row.expires_at_br}
                                onChange={(e) =>
                                  setPersonLinkRows((prev) =>
                                    prev.map((item, i) =>
                                      i === idx ? { ...item, expires_at_br: e.target.value } : item
                                    )
                                  )
                                }
                                placeholder="DD/MM/AAAA"
                              />
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}

                <div className="flex items-center justify-between pt-2 border-t border-border">
                  <span className="text-[11px] text-muted-foreground">
                    O arquivo permanece na pasta original e aparece na ficha da Pessoa em `/app/pessoas`.
                  </span>
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setPersonLinkModalOpen(false)}
                    >
                      Cancelar
                    </Button>
                    <Button type="submit" size="sm" disabled={savingPersonLinks}>
                      {savingPersonLinks ? "Salvando..." : "Salvar"}
                    </Button>
                  </div>
                </div>
              </form>
            </CardContent>
          </Card>
        </div>
      )}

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
