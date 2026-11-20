import React from "react";
import {
  IconCheck,
  IconCopy,
  IconEye,
  IconFileCode,
  IconLink,
  IconShieldLock,
  IconTrash,
  IconUser,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";
import { MaskedInput } from "@/components/ui/masked-input";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import {
  type EditablePersonLinkRow,
  type ExplorerSection,
  FOLDER_COLORS,
  type WorkspacePersonSummary,
} from "../storageMimeUtils";
import {
  type FileAgentReferenceInput,
  type FolderAclGrant,
  getFileCode,
  PERSON_DOCUMENT_ROLE_OPTIONS,
  type StorageFolderItem,
  type StorageFolderTreeNode,
  type StorageShareLinkItem,
  type StoredFileItem,
} from "../types";

export interface FolderFormModalProps {
  open: boolean;
  activeSection: ExplorerSection;
  repoPath: string;
  editingFolder: StorageFolderItem | null;
  renamingStoredFile: StoredFileItem | null;
  renamingRepoItem: { path: string; name: string } | null;
  folderParentOverride: string | null;
  folderNameInput: string;
  onFolderNameInputChange: (val: string) => void;
  folderScopeInput: "shared" | "personal";
  onFolderScopeInputChange: (val: "shared" | "personal") => void;
  folderColorInput: string;
  onFolderColorInputChange: (val: string) => void;
  folderDescInput: string;
  onFolderDescInputChange: (val: string) => void;
  savingFolder: boolean;
  onClose: () => void;
  onSubmit: (e: React.FormEvent) => void;
}

export const FolderFormModal: React.FC<FolderFormModalProps> = ({
  open,
  activeSection,
  repoPath,
  editingFolder,
  renamingStoredFile,
  renamingRepoItem,
  folderParentOverride,
  folderNameInput,
  onFolderNameInputChange,
  folderScopeInput,
  onFolderScopeInputChange,
  folderColorInput,
  onFolderColorInputChange,
  folderDescInput,
  onFolderDescInputChange,
  savingFolder,
  onClose,
  onSubmit,
}) => {
  if (!open) return null;

  return (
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
          <button type="button" onClick={onClose}>
            <IconX size={18} />
          </button>
        </CardHeader>
        <CardContent>
          <form onSubmit={onSubmit} className="space-y-3">
            <div className="space-y-1">
              <label className="text-xs font-semibold">
                {renamingStoredFile || (activeSection === "repo" && renamingRepoItem)
                  ? "Novo Nome"
                  : "Nome da Pasta"}
              </label>
              <Input
                value={folderNameInput}
                onChange={(e) => onFolderNameInputChange(e.target.value)}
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
                        onFolderScopeInputChange((val as "shared" | "personal") || "shared")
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
                        onClick={() => onFolderColorInputChange(c.value)}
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
                    onChange={(e) => onFolderDescInputChange(e.target.value)}
                    placeholder="Finalidade ou observações sobre esta pasta"
                  />
                </div>
              </>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" size="sm" onClick={onClose}>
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
  );
};

export interface FolderAclModalProps {
  open: boolean;
  aclTargetFolder: StorageFolderItem | null;
  aclInherit: boolean;
  onAclInheritChange: (val: boolean) => void;
  aclRoles: Record<string, FolderAclGrant>;
  onToggleRolePerm: (roleKey: string, permKey: keyof FolderAclGrant, value: boolean) => void;
  savingAcl: boolean;
  onClose: () => void;
  onSave: () => void;
}

export const FolderAclModal: React.FC<FolderAclModalProps> = ({
  open,
  aclTargetFolder,
  aclInherit,
  onAclInheritChange,
  aclRoles,
  onToggleRolePerm,
  savingAcl,
  onClose,
  onSave,
}) => {
  if (!open || !aclTargetFolder) return null;

  return (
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
          <button type="button" onClick={onClose}>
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
            <Switch checked={aclInherit} onCheckedChange={onAclInheritChange} />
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
                            onChange={(e) => onToggleRolePerm(r.key, permKey, e.target.checked)}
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
            <Button type="button" variant="outline" size="sm" onClick={onClose}>
              Cancelar
            </Button>
            <Button type="button" size="sm" onClick={onSave} disabled={savingAcl}>
              {savingAcl ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
};

export interface TextFileEditorModalProps {
  open: boolean;
  editingTextFileId: string | null;
  editingRepoTextPath: string | null;
  editingTextFileCode: string;
  editingTextFileHostPath: string;
  editingTextFileDownloadUrl: string;
  textFilename: string;
  onTextFilenameChange: (val: string) => void;
  textContent: string;
  onTextContentChange: (val: string) => void;
  textPreviewMd: boolean;
  onTogglePreviewMd: () => void;
  textLastSavedAt: string | null;
  copiedCodeFileId: string | null;
  onCopyFileCode: (file: FileAgentReferenceInput, e?: React.MouseEvent) => void;
  savingTextFile: boolean;
  onClose: () => void;
  onSubmit: (e: React.FormEvent) => void;
}

export const TextFileEditorModal: React.FC<TextFileEditorModalProps> = ({
  open,
  editingTextFileId,
  editingRepoTextPath,
  editingTextFileCode,
  editingTextFileHostPath,
  editingTextFileDownloadUrl,
  textFilename,
  onTextFilenameChange,
  textContent,
  onTextContentChange,
  textPreviewMd,
  onTogglePreviewMd,
  textLastSavedAt,
  copiedCodeFileId,
  onCopyFileCode,
  savingTextFile,
  onClose,
  onSubmit,
}) => {
  if (!open) return null;

  return (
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
                    onCopyFileCode(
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
          <button type="button" onClick={onClose}>
            <IconX size={18} />
          </button>
        </CardHeader>
        <CardContent>
          <form onSubmit={onSubmit} className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="w-full sm:w-80">
                <Input
                  value={textFilename}
                  onChange={(e) => onTextFilenameChange(e.target.value)}
                  placeholder="nome-do-arquivo.md"
                  required
                />
              </div>
              {textFilename.toLowerCase().endsWith(".md") && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={onTogglePreviewMd}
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
                onChange={(e) => onTextContentChange(e.target.value)}
                rows={16}
                className="w-full rounded-md border border-border bg-muted/20 p-3 font-mono text-xs focus:outline-none focus:ring-1 focus:ring-primary"
                placeholder="Digite o conteúdo do arquivo..."
              />
            )}

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-[11px] text-muted-foreground flex items-center gap-2">
                <span>
                  Atalho: pressione{" "}
                  <kbd className="px-1.5 py-0.5 rounded border border-border bg-muted font-mono text-[10px] text-foreground">
                    Ctrl + S
                  </kbd>{" "}
                  para salvar mantendo o editor aberto.
                </span>
                {textLastSavedAt && (
                  <span className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300">
                    <IconCheck size={12} />
                    Salvo às {textLastSavedAt}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2">
                <Button type="button" variant="outline" size="sm" onClick={onClose}>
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
  );
};

export interface ShareLinkCreateModalProps {
  open: boolean;
  shareTargetFile: StoredFileItem | null;
  shareTargetFolder: StorageFolderItem | null;
  createdShareLink: StorageShareLinkItem | null;
  copiedTokenId: string | null;
  shareTitle: string;
  onShareTitleChange: (val: string) => void;
  shareExpiresHours: string;
  onShareExpiresHoursChange: (val: string) => void;
  sharePassword: string;
  onSharePasswordChange: (val: string) => void;
  shareMaxDownloads: string;
  onShareMaxDownloadsChange: (val: string) => void;
  savingShare: boolean;
  onCopyShareUrl: (url: string, id: string) => void;
  onClose: () => void;
  onSubmit: (e: React.FormEvent) => void;
}

export const ShareLinkCreateModal: React.FC<ShareLinkCreateModalProps> = ({
  open,
  shareTargetFile,
  shareTargetFolder,
  createdShareLink,
  copiedTokenId,
  shareTitle,
  onShareTitleChange,
  shareExpiresHours,
  onShareExpiresHoursChange,
  sharePassword,
  onSharePasswordChange,
  shareMaxDownloads,
  onShareMaxDownloadsChange,
  savingShare,
  onCopyShareUrl,
  onClose,
  onSubmit,
}) => {
  const [usePassword, setUsePassword] = React.useState(false);
  const sharePasswordRef = React.useRef(sharePassword);
  sharePasswordRef.current = sharePassword;

  React.useEffect(() => {
    if (open) {
      setUsePassword(Boolean(sharePasswordRef.current.trim()));
    } else {
      setUsePassword(false);
    }
  }, [open]);

  if (!open) return null;

  return (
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
          <button type="button" onClick={onClose}>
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
                  onClick={() => onCopyShareUrl(createdShareLink.share_url, createdShareLink.id)}
                >
                  <IconCopy size={14} className="mr-1.5" />
                  {copiedTokenId === createdShareLink.id ? "Copiado" : "Copiar"}
                </Button>
                <Button type="button" size="sm" onClick={onClose}>
                  Concluir
                </Button>
              </div>
            </div>
          ) : (
            <form onSubmit={onSubmit} className="space-y-3">
              <div className="space-y-1">
                <label className="text-xs font-semibold">Título Amigável</label>
                <Input
                  value={shareTitle}
                  onChange={(e) => onShareTitleChange(e.target.value)}
                  placeholder="Nome exibido no link"
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-semibold">Validade do Link</label>
                <SearchableSelect
                  value={shareExpiresHours}
                  onChange={(val) => onShareExpiresHoursChange(val)}
                  options={[
                    { value: "24", label: "24 horas (1 dia)" },
                    { value: "168", label: "7 dias (1 semana)" },
                    { value: "720", label: "30 dias (1 mês)" },
                    { value: "", label: "Sem data de expiração" },
                  ]}
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-semibold">Máx. Downloads</label>
                <Input
                  type="number"
                  min={1}
                  value={shareMaxDownloads}
                  onChange={(e) => onShareMaxDownloadsChange(e.target.value)}
                  placeholder="Ilimitado"
                />
              </div>

              <div className="space-y-2 pt-1">
                <Switch
                  size="sm"
                  checked={usePassword}
                  onCheckedChange={(checked) => {
                    setUsePassword(checked);
                    if (!checked) {
                      onSharePasswordChange("");
                    }
                  }}
                  label="Proteger com senha"
                />
                {usePassword && (
                  <Input
                    type="password"
                    name="sf-external-share-secret"
                    autoComplete="new-password"
                    autoFocus
                    value={sharePassword}
                    onChange={(e) => onSharePasswordChange(e.target.value)}
                    placeholder="Digite a senha de acesso..."
                  />
                )}
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" size="sm" onClick={onClose}>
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
  );
};

export interface MoveBatchModalProps {
  open: boolean;
  totalSelectedCount: number;
  folderTree: StorageFolderTreeNode[];
  moveTargetFolderId: string;
  onMoveTargetFolderIdChange: (val: string) => void;
  savingMove: boolean;
  onClose: () => void;
  onConfirmMove: () => void;
}

export const MoveBatchModal: React.FC<MoveBatchModalProps> = ({
  open,
  totalSelectedCount,
  folderTree,
  moveTargetFolderId,
  onMoveTargetFolderIdChange,
  savingMove,
  onClose,
  onConfirmMove,
}) => {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
      <Card className="w-full max-w-md shadow-xl">
        <CardHeader className="pb-3 flex flex-row items-center justify-between">
          <div>
            <CardTitle className="text-base">Mover {totalSelectedCount} item(ns)</CardTitle>
            <CardDescription>Selecione a pasta de destino no workspace.</CardDescription>
          </div>
          <button type="button" onClick={onClose}>
            <IconX size={18} />
          </button>
        </CardHeader>
        <CardContent className="space-y-3">
          <SearchableSelect
            value={moveTargetFolderId}
            onChange={(val) => onMoveTargetFolderIdChange(val)}
            options={[
              { value: "", label: "Raiz do Escopo Atual" },
              ...folderTree.map((fl) => ({
                value: fl.id,
                label: `${fl.scope === "personal" ? "[Pessoal]" : "[Compartilhado]"} ${fl.name}`,
              })),
            ]}
          />
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" size="sm" onClick={onClose}>
              Cancelar
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={savingMove}
              onClick={onConfirmMove}
            >
              Mover
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
};

export interface PersonLinksModalProps {
  open: boolean;
  personLinkTargetFile: StoredFileItem | null;
  workspacePersons: WorkspacePersonSummary[];
  personLinkRows: EditablePersonLinkRow[];
  onSetPersonLinkRows: React.Dispatch<React.SetStateAction<EditablePersonLinkRow[]>>;
  personLinkAddSelect: string;
  onSetPersonLinkAddSelect: (val: string) => void;
  savingPersonLinks: boolean;
  onClose: () => void;
  onSubmit: (e: React.FormEvent) => void;
}

export const PersonLinksModal: React.FC<PersonLinksModalProps> = ({
  open,
  personLinkTargetFile,
  workspacePersons,
  personLinkRows,
  onSetPersonLinkRows,
  personLinkAddSelect,
  onSetPersonLinkAddSelect,
  savingPersonLinks,
  onClose,
  onSubmit,
}) => {
  if (!open || !personLinkTargetFile) return null;

  return (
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
          <button type="button" onClick={onClose}>
            <IconX size={18} />
          </button>
        </CardHeader>
        <CardContent className="pt-4">
          <form onSubmit={onSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-normal text-muted-foreground">
                Adicionar Pessoa ao Documento (Vínculo N:N)
              </label>
              <SearchableSelect
                value={personLinkAddSelect}
                onChange={(val) => {
                  if (!val) return;
                  if (personLinkRows.some((r) => r.person_id === val)) {
                    onSetPersonLinkAddSelect("");
                    return;
                  }
                  const found = workspacePersons.find((p) => p.id === val);
                  onSetPersonLinkRows((prev) => [
                    ...prev,
                    {
                      person_id: val,
                      person_name: found?.name || val,
                      role_label: "Titular",
                      expires_at_br: "",
                      notes: "",
                    },
                  ]);
                  onSetPersonLinkAddSelect("");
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
                            onSetPersonLinkRows((prev) =>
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
                              onSetPersonLinkRows((prev) =>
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
                              onSetPersonLinkRows((prev) =>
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
                <Button type="button" variant="outline" size="sm" onClick={onClose}>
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
  );
};
