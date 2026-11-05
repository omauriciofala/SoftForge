import React, { useEffect, useMemo, useRef, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type {
  ConversationSummary,
  WhatsAppConversation,
  WhatsAppInstance,
  WhatsAppMediaSendRequest,
  WhatsAppMessage,
} from "../types";
import { WhatsAppConversationMediaDrawer } from "./WhatsAppConversationMediaDrawer";
import { WhatsAppMediaPreviewModal } from "./WhatsAppMediaPreviewModal";
import {
  IconAlertCircle,
  IconCheck,
  IconChecks,
  IconClock,
  IconDownload,
  IconHeadphones,
  IconMessagePlus,
  IconMicrophone,
  IconPaperclip,
  IconPhone,
  IconPhoto,
  IconQrcode,
  IconRefresh,
  IconSearch,
  IconSend,
  IconTrash,
  IconUser,
  IconX,
} from "@tabler/icons-react";

interface WhatsAppChatTabProps {
  instances: WhatsAppInstance[];
  workspaceId: string;
  selectedInstanceId: string | null;
  onSelectInstance: (id: string) => void;
  onGoToConnect: (instance: WhatsAppInstance) => void;
  onRefreshInstances?: () => void;
}

export const WhatsAppChatTab: React.FC<WhatsAppChatTabProps> = ({
  instances,
  workspaceId,
  selectedInstanceId,
  onSelectInstance,
  onGoToConnect,
  onRefreshInstances,
}) => {
  const [messages, setMessages] = useState<WhatsAppMessage[]>([]);
  const [conversationsList, setConversationsList] = useState<WhatsAppConversation[]>([]);
  const [loadingMessages, setLoadingMessages] = useState<boolean>(false);
  const [sending, setSending] = useState<boolean>(false);
  const [inputText, setInputText] = useState<string>("");

  // Conversa ativa selecionada (número de telefone)
  const [activePhone, setActivePhone] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [isStartingNewChat, setIsStartingNewChat] = useState<boolean>(false);
  const [newChatPhone, setNewChatPhone] = useState<string>("");

  // Gaveta lateral de mídias da conversa
  const [isMediaDrawerOpen, setIsMediaDrawerOpen] = useState<boolean>(false);

  // Modal de preview de foto/vídeo antes do envio
  const [previewModalOpen, setPreviewModalOpen] = useState<boolean>(false);
  const [previewFile, setPreviewFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewMediaType, setPreviewMediaType] = useState<"image" | "video" | "audio" | "document">("image");

  // Gravação de Áudio (Nota de Voz PTT nativa)
  const [isRecording, setIsRecording] = useState<boolean>(false);
  const [recordingSeconds, setRecordingSeconds] = useState<number>(0);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const recordingTimerRef = useRef<any>(null);

  // Lightbox para imagens no chat
  const [zoomImageUrl, setZoomImageUrl] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const chatContainerRef = useRef<HTMLDivElement>(null);

  // Instância selecionada atualmente
  const activeInstance = useMemo(() => {
    if (!instances.length) return null;
    if (selectedInstanceId) {
      return instances.find((i) => i.id === selectedInstanceId) || instances[0];
    }
    const connected = instances.find((i) => i.status === "connected");
    return connected || instances[0];
  }, [instances, selectedInstanceId]);

  const normalizePhone = (p: string | null | undefined) => (p || "").replace(/\D/g, "");

  // Busca histórico de conversas (#xxxx) e mensagens
  const fetchData = async (silent = false) => {
    if (!activeInstance || !workspaceId) return;
    if (!silent) setLoadingMessages(true);

    try {
      const [msgRes, convRes] = await Promise.allSettled([
        AXIOS_INSTANCE.get<WhatsAppMessage[]>(
          `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${activeInstance.id}/messages`
        ),
        AXIOS_INSTANCE.get<WhatsAppConversation[]>(
          `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${activeInstance.id}/conversations`
        ),
      ]);

      if (msgRes.status === "fulfilled") {
        setMessages(msgRes.value.data);
      }
      if (convRes.status === "fulfilled") {
        setConversationsList(convRes.value.data);
      }
    } catch (err) {
      console.error("Erro ao carregar dados do WhatsApp:", err);
    } finally {
      if (!silent) setLoadingMessages(false);
    }
  };

  useEffect(() => {
    if (activeInstance) {
      fetchData(false);
    }
  }, [activeInstance?.id, workspaceId]);

  // Polling a cada 2s para sincronizar mensagens
  useEffect(() => {
    if (!activeInstance || !workspaceId) return;

    const interval = setInterval(() => {
      fetchData(true);
    }, 2000);

    return () => clearInterval(interval);
  }, [activeInstance?.id, workspaceId]);

  // Polling a cada 5s para sincronizar status da instância
  useEffect(() => {
    if (!onRefreshInstances) return;

    const interval = setInterval(() => {
      onRefreshInstances();
    }, 5000);

    return () => clearInterval(interval);
  }, [onRefreshInstances]);

  // Mapa de conversas por telefone normalizado
  const conversationCodeMap = useMemo(() => {
    const map = new Map<string, WhatsAppConversation>();
    for (const c of conversationsList) {
      map.set(normalizePhone(c.contact_phone), c);
    }
    return map;
  }, [conversationsList]);

  // Agrupa mensagens por número de contato
  const conversations = useMemo<ConversationSummary[]>(() => {
    const map = new Map<string, WhatsAppMessage>();

    const sorted = [...messages].sort(
      (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
    );

    for (const msg of sorted) {
      if ((msg.content === "[Text]" || msg.content === "[text]") && !msg.media_url) {
        continue;
      }
      const rawPhone = msg.direction === "outbound" ? msg.to_phone : msg.from_phone;
      const contactPhone = normalizePhone(rawPhone);
      if (contactPhone && !map.has(contactPhone)) {
        map.set(contactPhone, msg);
      }
    }

    // Inclui conversas da instância
    for (const conv of conversationsList) {
      const phone = normalizePhone(conv.contact_phone);
      if (phone && !map.has(phone)) {
        map.set(phone, {
          id: conv.id,
          workspace_id: conv.workspace_id,
          instance_id: conv.instance_id,
          direction: "inbound",
          to_phone: "system",
          from_phone: phone,
          content: "Conversa iniciada",
          status: "delivered",
          error_message: null,
          created_at: conv.created_at,
          conversation_id: conv.id,
          conversation_code: conv.code,
        });
      }
    }

    const result: ConversationSummary[] = [];
    map.forEach((lastMsg, phone) => {
      result.push({
        phone,
        lastMessage: lastMsg,
        conversation: conversationCodeMap.get(phone),
      });
    });

    return result;
  }, [messages, conversationsList, conversationCodeMap]);

  // Seleciona a primeira conversa por padrão
  useEffect(() => {
    if (!activePhone && conversations.length > 0) {
      setActivePhone(conversations[0].phone);
    }
  }, [conversations, activePhone]);

  // Objeto de conversa ativa (#xxxx)
  const activeConversation = useMemo(() => {
    if (!activePhone) return null;
    const norm = normalizePhone(activePhone);
    return conversationCodeMap.get(norm) || null;
  }, [activePhone, conversationCodeMap]);

  // Mensagens filtradas para a conversa ativa
  const activeConversationMessages = useMemo(() => {
    if (!activePhone) return [];
    const normActive = normalizePhone(activePhone);
    return messages
      .filter((m) => {
        // Ignora mensagens fantasmas legadas com conteúdo "[Text]" sem mídia
        if (
          (m.content === "[Text]" || m.content === "[text]") &&
          !m.media_url &&
          !m.media_type?.match(/^(image|video|audio|document)$/)
        ) {
          return false;
        }
        const normTo = normalizePhone(m.to_phone);
        const normFrom = normalizePhone(m.from_phone);
        return normTo === normActive || normFrom === normActive;
      })
      .sort((a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime());
  }, [messages, activePhone]);

  // Rola para a mensagem mais recente
  useEffect(() => {
    if (chatContainerRef.current) {
      chatContainerRef.current.scrollTop = chatContainerRef.current.scrollHeight;
    }
  }, [activeConversationMessages.length]);

  // Envio de Mensagem de Texto
  const handleSendMessage = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!inputText.trim() || !activePhone || !activeInstance || sending) return;

    const textToSend = inputText.trim();
    setInputText("");
    setSending(true);

    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${activeInstance.id}/messages`,
        {
          to_phone: normalizePhone(activePhone),
          content: textToSend,
        }
      );
      await fetchData(true);
    } catch (err: any) {
      console.error("Erro ao enviar mensagem no WhatsApp:", err);
      setInputText(textToSend);
      const detail =
        err?.response?.data?.message ||
        err?.response?.data?.error ||
        err?.message ||
        "Falha ao enviar mensagem";
      alert(`Não foi possível enviar a mensagem: ${detail}`);
    } finally {
      setSending(false);
    }
  };

  // Envio de Anexo de Mídia (Foto, Vídeo, Áudio ou Documento)
  const handleSendMedia = async (
    mediaType: "image" | "video" | "audio" | "document",
    mediaData: string,
    filename: string,
    caption?: string,
    isVoiceNote = false
  ) => {
    if (!activePhone || !activeInstance) return;

    setSending(true);
    try {
      const payload: WhatsAppMediaSendRequest = {
        to_phone: normalizePhone(activePhone),
        media_type: mediaType,
        media_data: mediaData,
        filename,
        caption,
        is_voice_note: isVoiceNote,
      };

      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${activeInstance.id}/messages/media`,
        payload
      );
      await fetchData(true);
    } catch (err: any) {
      console.error("Erro ao enviar mídia no WhatsApp:", err);
      const detail =
        err?.response?.data?.message ||
        err?.response?.data?.error ||
        err?.message ||
        "Falha ao enviar arquivo";
      alert(`Erro no envio de mídia: ${detail}`);
    } finally {
      setSending(false);
    }
  };

  // Manipulação de seleção de arquivo
  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    const mime = file.type;
    let type: "image" | "video" | "audio" | "document" = "document";
    if (mime.startsWith("image/")) type = "image";
    else if (mime.startsWith("video/")) type = "video";
    else if (mime.startsWith("audio/")) type = "audio";

    setPreviewFile(file);
    setPreviewMediaType(type);

    const objectUrl = URL.createObjectURL(file);
    setPreviewUrl(objectUrl);

    if (type === "image" || type === "video") {
      setPreviewModalOpen(true);
    } else {
      const reader = new FileReader();
      reader.onload = () => {
        if (typeof reader.result === "string") {
          handleSendMedia(type, reader.result, file.name, undefined, type === "audio");
        }
      };
      reader.readAsDataURL(file);
    }

    e.target.value = "";
  };

  // Confirmação do modal de preview
  const handleConfirmMediaSend = async (caption: string) => {
    if (!previewFile) return;

    const reader = new FileReader();
    reader.onload = async () => {
      if (typeof reader.result === "string") {
        await handleSendMedia(
          previewMediaType,
          reader.result,
          previewFile.name,
          caption,
          previewMediaType === "audio"
        );
        setPreviewModalOpen(false);
        setPreviewFile(null);
        if (previewUrl) URL.revokeObjectURL(previewUrl);
        setPreviewUrl(null);
      }
    };
    reader.readAsDataURL(previewFile);
  };

  // Gravação de Microfone (Nota de Voz WhatsApp PTT)
  const startRecording = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      audioChunksRef.current = [];

      let mimeType = "audio/ogg; codecs=opus";
      if (!MediaRecorder.isTypeSupported(mimeType)) {
        mimeType = "audio/webm; codecs=opus";
        if (!MediaRecorder.isTypeSupported(mimeType)) {
          mimeType = "";
        }
      }

      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);

      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) {
          audioChunksRef.current.push(e.data);
        }
      };

      recorder.start(100);
      mediaRecorderRef.current = recorder;
      setIsRecording(true);
      setRecordingSeconds(0);

      recordingTimerRef.current = setInterval(() => {
        setRecordingSeconds((prev) => prev + 1);
      }, 1000);
    } catch (err: any) {
      console.error("Erro ao acessar microfone:", err);
      alert("Não foi possível acessar o microfone. Verifique as permissões do navegador.");
    }
  };

  const cancelRecording = () => {
    if (recordingTimerRef.current) clearInterval(recordingTimerRef.current);
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      mediaRecorderRef.current.stop();
      mediaRecorderRef.current.stream.getTracks().forEach((t) => t.stop());
    }
    setIsRecording(false);
    setRecordingSeconds(0);
    audioChunksRef.current = [];
  };

  const stopAndSendRecording = () => {
    if (!mediaRecorderRef.current) return;
    if (recordingTimerRef.current) clearInterval(recordingTimerRef.current);

    const recorder = mediaRecorderRef.current;
    recorder.onstop = () => {
      const mime = recorder.mimeType || "audio/ogg";
      const audioBlob = new Blob(audioChunksRef.current, { type: mime });
      recorder.stream.getTracks().forEach((t) => t.stop());

      const reader = new FileReader();
      reader.onload = async () => {
        if (typeof reader.result === "string") {
          await handleSendMedia(
            "audio",
            reader.result,
            `ptt_${Date.now()}.ogg`,
            undefined,
            true
          );
        }
      };
      reader.readAsDataURL(audioBlob);

      setIsRecording(false);
      setRecordingSeconds(0);
      audioChunksRef.current = [];
    };

    recorder.stop();
  };

  const formatTimer = (sec: number) => {
    const mins = Math.floor(sec / 60);
    const s = sec % 60;
    return `${mins.toString().padStart(2, "0")}:${s.toString().padStart(2, "0")}`;
  };

  const handleStartNewChat = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = newChatPhone.replace(/\D/g, "");
    if (cleaned.length < 8) return;

    setActivePhone(cleaned);
    setNewChatPhone("");
    setIsStartingNewChat(false);
  };

  const filteredConversations = conversations.filter((c) =>
    c.phone.toLowerCase().includes(searchQuery.toLowerCase()) ||
    c.conversation?.code?.toLowerCase().includes(searchQuery.toLowerCase())
  );

  if (!activeInstance) {
    return (
      <Card className="p-12 text-center border-dashed">
        <p className="text-muted-foreground text-sm">
          Nenhuma instância de WhatsApp disponível neste workspace.
        </p>
      </Card>
    );
  }

  return (
    <div className="flex flex-col h-[calc(100vh-185px)] min-h-[550px] bg-card border border-border rounded-xl shadow-sm overflow-hidden relative">
      {/* Top Bar da Aba de Chat */}
      <div className="flex flex-wrap items-center justify-between px-4 py-2.5 bg-muted/30 border-b border-border text-xs gap-2">
        <div className="flex items-center space-x-2">
          <span className="text-muted-foreground font-medium">Instância:</span>
          <select
            value={activeInstance.id}
            onChange={(e) => onSelectInstance(e.target.value)}
            className="h-8 px-2.5 bg-background border border-border rounded-md text-xs font-semibold text-foreground focus:outline-none focus:ring-1 focus:ring-emerald-500"
          >
            {instances.map((inst) => (
              <option key={inst.id} value={inst.id}>
                {inst.name} {inst.status === "connected" ? "🟢 (Conectado)" : "⚪ (Desconectado)"}
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center space-x-3">
          {activeInstance.status === "connected" ? (
            <div className="flex items-center space-x-1.5 text-emerald-600 font-medium">
              <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
              <span>Conectado ({activeInstance.phone_number ? `+${activeInstance.phone_number}` : "Online"})</span>
            </div>
          ) : (
            <div className="flex items-center space-x-2">
              <span className="text-muted-foreground">Instância desconectada</span>
              <Button
                size="sm"
                variant="outline"
                className="h-7 text-xs text-emerald-600 border-emerald-500/30 hover:bg-emerald-50 dark:hover:bg-emerald-950/20"
                onClick={() => onGoToConnect(activeInstance)}
              >
                <IconQrcode className="h-3.5 w-3.5 mr-1" />
                Conectar QR Code
              </Button>
            </div>
          )}

          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              fetchData(false);
              onRefreshInstances?.();
            }}
            className="h-7 px-2 text-xs"
            title="Recarregar mensagens e status"
          >
            <IconRefresh className={`h-3.5 w-3.5 ${loadingMessages ? "animate-spin" : ""}`} />
          </Button>
        </div>
      </div>

      {/* Janela Principal Dividida */}
      <div className="flex flex-1 overflow-hidden">
        {/* Sidebar de Contatos / Conversas (Esquerda) */}
        <div className="w-80 border-r border-border flex flex-col bg-muted/10 shrink-0">
          <div className="p-3 border-b border-border space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                Conversas
              </span>
              <Button
                size="sm"
                variant="outline"
                onClick={() => setIsStartingNewChat(!isStartingNewChat)}
                className="h-7 text-xs space-x-1 text-emerald-600 hover:text-emerald-700 hover:bg-emerald-50 dark:hover:bg-emerald-950/30"
              >
                <IconMessagePlus className="h-3.5 w-3.5" />
                <span>Nova</span>
              </Button>
            </div>

            {isStartingNewChat && (
              <form onSubmit={handleStartNewChat} className="space-y-1.5 pt-1 animate-in fade-in duration-150">
                <Input
                  placeholder="Número (Ex: 5511999998888)"
                  value={newChatPhone}
                  onChange={(e) => setNewChatPhone(e.target.value)}
                  className="h-8 text-xs"
                  autoFocus
                />
                <div className="flex justify-end space-x-1">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-6 text-[11px]"
                    onClick={() => setIsStartingNewChat(false)}
                  >
                    Cancelar
                  </Button>
                  <Button
                    type="submit"
                    size="sm"
                    className="h-6 text-[11px] bg-emerald-600 hover:bg-emerald-700 text-white"
                  >
                    Iniciar Chat
                  </Button>
                </div>
              </form>
            )}

            <div className="relative">
              <IconSearch className="h-3.5 w-3.5 absolute left-2.5 top-2.5 text-muted-foreground" />
              <Input
                placeholder="Buscar por telefone ou #ID..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="h-8 pl-8 text-xs bg-background"
              />
            </div>
          </div>

          {/* Lista de Conversas com Badge #XXXX */}
          <div className="flex-1 overflow-y-auto divide-y divide-border/40">
            {filteredConversations.length === 0 ? (
              <div className="p-6 text-center text-xs text-muted-foreground space-y-1">
                <p>Nenhuma conversa encontrada.</p>
                <p className="text-[11px]">
                  Clique em <strong>+ Nova</strong> para iniciar um atendimento.
                </p>
              </div>
            ) : (
              filteredConversations.map((conv) => {
                const isSelected = activePhone === conv.phone;
                const isOutbound = conv.lastMessage.direction === "outbound";
                const convCode = conv.conversation?.code || conv.lastMessage.conversation_code;
                const mediaType = conv.lastMessage.media_type;

                return (
                  <button
                    key={conv.phone}
                    onClick={() => setActivePhone(conv.phone)}
                    className={`w-full text-left p-3 flex items-start space-x-3 transition-colors ${
                      isSelected
                        ? "bg-emerald-500/10 border-l-4 border-emerald-600"
                        : "hover:bg-muted/40"
                    }`}
                  >
                    <div className="h-9 w-9 rounded-full bg-emerald-600/10 text-emerald-600 flex items-center justify-center shrink-0 font-bold text-xs">
                      <IconUser className="h-4 w-4" />
                    </div>
                    <div className="flex-1 min-w-0 space-y-0.5">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center space-x-1.5 truncate">
                          <span className="font-semibold text-xs text-foreground truncate">
                            +{conv.phone}
                          </span>
                          {convCode && (
                            <span className="font-mono text-[10px] font-bold px-1.5 py-0.2 rounded bg-emerald-500/10 text-emerald-600 border border-emerald-500/20">
                              {convCode}
                            </span>
                          )}
                        </div>
                        <span className="text-[10px] text-muted-foreground whitespace-nowrap ml-1">
                          {new Date(conv.lastMessage.created_at).toLocaleTimeString([], {
                            hour: "2-digit",
                            minute: "2-digit",
                          })}
                        </span>
                      </div>
                      <p className="text-[11px] text-muted-foreground truncate flex items-center space-x-1">
                        {isOutbound && (
                          <span className="text-emerald-500 text-[10px]">Você: </span>
                        )}
                        {conv.lastMessage.status === "failed" && (
                          <span className="text-rose-500 text-[10px] font-semibold">(Falhou) </span>
                        )}
                        {mediaType === "image" && <span>📷 Foto</span>}
                        {mediaType === "video" && <span>🎥 Vídeo</span>}
                        {mediaType === "audio" && <span>🎙️ Áudio</span>}
                        {mediaType === "document" && <span>📄 Documento</span>}
                        {(!mediaType || mediaType === "text") && (
                          <span>{conv.lastMessage.content}</span>
                        )}
                      </p>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Janela de Conversa Ativa (Centro) */}
        {activePhone ? (
          <div className="flex-1 flex flex-col bg-background overflow-hidden">
            {/* Header da Conversa com Código #XXXX e Ações */}
            <div className="px-4 py-3 border-b border-border bg-card flex items-center justify-between shrink-0">
              <div className="flex items-center space-x-3">
                <div className="h-9 w-9 rounded-full bg-emerald-600 text-white flex items-center justify-center font-bold text-xs shadow-sm">
                  <IconPhone className="h-4 w-4" />
                </div>
                <div>
                  <div className="flex items-center space-x-2">
                    <h4 className="font-bold text-sm text-foreground">+{activePhone}</h4>
                    {activeConversation?.code && (
                      <Badge
                        variant="outline"
                        className="font-mono text-xs font-bold bg-emerald-500/10 text-emerald-600 border-emerald-500/30"
                      >
                        {activeConversation.code}
                      </Badge>
                    )}
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    Conversa permanente vinculada aos anexos
                  </p>
                </div>
              </div>

              <div className="flex items-center space-x-2">
                <Button
                  size="sm"
                  variant={isMediaDrawerOpen ? "secondary" : "outline"}
                  onClick={() => setIsMediaDrawerOpen(!isMediaDrawerOpen)}
                  className="h-8 text-xs space-x-1"
                  title="Ver fotos, vídeos e áudios desta conversa"
                >
                  <IconPhoto className="h-3.5 w-3.5 mr-1" />
                  <span>Mídias {activeConversation?.code ? activeConversation.code : ""}</span>
                </Button>

                <Badge variant="outline" className="text-xs text-muted-foreground">
                  {activeConversationMessages.length} msg
                </Badge>
              </div>
            </div>

            {/* Balões de Mensagem (Timeline) */}
            <div
              ref={chatContainerRef}
              className="flex-1 p-4 overflow-y-auto space-y-3 bg-muted/5 dark:bg-muted/10"
            >
              {activeConversationMessages.length === 0 ? (
                <div className="h-full flex flex-col items-center justify-center text-center p-6 text-muted-foreground">
                  <p className="text-xs">Inicie a conversa enviando uma mensagem ou mídia abaixo.</p>
                </div>
              ) : (
                activeConversationMessages.map((msg) => {
                  const isOutbound = msg.direction === "outbound";
                  const isFailed = msg.status === "failed";
                  const isImage = msg.media_type === "image";
                  const isVideo = msg.media_type === "video";
                  const isAudio = msg.media_type === "audio";
                  const isDocument = msg.media_type === "document";

                  return (
                    <div
                      key={msg.id}
                      className={`flex flex-col ${isOutbound ? "items-end" : "items-start"}`}
                    >
                      <div
                        className={`max-w-[75%] rounded-2xl p-2.5 shadow-sm text-xs leading-relaxed space-y-1.5 ${
                          isOutbound
                            ? isFailed
                              ? "bg-rose-600/90 text-white rounded-br-xs border border-rose-500/50"
                              : "bg-emerald-600 text-white rounded-br-xs"
                            : "bg-card border border-border text-foreground rounded-bl-xs"
                        }`}
                      >
                        {/* Imagem */}
                        {isImage && (
                          <div className="overflow-hidden rounded-xl bg-black/10">
                            {msg.media_url ? (
                              <img
                                src={msg.media_url}
                                alt={msg.caption || "Imagem"}
                                onClick={() => setZoomImageUrl(msg.media_url || null)}
                                className="max-h-64 w-auto rounded-xl object-contain cursor-pointer hover:opacity-95 transition-opacity"
                              />
                            ) : (
                              <div className="p-4 text-center">📷 Foto</div>
                            )}
                          </div>
                        )}

                        {/* Vídeo */}
                        {isVideo && (
                          <div className="overflow-hidden rounded-xl bg-black">
                            {msg.media_url ? (
                              <video
                                src={msg.media_url}
                                controls
                                className="max-h-64 w-full rounded-xl"
                              />
                            ) : (
                              <div className="p-4 text-center">🎥 Vídeo</div>
                            )}
                          </div>
                        )}

                        {/* Áudio (Nota de Voz PTT ou arquivo) */}
                        {isAudio && (
                          <div className="flex items-center space-x-2 py-1 px-2 rounded-lg bg-black/10 dark:bg-black/20 min-w-[220px]">
                            <div className="h-8 w-8 rounded-full bg-white/20 flex items-center justify-center shrink-0">
                              <IconHeadphones className="h-4 w-4" />
                            </div>
                            <div className="flex-1">
                              {msg.media_url ? (
                                <audio src={msg.media_url} controls className="w-full h-8" />
                              ) : (
                                <span className="text-[11px]">🎙️ Mensagem de voz</span>
                              )}
                            </div>
                          </div>
                        )}

                        {/* Documento */}
                        {isDocument && (
                          <div className="flex items-center space-x-2 py-1 px-2 rounded-lg bg-black/10">
                            <span className="font-semibold text-xs truncate">
                              📄 {msg.media_filename || "Documento"}
                            </span>
                            {msg.media_url && (
                              <a
                                href={msg.media_url}
                                target="_blank"
                                rel="noreferrer"
                                download
                                className="p-1 hover:opacity-80 transition-opacity"
                              >
                                <IconDownload className="h-4 w-4" />
                              </a>
                            )}
                          </div>
                        )}

                        {/* Texto ou Legenda */}
                        {(!isImage && !isVideo && !isAudio && !isDocument) && (
                          <p className="whitespace-pre-wrap break-words">{msg.content}</p>
                        )}
                        {(isImage || isVideo) && msg.caption && (
                          <p className="whitespace-pre-wrap break-words text-[11px] font-medium pt-0.5">
                            {msg.caption}
                          </p>
                        )}

                        {/* Rodapé do Balão com Hora e Status */}
                        <div
                          className={`flex items-center justify-end space-x-1 text-[10px] ${
                            isOutbound ? "text-emerald-100" : "text-muted-foreground"
                          }`}
                        >
                          <span>
                            {new Date(msg.created_at).toLocaleTimeString([], {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}
                          </span>
                          {isOutbound && (
                            <>
                              {isFailed ? (
                                <span
                                  className="flex items-center space-x-0.5 text-rose-200"
                                  title={msg.error_message || "Falha no envio"}
                                >
                                  <IconAlertCircle className="h-3 w-3" />
                                  <span className="text-[9px]">Falha</span>
                                </span>
                              ) : msg.status === "sent" ? (
                                <IconChecks className="h-3 w-3 text-emerald-200" title="Enviado ao WhatsApp" />
                              ) : msg.status === "delivered" ? (
                                <IconChecks className="h-3 w-3 text-sky-200" title="Entregue" />
                              ) : (
                                <IconCheck className="h-3 w-3 text-emerald-200" title="Processando" />
                              )}
                            </>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })
              )}
            </div>

            {/* Barra Inferior de Envio com Microfone e Anexos */}
            <div className="p-3 bg-card border-t border-border flex items-center space-x-2 shrink-0">
              <input
                type="file"
                ref={fileInputRef}
                onChange={handleFileSelect}
                className="hidden"
                accept="image/*,video/*,audio/*,application/pdf"
              />

              {isRecording ? (
                /* Modo de Gravação de Áudio Ativo */
                <div className="flex-1 flex items-center justify-between bg-rose-500/10 border border-rose-500/30 rounded-lg px-3 h-10 animate-in fade-in duration-150">
                  <div className="flex items-center space-x-2 text-rose-600 font-semibold text-xs">
                    <span className="h-2.5 w-2.5 rounded-full bg-rose-500 animate-pulse" />
                    <span>Gravando áudio... {formatTimer(recordingSeconds)}</span>
                  </div>

                  <div className="flex items-center space-x-1">
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={cancelRecording}
                      className="h-8 px-2 text-rose-600 hover:text-rose-700 hover:bg-rose-500/20"
                      title="Cancelar gravação"
                    >
                      <IconTrash className="h-4 w-4" />
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      onClick={stopAndSendRecording}
                      className="h-8 px-3 bg-emerald-600 hover:bg-emerald-700 text-white text-xs space-x-1"
                    >
                      <IconSend className="h-3.5 w-3.5 mr-1" />
                      <span>Enviar</span>
                    </Button>
                  </div>
                </div>
              ) : (
                /* Modo Normal de Digitação */
                <form onSubmit={handleSendMessage} className="flex-1 flex items-center space-x-2">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={activeInstance.status !== "connected" || sending}
                    className="h-10 px-2.5 text-muted-foreground hover:text-foreground"
                    title="Anexar foto, vídeo ou documento"
                  >
                    <IconPaperclip className="h-5 w-5" />
                  </Button>

                  <Input
                    placeholder={
                      activeInstance.status === "connected"
                        ? "Digite uma mensagem... (Enter para enviar)"
                        : "Instância desconectada. Conecte pelo QR Code para enviar."
                    }
                    value={inputText}
                    onChange={(e) => setInputText(e.target.value)}
                    disabled={activeInstance.status !== "connected" || sending}
                    className="flex-1 text-xs h-10 bg-background"
                    autoFocus
                  />

                  {inputText.trim() ? (
                    <Button
                      type="submit"
                      disabled={activeInstance.status !== "connected" || sending}
                      className="bg-emerald-600 hover:bg-emerald-700 text-white h-10 px-4 shadow-sm"
                    >
                      {sending ? (
                        <IconClock className="h-4 w-4 animate-spin" />
                      ) : (
                        <IconSend className="h-4 w-4" />
                      )}
                    </Button>
                  ) : (
                    <Button
                      type="button"
                      onClick={startRecording}
                      disabled={activeInstance.status !== "connected" || sending}
                      className="bg-muted hover:bg-emerald-600 hover:text-white text-foreground h-10 px-3 shadow-xs transition-colors"
                      title="Gravar mensagem de voz"
                    >
                      <IconMicrophone className="h-4 w-4" />
                    </Button>
                  )}
                </form>
              )}
            </div>
          </div>
        ) : (
          <div className="flex-1 flex flex-col items-center justify-center text-center p-8 text-muted-foreground bg-muted/5">
            <div className="h-16 w-16 rounded-full bg-emerald-500/10 text-emerald-600 flex items-center justify-center mb-3">
              <IconBrandWhatsappBig className="h-8 w-8" />
            </div>
            <h4 className="font-semibold text-foreground text-sm">Nenhuma conversa selecionada</h4>
            <p className="text-xs text-muted-foreground mt-1 max-w-xs">
              Selecione uma conversa na barra lateral ou inicie uma nova digitando o telefone do contato.
            </p>
            <Button
              size="sm"
              variant="outline"
              onClick={() => setIsStartingNewChat(true)}
              className="mt-4 text-xs space-x-1"
            >
              <IconMessagePlus className="h-3.5 w-3.5 mr-1" />
              <span>Iniciar Nova Conversa</span>
            </Button>
          </div>
        )}

        {/* Drawer de Mídias Isoladas da Conversa #xxxx (Direita) */}
        {activeConversation && (
          <WhatsAppConversationMediaDrawer
            isOpen={isMediaDrawerOpen}
            onClose={() => setIsMediaDrawerOpen(false)}
            workspaceId={workspaceId}
            instanceId={activeInstance.id}
            conversation={activeConversation}
          />
        )}
      </div>

      {/* Modal de Preview de Foto / Vídeo com Legenda */}
      <WhatsAppMediaPreviewModal
        isOpen={previewModalOpen}
        onClose={() => {
          setPreviewModalOpen(false);
          setPreviewFile(null);
          if (previewUrl) URL.revokeObjectURL(previewUrl);
          setPreviewUrl(null);
        }}
        file={previewFile}
        mediaType={previewMediaType}
        previewUrl={previewUrl}
        conversationCode={activeConversation?.code}
        recipientPhone={activePhone || ""}
        onSend={handleConfirmMediaSend}
        sending={sending}
      />

      {/* Lightbox Modal de Imagem Ampliada */}
      {zoomImageUrl && (
        <div
          onClick={() => setZoomImageUrl(null)}
          className="fixed inset-0 m-0 z-60 bg-black/80 backdrop-blur-xs flex items-center justify-center p-4 cursor-pointer"
        >
          <div className="relative max-w-3xl max-h-[90vh]" onClick={(e) => e.stopPropagation()}>
            <img
              src={zoomImageUrl}
              alt="Ampliada"
              className="max-h-[85vh] w-auto rounded-xl shadow-2xl object-contain"
            />
            <div className="absolute top-2 right-2 flex space-x-2">
              <a
                href={zoomImageUrl}
                target="_blank"
                rel="noreferrer"
                download
                className="bg-black/60 text-white p-2 rounded-full hover:bg-black/90 transition-colors"
                title="Baixar Foto"
              >
                <IconDownload className="h-4 w-4" />
              </a>
              <button
                onClick={() => setZoomImageUrl(null)}
                className="bg-black/60 text-white p-2 rounded-full hover:bg-black/90 transition-colors"
                title="Fechar"
              >
                <IconX className="h-4 w-4" />
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

const IconBrandWhatsappBig: React.FC<{ className?: string }> = ({ className }) => (
  <svg
    viewBox="0 0 24 24"
    width="24"
    height="24"
    stroke="currentColor"
    strokeWidth="2"
    fill="none"
    strokeLinecap="round"
    strokeLinejoin="round"
    className={className}
  >
    <path d="M3 21l1.65 -3.8a9 9 0 1 1 3.4 2.9l-5.05 .9" />
    <path d="M9 10a.5 .5 0 0 0 1 0v-1a.5 .5 0 0 0 -1 0v1a5 5 0 0 0 5 5h1a.5 .5 0 0 0 0 -1h-1a.5 .5 0 0 0 0 1" />
  </svg>
);
