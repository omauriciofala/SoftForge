/**
 * Engine WebRTC do navegador para chamadas de voz WhatsApp 1:1.
 * - AudioWorklet embutido via Blob URL (sem depender de arquivo estático externo).
 * - Coleta completa de ICE (Full ICE, sem trickle) antes de enviar SDP Offer ao backend.
 * - Envio contínuo em PCM16 LE mono 16 kHz (blocos de 20 ms = 320 amostras),
 *   incluindo quadros de silêncio quando mutado para não travar o buffer MLow de 60 ms.
 * - Seleção e troca dinâmica de microfone / saída de áudio (setSinkId quando suportado),
 *   medidores de nível RMS (TX/RX), tom de chamada (ringback) e feedback sonoro.
 */

export const VOICE_SAMPLE_RATE = 16000;
export const VOICE_FRAME_SAMPLES = 320; // 20 ms @ 16 kHz
const PCM_CHANNEL_LABEL = "pcm";
const ICE_GATHER_TIMEOUT_MS = 4000;
const LEVEL_EMIT_INTERVAL_MS = 120;

const STORAGE_INPUT_DEVICE_KEY = "softforge_voice_input_device_id";
const STORAGE_OUTPUT_DEVICE_KEY = "softforge_voice_output_device_id";

export const CAPTURE_PROCESSOR_NAME = "softforge-voice-capture";

export const CAPTURE_WORKLET_SOURCE = `
class SoftForgeVoiceCapture extends AudioWorkletProcessor {
  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (channel) {
      this.port.postMessage(channel.slice(0));
    }
    return true;
  }
}
registerProcessor("${CAPTURE_PROCESSOR_NAME}", SoftForgeVoiceCapture);
`;

export interface SavedAudioDevices {
  inputDeviceId: string;
  outputDeviceId: string;
}

export interface EnumeratedAudioDevices {
  inputs: MediaDeviceInfo[];
  outputs: MediaDeviceInfo[];
  canSelectOutput: boolean;
}

export interface VoiceWebRtcSession {
  sdpOffer: string;
  applyAnswer: (sdpAnswer: string) => Promise<void>;
  setMuted: (muted: boolean) => void;
  setInputDevice: (deviceId: string) => Promise<void>;
  setOutputDevice: (deviceId: string) => Promise<void>;
  stop: () => void;
}

export interface RingtonePlayer {
  start: () => void;
  setMuted: (muted: boolean) => void;
  stop: () => void;
}

type AudioContextWithSink = AudioContext & {
  setSinkId?: (sinkId: string) => Promise<void>;
};

export function getSavedAudioDevices(): SavedAudioDevices {
  if (typeof localStorage === "undefined") {
    return { inputDeviceId: "", outputDeviceId: "" };
  }
  try {
    return {
      inputDeviceId: localStorage.getItem(STORAGE_INPUT_DEVICE_KEY) || "",
      outputDeviceId: localStorage.getItem(STORAGE_OUTPUT_DEVICE_KEY) || "",
    };
  } catch {
    return { inputDeviceId: "", outputDeviceId: "" };
  }
}

export function saveAudioDevices(prefs: Partial<SavedAudioDevices>): void {
  if (typeof localStorage === "undefined") return;
  try {
    if (prefs.inputDeviceId !== undefined) {
      if (prefs.inputDeviceId) {
        localStorage.setItem(STORAGE_INPUT_DEVICE_KEY, prefs.inputDeviceId);
      } else {
        localStorage.removeItem(STORAGE_INPUT_DEVICE_KEY);
      }
    }
    if (prefs.outputDeviceId !== undefined) {
      if (prefs.outputDeviceId) {
        localStorage.setItem(STORAGE_OUTPUT_DEVICE_KEY, prefs.outputDeviceId);
      } else {
        localStorage.removeItem(STORAGE_OUTPUT_DEVICE_KEY);
      }
    }
  } catch {
    // Storage indisponível ou bloqueado
  }
}

export function supportsOutputDeviceSelection(): boolean {
  const Ctor = getAudioContextCtor();
  if (!Ctor) return false;
  return typeof (Ctor.prototype as AudioContextWithSink).setSinkId === "function";
}

export async function enumerateAudioDevices(): Promise<EnumeratedAudioDevices> {
  const canSelectOutput = supportsOutputDeviceSelection();
  if (
    typeof navigator === "undefined" ||
    !navigator.mediaDevices ||
    typeof navigator.mediaDevices.enumerateDevices !== "function"
  ) {
    return { inputs: [], outputs: [], canSelectOutput };
  }
  try {
    const all = await navigator.mediaDevices.enumerateDevices();
    return {
      inputs: all.filter((d) => d.kind === "audioinput"),
      outputs: all.filter((d) => d.kind === "audiooutput"),
      canSelectOutput,
    };
  } catch {
    return { inputs: [], outputs: [], canSelectOutput };
  }
}

function downsampleTo16k(
  input: Float32Array,
  sourceRate: number
): Float32Array {
  if (sourceRate === VOICE_SAMPLE_RATE) {
    return input;
  }
  const ratio = sourceRate / VOICE_SAMPLE_RATE;
  const outLength = Math.max(1, Math.floor(input.length / ratio));
  const out = new Float32Array(outLength);
  for (let i = 0; i < outLength; i += 1) {
    const srcIdx = i * ratio;
    const idx0 = Math.floor(srcIdx);
    const idx1 = Math.min(input.length - 1, idx0 + 1);
    const frac = srcIdx - idx0;
    out[i] = input[idx0] * (1 - frac) + input[idx1] * frac;
  }
  return out;
}

function computeNormalizedRms(samples: Float32Array): number {
  if (samples.length === 0) return 0;
  let sumSq = 0;
  for (let i = 0; i < samples.length; i += 1) {
    const s = samples[i] || 0;
    sumSq += s * s;
  }
  const rms = Math.sqrt(sumSq / samples.length);
  return Math.min(1, Math.max(0, rms * 3.5));
}

function float32ToInt16LEBuffer(samples: Float32Array): ArrayBuffer {
  const buf = new ArrayBuffer(samples.length * 2);
  const view = new DataView(buf);
  for (let i = 0; i < samples.length; i += 1) {
    const s = Math.max(-1, Math.min(1, samples[i] || 0));
    const v = s < 0 ? s * 0x8000 : s * 0x7fff;
    view.setInt16(i * 2, v, true);
  }
  return buf;
}

function int16LEToFloat32(data: ArrayBuffer | Uint8Array): Float32Array<ArrayBuffer> {
  const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
  const sampleCount = Math.floor(bytes.byteLength / 2);
  const view = new DataView(bytes.buffer, bytes.byteOffset, sampleCount * 2);
  const out = new Float32Array(new ArrayBuffer(sampleCount * 4));
  for (let i = 0; i < sampleCount; i += 1) {
    out[i] = view.getInt16(i * 2, true) / 32768;
  }
  return out;
}

function getAudioContextCtor(): typeof AudioContext | null {
  if (typeof window === "undefined") return null;
  const win = window as unknown as {
    AudioContext?: typeof AudioContext;
    webkitAudioContext?: typeof AudioContext;
  };
  return win.AudioContext || win.webkitAudioContext || null;
}

async function acquireMicrophoneStream(deviceId?: string): Promise<MediaStream> {
  const audioConstraints: MediaTrackConstraints = {
    echoCancellation: true,
    noiseSuppression: true,
    autoGainControl: true,
  };
  if (deviceId) {
    audioConstraints.deviceId = { ideal: deviceId };
  }
  return navigator.mediaDevices.getUserMedia({
    audio: audioConstraints,
    video: false,
  });
}

async function applyOutputSinkId(
  ctx: AudioContext,
  outputDeviceId?: string
): Promise<void> {
  if (!outputDeviceId) return;
  const withSink = ctx as AudioContextWithSink;
  if (typeof withSink.setSinkId === "function") {
    try {
      await withSink.setSinkId(outputDeviceId);
    } catch {
      // Navegador não suporta troca de saída ou dispositivo desconectado
    }
  }
}

async function waitForIceGatheringComplete(
  pc: RTCPeerConnection
): Promise<void> {
  if (pc.iceGatheringState === "complete") {
    return;
  }
  await new Promise<void>((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      pc.removeEventListener("icegatheringstatechange", onChange);
      window.clearTimeout(timer);
      resolve();
    };
    const onChange = () => {
      if (pc.iceGatheringState === "complete") {
        finish();
      }
    };
    const timer = window.setTimeout(finish, ICE_GATHER_TIMEOUT_MS);
    pc.addEventListener("icegatheringstatechange", onChange);
  });
}

export async function startWebRtcCallSession(opts?: {
  inputDeviceId?: string;
  outputDeviceId?: string;
  onConnectionState?: (state: string) => void;
  onAudioLevels?: (levels: { tx: number; rx: number }) => void;
}): Promise<VoiceWebRtcSession> {
  if (
    typeof navigator === "undefined" ||
    !navigator.mediaDevices ||
    typeof navigator.mediaDevices.getUserMedia !== "function"
  ) {
    throw new Error(
      "Seu navegador não oferece acesso ao microfone (verifique HTTPS e permissões)."
    );
  }
  if (typeof RTCPeerConnection === "undefined") {
    throw new Error("WebRTC não é suportado neste navegador.");
  }

  const AudioCtx = getAudioContextCtor();
  if (!AudioCtx) {
    throw new Error("Web Audio API indisponível neste navegador.");
  }

  let stream: MediaStream;
  try {
    stream = await acquireMicrophoneStream(opts?.inputDeviceId);
  } catch {
    throw new Error(
      "Permissão de microfone negada ou dispositivo de áudio não encontrado."
    );
  }

  const pc = new RTCPeerConnection({
    iceServers: [{ urls: "stun:stun.l.google.com:19302" }],
  });
  const dc = pc.createDataChannel(PCM_CHANNEL_LABEL, { ordered: true });
  dc.binaryType = "arraybuffer";

  const audioCtx = new AudioCtx();
  if (audioCtx.state === "suspended") {
    await audioCtx.resume().catch(() => {});
  }
  await applyOutputSinkId(audioCtx, opts?.outputDeviceId);

  let stopped = false;
  let muted = false;
  let workletNode: AudioWorkletNode | null = null;
  let scriptNode: ScriptProcessorNode | null = null;
  let workletBlobUrl: string | null = null;
  let nextPlayTime = 0;
  let captureQueue: number[] = [];
  let lastLevelEmit = 0;
  let latestTxLevel = 0;
  let latestRxLevel = 0;
  const silenceBuf = float32ToInt16LEBuffer(new Float32Array(VOICE_FRAME_SAMPLES));

  let sourceNode = audioCtx.createMediaStreamSource(stream);

  const emitLevels = (force = false) => {
    if (!opts?.onAudioLevels || stopped) return;
    const now = Date.now();
    if (!force && now - lastLevelEmit < LEVEL_EMIT_INTERVAL_MS) return;
    lastLevelEmit = now;
    opts.onAudioLevels({ tx: latestTxLevel, rx: latestRxLevel });
    latestRxLevel *= 0.6;
  };

  const enqueueAndSendPcm = (chunk: Float32Array) => {
    if (stopped || dc.readyState !== "open") return;
    latestTxLevel = muted ? 0 : computeNormalizedRms(chunk);
    emitLevels();

    const resampled = downsampleTo16k(chunk, audioCtx.sampleRate);
    for (let i = 0; i < resampled.length; i += 1) {
      captureQueue.push(resampled[i]);
    }
    while (captureQueue.length >= VOICE_FRAME_SAMPLES) {
      const frame = captureQueue.slice(0, VOICE_FRAME_SAMPLES);
      captureQueue = captureQueue.slice(VOICE_FRAME_SAMPLES);
      try {
        dc.send(muted ? silenceBuf : float32ToInt16LEBuffer(new Float32Array(frame)));
      } catch {
        break;
      }
    }
  };

  // Timer contínuo para manter silêncio ritmado a cada 20 ms durante o mute
  const silenceKeepAlive = window.setInterval(() => {
    if (stopped || dc.readyState !== "open") return;
    if (muted && captureQueue.length < VOICE_FRAME_SAMPLES) {
      try {
        dc.send(silenceBuf);
      } catch {
        // Canal fechando
      }
    }
  }, 20);

  if (
    audioCtx.audioWorklet &&
    typeof Blob !== "undefined" &&
    typeof URL.createObjectURL === "function"
  ) {
    try {
      const blob = new Blob([CAPTURE_WORKLET_SOURCE], {
        type: "application/javascript",
      });
      workletBlobUrl = URL.createObjectURL(blob);
      await audioCtx.audioWorklet.addModule(workletBlobUrl);
      workletNode = new AudioWorkletNode(audioCtx, CAPTURE_PROCESSOR_NAME);
      workletNode.port.onmessage = (ev: MessageEvent<Float32Array>) => {
        if (ev.data && ev.data.length > 0) {
          enqueueAndSendPcm(ev.data);
        }
      };
      sourceNode.connect(workletNode);
    } catch {
      workletNode = null;
    }
  }

  if (!workletNode && typeof audioCtx.createScriptProcessor === "function") {
    scriptNode = audioCtx.createScriptProcessor(1024, 1, 1);
    scriptNode.onaudioprocess = (ev: AudioProcessingEvent) => {
      const input = ev.inputBuffer.getChannelData(0);
      if (input && input.length > 0) {
        enqueueAndSendPcm(input);
      }
    };
    sourceNode.connect(scriptNode);
    scriptNode.connect(audioCtx.destination);
  }

  dc.onmessage = (ev: MessageEvent) => {
    if (stopped || typeof ev.data === "string") return;
    const pcmData =
      ev.data instanceof ArrayBuffer
        ? ev.data
        : ev.data instanceof Uint8Array
          ? ev.data
          : null;
    if (!pcmData) return;
    const floats = int16LEToFloat32(pcmData);
    if (floats.length === 0) return;

    latestRxLevel = computeNormalizedRms(floats);
    emitLevels();

    const buffer = audioCtx.createBuffer(1, floats.length, VOICE_SAMPLE_RATE);
    buffer.copyToChannel(floats, 0);
    const player = audioCtx.createBufferSource();
    player.buffer = buffer;
    player.connect(audioCtx.destination);

    const now = audioCtx.currentTime;
    if (nextPlayTime < now) {
      nextPlayTime = now + 0.02;
    }
    player.start(nextPlayTime);
    nextPlayTime += buffer.duration;
  };

  const reportConnState = () => {
    const connState = pc.connectionState || pc.iceConnectionState || "new";
    if (
      pc.iceConnectionState === "failed" ||
      pc.iceConnectionState === "disconnected"
    ) {
      opts?.onConnectionState?.(pc.iceConnectionState);
      return;
    }
    opts?.onConnectionState?.(connState);
  };

  pc.onconnectionstatechange = reportConnState;
  pc.oniceconnectionstatechange = reportConnState;

  const setInputDevice = async (deviceId: string): Promise<void> => {
    if (stopped) return;
    const nextStream = await acquireMicrophoneStream(deviceId || undefined);
    const nextSource = audioCtx.createMediaStreamSource(nextStream);
    try {
      sourceNode.disconnect();
    } catch {
      // noop
    }
    try {
      stream.getTracks().forEach((t) => t.stop());
    } catch {
      // noop
    }
    stream = nextStream;
    sourceNode = nextSource;
    if (workletNode) {
      sourceNode.connect(workletNode);
    } else if (scriptNode) {
      sourceNode.connect(scriptNode);
    }
  };

  const setOutputDevice = async (deviceId: string): Promise<void> => {
    if (stopped) return;
    await applyOutputSinkId(audioCtx, deviceId || undefined);
  };

  const stop = () => {
    if (stopped) return;
    stopped = true;
    window.clearInterval(silenceKeepAlive);
    captureQueue = [];
    try {
      workletNode?.port.close();
      workletNode?.disconnect();
    } catch {
      // noop
    }
    try {
      scriptNode?.disconnect();
    } catch {
      // noop
    }
    try {
      sourceNode.disconnect();
    } catch {
      // noop
    }
    try {
      stream.getTracks().forEach((t) => t.stop());
    } catch {
      // noop
    }
    try {
      dc.close();
    } catch {
      // noop
    }
    try {
      pc.close();
    } catch {
      // noop
    }
    try {
      void audioCtx.close();
    } catch {
      // noop
    }
    if (workletBlobUrl) {
      try {
        URL.revokeObjectURL(workletBlobUrl);
      } catch {
        // noop
      }
    }
  };

  try {
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    await waitForIceGatheringComplete(pc);
    const sdpOffer = pc.localDescription?.sdp || "";
    if (!sdpOffer) {
      throw new Error("Não foi possível gerar a oferta SDP WebRTC.");
    }
    return {
      sdpOffer,
      applyAnswer: async (sdpAnswer: string) => {
        if (stopped || !sdpAnswer.trim()) return;
        await pc.setRemoteDescription({ type: "answer", sdp: sdpAnswer });
      },
      setMuted: (nextMuted: boolean) => {
        muted = nextMuted;
        if (nextMuted) {
          latestTxLevel = 0;
          emitLevels(true);
        }
      },
      setInputDevice,
      setOutputDevice,
      stop,
    };
  } catch (err) {
    stop();
    throw err;
  }
}

export async function createMicrophoneMeter(opts: {
  deviceId?: string;
  onLevel: (level: number) => void;
}): Promise<{ stop: () => void }> {
  if (
    typeof navigator === "undefined" ||
    !navigator.mediaDevices ||
    typeof navigator.mediaDevices.getUserMedia !== "function"
  ) {
    throw new Error("Microfone indisponível neste navegador.");
  }
  const AudioCtx = getAudioContextCtor();
  if (!AudioCtx) {
    throw new Error("Web Audio API indisponível neste navegador.");
  }

  const stream = await acquireMicrophoneStream(opts.deviceId);
  const ctx = new AudioCtx();
  if (ctx.state === "suspended") {
    await ctx.resume().catch(() => {});
  }
  const source = ctx.createMediaStreamSource(stream);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 256;
  source.connect(analyser);

  const data = new Float32Array(analyser.fftSize);
  let stopped = false;

  const timer = window.setInterval(() => {
    if (stopped) return;
    if (typeof analyser.getFloatTimeDomainData === "function") {
      analyser.getFloatTimeDomainData(data);
      opts.onLevel(computeNormalizedRms(data));
    }
  }, 80);

  return {
    stop: () => {
      if (stopped) return;
      stopped = true;
      window.clearInterval(timer);
      opts.onLevel(0);
      try {
        source.disconnect();
      } catch {
        // noop
      }
      try {
        stream.getTracks().forEach((t) => t.stop());
      } catch {
        // noop
      }
      try {
        void ctx.close();
      } catch {
        // noop
      }
    },
  };
}

export function createRingtonePlayer(): RingtonePlayer {
  let active = false;
  let muted = false;
  let timer: number | null = null;
  let ctx: AudioContext | null = null;

  const playPulse = () => {
    if (!active || muted) return;
    const AudioCtx = getAudioContextCtor();
    if (!AudioCtx) return;
    try {
      if (!ctx || ctx.state === "closed") {
        ctx = new AudioCtx();
      }
      if (ctx.state === "suspended") {
        void ctx.resume().catch(() => {});
      }
      const now = ctx.currentTime;
      const gain = ctx.createGain();
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(0.05, now + 0.05);
      gain.gain.setValueAtTime(0.05, now + 0.85);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.95);
      gain.connect(ctx.destination);

      const osc1 = ctx.createOscillator();
      const osc2 = ctx.createOscillator();
      osc1.type = "sine";
      osc2.type = "sine";
      osc1.frequency.setValueAtTime(440, now);
      osc2.frequency.setValueAtTime(480, now);
      osc1.connect(gain);
      osc2.connect(gain);
      osc1.start(now);
      osc2.start(now);
      osc1.stop(now + 1.0);
      osc2.stop(now + 1.0);
    } catch {
      // Autoplay bloqueado ou ambiente sem Web Audio API (ex.: jsdom)
    }
  };

  return {
    start: () => {
      if (active) return;
      active = true;
      playPulse();
      timer = window.setInterval(playPulse, 3000);
    },
    setMuted: (nextMuted: boolean) => {
      muted = nextMuted;
    },
    stop: () => {
      active = false;
      if (timer !== null) {
        window.clearInterval(timer);
        timer = null;
      }
      if (ctx) {
        try {
          void ctx.close();
        } catch {
          // noop
        }
        ctx = null;
      }
    },
  };
}

/**
 * Tom de chamada de saída (ringback padrão BR: 425 Hz, 1s ligado / 4s desligado).
 */
export function createRingbackPlayer(): RingtonePlayer {
  let active = false;
  let muted = false;
  let timer: number | null = null;
  let ctx: AudioContext | null = null;

  const playPulse = () => {
    if (!active || muted) return;
    const AudioCtx = getAudioContextCtor();
    if (!AudioCtx) return;
    try {
      if (!ctx || ctx.state === "closed") {
        ctx = new AudioCtx();
      }
      if (ctx.state === "suspended") {
        void ctx.resume().catch(() => {});
      }
      const now = ctx.currentTime;
      const gain = ctx.createGain();
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(0.04, now + 0.04);
      gain.gain.setValueAtTime(0.04, now + 0.92);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 1.0);
      gain.connect(ctx.destination);

      const osc = ctx.createOscillator();
      osc.type = "sine";
      osc.frequency.setValueAtTime(425, now);
      osc.connect(gain);
      osc.start(now);
      osc.stop(now + 1.05);
    } catch {
      // noop em jsdom ou autoplay bloqueado
    }
  };

  return {
    start: () => {
      if (active) return;
      active = true;
      playPulse();
      timer = window.setInterval(playPulse, 5000);
    },
    setMuted: (nextMuted: boolean) => {
      muted = nextMuted;
    },
    stop: () => {
      active = false;
      if (timer !== null) {
        window.clearInterval(timer);
        timer = null;
      }
      if (ctx) {
        try {
          void ctx.close();
        } catch {
          // noop
        }
        ctx = null;
      }
    },
  };
}

export function playCallFeedbackTone(kind: "connected" | "ended"): void {
  const AudioCtx = getAudioContextCtor();
  if (!AudioCtx) return;
  try {
    const ctx = new AudioCtx();
    if (ctx.state === "suspended") {
      void ctx.resume().catch(() => {});
    }
    const now = ctx.currentTime;
    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(0.04, now + 0.015);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.14);
    gain.connect(ctx.destination);

    const osc = ctx.createOscillator();
    osc.type = "sine";
    osc.frequency.setValueAtTime(kind === "connected" ? 660 : 320, now);
    osc.connect(gain);
    osc.start(now);
    osc.stop(now + 0.15);
    window.setTimeout(() => {
      try {
        void ctx.close();
      } catch {
        // noop
      }
    }, 300);
  } catch {
    // noop em jsdom ou autoplay bloqueado
  }
}
