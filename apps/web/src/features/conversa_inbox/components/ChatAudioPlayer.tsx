import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconChevronDown,
  IconChevronUp,
  IconCopy,
  IconFileText,
  IconLoader2,
  IconMicrophone,
  IconPlayerPauseFilled,
  IconPlayerPlayFilled,
  IconRefresh,
} from "@tabler/icons-react";
import { cn } from "@/lib/utils";

export const AUDIO_PLAYBACK_RATES = [1, 1.5, 2] as const;
export type AudioPlaybackRate = (typeof AUDIO_PLAYBACK_RATES)[number];

export interface ChatAudioPlaybackHandle {
  playFromSequence: (rate: number) => void;
}

export interface ChatAudioPlayerProps {
  messageId: string;
  src: string;
  direction?: "inbound" | "outbound";
  isPlayedByRecipient?: boolean;
  compact?: boolean;
  className?: string;
  registerHandle?: (messageId: string, handle: ChatAudioPlaybackHandle | null) => void;
  onEndedSequence?: (activeRate: number) => void;
  transcriptionText?: string | null;
  transcriptionStatus?: string | null;
  transcriptionError?: string | null;
  transcriptionModel?: string | null;
  isTranscribing?: boolean;
  onTranscribe?: (force?: boolean) => void;
  onConfigureProviders?: () => void;
}

const HEARD_STORAGE_KEY = "softforge_heard_audio_ids";
const MAX_HEARD_IDS = 2000;
const WAVEFORM_BAR_COUNT = 28;

function readHeardIdList(): string[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(HEARD_STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((item): item is string => typeof item === "string" && item.length > 0);
  } catch {
    return [];
  }
}

export function isAudioMessageHeard(messageId?: string | null): boolean {
  const cleanId = (messageId || "").trim();
  if (!cleanId) return false;
  return readHeardIdList().includes(cleanId);
}

export function markAudioMessageHeard(messageId?: string | null): void {
  const cleanId = (messageId || "").trim();
  if (!cleanId || typeof window === "undefined") return;
  try {
    const existing = readHeardIdList().filter((id) => id !== cleanId);
    existing.push(cleanId);
    const trimmed =
      existing.length > MAX_HEARD_IDS
        ? existing.slice(existing.length - MAX_HEARD_IDS)
        : existing;
    window.localStorage.setItem(HEARD_STORAGE_KEY, JSON.stringify(trimmed));
  } catch {
    // Fallback seguro quando storage está indisponível/cheio
  }
}

function buildDeterministicWaveform(seedKey: string): number[] {
  let hash = 2166136261;
  const source = seedKey || "softforge-audio";
  for (let i = 0; i < source.length; i += 1) {
    hash ^= source.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }

  const bars: number[] = [];
  for (let i = 0; i < WAVEFORM_BAR_COUNT; i += 1) {
    hash ^= (i + 1) * 0x9e3779b1;
    hash = Math.imul(hash ^ (hash >>> 15), 2246822519);
    const normalized = ((hash >>> 0) % 100) / 100;
    const envelope = Math.sin(((i + 1) / (WAVEFORM_BAR_COUNT + 1)) * Math.PI);
    const pct = Math.round(24 + (normalized * 0.65 + envelope * 0.35) * 76);
    bars.push(Math.max(22, Math.min(100, pct)));
  }
  return bars;
}

function formatAudioSeconds(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return "0:00";
  const rounded = Math.floor(seconds);
  const mins = Math.floor(rounded / 60);
  const secs = rounded % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

function formatRateLabel(rate: AudioPlaybackRate): string {
  return rate === 1.5 ? "1,5x" : `${rate}x`;
}

function getNextRate(current: AudioPlaybackRate): AudioPlaybackRate {
  const idx = AUDIO_PLAYBACK_RATES.indexOf(current);
  if (idx < 0) return 1;
  return AUDIO_PLAYBACK_RATES[(idx + 1) % AUDIO_PLAYBACK_RATES.length];
}

function normalizeRate(candidate: number): AudioPlaybackRate {
  if (candidate === 1.5 || candidate === 2) return candidate;
  return 1;
}

export const ChatAudioPlayer: React.FC<ChatAudioPlayerProps> = ({
  messageId,
  src,
  direction = "inbound",
  isPlayedByRecipient = false,
  compact = false,
  className,
  registerHandle,
  onEndedSequence,
  transcriptionText,
  transcriptionStatus,
  transcriptionError,
  transcriptionModel,
  isTranscribing = false,
  onTranscribe,
  onConfigureProviders,
}) => {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const waveformRef = useRef<HTMLDivElement | null>(null);
  const isScrubbingRef = useRef(false);
  const playbackRateRef = useRef<AudioPlaybackRate>(1);
  const onEndedSequenceRef = useRef(onEndedSequence);
  onEndedSequenceRef.current = onEndedSequence;

  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [playbackRate, setPlaybackRate] = useState<AudioPlaybackRate>(1);
  const [hasError, setHasError] = useState(false);
  const [copiedTranscription, setCopiedTranscription] = useState(false);
  const [expandedTranscription, setExpandedTranscription] = useState(false);
  const [heard, setHeard] = useState<boolean>(
    () => direction === "outbound" || isAudioMessageHeard(messageId)
  );

  useEffect(() => {
    setHeard(direction === "outbound" || isAudioMessageHeard(messageId));
  }, [messageId, direction]);

  useEffect(() => {
    playbackRateRef.current = playbackRate;
    if (audioRef.current) {
      audioRef.current.playbackRate = playbackRate;
    }
  }, [playbackRate]);

  useEffect(() => {
    setIsPlaying(false);
    setCurrentTime(0);
    setDuration(0);
    setHasError(false);
    setPlaybackRate(1);
    playbackRateRef.current = 1;
    setCopiedTranscription(false);
    setExpandedTranscription(false);
  }, [src, messageId]);

  const markAsHeardNow = useCallback(() => {
    if (direction === "inbound") {
      markAudioMessageHeard(messageId);
      setHeard(true);
    }
  }, [direction, messageId]);

  useEffect(() => {
    if (!registerHandle || !messageId) return;
    registerHandle(messageId, {
      playFromSequence: (inheritedRate: number) => {
        const audio = audioRef.current;
        if (!audio) return;
        const normalized = normalizeRate(inheritedRate);
        playbackRateRef.current = normalized;
        setPlaybackRate(normalized);
        audio.playbackRate = normalized;
        if (audio.duration && Number.isFinite(audio.duration) && audio.currentTime >= audio.duration) {
          audio.currentTime = 0;
        }
        markAsHeardNow();
        const playResult = audio.play();
        if (playResult && typeof playResult.catch === "function") {
          playResult.catch(() => {
            setIsPlaying(false);
          });
        }
      },
    });
    return () => {
      registerHandle(messageId, null);
    };
  }, [registerHandle, messageId, markAsHeardNow]);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;

    const handlePlay = () => {
      setIsPlaying(true);
      setHasError(false);
      audio.playbackRate = playbackRateRef.current;
      markAsHeardNow();
    };

    const handlePause = () => {
      setIsPlaying(false);
      setCurrentTime(Number.isFinite(audio.currentTime) ? audio.currentTime : 0);
    };

    const handleEnded = () => {
      setIsPlaying(false);
      setCurrentTime(0);
      markAsHeardNow();
      onEndedSequenceRef.current?.(playbackRateRef.current);
    };

    const handleTimeUpdate = () => {
      if (Number.isFinite(audio.currentTime)) {
        setCurrentTime(audio.currentTime);
      }
    };

    const handleDurationChange = () => {
      if (Number.isFinite(audio.duration) && audio.duration > 0) {
        setDuration(audio.duration);
      }
    };

    const handleError = () => {
      setIsPlaying(false);
      setHasError(true);
    };

    audio.addEventListener("play", handlePlay);
    audio.addEventListener("pause", handlePause);
    audio.addEventListener("ended", handleEnded);
    audio.addEventListener("timeupdate", handleTimeUpdate);
    audio.addEventListener("loadedmetadata", handleDurationChange);
    audio.addEventListener("durationchange", handleDurationChange);
    audio.addEventListener("error", handleError);

    return () => {
      audio.removeEventListener("play", handlePlay);
      audio.removeEventListener("pause", handlePause);
      audio.removeEventListener("ended", handleEnded);
      audio.removeEventListener("timeupdate", handleTimeUpdate);
      audio.removeEventListener("loadedmetadata", handleDurationChange);
      audio.removeEventListener("durationchange", handleDurationChange);
      audio.removeEventListener("error", handleError);
    };
  }, [markAsHeardNow]);

  const bars = useMemo(
    () => buildDeterministicWaveform(messageId || src),
    [messageId, src]
  );

  const togglePlay = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) return;
    if (!audio.paused) {
      audio.pause();
      return;
    }
    setHasError(false);
    audio.playbackRate = playbackRateRef.current;
    markAsHeardNow();
    const playResult = audio.play();
    if (playResult && typeof playResult.catch === "function") {
      playResult.catch(() => {
        setIsPlaying(false);
      });
    }
  }, [markAsHeardNow]);

  const handleCycleSpeed = useCallback((e: React.MouseEvent) => {
    e.stopPropagation();
    const next = getNextRate(playbackRateRef.current);
    playbackRateRef.current = next;
    setPlaybackRate(next);
    if (audioRef.current) {
      audioRef.current.playbackRate = next;
    }
  }, []);

  const seekByRatio = useCallback((ratio: number) => {
    const audio = audioRef.current;
    if (!audio || !Number.isFinite(ratio)) return;
    const total = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : duration;
    if (!Number.isFinite(total) || total <= 0) return;
    const clamped = Math.max(0, Math.min(1, ratio));
    const targetTime = clamped * total;
    if (!Number.isFinite(targetTime)) return;
    audio.currentTime = targetTime;
    setCurrentTime(targetTime);
  }, [duration]);

  const updateSeekFromClientX = useCallback(
    (clientX: number) => {
      if (!Number.isFinite(clientX)) return;
      const el = waveformRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      if (!Number.isFinite(rect.width) || rect.width <= 0 || !Number.isFinite(rect.left)) return;
      seekByRatio((clientX - rect.left) / rect.width);
    },
    [seekByRatio]
  );

  const handleWaveformClick = (e: React.MouseEvent<HTMLDivElement>) => {
    e.stopPropagation();
    updateSeekFromClientX(e.clientX);
  };

  const handleWaveformPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    e.stopPropagation();
    isScrubbingRef.current = true;
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      // jsdom não implementa setPointerCapture
    }
    updateSeekFromClientX(e.clientX);
  };

  const handleWaveformPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isScrubbingRef.current) return;
    updateSeekFromClientX(e.clientX);
  };

  const handleWaveformPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isScrubbingRef.current) return;
    isScrubbingRef.current = false;
    try {
      e.currentTarget.releasePointerCapture(e.pointerId);
    } catch {
      // ignore
    }
  };

  const handleContainerKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const target = e.target as HTMLElement | null;
    if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA")) {
      return;
    }
    if (e.key === " " || e.code === "Space") {
      if (target?.dataset?.testid === "chat-audio-speed-btn") {
        return;
      }
      e.preventDefault();
      e.stopPropagation();
      togglePlay();
      return;
    }
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      const audio = audioRef.current;
      if (!audio) return;
      e.preventDefault();
      e.stopPropagation();
      const delta = e.key === "ArrowLeft" ? -5 : 5;
      const baseTime = Number.isFinite(audio.currentTime) ? audio.currentTime : currentTime;
      const maxDuration =
        Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : duration;
      const nextTime =
        maxDuration > 0
          ? Math.max(0, Math.min(maxDuration, baseTime + delta))
          : Math.max(0, baseTime + delta);
      audio.currentTime = nextTime;
      setCurrentTime(nextTime);
    }
  };

  const progressRatio = duration > 0 ? Math.max(0, Math.min(1, currentTime / duration)) : 0;
  const activeBarsCount = Math.round(progressRatio * bars.length);
  const showUnheardAccent = direction === "inbound" && !heard;

  const timeLabel = useMemo(() => {
    if (isPlaying || currentTime > 0) {
      return `${formatAudioSeconds(currentTime)} / ${formatAudioSeconds(duration)}`;
    }
    return formatAudioSeconds(duration);
  }, [isPlaying, currentTime, duration]);

  const cleanTranscription = (transcriptionText || "").trim();
  const isLongTranscription = cleanTranscription.length > 240;
  const displayedTranscription =
    isLongTranscription && !expandedTranscription
      ? `${cleanTranscription.slice(0, 240).trimEnd()}...`
      : cleanTranscription;

  const showTranscriptionArea = Boolean(
    onTranscribe ||
      cleanTranscription ||
      isTranscribing ||
      transcriptionError ||
      transcriptionStatus === "failed"
  );

  const handleCopyTranscription = async (e: React.MouseEvent) => {
    e.stopPropagation();
    if (!cleanTranscription || typeof navigator === "undefined" || !navigator.clipboard) return;
    try {
      await navigator.clipboard.writeText(cleanTranscription);
      setCopiedTranscription(true);
      window.setTimeout(() => setCopiedTranscription(false), 1800);
    } catch {
      // ignora erro de clipboard
    }
  };

  return (
    <div
      data-testid="chat-audio-player"
      data-message-id={messageId}
      data-heard={heard ? "true" : "false"}
      tabIndex={0}
      onKeyDown={handleContainerKeyDown}
      className={cn(
        "flex flex-col gap-1.5 rounded-xl border border-border/70 bg-background/85 dark:bg-background/50 text-foreground outline-none focus-visible:ring-2 focus-visible:ring-primary/50 select-none my-1",
        compact ? "px-2.5 py-1.5 min-w-[230px]" : "px-3 py-2 min-w-[260px] max-w-[340px]",
        className
      )}
    >
      <div className="flex items-center gap-2.5">
        {/* Elemento de áudio real preservado no DOM sem atributo controls (zero kebab) */}
        <audio ref={audioRef} src={src} preload="metadata" className="hidden" />

      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          togglePlay();
        }}
        data-testid="chat-audio-play-btn"
        aria-label={isPlaying ? "Pausar áudio" : "Reproduzir áudio"}
        title={isPlaying ? "Pausar" : "Reproduzir"}
        className={cn(
          "shrink-0 rounded-full flex items-center justify-center transition-colors bg-primary text-primary-foreground hover:opacity-90 shadow-2xs",
          compact ? "h-8 w-8" : "h-9 w-9"
        )}
      >
        {isPlaying ? (
          <IconPlayerPauseFilled size={compact ? 15 : 17} />
        ) : (
          <IconPlayerPlayFilled size={compact ? 15 : 17} className="translate-x-[1px]" />
        )}
      </button>

      <div className="flex-1 min-w-0 space-y-1">
        <div
          ref={waveformRef}
          role="slider"
          tabIndex={0}
          data-testid="chat-audio-waveform"
          aria-label="Progresso do áudio"
          aria-valuemin={0}
          aria-valuemax={Math.round(duration || 0)}
          aria-valuenow={Math.round(currentTime)}
          onClick={handleWaveformClick}
          onPointerDown={handleWaveformPointerDown}
          onPointerMove={handleWaveformPointerMove}
          onPointerUp={handleWaveformPointerUp}
          onPointerCancel={handleWaveformPointerUp}
          className="relative flex items-center gap-[2px] h-6 cursor-pointer touch-none"
        >
          {bars.map((heightPct, idx) => {
            const isPlayed = idx < activeBarsCount;
            return (
              <span
                key={idx}
                style={{ height: `${heightPct}%` }}
                className={cn(
                  "flex-1 min-w-[2px] rounded-full transition-colors",
                  isPlayed
                    ? "bg-primary"
                    : showUnheardAccent
                      ? "bg-primary/40"
                      : "bg-muted-foreground/35"
                )}
              />
            );
          })}
        </div>

        <div className="flex items-center justify-between gap-2 text-[10px] leading-none">
          <span className="inline-flex items-center gap-1.5 font-mono tabular-nums text-muted-foreground">
            {showUnheardAccent && (
              <span
                data-testid="chat-audio-unheard-dot"
                title="Áudio não ouvido"
                className="h-1.5 w-1.5 rounded-full bg-primary shrink-0"
              />
            )}
            <span>{hasError ? "Erro ao carregar" : timeLabel}</span>
          </span>
          {direction === "outbound" && (
            <span
              data-testid="chat-audio-played-mic"
              data-played={isPlayedByRecipient ? "true" : "false"}
              title={
                isPlayedByRecipient
                  ? "Áudio ouvido pelo destinatário"
                  : "Áudio enviado"
              }
              className={cn(
                "inline-flex items-center shrink-0 transition-colors",
                isPlayedByRecipient
                  ? "text-sky-500 dark:text-sky-400"
                  : "text-muted-foreground/70"
              )}
            >
              <IconMicrophone size={12} stroke={2} />
            </span>
          )}
        </div>
      </div>

      <button
        type="button"
        onClick={handleCycleSpeed}
        data-testid="chat-audio-speed-btn"
        aria-label={`Velocidade de reprodução ${formatRateLabel(playbackRate)}`}
        title="Alternar velocidade de reprodução (1x / 1,5x / 2x)"
        className="shrink-0 h-6 min-w-[38px] px-2 rounded-full border border-border bg-muted/70 hover:bg-muted text-foreground font-mono tabular-nums text-[11px] font-semibold transition-colors"
      >
        {formatRateLabel(playbackRate)}
      </button>
      </div>

      {showTranscriptionArea && (
        <div className="pt-1.5 border-t border-border/50 flex flex-col gap-1.5">
          {isTranscribing ? (
            <div
              data-testid="chat-audio-transcribing"
              className="flex items-center gap-1.5 text-[11px] text-muted-foreground"
            >
              <IconLoader2 size={13} className="animate-spin text-primary shrink-0" />
              <span>Transcrevendo áudio...</span>
            </div>
          ) : cleanTranscription ? (
            <div className="flex flex-col gap-1">
              <div className="flex items-center justify-between gap-2 text-[10px] text-muted-foreground">
                <span className="inline-flex items-center gap-1 font-medium">
                  <IconFileText size={11} />
                  <span>Transcrição</span>
                </span>
                {transcriptionModel && (
                  <span className="truncate max-w-[140px] opacity-80" title={transcriptionModel}>
                    {transcriptionModel}
                  </span>
                )}
              </div>
              <p
                data-testid="chat-audio-transcription-text"
                className="text-[length:calc(var(--sf-chat-font-size,13px)*0.95)] leading-relaxed text-foreground whitespace-pre-wrap break-words select-text"
              >
                {displayedTranscription}
              </p>
              <div className="flex items-center flex-wrap gap-2 pt-0.5">
                {isLongTranscription && (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setExpandedTranscription((prev) => !prev);
                    }}
                    className="inline-flex items-center gap-0.5 text-[11px] font-medium text-primary hover:underline"
                  >
                    {expandedTranscription ? (
                      <>
                        <IconChevronUp size={12} />
                        <span>Recolher</span>
                      </>
                    ) : (
                      <>
                        <IconChevronDown size={12} />
                        <span>Ver completo</span>
                      </>
                    )}
                  </button>
                )}
                <button
                  type="button"
                  data-testid="chat-audio-copy-transcription-btn"
                  onClick={handleCopyTranscription}
                  className="inline-flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground transition-colors"
                >
                  {copiedTranscription ? (
                    <>
                      <IconCheck size={12} className="text-emerald-600" />
                      <span>Copiado</span>
                    </>
                  ) : (
                    <>
                      <IconCopy size={12} />
                      <span>Copiar</span>
                    </>
                  )}
                </button>
                {onTranscribe && (
                  <button
                    type="button"
                    data-testid="chat-audio-retranscribe-btn"
                    onClick={(e) => {
                      e.stopPropagation();
                      onTranscribe(true);
                    }}
                    className="inline-flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground transition-colors ml-auto"
                  >
                    <IconRefresh size={12} />
                    <span>Re-transcrever</span>
                  </button>
                )}
              </div>
            </div>
          ) : transcriptionError || transcriptionStatus === "failed" ? (
            <div
              data-testid="chat-audio-transcription-error"
              className="flex flex-col gap-1 text-[11px] text-destructive"
            >
              <div className="flex items-start gap-1.5">
                <IconAlertTriangle size={13} className="shrink-0 mt-0.5" />
                <span className="whitespace-pre-wrap break-words">
                  {transcriptionError || "Falha ao transcrever este áudio."}
                </span>
              </div>
              <div className="flex items-center flex-wrap gap-2">
                {onTranscribe && (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onTranscribe(false);
                    }}
                    className="inline-flex items-center gap-1 font-medium text-foreground hover:underline"
                  >
                    <IconRefresh size={12} />
                    <span>Tentar novamente</span>
                  </button>
                )}
                {onConfigureProviders && (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onConfigureProviders();
                    }}
                    className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
                  >
                    <span>Configurar provedor</span>
                  </button>
                )}
              </div>
            </div>
          ) : onTranscribe ? (
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                data-testid="chat-audio-transcribe-btn"
                onClick={(e) => {
                  e.stopPropagation();
                  onTranscribe(false);
                }}
                className="inline-flex items-center gap-1.5 text-[11px] font-medium text-muted-foreground hover:text-primary transition-colors"
              >
                <IconFileText size={13} />
                <span>Transcrever</span>
              </button>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
};
