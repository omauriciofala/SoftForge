import React, { useEffect, useState } from "react";
import { IconFolderPlus, IconSticker } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import {
  useAddStickerFromFile,
  useCreateStickerPack,
  useStickerLibrary,
} from "@/features/conversa_inbox/conversaStickersApi";
import { withAuthMediaUrl } from "@/features/storage/types";

export interface ChatStickerSaveToPackTarget {
  storedFileId: string;
  mediaUrl: string;
  label?: string | null;
}

export interface ChatStickerSaveToPackModalProps {
  open: boolean;
  onClose: () => void;
  workspaceId: string;
  target: ChatStickerSaveToPackTarget | null;
  onSaved?: () => void;
}

export const ChatStickerSaveToPackModal: React.FC<ChatStickerSaveToPackModalProps> = ({
  open,
  onClose,
  workspaceId,
  target,
  onSaved,
}) => {
  const { data: library } = useStickerLibrary(workspaceId, open);
  const createPackMut = useCreateStickerPack(workspaceId);
  const addFromFileMut = useAddStickerFromFile(workspaceId);

  const packs = library?.packs || [];
  const [selectedPackId, setSelectedPackId] = useState<string>("");
  const [newPackName, setNewPackName] = useState("");
  const [label, setLabel] = useState("");
  const [keywords, setKeywords] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setLabel(target?.label || "");
    setKeywords("");
    setNewPackName("");
    if (packs.length > 0) {
      setSelectedPackId(packs[0].id);
    } else {
      setSelectedPackId("__new__");
    }
  }, [open, target, packs.length]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!target) return;
    setErrorMsg(null);
    try {
      let targetPackId = selectedPackId;
      if (targetPackId === "__new__" || !targetPackId) {
        const cleanName = newPackName.trim();
        if (!cleanName) {
          setErrorMsg("Informe o nome do novo pacote.");
          return;
        }
        const created = await createPackMut.mutateAsync({ name: cleanName });
        targetPackId = created.id;
      }

      await addFromFileMut.mutateAsync({
        packId: targetPackId,
        payload: {
          stored_file_id: target.storedFileId,
          label: label.trim() || null,
          keywords: keywords.trim() || null,
        },
      });
      onSaved?.();
      onClose();
    } catch {
      setErrorMsg("Não foi possível salvar a figurinha no pacote.");
    }
  };

  const saving = createPackMut.isPending || addFromFileMut.isPending;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Salvar figurinha em pacote"
      icon={<IconSticker size={18} className="text-primary" />}
      size="sm"
      footer={
        <div className="flex justify-end gap-2 w-full">
          <Button type="button" variant="outline" size="sm" onClick={onClose} disabled={saving}>
            Cancelar
          </Button>
          <Button
            type="submit"
            form="save-sticker-to-pack-form"
            size="sm"
            disabled={saving || !target}
            data-testid="confirm-save-sticker-to-pack-btn"
          >
            {saving ? "Salvando..." : "Salvar"}
          </Button>
        </div>
      }
    >
      <form id="save-sticker-to-pack-form" onSubmit={handleSubmit} className="space-y-3">
        {target && (
          <div className="flex items-center justify-center rounded-lg border border-border bg-muted/30 py-3">
            <img
              src={withAuthMediaUrl(target.mediaUrl)}
              alt={target.label || "Figurinha"}
              className="h-24 w-24 object-contain"
            />
          </div>
        )}

        {errorMsg && (
          <p role="alert" className="text-xs text-destructive">
            {errorMsg}
          </p>
        )}

        <div className="space-y-1">
          <label className="text-xs font-medium text-foreground">Pacote de destino</label>
          <select
            value={selectedPackId}
            onChange={(e) => setSelectedPackId(e.target.value)}
            aria-label="Pacote de destino"
            className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-xs shadow-2xs focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
          >
            {packs.map((pack) => (
              <option key={pack.id} value={pack.id}>
                {pack.name} ({pack.stickers_count})
              </option>
            ))}
            <option value="__new__">+ Criar novo pacote...</option>
          </select>
        </div>

        {(selectedPackId === "__new__" || packs.length === 0) && (
          <div className="space-y-1">
            <label className="text-xs font-medium text-foreground flex items-center gap-1">
              <IconFolderPlus size={13} className="text-primary" />
              <span>Nome do novo pacote</span>
            </label>
            <ClearableInput
              value={newPackName}
              onChange={(e) => setNewPackName(e.target.value)}
              onClear={() => setNewPackName("")}
              placeholder="Ex.: Figurinhas da Equipe"
              className="h-8 text-xs"
            />
          </div>
        )}

        <div className="space-y-1">
          <label className="text-xs font-medium text-foreground">Rótulo (opcional)</label>
          <ClearableInput
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            onClear={() => setLabel("")}
            placeholder="Ex.: Obrigado!"
            className="h-8 text-xs"
          />
        </div>

        <div className="space-y-1">
          <label className="text-xs font-medium text-foreground">
            Palavras-chave de busca (opcional)
          </label>
          <ClearableInput
            value={keywords}
            onChange={(e) => setKeywords(e.target.value)}
            onClear={() => setKeywords("")}
            placeholder="Ex.: agradecimento bom dia"
            className="h-8 text-xs"
          />
        </div>
      </form>
    </Modal>
  );
};
