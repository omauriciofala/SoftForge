import React, { useEffect, useRef, useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconLoader2,
  IconMicrophone,
  IconPhoneCall,
  IconSettings,
  IconVolume,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import {
  type ConversaCallDiagnosticsResponse,
  getVoiceCallsDiagnostics,
} from "../conversaCallsApi";
import {
  createMicrophoneMeter,
  enumerateAudioDevices,
  getSavedAudioDevices,
  saveAudioDevices,
} from "../voice/voiceWebRtcEngine";
import { startOutboundCall, useVoiceCallsState } from "../voice/voiceCallsStore";

export interface PreCallPopoverProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  workspaceId: string;
  threadId: string;
  contactName: string;
  contactPhone?: string | null;
  onNavigateToWhatsAppSettings?: () => void;
}

export const PreCallPopover: React.FC<PreCallPopoverProps> = ({
  open,
  onOpenChange,
  workspaceId,
  threadId,
  contactName,
  contactPhone,
  onNavigateToWhatsAppSettings,
}) => {
  const voice = useVoiceCallsState();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const meterRef = useRef<{ stop: () => void } | null>(null);

  const [loadingDiag, setLoadingDiag] = useState(false);
  const [diagnostics, setDiagnostics] = useState<ConversaCallDiagnosticsResponse | null>(null);
  const [selectedInstanceId, setSelectedInstanceId] = useState("");
  const [inputs, setInputs] = useState<MediaDeviceInfo[]>([]);
  const [outputs, setOutputs] = useState<MediaDeviceInfo[]>([]);
  const [canSelectOutput, setCanSelectOutput] = useState(false);
  const [inputDeviceId, setInputDeviceId] = useState(() => getSavedAudioDevices().inputDeviceId);
  const [outputDeviceId, setOutputDeviceId] = useState(() => getSavedAudioDevices().outputDeviceId);
  const [micTesting, setMicTesting] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [micError, setMicError] = useState<string | null>(null);

  const stopMeter = () => {
    if (meterRef.current) {
      meterRef.current.stop();
      meterRef.current = null;
    }
    setMicTesting(false);
    setMicLevel(0);
  };

  useEffect(() => {
    if (!open) {
      stopMeter();
      return;
    }

    let cancelled = false;
    setLoadingDiag(true);
    setMicError(null);

    const saved = getSavedAudioDevices();
    setInputDeviceId(saved.inputDeviceId);
    setOutputDeviceId(saved.outputDeviceId);

    void getVoiceCallsDiagnostics(workspaceId)
      .then((res) => {
        if (cancelled) return;
        setDiagnostics(res);
        const preferred =
          res.instances.find((i) => i.ready) ||
          res.instances.find((i) => i.status === "connected" && i.enable_voice_calls && !i.reject_calls) ||
          res.instances.find((i) => i.status === "connected") ||
          res.instances[0];
        setSelectedInstanceId(preferred ? preferred.instance_id : "");
      })
      .catch(() => {
        if (cancelled) return;
        setDiagnostics({
          gateway_reachable: false,
          webrtc_udp_port: 0,
          webrtc_public_ips: [],
          stun_urls: [],
          udp_configured: false,
          public_ip_configured: false,
          voice_ready: false,
          instances: [],
          warnings: ["Não foi possível consultar o diagnóstico de voz."],
        });
      })
      .finally(() => {
        if (!cancelled) setLoadingDiag(false);
      });

    void enumerateAudioDevices().then((devs) => {
      if (cancelled) return;
      setInputs(devs.inputs);
      setOutputs(devs.outputs);
      setCanSelectOutput(devs.canSelectOutput);
    });

    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        onOpenChange(false);
      }
    };
    const onMouseDown = (ev: MouseEvent) => {
      const target = ev.target as Node | null;
      if (containerRef.current && target && !containerRef.current.contains(target)) {
        const trigger = (target as HTMLElement | null)?.closest?.(
          '[data-testid="inbox-thread-call-button"], [data-testid="timeline-call-again-button"]'
        );
        if (!trigger) {
          onOpenChange(false);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onMouseDown);

    return () => {
      cancelled = true;
      stopMeter();
      window.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onMouseDown);
    };
  }, [open, workspaceId, onOpenChange]);

  if (!open) return null;

  const selectedInstance =
    diagnostics?.instances.find((i) => i.instance_id === selectedInstanceId) || null;
  const canDial = Boolean(
    !voice.activeCall &&
      diagnostics?.gateway_reachable &&
      diagnostics?.udp_configured &&
      selectedInstance &&
      selectedInstance.status === "connected" &&
      selectedInstance.enable_voice_calls &&
      !selectedInstance.reject_calls
  );
  const showWhatsAppShortcut = Boolean(
    onNavigateToWhatsAppSettings &&
      diagnostics &&
      !diagnostics.instances.some(
        (i) => i.status === "connected" && i.enable_voice_calls && !i.reject_calls
      )
  );

  const handleToggleMicTest = async () => {
    if (micTesting) {
      stopMeter();
      return;
    }
    setMicError(null);
    try {
      const meter = await createMicrophoneMeter({
        deviceId: inputDeviceId || undefined,
        onLevel: (lvl) => setMicLevel(lvl),
      });
      meterRef.current = meter;
      setMicTesting(true);
      // Atualiza labels dos dispositivos após concessão de permissão
      const devs = await enumerateAudioDevices();
      setInputs(devs.inputs);
      setOutputs(devs.outputs);
      setCanSelectOutput(devs.canSelectOutput);
    } catch {
      setMicError("Permissão de microfone negada ou indisponível.");
    }
  };

  const handleStartCall = async () => {
    stopMeter();
    saveAudioDevices({ inputDeviceId, outputDeviceId });
    const started = await startOutboundCall(threadId, {
      instanceId: selectedInstanceId || undefined,
      inputDeviceId,
      outputDeviceId,
    });
    if (started) {
      onOpenChange(false);
    }
  };

  const pct = Math.round(Math.min(1, Math.max(0, micLevel)) * 100);

  return (
    <div
      ref={containerRef}
      role="dialog"
      aria-label="Preparar chamada de voz WhatsApp"
      data-testid="pre-call-popover"
      className="absolute right-0 top-full z-50 mt-2 w-80 max-w-[calc(100vw-2rem)] rounded-lg border border-border bg-card p-3.5 text-card-foreground shadow-xl"
    >
      <div className="flex items-start justify-between gap-2 border-b border-border pb-2.5">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
            <IconPhoneCall className="h-3.5 w-3.5 shrink-0 text-primary" stroke={1.75} />
            <span className="truncate">{contactName}</span>
          </div>
          {contactPhone ? (
            <p className="mt-0.5 truncate text-[11px] text-muted-foreground">
              {contactPhone}
            </p>
          ) : null}
        </div>
        <button
          type="button"
          aria-label="Fechar pré-chamada"
          onClick={() => onOpenChange(false)}
          className="rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground"
        >
          <IconX className="h-3.5 w-3.5" stroke={1.75} />
        </button>
      </div>

      <div className="mt-2.5 space-y-2.5 text-xs">
        {loadingDiag ? (
          <div className="flex items-center gap-2 rounded-md border border-border bg-muted/30 px-2.5 py-2 text-[11px] text-muted-foreground">
            <IconLoader2 className="h-3.5 w-3.5 animate-spin" stroke={1.75} />
            Verificando saúde WebRTC e instância...
          </div>
        ) : diagnostics?.voice_ready && diagnostics.warnings.length === 0 ? (
          <div className="flex items-center gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1.5 text-[11px] text-foreground">
            <IconCheck className="h-3.5 w-3.5 shrink-0 text-emerald-600" stroke={1.75} />
            <span>
              Pronto para ligar · UDP {diagnostics.webrtc_udp_port}
              {diagnostics.public_ip_configured ? " · IP público OK" : ""}
            </span>
          </div>
        ) : (
          <div className="space-y-1.5 rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-2 text-[11px] text-foreground">
            {(diagnostics?.warnings || ["Diagnóstico indisponível."]).map((w, idx) => (
              <div key={idx} className="flex items-start gap-1.5">
                <IconAlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" stroke={1.75} />
                <span>{w}</span>
              </div>
            ))}
            {showWhatsAppShortcut ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="mt-1 h-7 w-full gap-1.5 text-[11px]"
                onClick={() => {
                  onOpenChange(false);
                  onNavigateToWhatsAppSettings?.();
                }}
              >
                <IconSettings className="h-3 w-3" stroke={1.75} />
                Configurar WhatsApp
              </Button>
            ) : null}
          </div>
        )}

        {diagnostics && diagnostics.instances.length > 0 ? (
          <label className="block space-y-1">
            <span className="text-[11px] font-medium text-muted-foreground">
              Instância WhatsApp
            </span>
            <select
              aria-label="Instância WhatsApp"
              value={selectedInstanceId}
              onChange={(e) => setSelectedInstanceId(e.target.value)}
              className="h-8 w-full rounded-md border border-border bg-background px-2 text-xs text-foreground outline-none focus:border-primary"
            >
              {diagnostics.instances.map((inst) => (
                <option key={inst.instance_id} value={inst.instance_id}>
                  {inst.name}
                  {inst.phone_number ? ` (${inst.phone_number})` : ""}
                  {inst.ready ? " — pronta" : inst.status !== "connected" ? " — offline" : " — voz inativa"}
                </option>
              ))}
            </select>
          </label>
        ) : null}

        <label className="block space-y-1">
          <span className="flex items-center gap-1 text-[11px] font-medium text-muted-foreground">
            <IconMicrophone className="h-3 w-3" stroke={1.75} />
            Microfone
          </span>
          <select
            aria-label="Microfone"
            value={inputDeviceId}
            onChange={(e) => {
              const val = e.target.value;
              setInputDeviceId(val);
              saveAudioDevices({ inputDeviceId: val });
              if (micTesting) stopMeter();
            }}
            className="h-8 w-full rounded-md border border-border bg-background px-2 text-xs text-foreground outline-none focus:border-primary"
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
            <span className="flex items-center gap-1 text-[11px] font-medium text-muted-foreground">
              <IconVolume className="h-3 w-3" stroke={1.75} />
              Saída de áudio
            </span>
            <select
              aria-label="Saída de áudio"
              value={outputDeviceId}
              onChange={(e) => {
                const val = e.target.value;
                setOutputDeviceId(val);
                saveAudioDevices({ outputDeviceId: val });
              }}
              className="h-8 w-full rounded-md border border-border bg-background px-2 text-xs text-foreground outline-none focus:border-primary"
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

        <div className="rounded-md border border-border bg-muted/30 p-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] text-muted-foreground">Teste de microfone</span>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-6 px-2 text-[11px]"
              onClick={() => void handleToggleMicTest()}
            >
              {micTesting ? "Parar" : "Testar microfone"}
            </Button>
          </div>
          <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full bg-emerald-500 transition-all duration-75"
              style={{ width: `${pct}%` }}
            />
          </div>
          {micError ? (
            <p className="mt-1 text-[10px] text-destructive">{micError}</p>
          ) : null}
        </div>
      </div>

      <div className="mt-3 flex items-center justify-end gap-2 border-t border-border pt-2.5">
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-8 text-xs"
          onClick={() => onOpenChange(false)}
        >
          Cancelar
        </Button>
        <Button
          type="button"
          size="sm"
          data-testid="pre-call-start-button"
          disabled={!canDial || voice.busyAction === "outbound"}
          title={
            !canDial
              ? "Resolva os alertas de diagnóstico acima antes de ligar"
              : "Iniciar chamada de voz WhatsApp 1:1"
          }
          onClick={() => void handleStartCall()}
          className="h-8 gap-1.5 text-xs"
        >
          <IconPhoneCall className="h-3.5 w-3.5" stroke={1.75} />
          {voice.busyAction === "outbound" ? "Discando..." : "Iniciar ligação"}
        </Button>
      </div>
    </div>
  );
};

export default PreCallPopover;
