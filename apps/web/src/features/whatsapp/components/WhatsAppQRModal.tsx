import React, { useEffect, useState } from "react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import type { WhatsAppInstance, WhatsAppStatusResponse } from "../types";
import {
  IconCheck,
  IconLoader2,
  IconMessageDots,
  IconQrcode,
  IconRefresh,
  IconX,
} from "@tabler/icons-react";

interface WhatsAppQRModalProps {
  instance: WhatsAppInstance;
  workspaceId: string;
  onClose: () => void;
  onGoToChat: (instanceId: string) => void;
  onStatusUpdated: () => void;
}

const isValidBase64Image = (str: string | null | undefined): boolean => {
  return typeof str === "string" && str.startsWith("data:image/") && str.length > 50;
};

export const WhatsAppQRModal: React.FC<WhatsAppQRModalProps> = ({
  instance,
  workspaceId,
  onClose,
  onGoToChat,
  onStatusUpdated,
}) => {
  const [qrBase64, setQrBase64] = useState<string | null>(null);
  const [status, setStatus] = useState<string>(instance.status);
  const [phone, setPhone] = useState<string | null>(instance.phone_number);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);

  const startSession = async () => {
    try {
      setRefreshing(true);
      const res = await AXIOS_INSTANCE.post<{
        instance_id: string;
        status: string;
        qr_code: string | null;
        qr_base64: string | null;
      }>(`/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instance.id}/start`);

      setStatus(res.data.status);
      if (isValidBase64Image(res.data.qr_base64)) {
        setQrBase64(res.data.qr_base64);
      }
    } catch (err) {
      console.error("Erro ao iniciar sessão do WhatsApp:", err);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    startSession();
  }, [instance.id]);

  // Polling de status enquanto aguarda o escaneamento do QR Code
  useEffect(() => {
    if (status === "connected") return;

    const interval = setInterval(async () => {
      try {
        const res = await AXIOS_INSTANCE.get<{
          instance_id: string;
          status: string;
          qr_code: string | null;
          qr_base64: string | null;
        }>(`/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instance.id}/qr`);

        if (res.data.status === "connected") {
          setStatus("connected");
          onStatusUpdated();
          void AXIOS_INSTANCE.post(
            `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instance.id}/sync`
          ).catch(() => {});
          try {
            const statusRes = await AXIOS_INSTANCE.get<WhatsAppStatusResponse>(
              `/api/v1/workspaces/${workspaceId}/whatsapp/instances/${instance.id}/status`
            );
            if (statusRes.data.phone) {
              setPhone(statusRes.data.phone);
            }
          } catch {
            // Ignora falha de leitura do telefone
          }
        } else {
          setStatus(res.data.status);
          if (isValidBase64Image(res.data.qr_base64)) {
            setQrBase64(res.data.qr_base64);
            setLoading(false);
          }
        }
      } catch (err) {
        console.error("Erro no polling de status do WhatsApp:", err);
      }
    }, 2000);

    return () => clearInterval(interval);
  }, [instance.id, status, workspaceId]);

  return (
    <div className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4 animate-in fade-in duration-200">
      <div className="bg-card border border-border rounded-xl shadow-2xl max-w-md w-full overflow-hidden flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-border bg-muted/40">
          <div className="flex items-center space-x-2">
            <div className="p-2 rounded-lg bg-emerald-500/10 text-emerald-500">
              <IconBrandWhatsappLogo className="h-5 w-5" />
            </div>
            <div>
              <h3 className="font-semibold text-foreground text-sm">Conectar WhatsApp</h3>
              <p className="text-xs text-muted-foreground">{instance.name}</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
          >
            <IconX className="h-4 w-4" />
          </button>
        </div>

        {/* Content */}
        <div className="p-6 flex flex-col items-center text-center">
          {status === "connected" ? (
            <div className="flex flex-col items-center py-6 space-y-4 animate-in zoom-in-95 duration-200">
              <div className="h-16 w-16 rounded-full bg-emerald-500/10 border-2 border-emerald-500 flex items-center justify-center text-emerald-500 shadow-lg shadow-emerald-500/10">
                <IconCheck className="h-8 w-8 stroke-[3]" />
              </div>
              <div className="space-y-1">
                <h4 className="text-lg font-bold text-foreground">Conectado com Sucesso!</h4>
                <p className="text-sm text-muted-foreground">
                  Seu WhatsApp já está autenticado no SoftForge.
                </p>
                {phone && (
                  <Badge variant="outline" className="mt-2 text-xs border-emerald-500/30 text-emerald-600 bg-emerald-500/5">
                    Número: +{phone}
                  </Badge>
                )}
              </div>
              <div className="pt-4 flex w-full space-x-2">
                <Button variant="outline" className="flex-1" onClick={onClose}>
                  Fechar
                </Button>
                <Button
                  className="flex-1 bg-emerald-600 hover:bg-emerald-700 text-white flex items-center justify-center space-x-2 shadow-md shadow-emerald-600/20"
                  onClick={() => {
                    onClose();
                    onGoToChat(instance.id);
                  }}
                >
                  <IconMessageDots className="h-4 w-4" />
                  <span>Caixa de Entrada</span>
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-col items-center space-y-4 w-full">
              {/* Box do QR Code */}
              <div className="relative p-3 bg-white rounded-xl shadow-md border border-border/80 flex items-center justify-center min-h-[260px] min-w-[260px]">
                {loading ? (
                  <div className="flex flex-col items-center justify-center space-y-3 py-10">
                    <IconLoader2 className="h-8 w-8 animate-spin text-emerald-600" />
                    <span className="text-xs text-muted-foreground font-medium">
                      Iniciando canal de pareamento...
                    </span>
                  </div>
                ) : qrBase64 ? (
                  <img
                    src={qrBase64}
                    alt="WhatsApp QR Code"
                    className="h-60 w-60 object-contain rounded-md"
                    onError={() => {
                      setQrBase64(null);
                    }}
                  />
                ) : (
                  <div className="flex flex-col items-center justify-center space-y-2 py-8 text-muted-foreground">
                    <IconQrcode className="h-10 w-10 text-muted-foreground/40" />
                    <span className="text-xs">QR Code não disponível</span>
                  </div>
                )}
              </div>

              {/* Status e Instruções */}
              <div className="space-y-2 text-left bg-muted/30 p-3.5 rounded-lg border border-border/60 text-xs w-full">
                <p className="font-semibold text-foreground flex items-center space-x-1.5">
                  <span className="flex h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
                  <span>Como conectar pelo celular:</span>
                </p>
                <ol className="list-decimal list-inside space-y-1 text-muted-foreground text-[11px] leading-relaxed">
                  <li>Abra o WhatsApp no seu smartphone</li>
                  <li>Toque nos <strong>três pontos</strong> ou em <strong>Configurações</strong></li>
                  <li>Selecione <strong>Aparelhos conectados</strong></li>
                  <li>Toque em <strong>Conectar um aparelho</strong> e aponte a câmera para este QR Code</li>
                </ol>
              </div>

              {/* Ações */}
              <div className="flex items-center justify-between w-full pt-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={startSession}
                  disabled={refreshing}
                  className="text-xs flex items-center space-x-1.5"
                >
                  <IconRefresh className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
                  <span>Atualizar QR Code</span>
                </Button>
                <Button variant="ghost" size="sm" onClick={onClose} className="text-xs">
                  Cancelar
                </Button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

const IconBrandWhatsappLogo: React.FC<{ className?: string }> = ({ className }) => (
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
