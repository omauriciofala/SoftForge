import React, { useEffect, useRef, useState } from "react";
import {
  IconCheck,
  IconEdit,
  IconPlus,
  IconSticker,
  IconTrash,
  IconUpload,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import {
  type ConversaStickerItem,
  type ConversaStickerPack,
  useCreateStickerPack,
  useDeleteSticker,
  useDeleteStickerPack,
  useStickerLibrary,
  useUpdateSticker,
  useUpdateStickerPack,
  useUploadStickersToPack,
} from "@/features/conversa_inbox/conversaStickersApi";
import { withAuthMediaUrl } from "@/features/storage/types";
import { cn } from "@/lib/utils";

export interface StickerPackManagerModalProps {
  open: boolean;
  onClose: () => void;
  workspaceId: string;
}

export const StickerPackManagerModal: React.FC<StickerPackManagerModalProps> = ({
  open,
  onClose,
  workspaceId,
}) => {
  const { data: library, isLoading } = useStickerLibrary(workspaceId, open);
  const createPackMut = useCreateStickerPack(workspaceId);
  const updatePackMut = useUpdateStickerPack(workspaceId);
  const deletePackMut = useDeleteStickerPack(workspaceId);
  const uploadStickersMut = useUploadStickersToPack(workspaceId);
  const updateStickerMut = useUpdateSticker(workspaceId);
  const deleteStickerMut = useDeleteSticker(workspaceId);

  const [selectedPackId, setSelectedPackId] = useState<string | null>(null);
  const [newPackName, setNewPackName] = useState("");
  const [renamingPackId, setRenamingPackId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [editingSticker, setEditingSticker] = useState<ConversaStickerItem | null>(null);
  const [stickerLabelDraft, setStickerLabelDraft] = useState("");
  const [stickerKeywordsDraft, setStickerKeywordsDraft] = useState("");
  const [stickerEmojisDraft, setStickerEmojisDraft] = useState("");
  const [dragActive, setDragActive] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const packs = library?.packs || [];

  useEffect(() => {
    if (!open) {
      setErrorMsg(null);
      setRenamingPackId(null);
      setEditingSticker(null);
      return;
    }
    if (packs.length > 0 && (!selectedPackId || !packs.some((p) => p.id === selectedPackId))) {
      setSelectedPackId(packs[0].id);
    } else if (packs.length === 0) {
      setSelectedPackId(null);
    }
  }, [open, packs, selectedPackId]);

  const activePack: ConversaStickerPack | null =
    packs.find((p) => p.id === selectedPackId) || null;

  const handleCreatePack = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = newPackName.trim();
    if (!clean || createPackMut.isPending) return;
    setErrorMsg(null);
    try {
      const created = await createPackMut.mutateAsync({ name: clean });
      setNewPackName("");
      setSelectedPackId(created.id);
    } catch {
      setErrorMsg("Não foi possível criar o pacote.");
    }
  };

  const handleSaveRenamePack = async (packId: string) => {
    const clean = renameDraft.trim();
    if (!clean) {
      setRenamingPackId(null);
      return;
    }
    setErrorMsg(null);
    try {
      await updatePackMut.mutateAsync({ packId, payload: { name: clean } });
      setRenamingPackId(null);
    } catch {
      setErrorMsg("Não foi possível renomear o pacote.");
    }
  };

  const handleDeletePack = async (pack: ConversaStickerPack) => {
    setErrorMsg(null);
    try {
      await deletePackMut.mutateAsync(pack.id);
      if (selectedPackId === pack.id) {
        setSelectedPackId(null);
      }
    } catch {
      setErrorMsg("Não foi possível excluir o pacote.");
    }
  };

  const handleUploadFiles = async (files: File[]) => {
    if (!activePack || files.length === 0) return;
    setErrorMsg(null);
    try {
      await uploadStickersMut.mutateAsync({ packId: activePack.id, files });
    } catch {
      setErrorMsg("Erro ao converter/enviar uma ou mais figurinhas. Use PNG, JPG, WebP ou GIF.");
    }
  };

  const handleOpenEditSticker = (st: ConversaStickerItem) => {
    setEditingSticker(st);
    setStickerLabelDraft(st.label || "");
    setStickerKeywordsDraft(st.keywords || "");
    setStickerEmojisDraft((st.emojis || []).join(" "));
  };

  const handleSaveStickerMeta = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingSticker) return;
    setErrorMsg(null);
    const parsedEmojis = stickerEmojisDraft
      .replace(/,/g, " ")
      .split(/\s+/)
      .map((t) => t.trim())
      .filter(Boolean);
    try {
      await updateStickerMut.mutateAsync({
        stickerId: editingSticker.id,
        payload: {
          label: stickerLabelDraft.trim() || null,
          keywords: stickerKeywordsDraft.trim() || null,
          emojis: parsedEmojis,
        },
      });
      setEditingSticker(null);
    } catch {
      setErrorMsg("Não foi possível atualizar os dados da figurinha.");
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Pacotes de Figurinhas"
      subtitle="Pacotes compartilhados do Workspace para usar em Grupos e Caixa de Entrada"
      icon={<IconSticker size={18} className="text-primary" />}
      size="lg"
      footer={
        <div className="flex items-center justify-between w-full">
          <span className="text-xs text-muted-foreground">
            PNG, JPG, WebP e GIF convertidos automaticamente para WebP 512×512.
          </span>
          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            Fechar
          </Button>
        </div>
      }
    >
      <div className="space-y-4">
        {errorMsg && (
          <div
            role="alert"
            className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive flex items-center justify-between"
          >
            <span>{errorMsg}</span>
            <button type="button" onClick={() => setErrorMsg(null)} aria-label="Fechar erro">
              <IconX size={14} />
            </button>
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-12 gap-4 min-h-[360px]">
          {/* Coluna Esquerda: Lista e Criação de Pacotes */}
          <div className="md:col-span-4 border border-border rounded-lg bg-muted/20 p-3 flex flex-col gap-3">
            <form onSubmit={handleCreatePack} className="flex items-center gap-1.5">
              <ClearableInput
                value={newPackName}
                onChange={(e) => setNewPackName(e.target.value)}
                onClear={() => setNewPackName("")}
                placeholder="Novo pacote..."
                aria-label="Nome do novo pacote"
                containerClassName="flex-1"
                className="h-8 text-xs"
              />
              <Button
                type="submit"
                size="sm"
                disabled={!newPackName.trim() || createPackMut.isPending}
                className="h-8 px-2.5 text-xs shrink-0"
                data-testid="create-sticker-pack-btn"
              >
                <IconPlus size={14} />
              </Button>
            </form>

            <div className="flex-1 space-y-1 overflow-y-auto max-h-[320px]">
              {isLoading ? (
                <div className="text-xs text-muted-foreground py-6 text-center">
                  Carregando pacotes...
                </div>
              ) : packs.length === 0 ? (
                <div className="text-xs text-muted-foreground py-6 text-center">
                  Nenhum pacote criado ainda. Crie o primeiro pacote acima.
                </div>
              ) : (
                packs.map((pack) => {
                  const isActive = pack.id === activePack?.id;
                  const isRenaming = renamingPackId === pack.id;
                  return (
                    <div
                      key={pack.id}
                      className={cn(
                        "group flex items-center gap-2 rounded-md px-2 py-1.5 text-xs border transition-colors",
                        isActive
                          ? "border-primary/40 bg-primary/10 text-foreground"
                          : "border-transparent hover:bg-muted text-muted-foreground hover:text-foreground"
                      )}
                    >
                      {isRenaming ? (
                        <div className="flex-1 flex items-center gap-1">
                          <input
                            type="text"
                            value={renameDraft}
                            onChange={(e) => setRenameDraft(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") {
                                e.preventDefault();
                                void handleSaveRenamePack(pack.id);
                              } else if (e.key === "Escape") {
                                setRenamingPackId(null);
                              }
                            }}
                            autoFocus
                            className="flex-1 h-7 rounded border border-input bg-background px-2 text-xs"
                          />
                          <button
                            type="button"
                            onClick={() => void handleSaveRenamePack(pack.id)}
                            className="p-1 text-primary hover:bg-muted rounded"
                            aria-label="Salvar"
                          >
                            <IconCheck size={13} />
                          </button>
                        </div>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={() => setSelectedPackId(pack.id)}
                            className="flex-1 flex items-center gap-2 text-left min-w-0"
                          >
                            <div className="h-7 w-7 rounded bg-background border border-border flex items-center justify-center shrink-0 overflow-hidden">
                              {pack.cover_media_url ? (
                                <img
                                  src={withAuthMediaUrl(pack.cover_media_url)}
                                  alt={pack.name}
                                  className="h-6 w-6 object-contain"
                                />
                              ) : (
                                <IconSticker size={14} className="text-muted-foreground" />
                              )}
                            </div>
                            <div className="min-w-0 flex-1">
                              <div className="font-medium truncate">{pack.name}</div>
                              <div className="text-[10px] text-muted-foreground">
                                {pack.stickers_count}{" "}
                                {pack.stickers_count === 1 ? "figurinha" : "figurinhas"}
                              </div>
                            </div>
                          </button>
                          <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity">
                            <button
                              type="button"
                              onClick={() => {
                                setRenamingPackId(pack.id);
                                setRenameDraft(pack.name);
                              }}
                              title="Renomear pacote"
                              aria-label="Renomear pacote"
                              className="p-1 rounded hover:bg-background text-muted-foreground hover:text-foreground"
                            >
                              <IconEdit size={13} />
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleDeletePack(pack)}
                              title="Excluir pacote"
                              aria-label="Excluir pacote"
                              className="p-1 rounded hover:bg-background text-muted-foreground hover:text-destructive"
                            >
                              <IconTrash size={13} />
                            </button>
                          </div>
                        </>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          </div>

          {/* Coluna Direita: Upload e Grade de Figurinhas do Pacote */}
          <div className="md:col-span-8 border border-border rounded-lg p-3 flex flex-col gap-3">
            {!activePack ? (
              <div className="flex-1 flex flex-col items-center justify-center text-center text-xs text-muted-foreground py-12">
                <IconSticker size={32} className="mb-2 opacity-50" />
                Selecione ou crie um pacote à esquerda para adicionar figurinhas.
              </div>
            ) : (
              <>
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept="image/png,image/jpeg,image/webp,image/gif"
                  onChange={(e) => {
                    const selected = Array.from(e.target.files || []);
                    e.target.value = "";
                    void handleUploadFiles(selected);
                  }}
                  className="hidden"
                />

                <div
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragActive(true);
                  }}
                  onDragLeave={() => setDragActive(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragActive(false);
                    const dropped = Array.from(e.dataTransfer.files || []);
                    void handleUploadFiles(dropped);
                  }}
                  className={cn(
                    "rounded-lg border-2 border-dashed px-4 py-3 flex flex-wrap items-center justify-between gap-2 transition-colors",
                    dragActive
                      ? "border-primary bg-primary/5"
                      : "border-border bg-muted/20"
                  )}
                >
                  <div className="text-xs">
                    <div className="font-medium text-foreground">{activePack.name}</div>
                    <div className="text-[11px] text-muted-foreground">
                      Arraste imagens/GIFs aqui ou clique para enviar em lote.
                    </div>
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    disabled={uploadStickersMut.isPending}
                    onClick={() => fileInputRef.current?.click()}
                    data-testid="upload-stickers-btn"
                    className="h-8 text-xs gap-1.5"
                  >
                    <IconUpload size={14} />
                    <span>
                      {uploadStickersMut.isPending ? "Convertendo..." : "Adicionar figurinhas"}
                    </span>
                  </Button>
                </div>

                {editingSticker && (
                  <form
                    onSubmit={handleSaveStickerMeta}
                    className="rounded-lg border border-primary/30 bg-primary/5 p-2.5 space-y-2"
                  >
                    <div className="flex items-center justify-between text-xs font-medium">
                      <span>Editar metadados da figurinha</span>
                      <button
                        type="button"
                        onClick={() => setEditingSticker(null)}
                        className="text-muted-foreground hover:text-foreground"
                      >
                        <IconX size={14} />
                      </button>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                      <ClearableInput
                        value={stickerLabelDraft}
                        onChange={(e) => setStickerLabelDraft(e.target.value)}
                        onClear={() => setStickerLabelDraft("")}
                        placeholder="Rótulo (ex.: Bom dia)"
                        className="h-8 text-xs"
                      />
                      <ClearableInput
                        value={stickerEmojisDraft}
                        onChange={(e) => setStickerEmojisDraft(e.target.value)}
                        onClear={() => setStickerEmojisDraft("")}
                        placeholder="Emojis (ex.: 👋 ☀️)"
                        className="h-8 text-xs"
                      />
                      <ClearableInput
                        value={stickerKeywordsDraft}
                        onChange={(e) => setStickerKeywordsDraft(e.target.value)}
                        onClear={() => setStickerKeywordsDraft("")}
                        placeholder="Palavras-chave"
                        className="h-8 text-xs"
                      />
                    </div>
                    <div className="flex justify-end gap-1.5">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => setEditingSticker(null)}
                        className="h-7 text-xs"
                      >
                        Cancelar
                      </Button>
                      <Button
                        type="submit"
                        size="sm"
                        disabled={updateStickerMut.isPending}
                        className="h-7 text-xs"
                      >
                        Salvar
                      </Button>
                    </div>
                  </form>
                )}

                {activePack.stickers.length === 0 ? (
                  <div className="flex-1 flex items-center justify-center text-xs text-muted-foreground py-10">
                    Nenhuma figurinha neste pacote ainda.
                  </div>
                ) : (
                  <div className="grid grid-cols-4 sm:grid-cols-5 gap-2.5 overflow-y-auto max-h-[260px] pr-1">
                    {activePack.stickers.map((st) => (
                      <div
                        key={st.id}
                        className="group relative rounded-lg border border-border bg-muted/20 p-2 flex flex-col items-center gap-1"
                      >
                        <img
                          src={withAuthMediaUrl(st.media_url)}
                          alt={st.label || st.filename}
                          className="h-16 w-16 object-contain"
                        />
                        <span className="text-[10px] text-muted-foreground truncate w-full text-center">
                          {st.label || st.filename}
                        </span>
                        <div className="absolute top-1 right-1 flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity">
                          <button
                            type="button"
                            onClick={() => handleOpenEditSticker(st)}
                            title="Editar rótulo e busca"
                            aria-label="Editar figurinha"
                            className="h-5 w-5 rounded bg-card border border-border text-muted-foreground hover:text-foreground flex items-center justify-center shadow-2xs"
                          >
                            <IconEdit size={11} />
                          </button>
                          <button
                            type="button"
                            onClick={() => void deleteStickerMut.mutateAsync(st.id)}
                            title="Remover do pacote"
                            aria-label="Excluir figurinha"
                            className="h-5 w-5 rounded bg-card border border-border text-muted-foreground hover:text-destructive flex items-center justify-center shadow-2xs"
                          >
                            <IconTrash size={11} />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      </div>
    </Modal>
  );
};
