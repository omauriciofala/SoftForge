import React from "react";
import {
  IconBrandPython,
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
  IconHeadphones,
  IconJson,
  IconMarkdown,
  IconMovie,
  IconPhoto,
  IconTerminal2,
} from "@tabler/icons-react";
import type {
  StorageFolderItem,
  StorageFolderTreeNode,
  StorageRepoFileItem,
  StoredFileItem,
} from "./types";

export interface WorkspacePersonSummary {
  id: string;
  code?: number;
  name: string;
  profile_name?: string | null;
  doc_num?: string | null;
  person_type?: string | null;
}

export interface EditablePersonLinkRow {
  person_id: string;
  person_name: string;
  role_label: string;
  expires_at_br: string;
  notes: string;
}

export type ExplorerSection =
  | "inicio"
  | "acervo"
  | "explorador"
  | "meus-arquivos"
  | "compartilhados"
  | "repo"
  | "modulos"
  | "nuvem"
  | "links"
  | "lixeira";

export type HomeRecentTab =
  | "all"
  | "personal"
  | "shared"
  | "docs"
  | "sheets"
  | "images"
  | "code";

export const FOLDER_COLORS: Array<{
  value: string;
  label: string;
  dotClass: string;
  iconClass: string;
}> = [
  { value: "sky", label: "Azul (Padrão)", dotClass: "bg-sky-500", iconClass: "text-sky-500" },
  { value: "emerald", label: "Verde", dotClass: "bg-emerald-500", iconClass: "text-emerald-500" },
  { value: "amber", label: "Âmbar", dotClass: "bg-amber-500", iconClass: "text-amber-500" },
  { value: "violet", label: "Violeta", dotClass: "bg-violet-500", iconClass: "text-violet-500" },
  { value: "rose", label: "Rosa", dotClass: "bg-rose-500", iconClass: "text-rose-500" },
  { value: "slate", label: "Cinza", dotClass: "bg-slate-500", iconClass: "text-slate-500" },
];

export function getFolderIconColor(color?: string | null): string {
  const found = FOLDER_COLORS.find((c) => c.value === color);
  return found ? found.iconClass : "text-sky-500";
}

export interface FileMimeVisualMeta {
  Icon: React.ComponentType<{
    size?: number | string;
    className?: string;
    stroke?: number | string;
  }>;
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

export function matchesHomeTabFilter(file: StoredFileItem, tab: HomeRecentTab): boolean {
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
}

export function treeNodeToFolderItem(
  node: StorageFolderTreeNode,
  workspaceId: string
): StorageFolderItem {
  return {
    id: node.id,
    workspace_id: workspaceId,
    parent_id: node.parent_id || null,
    scope: node.scope,
    owner_user_id: "",
    name: node.name,
    slug: node.slug,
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
  };
}

export function repoFileToStoredFileItem(
  rf: StorageRepoFileItem,
  workspaceId: string
): StoredFileItem {
  return {
    id: rf.path,
    code: rf.code,
    workspace_id: workspaceId,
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
  };
}
