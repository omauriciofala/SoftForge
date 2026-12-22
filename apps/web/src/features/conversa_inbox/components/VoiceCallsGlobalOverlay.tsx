import React, { useEffect, useState } from "react";
import {
  IconHeadphones,
  IconMessage,
  IconMicrophone,
  IconMicrophoneOff,
  IconPhone,
  IconPhoneCall,
  IconPhoneOff,
  IconRefresh,
  IconVolume,
  IconVolumeOff,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { useRouter } from "@/core/router";
import { useAuth } from "@/features/auth/AuthContext";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import type { ConversaCallItem } from "../conversaCallsApi";
import { enumerateAudioDevices } from "../voice/voiceWebRtcEngine";
import {
  acceptIncomingCall,
  clearVoiceError,
  configureVoiceCallsSession,
  endActiveCall,
  reconnectActiveCallAudio,
  refreshVoiceEnabled,
  rejectIncomingCall,
  setPreferredAudioDevices,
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

function statusLabel(status: string, webrtcState: string, reconnecting: boolean): string {
  if (reconnecting || status === "reconnecting") return "Reconectando áudio...";
  if (webrtcState === "failed" || webrtcState === "disconnected") return "Áudio desconectado";
  if (status === "active") {
    return webrtcState === "connected" ? "Em chamada · Áudio conectado" : "Em chamada";
  }
  if (status === "connecting") return "Conectando áudio...";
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
  const [devicesOpen, setDevicesOpen] = useState(false);
  const [inputs, setInputs] = useState<MediaDeviceInfo[]>([]);
  const [outputs, setOutputs] = useState<MediaDeviceInfo[]>([]);
  const [canSelectOutput, setCanSelectOutput] = useState(false);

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
    if (!voice.activeCall) {
      setDevicesOpen(false);
      return;
    }
    const timer = window.setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => window.clearInterval(timer);
  }, [voice.activeCall?.id]);

  useEffect(() => {
    if (!devicesOpen) return;
    let cancelled = false;
    void enumerateAudioDevices().then((devs) => {
      if (cancelled) return;
      setInputs(devs.inputs);
      setOutputs(devs.outputs);
      setCanSelectOutput(devs.canSelectOutput);
    });
    return () => {
      cancelled = true;
    };
  }, [devicesOpen]);

  const primaryIncoming = voice.incomingCalls[0] ?? null;
  const activeCall = voice.activeCall;
  const isBusy = Boolean(activeCall);
  const showReconnectButton = Boolean(
    activeCall &&
      !voice.reconnecting &&
      (voice.webrtcState === "failed" ||
        voice.webrtcState === "disconnected" ||
        activeCall.status === "reconnecting")
  );

  const openCallThread = (call: ConversaCallItem) => {
    if (call.thread_id) {
      navigate(`/crm/inbox?thread=${encodeURIComponent(call.thread_id)}`);
      return;
    }
    navigate("/crm/inbox");
  };

  if (!primaryIncoming && !activeCall && !voice.errorMessage) {
    return null;
  }

  const txPct = Math.round(Math.min(1, Math.max(0, voice.txLevel)) * 100);
  const rxPct = Math.round(Math.min(1, Math.max(0, voice.rxLevel)) * 100);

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
              onClick={() => openCallThread(primaryIncoming)}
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
                  {statusLabel(activeCall.status, voice.webrtcState, voice.reconnecting)}
                </span>
                <span className="shrink-0 font-mono text-foreground">
                  {formatElapsed(activeCall.answered_at || activeCall.started_at, nowMs)}
                </span>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2" aria-label="Níveis de áudio">
            <div className="space-y-1">
              <div className="flex items-center justify-between text-[10px] text-muted-foreground">
                <span>Mic (TX)</span>
                <span>{activeCall.muted ? "Mudo" : `${txPct}%`}</span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full rounded-full bg-primary transition-all duration-100"
                  style={{ width: `${activeCall.muted ? 0 : txPct}%` }}
                />
              </div>
            </div>
            <div className="space-y-1">
              <div className="flex items-center justify-between text-[10px] text-muted-foreground">
                <span>Cliente (RX)</span>
                <span>{rxPct}%</span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full rounded-full bg-emerald-500 transition-all duration-100"
                  style={{ width: `${rxPct}%` }}
                />
              </div>
            </div>
          </div>

          {devicesOpen ? (
            <div className="space-y-2 rounded-md border border-border bg-muted/30 p-2 text-[11px]">
              <label className="block space-y-1">
                <span className="text-muted-foreground">Microfone</span>
                <select
                  aria-label="Trocar microfone"
                  value={voice.inputDeviceId}
                  onChange={(e) =>
                    void setPreferredAudioDevices({ inputDeviceId: e.target.value })
                  }
                  className="h-7 w-full rounded border border-border bg-background px-1.5 text-[11px] text-foreground outline-none focus:border-primary"
                >
                  <option value="">Padrão do sistema</option>
                  {inputs.map((dev, i) => (
                    <option key={dev.deviceId || i} value={dev.deviceId}>
                      {dev.label || `Microfone ${i + 1}`}
                    </option>
                  ))}
                </select>
              </label>
              {canSelectOutput ? (
                <label className="block space-y-1">
                  <span className="text-muted-foreground">Saída de áudio</span>
                  <select
                    aria-label="Trocar saída de áudio"
                    value={voice.outputDeviceId}
                    onChange={(e) =>
                      void setPreferredAudioDevices({ outputDeviceId: e.target.value })
                    }
                    className="h-7 w-full rounded border border-border bg-background px-1.5 text-[11px] text-foreground outline-none focus:border-primary"
                  >
                    <option value="">Padrão do sistema</option>
                    {outputs.map((dev, i) => (
                      <option key={dev.deviceId || i} value={dev.deviceId}>
                        {dev.label || `Saída ${i + 1}`}
                      </option>
                    ))}
                  </select>
                </label>
              ) : null}
            </div>
          ) : null}

          {showReconnectButton ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              data-testid="dock-reconnect-audio-button"
              onClick={() => void reconnectActiveCallAudio("manual")}
              className="h-7 w-full gap-1.5 border-amber-500/40 text-[11px] text-foreground hover:bg-amber-500/10"
            >
              <IconRefresh className="h-3.5 w-3.5 text-amber-600" stroke={1.75} />
              Reconectar áudio
            </Button>
          ) : null}

          <div className="flex items-center justify-end gap-1.5">
            <Button
              type="button"
              variant={devicesOpen ? "default" : "outline"}
              size="sm"
              onClick={() => setDevicesOpen((prev) => !prev)}
              aria-label="Dispositivos de áudio"
              title="Trocar microfone ou saída de áudio"
              className="px-2"
            >
              <IconHeadphones className="h-3.5 w-3.5" stroke={1.75} />
            </Button>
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
              onClick={() => openCallThread(activeCall)}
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
