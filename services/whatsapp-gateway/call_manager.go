package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"sort"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/pion/webrtc/v4"
	voipcall "github.com/softforge/whatsapp-gateway/internal/voip/call"
	"github.com/softforge/whatsapp-gateway/internal/voip/codec/mlow"
	"github.com/softforge/whatsapp-gateway/internal/voip/codec/nativemlow"
	"github.com/softforge/whatsapp-gateway/internal/voip/codec/opus"
	voipcore "github.com/softforge/whatsapp-gateway/internal/voip/core"
	"github.com/softforge/whatsapp-gateway/internal/voip/engine"
	"github.com/softforge/whatsapp-gateway/internal/voip/extension/audio"
	"go.mau.fi/whatsmeow"
	waBinary "go.mau.fi/whatsmeow/binary"
	"go.mau.fi/whatsmeow/types"
)

const defaultOfflineReplayMaxWindow = 25 * time.Second

// ActiveCallRecord representa o snapshot serializável de uma chamada em andamento ou tocando.
type ActiveCallRecord struct {
	InstanceID  string `json:"instance_id"`
	CallID      string `json:"call_id"`
	Direction   string `json:"direction"` // "inbound" | "outbound"
	PeerJID     string `json:"peer_jid"`
	PeerPhone   string `json:"peer_phone"`
	State       string `json:"state"` // "ringing" | "connecting" | "active" | "reconnecting" | "ended"
	StartedAt   string `json:"started_at"`
	ConnectedAt string `json:"connected_at,omitempty"`
	Muted       bool   `json:"muted"`
}

// SessionCallController gerencia chamadas de voz 1:1 de uma sessão whatsmeow específica.
// Ele é sempre recriado/reassociado quando o *whatsmeow.Client muda (re-pair/start/restore),
// evitando o bug de manter referência ao cliente antigo (Lição #1 DeskVoice).
type SessionCallController struct {
	server     *GatewayServer
	instanceID string
	client     *whatsmeow.Client
	voipClient *voipcall.Client
	log        *slog.Logger

	mu          sync.Mutex
	bridges     map[string]*CallBridge
	records     map[string]*ActiveCallRecord
	endedSent   map[string]bool
	graceTimers map[string]*time.Timer
	graceDur    time.Duration

	offlineReplaying atomic.Bool
	replayGen        atomic.Int64
	closed           atomic.Bool
}

func newSessionCallController(server *GatewayServer, instanceID string, client *whatsmeow.Client) *SessionCallController {
	log := server.getCallLogger().With("instance_id", instanceID)
	graceSecs := server.config.CallGraceSeconds
	if graceSecs <= 0 {
		graceSecs = 15
	}
	maxCalls := server.config.CallMaxPerSession
	if maxCalls <= 0 {
		maxCalls = 20
	}

	ctrl := &SessionCallController{
		server:      server,
		instanceID:  instanceID,
		client:      client,
		log:         log,
		bridges:     make(map[string]*CallBridge),
		records:     make(map[string]*ActiveCallRecord),
		endedSent:   make(map[string]bool),
		graceTimers: make(map[string]*time.Timer),
		graceDur:    time.Duration(graceSecs) * time.Second,
	}

	if client != nil {
		ctrl.voipClient = voipcall.NewClient(
			newWhatsmeowCallSocket(client),
			log,
			ctrl.makeExtensions,
			maxCalls,
			ctrl.wireCall,
			nil,
		)
	}
	return ctrl
}

func (c *SessionCallController) makeExtensions() []engine.Extension {
	var exts []engine.Extension
	if codec, err := mlow.NewMLowCodec(mlow.DefaultCodecOptions); err == nil {
		wrapped, mode := nativemlow.WrapEncoder(codec)
		c.log.Debug("codec de voz pronto", "encoder", mode)
		exts = append(exts, audio.New(opus.WithFallback(wrapped)))
	} else {
		c.log.Warn("codec MLow indisponível; chamada seguirá sem áudio", "err", err)
	}
	return exts
}

func (c *SessionCallController) wireCall(callID string, cm *voipcall.CallManager) {
	cm.OnIncoming = func(info *voipcall.CallInfo) {
		peerJID := strings.TrimSpace(info.PeerJid)
		peerPhone := c.resolvePeerPhone(peerJID, info.CallerPn)
		nowStr := time.Now().UTC().Format(time.RFC3339)

		c.mu.Lock()
		c.records[info.CallID] = &ActiveCallRecord{
			InstanceID: c.instanceID,
			CallID:     info.CallID,
			Direction:  "inbound",
			PeerJID:    peerJID,
			PeerPhone:  peerPhone,
			State:      "ringing",
			StartedAt:  nowStr,
		}
		c.mu.Unlock()

		c.server.sendWebhook("whatsapp.call.offer", map[string]any{
			"instance_id": c.instanceID,
			"call_id":     info.CallID,
			"direction":   "inbound",
			"peer_jid":    peerJID,
			"peer_phone":  peerPhone,
			"state":       "ringing",
			"media":       "audio",
			"timestamp":   nowStr,
		})
	}

	cm.OnStateChange = func(info *voipcall.CallInfo) {
		if info.IsEnded() {
			c.finalizeCall(info, string(info.StateData.EndReason))
			return
		}

		dir := "outbound"
		if info.Direction == voipcore.CallDirectionIncoming {
			dir = "inbound"
		}
		mappedState := mapVoipCallState(info.StateData.State)
		connectedAtStr := ""
		if info.StateData.ConnectedAt != nil {
			connectedAtStr = info.StateData.ConnectedAt.UTC().Format(time.RFC3339)
		}

		c.mu.Lock()
		rec := c.records[info.CallID]
		if rec == nil {
			rec = &ActiveCallRecord{
				InstanceID: c.instanceID,
				CallID:     info.CallID,
				Direction:  dir,
				PeerJID:    strings.TrimSpace(info.PeerJid),
				PeerPhone:  c.resolvePeerPhone(info.PeerJid, info.CallerPn),
				StartedAt:  info.CreatedAt.UTC().Format(time.RFC3339),
			}
			c.records[info.CallID] = rec
		}
		prevState := rec.State
		rec.State = mappedState
		rec.Muted = info.StateData.AudioMuted
		if connectedAtStr != "" {
			rec.ConnectedAt = connectedAtStr
		}
		recCopy := *rec
		bridge := c.bridges[info.CallID]
		c.mu.Unlock()

		if mappedState == "active" && bridge != nil {
			bridge.SetMediaConnected(true)
			if prevState != "active" {
				c.server.sendWebhook("whatsapp.call.accepted", map[string]any{
					"instance_id":  c.instanceID,
					"call_id":      recCopy.CallID,
					"direction":    recCopy.Direction,
					"peer_jid":     recCopy.PeerJID,
					"peer_phone":   recCopy.PeerPhone,
					"state":        "active",
					"connected_at": recCopy.ConnectedAt,
					"timestamp":    time.Now().UTC().Format(time.RFC3339),
				})
			}
		}

		c.server.sendWebhook("whatsapp.call.state", map[string]any{
			"instance_id":  c.instanceID,
			"call_id":      recCopy.CallID,
			"direction":    recCopy.Direction,
			"peer_jid":     recCopy.PeerJID,
			"peer_phone":   recCopy.PeerPhone,
			"state":        recCopy.State,
			"muted":        recCopy.Muted,
			"connected_at": recCopy.ConnectedAt,
			"timestamp":    time.Now().UTC().Format(time.RFC3339),
		})
	}

	cm.OnEnded = func(info *voipcall.CallInfo) {
		c.finalizeCall(info, string(info.StateData.EndReason))
	}

	cm.OnPeerAudio = func(pcm16 []float32) {
		c.mu.Lock()
		bridge := c.bridges[callID]
		c.mu.Unlock()
		if bridge != nil {
			_ = bridge.WritePCM(pcm16)
		}
	}

	cm.OnPeerMute = func(cID string, muted bool) {
		c.server.sendWebhook("whatsapp.call.state", map[string]any{
			"instance_id": c.instanceID,
			"call_id":     cID,
			"peer_muted":  muted,
			"timestamp":   time.Now().UTC().Format(time.RFC3339),
		})
	}
}

func (c *SessionCallController) finalizeCall(info *voipcall.CallInfo, rawReason string) {
	if info == nil {
		return
	}
	callID := info.CallID
	reason := strings.TrimSpace(rawReason)
	if reason == "" {
		reason = string(voipcore.EndCallReasonUnknown)
	}

	c.mu.Lock()
	if c.endedSent[callID] {
		c.mu.Unlock()
		return
	}
	c.endedSent[callID] = true
	bridge := c.bridges[callID]
	delete(c.bridges, callID)
	rec := c.records[callID]
	delete(c.records, callID)
	if timer := c.graceTimers[callID]; timer != nil {
		timer.Stop()
		delete(c.graceTimers, callID)
	}
	c.mu.Unlock()

	var telemetry CallMediaTelemetry
	if bridge != nil {
		telemetry = bridge.TelemetrySnapshot()
		bridge.Close()
	}
	if c.voipClient != nil {
		c.voipClient.Remove(callID)
	}

	durationMs := int64(0)
	if info.StateData.ConnectedAt != nil {
		endTime := time.Now()
		if info.StateData.EndedAt != nil {
			endTime = *info.StateData.EndedAt
		}
		if d := endTime.Sub(*info.StateData.ConnectedAt).Milliseconds(); d > 0 {
			durationMs = d
		}
	}

	dir := "outbound"
	if info.Direction == voipcore.CallDirectionIncoming {
		dir = "inbound"
	}
	peerJID := strings.TrimSpace(info.PeerJid)
	peerPhone := c.resolvePeerPhone(peerJID, info.CallerPn)
	if rec != nil {
		dir = rec.Direction
		if peerJID == "" {
			peerJID = rec.PeerJID
		}
		if peerPhone == "" {
			peerPhone = rec.PeerPhone
		}
	}

	c.server.sendWebhook("whatsapp.call.terminated", map[string]any{
		"instance_id": c.instanceID,
		"call_id":     callID,
		"direction":   dir,
		"peer_jid":    peerJID,
		"peer_phone":  peerPhone,
		"state":       "ended",
		"end_reason":  reason,
		"duration_ms": durationMs,
		"telemetry":   telemetry,
		"timestamp":   time.Now().UTC().Format(time.RFC3339),
	})
}

func (c *SessionCallController) resolvePeerPhone(rawJID, callerPN string) string {
	if pn := strings.TrimSpace(callerPN); pn != "" {
		return cleanPhoneNumber(pn)
	}
	if rawJID == "" {
		return ""
	}
	jid, err := types.ParseJID(rawJID)
	if err != nil {
		return ""
	}
	return c.server.resolvePhoneFromJID(jid)
}

func (c *SessionCallController) armReplayWindow() {
	c.offlineReplaying.Store(true)
	gen := c.replayGen.Add(1)
	time.AfterFunc(defaultOfflineReplayMaxWindow, func() {
		if c.replayGen.Load() == gen {
			c.offlineReplaying.Store(false)
		}
	})
}

func (c *SessionCallController) clearReplayWindow() {
	c.offlineReplaying.Store(false)
}

func (c *SessionCallController) HandleOffer(ctx context.Context, from types.JID, inner *waBinary.Node, offerTS time.Time) {
	if c == nil || c.closed.Load() || c.voipClient == nil {
		return
	}
	if isStaleCallOffer(offerTS, c.offlineReplaying.Load(), time.Now()) {
		c.log.Info("oferta de chamada antiga/replay offline ignorada", "from", from.String(), "offer_ts", offerTS)
		return
	}
	c.voipClient.HandleOffer(ctx, wrapCallNode(from, inner), from)
}

func (c *SessionCallController) HandleAccept(ctx context.Context, from types.JID, inner *waBinary.Node) {
	if c == nil || c.closed.Load() || c.voipClient == nil {
		return
	}
	c.voipClient.HandleAccept(ctx, wrapCallNode(from, inner), from)
}

func (c *SessionCallController) HandleTransport(ctx context.Context, from types.JID, inner *waBinary.Node) {
	if c == nil || c.closed.Load() || c.voipClient == nil {
		return
	}
	c.voipClient.HandleTransport(ctx, wrapCallNode(from, inner), from)
}

func (c *SessionCallController) HandleRelayLatency(ctx context.Context, from types.JID, inner *waBinary.Node) {
	if c == nil || c.closed.Load() || c.voipClient == nil {
		return
	}
	c.voipClient.HandleRelayLatency(ctx, wrapCallNode(from, inner), from)
}

func (c *SessionCallController) HandleTerminate(from types.JID, inner *waBinary.Node) {
	if c == nil || c.closed.Load() || c.voipClient == nil {
		return
	}
	c.voipClient.HandleTerminate(wrapCallNode(from, inner))
}

func (c *SessionCallController) HandleMute(node *waBinary.Node) {
	if c == nil || c.closed.Load() || c.voipClient == nil || node == nil {
		return
	}
	c.voipClient.HandleMute(node)
}

func (c *SessionCallController) attachBridge(callID string, br *CallBridge) error {
	if c.voipClient == nil {
		br.Close()
		return errors.New("cliente de chamadas indisponível")
	}
	cm, ok := c.voipClient.Get(callID)
	if !ok || cm == nil {
		br.Close()
		return fmt.Errorf("chamada %s não encontrada ou já encerrada", callID)
	}

	br.OnBrowserPCM = func(pcm []float32) {
		cm.FeedCapturedPCM(pcm)
	}
	br.OnTerminalICE = func() {
		c.onBridgeDetached(callID, br)
	}

	if info := cm.CurrentCall(); info != nil && info.IsActive() {
		br.SetMediaConnected(true)
	}

	c.mu.Lock()
	old := c.bridges[callID]
	c.bridges[callID] = br
	if timer := c.graceTimers[callID]; timer != nil {
		timer.Stop()
		delete(c.graceTimers, callID)
	}
	c.mu.Unlock()

	if old != nil && old != br {
		old.Close()
	}
	return nil
}

func (c *SessionCallController) onBridgeDetached(callID string, br *CallBridge) {
	c.mu.Lock()
	if c.closed.Load() || c.bridges[callID] != br {
		c.mu.Unlock()
		return
	}
	if old := c.graceTimers[callID]; old != nil {
		old.Stop()
	}
	c.log.Info("perna WebRTC do navegador desconectou; aguardando reconexão", "call_id", callID, "grace", c.graceDur)
	c.graceTimers[callID] = time.AfterFunc(c.graceDur, func() {
		c.mu.Lock()
		stillSame := !c.closed.Load() && c.bridges[callID] == br
		delete(c.graceTimers, callID)
		c.mu.Unlock()
		if stillSame && c.voipClient != nil {
			c.log.Warn("prazo de reconexão do navegador expirou; encerrando chamada", "call_id", callID)
			_ = c.voipClient.EndCall(context.Background(), callID, voipcore.EndCallReasonFailed)
			if cm, ok := c.voipClient.Get(callID); ok && cm != nil {
				c.finalizeCall(cm.CurrentCall(), "peer_disconnected")
			}
		}
	})
	c.mu.Unlock()
}

func (c *SessionCallController) Snapshot() []ActiveCallRecord {
	if c == nil {
		return []ActiveCallRecord{}
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	out := make([]ActiveCallRecord, 0, len(c.records))
	for _, rec := range c.records {
		if rec != nil {
			out = append(out, *rec)
		}
	}
	sort.Slice(out, func(i, j int) bool {
		return out[i].StartedAt < out[j].StartedAt
	})
	return out
}

func (c *SessionCallController) Teardown() {
	if c == nil || !c.closed.CompareAndSwap(false, true) {
		return
	}
	c.mu.Lock()
	timers := c.graceTimers
	c.graceTimers = make(map[string]*time.Timer)
	bridges := c.bridges
	c.bridges = make(map[string]*CallBridge)
	c.records = make(map[string]*ActiveCallRecord)
	c.mu.Unlock()

	for _, t := range timers {
		if t != nil {
			t.Stop()
		}
	}
	if c.voipClient != nil {
		for _, cm := range c.voipClient.Drain() {
			if cm != nil {
				_ = cm.EndCall(context.Background(), voipcore.EndCallReasonUserEnded)
			}
		}
	}
	for _, b := range bridges {
		if b != nil {
			b.Close()
		}
	}
}

func mapVoipCallState(st voipcore.CallState) string {
	switch st {
	case voipcore.CallStateInitiating, voipcore.CallStateRinging, voipcore.CallStateIncomingRinging:
		return "ringing"
	case voipcore.CallStateConnecting:
		return "connecting"
	case voipcore.CallStateActive, voipcore.CallStateOnHold:
		return "active"
	case voipcore.CallStateReconnecting:
		return "reconnecting"
	case voipcore.CallStateEnded:
		return "ended"
	default:
		return string(st)
	}
}

// ---------------------------------
// Integração com GatewayServer
// ---------------------------------

func (s *GatewayServer) getCallLogger() *slog.Logger {
	s.webrtcMu.Lock()
	defer s.webrtcMu.Unlock()
	if s.callLog == nil {
		s.callLog = slog.Default()
	}
	return s.callLog
}

func (s *GatewayServer) ensureWebRTCAPI() (*webrtc.API, webrtc.Configuration, error) {
	s.webrtcMu.Lock()
	defer s.webrtcMu.Unlock()
	if s.webrtcAPI != nil {
		return s.webrtcAPI, s.webrtcCfg, nil
	}
	api, rtcCfg, err := buildBrowserWebRTCAPI(WebRTCConfig{
		UDPPort:   s.config.WebRTCUDPPort,
		PublicIPs: s.config.WebRTCPublicIPs,
		STUNURLs:  s.config.WebRTCSTUNURLs,
	})
	if err != nil {
		return nil, rtcCfg, err
	}
	s.webrtcAPI = api
	s.webrtcCfg = rtcCfg
	return api, rtcCfg, nil
}

func (s *GatewayServer) bindSessionCallController(sess *InstanceSession, client *whatsmeow.Client) {
	if sess == nil {
		return
	}
	ctrl := newSessionCallController(s, sess.InstanceID, client)
	sess.mu.Lock()
	old := sess.calls
	sess.calls = ctrl
	sess.mu.Unlock()
	if old != nil {
		old.Teardown()
	}
}

func (s *GatewayServer) teardownSessionCalls(sess *InstanceSession) {
	if sess == nil {
		return
	}
	sess.mu.Lock()
	old := sess.calls
	sess.calls = nil
	sess.mu.Unlock()
	if old != nil {
		old.Teardown()
	}
}

func (s *GatewayServer) snapshotAllCalls() []ActiveCallRecord {
	all := make([]ActiveCallRecord, 0)
	s.sessions.Range(func(_, value any) bool {
		sess, ok := value.(*InstanceSession)
		if !ok || sess == nil {
			return true
		}
		sess.mu.RLock()
		ctrl := sess.calls
		sess.mu.RUnlock()
		if ctrl != nil {
			all = append(all, ctrl.Snapshot()...)
		}
		return true
	})
	sort.Slice(all, func(i, j int) bool {
		return all[i].StartedAt < all[j].StartedAt
	})
	return all
}

func (s *GatewayServer) getSessionCallController(instanceID string) (*InstanceSession, *SessionCallController) {
	val, ok := s.sessions.Load(instanceID)
	if !ok {
		return nil, nil
	}
	sess, ok := val.(*InstanceSession)
	if !ok || sess == nil {
		return nil, nil
	}
	sess.mu.RLock()
	ctrl := sess.calls
	sess.mu.RUnlock()
	return sess, ctrl
}

// ---------------------------------
// Handlers HTTP de Chamadas
// ---------------------------------

type SessionVoiceDiagnostic struct {
	InstanceID       string `json:"instance_id"`
	Connected        bool   `json:"connected"`
	LoggedIn         bool   `json:"logged_in"`
	EnableVoiceCalls bool   `json:"enable_voice_calls"`
	RejectCalls      bool   `json:"reject_calls"`
	ActiveCalls      int    `json:"active_calls"`
}

func (s *GatewayServer) handleCallsDiagnostics(w http.ResponseWriter, r *http.Request) {
	seen := make(map[string]struct{})
	sessions := make([]SessionVoiceDiagnostic, 0)

	s.sessions.Range(func(key, value any) bool {
		instID, okKey := key.(string)
		sess, okVal := value.(*InstanceSession)
		if !okKey || !okVal || strings.TrimSpace(instID) == "" {
			return true
		}
		seen[instID] = struct{}{}

		sess.mu.RLock()
		connected := false
		loggedIn := false
		if sess.Client != nil {
			connected = sess.Client.IsConnected()
			loggedIn = sess.Client.IsLoggedIn()
		}
		beh := sess.Behavior
		ctrl := sess.calls
		sess.mu.RUnlock()

		activeCount := 0
		if ctrl != nil {
			activeCount = len(ctrl.Snapshot())
		}
		sessions = append(sessions, SessionVoiceDiagnostic{
			InstanceID:       instID,
			Connected:        connected,
			LoggedIn:         loggedIn,
			EnableVoiceCalls: beh.EnableVoiceCalls,
			RejectCalls:      beh.RejectCalls,
			ActiveCalls:      activeCount,
		})
		return true
	})

	for instID, beh := range s.listPersistedBehaviors() {
		if _, ok := seen[instID]; ok || strings.TrimSpace(instID) == "" {
			continue
		}
		sessions = append(sessions, SessionVoiceDiagnostic{
			InstanceID:       instID,
			Connected:        false,
			LoggedIn:         false,
			EnableVoiceCalls: beh.EnableVoiceCalls,
			RejectCalls:      beh.RejectCalls,
			ActiveCalls:      0,
		})
	}

	sort.Slice(sessions, func(i, j int) bool {
		return sessions[i].InstanceID < sessions[j].InstanceID
	})

	publicIPs := make([]string, 0, len(s.config.WebRTCPublicIPs))
	for _, ip := range s.config.WebRTCPublicIPs {
		if trimmed := strings.TrimSpace(ip); trimmed != "" {
			publicIPs = append(publicIPs, trimmed)
		}
	}
	stunURLs := make([]string, 0, len(s.config.WebRTCSTUNURLs))
	for _, u := range s.config.WebRTCSTUNURLs {
		if trimmed := strings.TrimSpace(u); trimmed != "" {
			stunURLs = append(stunURLs, trimmed)
		}
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"webrtc_udp_port":      s.config.WebRTCUDPPort,
		"webrtc_public_ips":    publicIPs,
		"stun_urls":            stunURLs,
		"udp_configured":       s.config.WebRTCUDPPort > 0,
		"public_ip_configured": len(publicIPs) > 0,
		"sessions":             sessions,
	})
}

func (s *GatewayServer) handleListAllCalls(w http.ResponseWriter, r *http.Request) {
	respondJSON(w, http.StatusOK, map[string]any{
		"calls": s.snapshotAllCalls(),
	})
}

func (s *GatewayServer) handleListSessionCalls(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	if strings.TrimSpace(instanceID) == "" {
		respondError(w, http.StatusBadRequest, "ID da instância ausente")
		return
	}
	_, ctrl := s.getSessionCallController(instanceID)
	if ctrl == nil {
		respondJSON(w, http.StatusOK, map[string]any{"calls": []ActiveCallRecord{}})
		return
	}
	respondJSON(w, http.StatusOK, map[string]any{"calls": ctrl.Snapshot()})
}

type OutboundCallRequest struct {
	To       string `json:"to"`
	SDPOffer string `json:"sdp_offer,omitempty"`
}

func (s *GatewayServer) handleOutboundCall(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	var req OutboundCallRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil || strings.TrimSpace(req.To) == "" {
		respondError(w, http.StatusBadRequest, "Parâmetro 'to' é obrigatório")
		return
	}

	sess, ctrl := s.getSessionCallController(instanceID)
	if sess == nil {
		sess = s.getOrRestoreSession(instanceID)
		sess.mu.RLock()
		ctrl = sess.calls
		sess.mu.RUnlock()
	}

	beh := sess.getBehavior()
	if beh.RejectCalls {
		respondError(w, http.StatusConflict, "Chamadas bloqueadas: 'reject_calls' está ativo nesta instância")
		return
	}
	if !beh.EnableVoiceCalls {
		respondError(w, http.StatusConflict, "Chamadas de voz não estão habilitadas nesta instância ('enable_voice_calls=false')")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}
	if ctrl == nil || ctrl.voipClient == nil {
		s.bindSessionCallController(sess, client)
		sess.mu.RLock()
		ctrl = sess.calls
		sess.mu.RUnlock()
	}

	ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
	defer cancel()

	peerJID, err := s.resolveOutboundCallJID(ctx, client, req.To)
	if err != nil {
		respondError(w, http.StatusBadRequest, fmt.Sprintf("Destinatário inválido: %v", err))
		return
	}
	peerPhone := s.resolvePhoneFromJID(peerJID)
	if peerPhone == "" {
		peerPhone = cleanPhoneNumber(req.To)
	}

	callID, err := ctrl.voipClient.StartCall(ctx, peerJID)
	if err != nil {
		respondError(w, http.StatusBadGateway, fmt.Sprintf("Falha ao iniciar chamada: %v", err))
		return
	}

	nowStr := time.Now().UTC().Format(time.RFC3339)
	ctrl.mu.Lock()
	ctrl.records[callID] = &ActiveCallRecord{
		InstanceID: instanceID,
		CallID:     callID,
		Direction:  "outbound",
		PeerJID:    peerJID.String(),
		PeerPhone:  peerPhone,
		State:      "ringing",
		StartedAt:  nowStr,
	}
	ctrl.mu.Unlock()

	sdpAnswer := ""
	if strings.TrimSpace(req.SDPOffer) != "" {
		api, rtcCfg, apiErr := s.ensureWebRTCAPI()
		if apiErr != nil {
			_ = ctrl.voipClient.EndCall(context.Background(), callID, voipcore.EndCallReasonFailed)
			respondError(w, http.StatusInternalServerError, fmt.Sprintf("Falha ao inicializar WebRTC: %v", apiErr))
			return
		}
		br, answer, brErr := NewCallBridge(api, rtcCfg, req.SDPOffer, ctrl.log)
		if brErr != nil {
			_ = ctrl.voipClient.EndCall(context.Background(), callID, voipcore.EndCallReasonFailed)
			respondError(w, http.StatusBadRequest, fmt.Sprintf("Falha na negociação SDP: %v", brErr))
			return
		}
		if attErr := ctrl.attachBridge(callID, br); attErr != nil {
			respondError(w, http.StatusConflict, attErr.Error())
			return
		}
		sdpAnswer = answer
	}

	s.sendWebhook("whatsapp.call.state", map[string]any{
		"instance_id": instanceID,
		"call_id":     callID,
		"direction":   "outbound",
		"peer_jid":    peerJID.String(),
		"peer_phone":  peerPhone,
		"state":       "ringing",
		"timestamp":   nowStr,
	})

	respondJSON(w, http.StatusOK, map[string]any{
		"call_id":    callID,
		"peer_jid":   peerJID.String(),
		"peer_phone": peerPhone,
		"state":      "ringing",
		"sdp_answer": sdpAnswer,
	})
}

type CallSDPRequest struct {
	SDPOffer string `json:"sdp_offer"`
}

func (s *GatewayServer) handleCallSDP(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	callID := strings.TrimSpace(r.PathValue("call_id"))
	if callID == "" {
		respondError(w, http.StatusBadRequest, "ID da chamada ausente")
		return
	}
	var req CallSDPRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil || strings.TrimSpace(req.SDPOffer) == "" {
		respondError(w, http.StatusBadRequest, "Parâmetro 'sdp_offer' é obrigatório")
		return
	}

	_, ctrl := s.getSessionCallController(instanceID)
	if ctrl == nil || ctrl.voipClient == nil {
		respondError(w, http.StatusNotFound, "Sessão sem controlador de chamadas ativo")
		return
	}
	if _, ok := ctrl.voipClient.Get(callID); !ok {
		respondError(w, http.StatusNotFound, "Chamada não encontrada ou já encerrada")
		return
	}

	api, rtcCfg, err := s.ensureWebRTCAPI()
	if err != nil {
		respondError(w, http.StatusInternalServerError, fmt.Sprintf("Falha ao inicializar WebRTC: %v", err))
		return
	}
	br, answer, err := NewCallBridge(api, rtcCfg, req.SDPOffer, ctrl.log)
	if err != nil {
		respondError(w, http.StatusBadRequest, fmt.Sprintf("Falha na negociação SDP: %v", err))
		return
	}
	if err := ctrl.attachBridge(callID, br); err != nil {
		respondError(w, http.StatusConflict, err.Error())
		return
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"call_id":    callID,
		"sdp_answer": answer,
	})
}

type CallAcceptRequest struct {
	SDPOffer string `json:"sdp_offer,omitempty"`
}

func (s *GatewayServer) handleAcceptCall(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	callID := strings.TrimSpace(r.PathValue("call_id"))
	if callID == "" {
		respondError(w, http.StatusBadRequest, "ID da chamada ausente")
		return
	}
	var req CallAcceptRequest
	if r.Body != nil {
		_ = json.NewDecoder(r.Body).Decode(&req)
	}

	_, ctrl := s.getSessionCallController(instanceID)
	if ctrl == nil || ctrl.voipClient == nil {
		respondError(w, http.StatusNotFound, "Sessão sem controlador de chamadas ativo")
		return
	}
	if _, ok := ctrl.voipClient.Get(callID); !ok {
		respondError(w, http.StatusNotFound, "Chamada não encontrada ou já encerrada")
		return
	}

	// Lição #2 DeskVoice: negociar SDP (Full ICE) e abrir DataChannel "pcm" ANTES de enviar <accept>.
	sdpAnswer := ""
	if strings.TrimSpace(req.SDPOffer) != "" {
		api, rtcCfg, err := s.ensureWebRTCAPI()
		if err != nil {
			respondError(w, http.StatusInternalServerError, fmt.Sprintf("Falha ao inicializar WebRTC: %v", err))
			return
		}
		br, answer, err := NewCallBridge(api, rtcCfg, req.SDPOffer, ctrl.log)
		if err != nil {
			respondError(w, http.StatusBadRequest, fmt.Sprintf("Falha na negociação SDP: %v", err))
			return
		}
		if err := ctrl.attachBridge(callID, br); err != nil {
			respondError(w, http.StatusConflict, err.Error())
			return
		}
		sdpAnswer = answer
	}

	ctx, cancel := context.WithTimeout(r.Context(), 12*time.Second)
	defer cancel()
	if err := ctrl.voipClient.AcceptCall(ctx, callID); err != nil {
		respondError(w, http.StatusConflict, fmt.Sprintf("Falha ao aceitar chamada: %v", err))
		return
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"call_id":    callID,
		"state":      "connecting",
		"sdp_answer": sdpAnswer,
	})
}

type CallReasonRequest struct {
	Reason string `json:"reason,omitempty"`
}

func (s *GatewayServer) handleRejectCall(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	callID := strings.TrimSpace(r.PathValue("call_id"))
	if callID == "" {
		respondError(w, http.StatusBadRequest, "ID da chamada ausente")
		return
	}
	var req CallReasonRequest
	if r.Body != nil {
		_ = json.NewDecoder(r.Body).Decode(&req)
	}
	reason := voipcore.EndCallReasonDeclined
	if strings.TrimSpace(req.Reason) != "" {
		reason = voipcore.EndCallReason(strings.TrimSpace(req.Reason))
	}

	_, ctrl := s.getSessionCallController(instanceID)
	if ctrl == nil || ctrl.voipClient == nil {
		respondError(w, http.StatusNotFound, "Sessão sem controlador de chamadas ativo")
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 10*time.Second)
	defer cancel()
	if err := ctrl.voipClient.RejectCall(ctx, callID, reason); err != nil {
		respondError(w, http.StatusNotFound, fmt.Sprintf("Falha ao recusar chamada: %v", err))
		return
	}
	respondJSON(w, http.StatusOK, map[string]any{"call_id": callID, "state": "ended", "reason": string(reason)})
}

func (s *GatewayServer) handleEndCall(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	callID := strings.TrimSpace(r.PathValue("call_id"))
	if callID == "" {
		respondError(w, http.StatusBadRequest, "ID da chamada ausente")
		return
	}
	var req CallReasonRequest
	if r.Body != nil {
		_ = json.NewDecoder(r.Body).Decode(&req)
	}
	reason := voipcore.EndCallReasonUserEnded
	if strings.TrimSpace(req.Reason) != "" {
		reason = voipcore.EndCallReason(strings.TrimSpace(req.Reason))
	}

	_, ctrl := s.getSessionCallController(instanceID)
	if ctrl == nil || ctrl.voipClient == nil {
		respondJSON(w, http.StatusOK, map[string]any{"call_id": callID, "state": "ended", "reason": string(reason)})
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 10*time.Second)
	defer cancel()
	_ = ctrl.voipClient.EndCall(ctx, callID, reason)
	respondJSON(w, http.StatusOK, map[string]any{"call_id": callID, "state": "ended", "reason": string(reason)})
}

type CallMuteRequest struct {
	Muted bool `json:"muted"`
}

func (s *GatewayServer) handleMuteCall(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	callID := strings.TrimSpace(r.PathValue("call_id"))
	if callID == "" {
		respondError(w, http.StatusBadRequest, "ID da chamada ausente")
		return
	}
	var req CallMuteRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		respondError(w, http.StatusBadRequest, "Payload JSON inválido")
		return
	}

	_, ctrl := s.getSessionCallController(instanceID)
	if ctrl == nil || ctrl.voipClient == nil {
		respondError(w, http.StatusNotFound, "Sessão sem controlador de chamadas ativo")
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 6*time.Second)
	defer cancel()
	if err := ctrl.voipClient.SetMute(ctx, callID, req.Muted); err != nil {
		respondError(w, http.StatusNotFound, fmt.Sprintf("Falha ao ajustar mudo: %v", err))
		return
	}
	respondJSON(w, http.StatusOK, map[string]any{"call_id": callID, "muted": req.Muted})
}
