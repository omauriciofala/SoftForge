import React, { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { IconSend, IconX } from "@tabler/icons-react";

interface WhatsAppMediaPreviewModalProps {
  isOpen: boolean;
  onClose: () => void;
  file: File | null;
  mediaType: "image" | "video" | "audio" | "document";
  previewUrl: string | null;
  conversationCode?: string | null;
  recipientPhone: string;
  onSend: (caption: string) => Promise<void>;
  sending: boolean;
}

export const WhatsAppMediaPreviewModal: React.FC<WhatsAppMediaPreviewModalProps> = ({
  isOpen,
  onClose,
  file,
  mediaType,
  previewUrl,
  conversationCode,
  recipientPhone,
  onSend,
  sending,
}) => {
  const [caption, setCaption] = useState<string>("");

  if (!isOpen || !file) return null;

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (sending) return;
    await onSend(caption);
    setCaption("");
  };

  const formatFileSize = (bytes: number): string => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  };

  return (
    <div className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-xs p-4 animate-in fade-in duration-200">
      <div className="bg-card border border-border rounded-2xl shadow-2xl max-w-lg w-full overflow-hidden flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="px-4 py-3 border-b border-border flex items-center justify-between bg-muted/30">
          <div className="flex items-center space-x-2">
            <span className="font-semibold text-sm text-foreground">
              Enviar {mediaType === "image" ? "Foto" : mediaType === "video" ? "Vídeo" : "Arquivo"}
            </span>
            {conversationCode && (
              <span className="font-mono text-xs px-2 py-0.5 rounded-md bg-emerald-500/10 text-emerald-600 font-bold border border-emerald-500/20">
                {conversationCode}
              </span>
            )}
          </div>
          <button
            onClick={onClose}
            disabled={sending}
            className="text-muted-foreground hover:text-foreground p-1 rounded-md transition-colors"
          >
            <IconX className="h-4 w-4" />
          </button>
        </div>

        {/* Preview do Arquivo */}
        <div className="p-4 flex-1 flex flex-col items-center justify-center bg-black/5 dark:bg-black/30 overflow-hidden">
          {previewUrl && mediaType === "image" && (
            <img
              src={previewUrl}
              alt="Preview"
              className="max-h-[340px] w-auto max-w-full rounded-xl object-contain shadow-md"
            />
          )}

          {previewUrl && mediaType === "video" && (
            <video
              src={previewUrl}
              controls
              className="max-h-[340px] w-auto max-w-full rounded-xl shadow-md bg-black"
            />
          )}

          <div className="mt-3 text-center">
            <p className="text-xs font-medium text-foreground truncate max-w-sm">{file.name}</p>
            <p className="text-[11px] text-muted-foreground">{formatFileSize(file.size)}</p>
          </div>
        </div>

        {/* Input de Legenda e Envio */}
        <form onSubmit={handleSend} className="p-4 border-t border-border bg-card space-y-3">
          <Input
            placeholder="Adicione uma legenda opcional..."
            value={caption}
            onChange={(e) => setCaption(e.target.value)}
            disabled={sending}
            className="text-xs h-10"
            autoFocus
          />

          <div className="flex items-center justify-between">
            <span className="text-[11px] text-muted-foreground">
              Para: <strong className="text-foreground">+{recipientPhone}</strong>
            </span>

            <div className="flex items-center space-x-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={onClose}
                disabled={sending}
                className="text-xs h-9"
              >
                Cancelar
              </Button>
              <Button
                type="submit"
                size="sm"
                disabled={sending}
                className="bg-emerald-600 hover:bg-emerald-700 text-white text-xs h-9 px-4 space-x-1"
              >
                <IconSend className="h-3.5 w-3.5 mr-1" />
                <span>{sending ? "Enviando..." : "Enviar Anexo"}</span>
              </Button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
};
