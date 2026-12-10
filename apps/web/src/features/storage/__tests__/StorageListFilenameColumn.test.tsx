import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RepoExplorerSection } from "../components/RepoExplorerSection";
import { WorkspaceExplorerSection } from "../components/WorkspaceExplorerSection";
import type {
  FolderEffectivePermissions,
  StorageExplorerResponse,
  StorageFolderItem,
  StorageRepoExplorerResponse,
  StoredFileItem,
} from "../types";

const FULL_PERMS: FolderEffectivePermissions = {
  can_view: true,
  can_upload: true,
  can_edit: true,
  can_delete: true,
  can_share: true,
  can_manage_acl: true,
};

const LONG_WS_FOLDER_NAME =
  "Pasta_Corporativa_Com_Nome_Extremamente_Longo_Para_Validar_Expansao_Horizontal_Sem_Corte_Prematuro_2026";
const LONG_WS_FILE_NAME =
  "Contrato_Prestacao_Servicos_Fibra_Optica_RedePronta_2026_Versao_Final_Assinado_Digitalmente_Cliente_ABC.pdf";
const LONG_REPO_FOLDER_NAME =
  "repositorio_backups_diarios_postgresql_agy1_homologacao_producao_sem_limite_320px_2026";
const LONG_REPO_FILE_NAME =
  "relatorio_auditoria_completa_infraestrutura_redepronta_sf_2026_12_10_consolidado_final.log";

describe("UFC-ER9 — Coluna Arquivo expandida no modo de lista do App Arquivos", () => {
  afterEach(() => {
    cleanup();
  });

  it("expande a coluna Arquivo no WorkspaceExplorerSection (/arq/meus) sem max-w-xs e exibe title completo", () => {
    const folder: StorageFolderItem = {
      id: "fld-1",
      workspace_id: "ws-1",
      parent_id: null,
      scope: "personal",
      owner_user_id: "u-1",
      name: LONG_WS_FOLDER_NAME,
      slug: "pasta-longa",
      color: "sky",
      acl_rules: {},
      is_trashed: false,
      subfolders_count: 0,
      files_count: 1,
      total_bytes: 2048,
      effective_permissions: FULL_PERMS,
      created_at: "2026-12-10T08:00:00Z",
    };

    const file: StoredFileItem = {
      id: "file-1",
      code: "ARQ-9001",
      workspace_id: "ws-1",
      uploaded_by_user_id: "u-1",
      folder_id: null,
      scope: "personal",
      filename: LONG_WS_FILE_NAME,
      content_type: "application/pdf",
      file_size_bytes: 102400,
      storage_backend: "local",
      is_public: false,
      tags: [],
      metadata_json: {},
      download_url: "/api/v1/storage/files/file-1/download",
      created_at: "2026-12-10T08:05:00Z",
      updated_at: "2026-12-10T08:05:00Z",
    };

    const explorer: StorageExplorerResponse = {
      scope: "personal",
      current_folder: null,
      breadcrumbs: [],
      effective_permissions: FULL_PERMS,
      folder_tree: [],
      folders: [folder],
      files: [file],
      module_buckets: [],
      stats: {
        personal_bytes: 102400,
        shared_bytes: 0,
        module_bytes: 0,
        trash_bytes: 0,
        total_files: 1,
        total_folders: 1,
        active_shares: 0,
      },
    };

    const { container } = render(
      <WorkspaceExplorerSection
        activeSection="meus-arquivos"
        selectedModuleKey={null}
        onSelectModuleKey={vi.fn()}
        explorer={explorer}
        isExplorerContextLoading={false}
        folders={[folder]}
        displayedFiles={[file]}
        effectivePerms={FULL_PERMS}
        viewMode="table"
        selectedFileIds={new Set()}
        selectedFolderIds={new Set()}
        totalSelectedCount={0}
        onToggleFileSelect={vi.fn()}
        onToggleFolderSelect={vi.fn()}
        onSelectAllItems={vi.fn()}
        folderByIdMap={new Map()}
        copiedCodeFileId={null}
        onCopyFileCode={vi.fn()}
        onNavigateToFolder={vi.fn()}
        onOpenCreateTextModal={vi.fn()}
        onTriggerUpload={vi.fn()}
        onOpenEditTextModal={vi.fn()}
        onPreviewStoredFile={vi.fn()}
        onOpenPersonLinkModal={vi.fn()}
        onOpenRenameStoredFileModal={vi.fn()}
        onOpenCreateShareModal={vi.fn()}
        onCopyFile={vi.fn()}
        onOpenMoveSingleFile={vi.fn()}
        onExecuteBatchAction={vi.fn()}
      />
    );

    const fileHeading = screen.getByTitle(LONG_WS_FILE_NAME);
    expect(fileHeading).toHaveTextContent(LONG_WS_FILE_NAME);
    expect(fileHeading.className).toContain("truncate");
    expect(fileHeading.className).not.toContain("max-w-xs");

    const fileCell = fileHeading.closest("td");
    expect(fileCell).not.toBeNull();
    expect(fileCell?.className).toContain("w-full");
    expect(fileCell?.className).toContain("max-w-0");

    const folderHeading = screen.getByTitle(LONG_WS_FOLDER_NAME);
    expect(folderHeading).toHaveTextContent(LONG_WS_FOLDER_NAME);
    expect(folderHeading.className).toContain("truncate");
    const folderCell = folderHeading.closest("td");
    expect(folderCell?.className).toContain("w-full");
    expect(folderCell?.className).toContain("max-w-0");

    const arquivoHeader = screen.getByText("Arquivo").closest("th");
    expect(arquivoHeader?.className).toContain("w-full");
    expect(arquivoHeader?.className).toContain("min-w-[240px]");

    const tamanhoHeader = screen.getByText("Tamanho").closest("th");
    expect(tamanhoHeader?.className).toContain("whitespace-nowrap");
    expect(tamanhoHeader?.className).toContain("w-px");

    expect(container.querySelector(".max-w-xs")).toBeNull();
  });

  it("expande a coluna Arquivo no RepoExplorerSection (/arq/repositorio) sem max-w-xs e exibe title completo", () => {
    const repoExplorer: StorageRepoExplorerResponse = {
      root_path: "/var/repo",
      current_path: "",
      current_name: "Raiz",
      breadcrumbs: [],
      effective_permissions: FULL_PERMS,
      folder_tree: [],
      folders: [
        {
          name: LONG_REPO_FOLDER_NAME,
          path: LONG_REPO_FOLDER_NAME,
          parent_path: null,
          host_path: `/var/repo/${LONG_REPO_FOLDER_NAME}`,
          subfolders_count: 2,
          files_count: 5,
          total_bytes: 4096,
          is_symlink: false,
          updated_at: "2026-12-10T08:00:00Z",
        },
      ],
      files: [
        {
          code: "REP-0101",
          name: LONG_REPO_FILE_NAME,
          path: `logs/${LONG_REPO_FILE_NAME}`,
          parent_path: "logs",
          host_path: `/var/repo/logs/${LONG_REPO_FILE_NAME}`,
          content_type: "text/plain",
          file_size_bytes: 8192,
          is_text_editable: true,
          is_spreadsheet_previewable: false,
          download_url: "/api/v1/storage/repo/download",
          updated_at: "2026-12-10T08:10:00Z",
        },
      ],
      stats: {
        root_path: "/var/repo",
        top_folders_count: 1,
        current_folders_count: 1,
        current_files_count: 1,
        current_total_bytes: 12288,
      },
    };

    const { container } = render(
      <RepoExplorerSection
        workspaceId="ws-1"
        isRepoContextLoading={false}
        repoExplorer={repoExplorer}
        repoPath=""
        viewMode="table"
        selectedRepoPaths={new Set()}
        onSetSelectedRepoPaths={vi.fn()}
        onToggleRepoPathSelect={vi.fn()}
        copiedCodeFileId={null}
        onCopyFileCode={vi.fn()}
        onOpenRepoFolder={vi.fn()}
        onOpenCreateRepoFolderModal={vi.fn()}
        onOpenCreateTextModal={vi.fn()}
        onTriggerUpload={vi.fn()}
        onOpenRenameRepoItemModal={vi.fn()}
        onDownloadRepoZip={vi.fn()}
        onDeleteRepoItems={vi.fn()}
        onOpenEditRepoTextModal={vi.fn()}
        onPreviewRepoFile={vi.fn()}
      />
    );

    const fileHeading = screen.getByTitle(LONG_REPO_FILE_NAME);
    expect(fileHeading).toHaveTextContent(LONG_REPO_FILE_NAME);
    expect(fileHeading.className).toContain("truncate");
    expect(fileHeading.className).not.toContain("max-w-xs");
    const fileCell = fileHeading.closest("td");
    expect(fileCell?.className).toContain("w-full");
    expect(fileCell?.className).toContain("max-w-0");

    const folderHeading = screen.getByTitle(LONG_REPO_FOLDER_NAME);
    expect(folderHeading).toHaveTextContent(LONG_REPO_FOLDER_NAME);
    expect(folderHeading.className).toContain("truncate");
    const folderCell = folderHeading.closest("td");
    expect(folderCell?.className).toContain("w-full");
    expect(folderCell?.className).toContain("max-w-0");

    const arquivoHeader = screen.getByText("Arquivo").closest("th");
    expect(arquivoHeader?.className).toContain("w-full");
    expect(arquivoHeader?.className).toContain("min-w-[240px]");

    const tamanhoHeader = screen.getByText("Tamanho").closest("th");
    expect(tamanhoHeader?.className).toContain("whitespace-nowrap");
    expect(tamanhoHeader?.className).toContain("w-px");

    expect(container.querySelector(".max-w-xs")).toBeNull();
  });
});
