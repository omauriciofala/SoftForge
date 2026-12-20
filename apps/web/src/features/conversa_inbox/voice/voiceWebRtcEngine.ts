/**
 * Engine WebRTC do navegador para chamadas de voz WhatsApp 1:1.
 * - AudioWorklet embutido via Blob URL (sem depender de arquivo estático externo).
 * - Coleta completa de ICE (Full ICE, sem trickle) antes de enviar SDP Offer ao backend.
 * - Envio contínuo em PCM16 LE mono 16 kHz (blocos de 20 ms = 320 amostras),
 *   incluindo quadros de silêncio quando mutado para não travar o buffer MLow de 60 ms.
 */

export const VOICE_SAMPLE_RATE = 16000;
export const VOICE_FRAME_SAMPLES = 320; // 20 ms @ 16 kHz
const PCM_CHANNEL_LABEL = "pcm";
const ICE_GATHER_TIMEOUT_MS = 4000;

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

export interface VoiceWebRtcSession {
  sdpOffer: string;
  applyAnswer: (sdpAnswer: string) => Promise<void>;
  setMuted: (muted: boolean) => void;
  stop: () => void;
}

export interface RingtonePlayer {
  start: () => void;
  setMuted: (muted: boolean) => void;
  stop: () => void;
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
  onConnectionState?: (state: string) => void;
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
    stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
      video: false,
    });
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

  let stopped = false;
  let muted = false;
  let workletNode: AudioWorkletNode | null = null;
  let scriptNode: ScriptProcessorNode | null = null;
  let workletBlobUrl: string | null = null;
  let nextPlayTime = 0;
  let captureQueue: number[] = [];
  const silenceBuf = float32ToInt16LEBuffer(new Float32Array(VOICE_FRAME_SAMPLES));

  const sourceNode = audioCtx.createMediaStreamSource(stream);

  const enqueueAndSendPcm = (chunk: Float32Array) => {
    if (stopped || dc.readyState !== "open") return;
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

  if (audioCtx.audioWorklet && typeof Blob !== "undefined" && typeof URL.createObjectURL === "function") {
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

  pc.onconnectionstatechange = () => {
    opts?.onConnectionState?.(pc.connectionState);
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
      },
      stop,
    };
  } catch (err) {
    stop();
    throw err;
  }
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
