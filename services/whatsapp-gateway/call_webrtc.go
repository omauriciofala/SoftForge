package main

import (
	"errors"
	"log/slog"
	"os"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/pion/ice/v4"
	"github.com/pion/webrtc/v4"
	"github.com/softforge/whatsapp-gateway/internal/voip/media"
)

const pcmChannelLabel = "pcm"

// WebRTCConfig define a rede ICE/UDP mux usada pela perna WebRTC com o navegador.
type WebRTCConfig struct {
	UDPPort   int
	PublicIPs []string
	STUNURLs  []string
}

// CallMediaTelemetry registra métricas leves de áudio para diagnóstico (DTX/silêncio vs falha NAT/SRTP/codec).
type CallMediaTelemetry struct {
	RXPackets        uint64 `json:"rx_packets"`
	TXPackets        uint64 `json:"tx_packets"`
	RXNonZeroSamples uint64 `json:"rx_nonzero_samples"`
	TXNonZeroSamples uint64 `json:"tx_nonzero_samples"`
	ConnectedMs      int64  `json:"connected_ms"`
}

// buildBrowserWebRTCAPI cria a API Pion WebRTC com 1 porta UDP mux fixa (quando configurada),
// reescrita opcional de IP público (NAT1To1/Host) e servidores STUN públicos (sem TURN externo).
func buildBrowserWebRTCAPI(cfg WebRTCConfig) (*webrtc.API, webrtc.Configuration, error) {
	rtcCfg := webrtc.Configuration{}
	if len(cfg.STUNURLs) > 0 {
		rtcCfg.ICEServers = []webrtc.ICEServer{
			{URLs: cfg.STUNURLs},
		}
	}

	if cfg.UDPPort <= 0 && len(cfg.PublicIPs) == 0 {
		return webrtc.NewAPI(), rtcCfg, nil
	}

	se := webrtc.SettingEngine{}
	if cfg.UDPPort > 0 {
		opts := []ice.UDPMuxFromPortOption{ice.UDPMuxFromPortWithNetworks(ice.NetworkTypeUDP4)}
		if iface := detectDefaultRouteInterface(); iface != "" {
			opts = append(opts, ice.UDPMuxFromPortWithInterfaceFilter(func(name string) bool {
				return name == iface
			}))
		}
		mux, err := ice.NewMultiUDPMuxFromPort(cfg.UDPPort, opts...)
		if err != nil {
			return nil, rtcCfg, err
		}
		se.SetICEUDPMux(mux)
	}

	if len(cfg.PublicIPs) > 0 {
		if err := se.SetICEAddressRewriteRules(webrtc.ICEAddressRewriteRule{
			External:        cfg.PublicIPs,
			AsCandidateType: webrtc.ICECandidateTypeHost,
		}); err != nil {
			return nil, rtcCfg, err
		}
	}

	return webrtc.NewAPI(webrtc.WithSettingEngine(se)), rtcCfg, nil
}

func detectDefaultRouteInterface() string {
	data, err := os.ReadFile("/proc/net/route")
	if err != nil {
		return ""
	}
	return parseDefaultRouteInterface(string(data))
}

func parseDefaultRouteInterface(table string) string {
	for _, line := range strings.Split(table, "\n")[1:] {
		fields := strings.Fields(line)
		if len(fields) >= 4 && fields[1] == "00000000" && fields[0] != "" {
			return fields[0]
		}
	}
	return ""
}

// CallBridge adapta a perna WebRTC do navegador (DataChannel "pcm", PCM16 LE mono 16 kHz)
// ao motor VoIP pure-Go ([]float32).
type CallBridge struct {
	pc  *webrtc.PeerConnection
	dc  atomic.Pointer[webrtc.DataChannel]
	log *slog.Logger

	mediaConnected    atomic.Bool
	connectedAtUnixMs atomic.Int64
	rxPackets         atomic.Uint64
	txPackets         atomic.Uint64
	rxNonZeroSamples  atomic.Uint64
	txNonZeroSamples  atomic.Uint64
	closeOnce         sync.Once
	closed            atomic.Bool

	// OnBrowserPCM é chamado com áudio 16 kHz mono do microfone somente após mediaConnected=true.
	OnBrowserPCM func(pcm []float32)
	// OnTerminalICE é acionado quando o ICE entra em failed ou closed.
	OnTerminalICE func()
}

// NewCallBridge negocia uma oferta SDP com coleta completa de ICE (Full ICE, sem trickle)
// abrindo o DataChannel ordenado "pcm".
func NewCallBridge(api *webrtc.API, rtcCfg webrtc.Configuration, offerSDP string, logger *slog.Logger) (*CallBridge, string, error) {
	if logger == nil {
		logger = slog.Default()
	}
	pc, err := api.NewPeerConnection(rtcCfg)
	if err != nil {
		return nil, "", err
	}

	br := &CallBridge{pc: pc, log: logger}

	pc.OnDataChannel(func(dc *webrtc.DataChannel) {
		if dc.Label() != pcmChannelLabel {
			return
		}
		br.dc.Store(dc)
		dc.OnMessage(func(msg webrtc.DataChannelMessage) {
			if br.closed.Load() || len(msg.Data) < 2 {
				return
			}
			// Lição #3 DeskVoice: descartar áudio antes da perna WhatsApp estar connected
			// para não saturar o buffer de 240 ms do encoder MLow.
			if !br.mediaConnected.Load() {
				return
			}
			pcmLen := len(msg.Data) - (len(msg.Data) % 2)
			pcm := media.PCMInt16LEToFloat32(msg.Data[:pcmLen])
			br.rxPackets.Add(1)
			var nonZero uint64
			for _, s := range pcm {
				if s != 0 {
					nonZero++
				}
			}
			if nonZero > 0 {
				br.rxNonZeroSamples.Add(nonZero)
			}
			if cb := br.OnBrowserPCM; cb != nil {
				cb(pcm)
			}
		})
	})

	pc.OnICEConnectionStateChange(func(state webrtc.ICEConnectionState) {
		br.log.Debug("estado ICE do navegador", "state", state.String())
		if state == webrtc.ICEConnectionStateFailed || state == webrtc.ICEConnectionStateClosed {
			if cb := br.OnTerminalICE; cb != nil {
				cb()
			}
		}
	})

	if err := pc.SetRemoteDescription(webrtc.SessionDescription{
		Type: webrtc.SDPTypeOffer,
		SDP:  offerSDP,
	}); err != nil {
		_ = pc.Close()
		return nil, "", err
	}

	answer, err := pc.CreateAnswer(nil)
	if err != nil {
		_ = pc.Close()
		return nil, "", err
	}

	gatherComplete := webrtc.GatheringCompletePromise(pc)
	if err := pc.SetLocalDescription(answer); err != nil {
		_ = pc.Close()
		return nil, "", err
	}
	<-gatherComplete

	localDesc := pc.LocalDescription()
	if localDesc == nil || localDesc.SDP == "" {
		_ = pc.Close()
		return nil, "", errors.New("resposta SDP local vazia")
	}

	return br, localDesc.SDP, nil
}

// SetMediaConnected libera ou bloqueia o fluxo de áudio vindo do navegador.
func (b *CallBridge) SetMediaConnected(connected bool) {
	if b == nil {
		return
	}
	b.mediaConnected.Store(connected)
	if connected {
		b.connectedAtUnixMs.CompareAndSwap(0, time.Now().UnixMilli())
	}
}

// WritePCM envia áudio 16 kHz mono float32 ao navegador como PCM16 LE no DataChannel "pcm".
func (b *CallBridge) WritePCM(pcm []float32) error {
	if b == nil || b.closed.Load() || len(pcm) == 0 {
		return nil
	}
	dc := b.dc.Load()
	if dc == nil {
		return nil
	}
	if err := dc.Send(media.PCMFloat32ToInt16LE(pcm)); err != nil {
		return err
	}
	b.txPackets.Add(1)
	var nonZero uint64
	for _, s := range pcm {
		if s != 0 {
			nonZero++
		}
	}
	if nonZero > 0 {
		b.txNonZeroSamples.Add(nonZero)
	}
	return nil
}

// TelemetrySnapshot retorna métricas agregadas de RX/TX e duração conectada.
func (b *CallBridge) TelemetrySnapshot() CallMediaTelemetry {
	if b == nil {
		return CallMediaTelemetry{}
	}
	var connectedMs int64
	if start := b.connectedAtUnixMs.Load(); start > 0 {
		connectedMs = time.Since(time.UnixMilli(start)).Milliseconds()
		if connectedMs < 0 {
			connectedMs = 0
		}
	}
	return CallMediaTelemetry{
		RXPackets:        b.rxPackets.Load(),
		TXPackets:        b.txPackets.Load(),
		RXNonZeroSamples: b.rxNonZeroSamples.Load(),
		TXNonZeroSamples: b.txNonZeroSamples.Load(),
		ConnectedMs:      connectedMs,
	}
}

// Close encerra o PeerConnection de forma idempotente.
func (b *CallBridge) Close() {
	if b == nil {
		return
	}
	b.closeOnce.Do(func() {
		b.closed.Store(true)
		b.mediaConnected.Store(false)
		if b.pc != nil {
			_ = b.pc.Close()
		}
	})
}
