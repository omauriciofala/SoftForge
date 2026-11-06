import React, { useEffect, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Badge } from "@/components/ui/badge";
import type { WhatsAppConversation, WhatsAppMessage } from "../types";
import {
  IconDownload,
  IconHeadphones,
  IconPhoto,
  IconPlayerPlay,
  IconVideo,
  IconX,
} from "@tabler/icons-react";

interface WhatsAppConversationMediaDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  workspaceId: string;
  instanceId: string;
  conversation: WhatsAppConversation | null;
}

type MediaFilter = "all" | "image" | "video" | "audio";

export const WhatsAppConversationMediaDrawer: React.FC<WhatsAppConversationMediaDrawerProps> = ({
  isOpen,
  onClose,
  workspaceId,
  instanceId,
  conversation,
}) => {
  const [mediaItems, setMediaItems] = useState<WhatsAppMessage[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [activeFilter, setActiveFilter] = useState<MediaFilter>("all");
  const [selectedImage, setSelectedImage] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen || !conversation || !workspaceId || !instanceId) return;

    const fetchMedia = async () => {
      setLoading(true);
      try {
        const queryParam = activeFilter !== "all" ? `?media_type=${activeFilter}` : "";
        const res = await AXIOS_INSTANCE.get<WhatsAppMessage[]>(
          `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instanceId}/conversations/${conversation.id}/media${queryParam}`
        );
        setMediaItems(res.data);
      } catch (err) {
        console.error("Erro ao carregar mídias da conversa:", err);
      } finally {
        setLoading(false);
      }
    };

    fetchMedia();
  }, [isOpen, conversation?.id, activeFilter, workspaceId, instanceId]);

  if (!isOpen || !conversation) return null;

  return (
    <>
      <div className="w-80 border-l border-border bg-card flex flex-col shrink-0 h-full animate-in slide-in-from-right duration-200">
        {/* Header da Gaveta */}
        <div className="p-3 border-b border-border flex items-center justify-between bg-muted/20">
          <div className="flex items-center space-x-2 truncate">
            <span className="font-bold text-xs text-foreground truncate">Mídias da Conversa</span>
            <Badge
              variant="outline"
              className="font-mono text-[11px] font-bold bg-emerald-500/10 text-emerald-600 border-emerald-500/30"
            >
              {conversation.code}
            </Badge>
          </div>
          <button
            onClick={onClose}
            className="text-muted-foreground hover:text-foreground p-1 rounded-md transition-colors"
          >
            <IconX className="h-4 w-4" />
          </button>
        </div>

        {/* Abas de Filtro */}
        <div className="flex border-b border-border p-1 bg-muted/10 text-xs">
          <button
            onClick={() => setActiveFilter("all")}
            className={`flex-1 py-1 px-2 rounded-md font-medium text-center transition-colors ${
              activeFilter === "all"
                ? "bg-background text-foreground shadow-xs"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            Todas
          </button>
          <button
            onClick={() => setActiveFilter("image")}
            className={`flex-1 py-1 px-2 rounded-md font-medium text-center transition-colors ${
              activeFilter === "image"
                ? "bg-background text-foreground shadow-xs"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            Fotos
          </button>
          <button
            onClick={() => setActiveFilter("video")}
            className={`flex-1 py-1 px-2 rounded-md font-medium text-center transition-colors ${
              activeFilter === "video"
                ? "bg-background text-foreground shadow-xs"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            Vídeos
          </button>
          <button
            onClick={() => setActiveFilter("audio")}
            className={`flex-1 py-1 px-2 rounded-md font-medium text-center transition-colors ${
              activeFilter === "audio"
                ? "bg-background text-foreground shadow-xs"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            Áudios
          </button>
        </div>

        {/* Lista / Grade de Mídias */}
        <div className="flex-1 overflow-y-auto p-3 space-y-3">
          {loading ? (
            <div className="text-center py-10 text-xs text-muted-foreground">
              Carregando mídias...
            </div>
          ) : mediaItems.length === 0 ? (
            <div className="text-center py-10 text-xs text-muted-foreground space-y-1">
              <p>Nenhuma mídia encontrada nesta conversa.</p>
              <p className="text-[11px] text-muted-foreground/80">
                Fotos, vídeos e áudios enviados ou recebidos no código <strong>{conversation.code}</strong> aparecerão aqui.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2">
              {mediaItems.map((item) => (
                <div
                  key={item.id}
                  className="group relative rounded-lg border border-border bg-muted/20 overflow-hidden flex flex-col shadow-2xs hover:border-emerald-500/50 transition-colors"
                >
                  {/* Thumbnail por tipo de mídia */}
                  {item.media_type === "image" ? (
                    <div
                      onClick={() => item.media_url && setSelectedImage(item.media_url)}
                      className="cursor-pointer aspect-square w-full bg-black/5 flex items-center justify-center overflow-hidden"
                    >
                      {item.media_url ? (
                        <img
                          src={item.media_url}
                          alt={item.caption || "Foto"}
                          className="h-full w-full object-cover group-hover:scale-105 transition-transform duration-200"
                        />
                      ) : (
                        <IconPhoto className="h-8 w-8 text-muted-foreground" />
                      )}
                    </div>
                  ) : item.media_type === "video" ? (
                    <div className="aspect-square w-full bg-black/80 flex items-center justify-center relative">
                      <IconVideo className="h-8 w-8 text-white/80" />
                      <div className="absolute inset-0 flex items-center justify-center bg-black/30 group-hover:bg-black/10 transition-colors">
                        <IconPlayerPlay className="h-6 w-6 text-white" />
                      </div>
                    </div>
                  ) : (
                    <div className="aspect-square w-full bg-emerald-500/10 flex flex-col items-center justify-center p-2 text-emerald-600">
                      <IconHeadphones className="h-8 w-8 mb-1" />
                      <span className="text-[10px] font-semibold">Áudio</span>
                    </div>
                  )}

                  {/* Informações e Botão de Download */}
                  <div className="p-1.5 flex items-center justify-between bg-card text-[10px] text-muted-foreground border-t border-border">
                    <span className="truncate">
                      {new Date(item.created_at).toLocaleDateString([], {
                        day: "2-digit",
                        month: "2-digit",
                      })}
                    </span>
                    {item.media_url && (
                      <a
                        href={item.media_url}
                        target="_blank"
                        rel="noreferrer"
                        download
                        className="text-muted-foreground hover:text-emerald-600 p-0.5 rounded transition-colors"
                        title="Baixar arquivo"
                      >
                        <IconDownload className="h-3 w-3" />
                      </a>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Lightbox Modal de Imagem */}
      {selectedImage && (
        <div
          onClick={() => setSelectedImage(null)}
          className="fixed inset-0 m-0 z-60 bg-black/80 backdrop-blur-xs flex items-center justify-center p-4 cursor-pointer"
        >
          <div className="relative max-w-3xl max-h-[90vh]" onClick={(e) => e.stopPropagation()}>
            <img
              src={selectedImage}
              alt="Ampliada"
              className="max-h-[85vh] w-auto rounded-xl shadow-2xl object-contain"
            />
            <div className="absolute top-2 right-2 flex space-x-2">
              <a
                href={selectedImage}
                target="_blank"
                rel="noreferrer"
                download
                className="bg-black/60 text-white p-2 rounded-full hover:bg-black/90 transition-colors"
                title="Baixar"
              >
                <IconDownload className="h-4 w-4" />
              </a>
              <button
                onClick={() => setSelectedImage(null)}
                className="bg-black/60 text-white p-2 rounded-full hover:bg-black/90 transition-colors"
                title="Fechar"
              >
                <IconX className="h-4 w-4" />
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
};
