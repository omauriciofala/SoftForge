import React, { useEffect, useState } from "react";
import {
  IconMessage,
  IconMicrophone,
  IconMicrophoneOff,
  IconPhone,
  IconPhoneCall,
  IconPhoneOff,
  IconVolume,
  IconVolumeOff,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { useRouter } from "@/core/router";
import { useAuth } from "@/features/auth/AuthContext";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  acceptIncomingCall,
  clearVoiceError,
  configureVoiceCallsSession,
  endActiveCall,
  refreshVoiceEnabled,
  rejectIncomingCall,
  silenceRingtone,
  toggleActiveCallMute,
  useVoiceCallsState,
} from "../voice/voiceCallsStore";

function formatElapsed(startedIso: string | null | undefined, nowMs: number): string {
  if (!startedIso) return "00:00";
  const parsed = Date.parse(startedIso);
  if (Number.isNaN(parsed)) return "00:00";
  const secs = Math.max(0, Math.floor((nowMs - parsed) / 1000));
  const mins = Math.floor(secs / 60);
  const rem = secs % 60;
  return `${String(mins).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

function initialsOf(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "WA";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

function statusLabel(status: string, webrtcState: string): string {
  if (status === "active") {
    return webrtcState === "connected" ? "Em chamada · Áudio conectado" : "Em chamada";
  }
  if (status === "connecting") return "Conectando áudio...";
  if (status === "reconnecting") return "Reconectando...";
  if (status === "ringing") return "Chamando...";
  if (status === "handoff_pending") return "Aguardando operador iniciar";
  return status;
}

export const VoiceCallsGlobalOverlay: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { user } = useAuth();
  const { navigate } = useRouter();
  const voice = useVoiceCallsState();
  const [nowMs, setNowMs] = useState(() => Date.now());

  const enabled =
    Boolean(activeWorkspace?.id) &&
    activeWorkspace?.role !== "viewer";

  useEffect(() => {
    configureVoiceCallsSession({
      workspaceId: activeWorkspace?.id ?? null,
      userId: user?.id ?? null,
      enabled,
    });
    return () => {
      configureVoiceCallsSession({
        workspaceId: null,
        userId: null,
        enabled: false,
      });
    };
  }, [activeWorkspace?.id, user?.id, enabled]);

  useEffect(() => {
    if (!activeWorkspace?.id || !enabled) return;
    const wsId = activeWorkspace.id;
    const onSettingsUpdated = () => {
      void refreshVoiceEnabled(wsId);
    };
    window.addEventListener("softforge:whatsapp-settings-updated", onSettingsUpdated);
    return () => {
      window.removeEventListener("softforge:whatsapp-settings-updated", onSettingsUpdated);
    };
  }, [activeWorkspace?.id, enabled]);

  useEffect(() => {
    if (!voice.activeCall) return;
    const timer = window.setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => window.clearInterval(timer);
  }, [voice.activeCall?.id]);

  const primaryIncoming = voice.incomingCalls[0] ?? null;
  const activeCall = voice.activeCall;
  const isBusy = Boolean(activeCall);

  const openInbox = () => {
    navigate("/app/conversa/inbox");
  };

  if (!primaryIncoming && !activeCall && !voice.errorMessage) {
    return null;
  }

  return (
    <>
      {primaryIncoming ? (
        <div
          role="dialog"
          aria-label="Chamada de voz recebida"
          data-testid="incoming-voice-call-popup"
          className="fixed right-4 top-4 z-[70] w-80 max-w-[calc(100vw-2rem)] rounded-lg border border-border bg-card p-4 text-card-foreground shadow-xl"
        >
          <div className="flex items-start gap-3">
            <div className="relative flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
              <div className="absolute inset-0 rounded-full border border-primary/40 animate-ping" />
              {initialsOf(
                primaryIncoming.contact_name ||
                  primaryIncoming.peer_name ||
                  primaryIncoming.peer_phone ||
                  "WA"
              )}
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-medium text-primary">
                  {primaryIncoming.direction === "ai_handoff"
                    ? "Solicitada pela IA"
                    : "Chamada de voz recebida"}
                </span>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={silenceRingtone}
                  aria-label={voice.ringtoneMuted ? "Reativar toque" : "Silenciar toque"}
                  className="h-6 w-6 p-0"
                >
                  {voice.ringtoneMuted ? (
                    <IconVolumeOff className="h-3.5 w-3.5 text-muted-foreground" stroke={1.75} />
                  ) : (
                    <IconVolume className="h-3.5 w-3.5 text-muted-foreground" stroke={1.75} />
                  )}
                </Button>
              </div>
              <p className="truncate text-sm font-semibold text-foreground">
                {primaryIncoming.contact_name ||
                  primaryIncoming.peer_name ||
                  primaryIncoming.peer_phone ||
                  primaryIncoming.peer_jid ||
                  "Contato WhatsApp"}
              </p>
              {primaryIncoming.peer_phone ? (
                <p className="truncate text-xs text-muted-foreground">
                  {primaryIncoming.peer_phone}
                </p>
              ) : null}
            </div>
          </div>

          {primaryIncoming.ai_reason ? (
            <div className="mt-3 rounded-md border border-border bg-muted/40 p-2.5 text-xs">
              <div className="font-medium text-foreground">
                Motivo: {primaryIncoming.ai_reason}
              </div>
              {primaryIncoming.ai_summary ? (
                <p className="mt-1 text-muted-foreground">{primaryIncoming.ai_summary}</p>
              ) : null}
            </div>
          ) : null}

          {isBusy ? (
            <p className="mt-2.5 text-[11px] font-medium text-amber-600">
              Em chamada — outro operador livre pode atender.
            </p>
          ) : null}

          <div className="mt-3 flex items-center gap-2">
            <Button
              type="button"
              size="sm"
              className="flex-1 gap-1.5"
              disabled={isBusy || voice.busyAction === "accept"}
              onClick={() => void acceptIncomingCall(primaryIncoming)}
            >
              <IconPhoneCall className="h-3.5 w-3.5" stroke={1.75} />
              {primaryIncoming.direction === "ai_handoff" ? "Iniciar ligação" : "Atender"}
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              className="gap-1.5"
              disabled={voice.busyAction === "reject"}
              onClick={() => void rejectIncomingCall(primaryIncoming.id)}
            >
              <IconPhoneOff className="h-3.5 w-3.5" stroke={1.75} />
              Recusar
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              aria-label="Abrir conversa"
              title="Abrir conversa"
              className="px-2"
              onClick={openInbox}
            >
              <IconMessage className="h-3.5 w-3.5" stroke={1.75} />
            </Button>
          </div>
        </div>
      ) : null}

      {activeCall ? (
        <div
          data-testid="active-voice-call-dock"
          className="fixed bottom-4 right-4 z-[70] flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2.5 rounded-lg border border-border bg-card p-3.5 text-card-foreground shadow-xl"
        >
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-emerald-500/15 text-emerald-600">
              <IconPhone className="h-4 w-4" stroke={1.75} />
            </div>
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-semibold text-foreground">
                {activeCall.contact_name ||
                  activeCall.peer_name ||
                  activeCall.peer_phone ||
                  "Chamada WhatsApp"}
              </div>
              <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
                <span className="truncate">
                  {statusLabel(activeCall.status, voice.webrtcState)}
                </span>
                <span className="shrink-0 font-mono text-foreground">
                  {formatElapsed(activeCall.answered_at || activeCall.started_at, nowMs)}
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center justify-end gap-2">
            <Button
              type="button"
              variant={activeCall.muted ? "default" : "outline"}
              size="sm"
              onClick={() => void toggleActiveCallMute()}
              disabled={voice.busyAction === "mute"}
              aria-label={activeCall.muted ? "Ativar microfone" : "Silenciar microfone"}
              className="gap-1.5"
            >
              {activeCall.muted ? (
                <IconMicrophoneOff className="h-3.5 w-3.5" stroke={1.75} />
              ) : (
                <IconMicrophone className="h-3.5 w-3.5" stroke={1.75} />
              )}
              {activeCall.muted ? "Mutado" : "Mudo"}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={openInbox}
              title="Ir para a conversa"
              className="gap-1.5"
            >
              <IconMessage className="h-3.5 w-3.5" stroke={1.75} />
              Conversa
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              onClick={() => void endActiveCall()}
              disabled={voice.busyAction === "end"}
              className="gap-1.5"
            >
              <IconPhoneOff className="h-3.5 w-3.5" stroke={1.75} />
              Encerrar
            </Button>
          </div>
        </div>
      ) : null}

      {voice.errorMessage ? (
        <div
          role="alert"
          data-testid="voice-call-error-banner"
          className="fixed bottom-4 left-4 z-[70] flex max-w-sm items-start gap-2.5 rounded-lg border border-destructive/40 bg-card p-3 text-xs text-foreground shadow-lg"
        >
          <IconPhoneOff className="mt-0.5 h-4 w-4 shrink-0 text-destructive" stroke={1.75} />
          <span className="flex-1">{voice.errorMessage}</span>
          <button
            type="button"
            aria-label="Fechar aviso de chamada"
            onClick={clearVoiceError}
            className="text-muted-foreground hover:text-foreground"
          >
            <IconX className="h-3.5 w-3.5" stroke={1.75} />
          </button>
        </div>
      ) : null}
    </>
  );
};

export default VoiceCallsGlobalOverlay;
