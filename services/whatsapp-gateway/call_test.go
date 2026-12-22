package main

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/pion/webrtc/v4"
	"github.com/softforge/whatsapp-gateway/internal/voip/media"
)

func TestSessionBehaviorConfigEnableVoiceCallsAndRejectPrecedence(t *testing.T) {
	srv := &GatewayServer{}
	mux := srv.buildMux()

	// Habilita enable_voice_calls via /config
	body := strings.NewReader(`{"always_online":false,"reject_calls":false,"reject_calls_message":"","enable_voice_calls":true,"auto_view_status":false,"ignore_groups":false}`)
	req := httptest.NewRequest(http.MethodPost, "/api/sessions/inst-voice/config", body)
	rec := httptest.NewRecorder()
	mux.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("esperado 200 em /config, obteve %d (%s)", rec.Code, rec.Body.String())
	}

	sess := srv.getOrCreateSession("inst-voice")
	beh := sess.getBehavior()
	if !beh.EnableVoiceCalls || beh.RejectCalls {
		t.Fatalf("config inesperada: %+v", beh)
	}

	// Atualiza para reject_calls=true mantendo retrocompatibilidade de payloads antigos sem enable_voice_calls
	legacyBody := strings.NewReader(`{"always_online":true,"reject_calls":true,"reject_calls_message":"Recusada","auto_view_status":true,"ignore_groups":true}`)
	req2 := httptest.NewRequest(http.MethodPost, "/api/sessions/inst-voice/config", legacyBody)
	rec2 := httptest.NewRecorder()
	mux.ServeHTTP(rec2, req2)
	if rec2.Code != http.StatusOK {
		t.Fatalf("esperado 200 em /config legado, obteve %d", rec2.Code)
	}
	beh2 := sess.getBehavior()
	if !beh2.RejectCalls || beh2.EnableVoiceCalls {
		t.Fatalf("esperado reject_calls=true e enable_voice_calls=false com payload legado, obteve: %+v", beh2)
	}
}

func TestCallBridgeWebRTCPCMRoundtripAndGating(t *testing.T) {
	api, rtcCfg, err := buildBrowserWebRTCAPI(WebRTCConfig{})
	if err != nil {
		t.Fatalf("buildBrowserWebRTCAPI falhou: %v", err)
	}

	// Cria peer cliente (simulando o navegador) com DataChannel "pcm"
	clientPC, err := api.NewPeerConnection(rtcCfg)
	if err != nil {
		t.Fatalf("NewPeerConnection cliente falhou: %v", err)
	}
	defer func() { _ = clientPC.Close() }()

	dcOpen := make(chan struct{})
	clientRx := make(chan []byte, 4)
	dc, err := clientPC.CreateDataChannel(pcmChannelLabel, nil)
	if err != nil {
		t.Fatalf("CreateDataChannel falhou: %v", err)
	}
	dc.OnOpen(func() { close(dcOpen) })
	dc.OnMessage(func(msg webrtc.DataChannelMessage) {
		cp := make([]byte, len(msg.Data))
		copy(cp, msg.Data)
		clientRx <- cp
	})

	offer, err := clientPC.CreateOffer(nil)
	if err != nil {
		t.Fatalf("CreateOffer falhou: %v", err)
	}
	gather := webrtc.GatheringCompletePromise(clientPC)
	if err := clientPC.SetLocalDescription(offer); err != nil {
		t.Fatalf("SetLocalDescription falhou: %v", err)
	}
	<-gather

	br, answerSDP, err := NewCallBridge(api, rtcCfg, clientPC.LocalDescription().SDP, nil)
	if err != nil {
		t.Fatalf("NewCallBridge falhou: %v", err)
	}
	defer br.Close()

	var mu sync.Mutex
	var gotPCM [][]float32
	gotChan := make(chan struct{}, 2)
	br.OnBrowserPCM = func(pcm []float32) {
		mu.Lock()
		gotPCM = append(gotPCM, pcm)
		mu.Unlock()
		select {
		case gotChan <- struct{}{}:
		default:
		}
	}

	if err := clientPC.SetRemoteDescription(webrtc.SessionDescription{Type: webrtc.SDPTypeAnswer, SDP: answerSDP}); err != nil {
		t.Fatalf("SetRemoteDescription answer falhou: %v", err)
	}

	select {
	case <-dcOpen:
	case <-time.After(8 * time.Second):
		t.Fatal("timeout aguardando DataChannel pcm abrir")
	}

	// 1) Antes de mediaConnected=true, áudio do navegador deve ser descartado (Lição #3 DeskVoice)
	preTone := make([]float32, 320)
	for i := range preTone {
		preTone[i] = 0.25
	}
	if err := dc.Send(media.PCMFloat32ToInt16LE(preTone)); err != nil {
		t.Fatalf("envio PCM pré-connected falhou: %v", err)
	}
	time.Sleep(120 * time.Millisecond)
	mu.Lock()
	if len(gotPCM) != 0 {
		mu.Unlock()
		t.Fatalf("esperado 0 pacotes antes de mediaConnected, recebeu %d", len(gotPCM))
	}
	mu.Unlock()

	// 2) Após mediaConnected=true, áudio deve passar e telemetria deve contabilizar
	br.SetMediaConnected(true)
	if err := dc.Send(media.PCMFloat32ToInt16LE(preTone)); err != nil {
		t.Fatalf("envio PCM pós-connected falhou: %v", err)
	}
	select {
	case <-gotChan:
	case <-time.After(5 * time.Second):
		t.Fatal("timeout aguardando PCM no CallBridge após mediaConnected=true")
	}

	// 3) Downlink bridge -> navegador
	downTone := make([]float32, 160)
	for i := range downTone {
		downTone[i] = -0.5
	}
	if err := br.WritePCM(downTone); err != nil {
		t.Fatalf("WritePCM falhou: %v", err)
	}
	select {
	case raw := <-clientRx:
		if len(raw) != len(downTone)*2 {
			t.Fatalf("tamanho inesperado no downlink: %d", len(raw))
		}
	case <-time.After(5 * time.Second):
		t.Fatal("timeout aguardando PCM no cliente")
	}

	tel := br.TelemetrySnapshot()
	if tel.RXPackets < 1 || tel.TXPackets < 1 || tel.RXNonZeroSamples == 0 || tel.TXNonZeroSamples == 0 {
		t.Fatalf("telemetria incompleta: %+v", tel)
	}
}

func TestCallControllerRebindAndStaleOfferFilter(t *testing.T) {
	now := time.Now()
	if !isStaleCallOffer(now, true, now) {
		t.Fatal("esperado true durante offline replay")
	}
	if !isStaleCallOffer(now.Add(-90*time.Second), false, now) {
		t.Fatal("esperado true para oferta > 60s")
	}
	if isStaleCallOffer(now.Add(-10*time.Second), false, now) {
		t.Fatal("esperado false para oferta recente")
	}

	srv := &GatewayServer{}
	sess := srv.getOrCreateSession("inst-rebind")
	srv.bindSessionCallController(sess, nil)
	first := sess.calls
	if first == nil {
		t.Fatal("primeiro controller não deveria ser nil")
	}
	first.mu.Lock()
	first.records["CALL1"] = &ActiveCallRecord{
		InstanceID: "inst-rebind",
		CallID:     "CALL1",
		Direction:  "inbound",
		State:      "ringing",
		StartedAt:  now.UTC().Format(time.RFC3339),
	}
	first.mu.Unlock()

	if got := len(srv.snapshotAllCalls()); got != 1 {
		t.Fatalf("esperado 1 chamada no snapshot antes do rebind, obteve %d", got)
	}

	// Rebind simula novo pareamento/restauração: antigo controller deve ser encerrado/limpo
	srv.bindSessionCallController(sess, nil)
	if !first.closed.Load() {
		t.Fatal("controller anterior não foi fechado no rebind")
	}
	if got := len(srv.snapshotAllCalls()); got != 0 {
		t.Fatalf("esperado 0 chamadas após rebind, obteve %d", got)
	}
}

func TestCallHTTPEndpointsGuardsAndSnapshots(t *testing.T) {
	srv := &GatewayServer{}
	mux := srv.buildMux()

	// Snapshot global inicialmente vazio
	recList := httptest.NewRecorder()
	mux.ServeHTTP(recList, httptest.NewRequest(http.MethodGet, "/api/calls", nil))
	if recList.Code != http.StatusOK {
		t.Fatalf("esperado 200 em GET /api/calls, obteve %d", recList.Code)
	}
	var listResp struct {
		Calls []ActiveCallRecord `json:"calls"`
	}
	if err := json.Unmarshal(recList.Body.Bytes(), &listResp); err != nil {
		t.Fatalf("JSON inválido em /api/calls: %v", err)
	}
	if len(listResp.Calls) != 0 {
		t.Fatalf("esperado lista vazia, obteve %d", len(listResp.Calls))
	}

	// Outbound bloqueado por padrão (enable_voice_calls=false)
	sess := srv.getOrCreateSession("inst-guard")
	sess.setBehavior(SessionBehaviorConfig{EnableVoiceCalls: false, RejectCalls: false})
	recOut := httptest.NewRecorder()
	mux.ServeHTTP(recOut, httptest.NewRequest(http.MethodPost, "/api/sessions/inst-guard/calls/outbound", bytes.NewBufferString(`{"to":"5511999999999"}`)))
	if recOut.Code != http.StatusConflict {
		t.Fatalf("esperado 409 com enable_voice_calls=false, obteve %d (%s)", recOut.Code, recOut.Body.String())
	}

	// Outbound bloqueado quando reject_calls=true mesmo se enable_voice_calls=true
	sess.setBehavior(SessionBehaviorConfig{EnableVoiceCalls: true, RejectCalls: true})
	recOut2 := httptest.NewRecorder()
	mux.ServeHTTP(recOut2, httptest.NewRequest(http.MethodPost, "/api/sessions/inst-guard/calls/outbound", bytes.NewBufferString(`{"to":"5511999999999"}`)))
	if recOut2.Code != http.StatusConflict {
		t.Fatalf("esperado 409 com reject_calls=true, obteve %d (%s)", recOut2.Code, recOut2.Body.String())
	}

	// Accept em chamada inexistente retorna 404
	recAcc := httptest.NewRecorder()
	mux.ServeHTTP(recAcc, httptest.NewRequest(http.MethodPost, "/api/sessions/inst-guard/calls/UNKNOWN/accept", bytes.NewBufferString(`{}`)))
	if recAcc.Code != http.StatusNotFound {
		t.Fatalf("esperado 404 em accept inexistente, obteve %d", recAcc.Code)
	}

	// Health inclui webrtc_udp_port e active_calls
	recHealth := httptest.NewRecorder()
	mux.ServeHTTP(recHealth, httptest.NewRequest(http.MethodGet, "/health", nil))
	if recHealth.Code != http.StatusOK || !strings.Contains(recHealth.Body.String(), "webrtc_udp_port") || !strings.Contains(recHealth.Body.String(), "active_calls") {
		t.Fatalf("health inesperado: %d %s", recHealth.Code, recHealth.Body.String())
	}
}

func TestSessionBehaviorPersistenceAcrossRestart(t *testing.T) {
	cfgPath := filepath.Join(t.TempDir(), "behavior_configs.json")

	srv1 := &GatewayServer{behaviorConfigPath: cfgPath}
	mux1 := srv1.buildMux()

	body := strings.NewReader(`{"always_online":true,"reject_calls":false,"reject_calls_message":"","enable_voice_calls":true,"auto_view_status":false,"ignore_groups":true}`)
	req := httptest.NewRequest(http.MethodPost, "/api/sessions/inst-persist/config", body)
	rec := httptest.NewRecorder()
	mux1.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("esperado 200 ao salvar config persistida, obteve %d (%s)", rec.Code, rec.Body.String())
	}

	// Simula restart criando novo GatewayServer apontando para o mesmo JSON
	srv2 := &GatewayServer{behaviorConfigPath: cfgPath}
	srv2.loadBehaviorConfigs()
	sess2 := srv2.getOrCreateSession("inst-persist")
	beh2 := sess2.getBehavior()
	if !beh2.EnableVoiceCalls || !beh2.AlwaysOnline || !beh2.IgnoreGroups || beh2.RejectCalls {
		t.Fatalf("comportamento não foi restaurado após restart simulado: %+v", beh2)
	}
}

func TestHandleCallsDiagnostics(t *testing.T) {
	// 1) Sem UDP nem IP público
	srvEmpty := &GatewayServer{}
	muxEmpty := srvEmpty.buildMux()
	recEmpty := httptest.NewRecorder()
	muxEmpty.ServeHTTP(recEmpty, httptest.NewRequest(http.MethodGet, "/api/calls/diagnostics", nil))
	if recEmpty.Code != http.StatusOK {
		t.Fatalf("esperado 200 em diagnostics vazio, obteve %d", recEmpty.Code)
	}
	var diagEmpty struct {
		WebRTCUDPPort      int                      `json:"webrtc_udp_port"`
		UDPConfigured      bool                     `json:"udp_configured"`
		PublicIPConfigured bool                     `json:"public_ip_configured"`
		Sessions           []SessionVoiceDiagnostic `json:"sessions"`
	}
	if err := json.Unmarshal(recEmpty.Body.Bytes(), &diagEmpty); err != nil {
		t.Fatalf("JSON inválido em diagnostics vazio: %v", err)
	}
	if diagEmpty.UDPConfigured || diagEmpty.PublicIPConfigured || diagEmpty.WebRTCUDPPort != 0 {
		t.Fatalf("esperado flags false/0 sem env WebRTC, obteve %+v", diagEmpty)
	}

	// 2) Com UDP, IP público, STUN e sessão com enable_voice_calls=true
	srv := &GatewayServer{
		config: Config{
			WebRTCUDPPort:   34790,
			WebRTCPublicIPs: []string{"203.0.113.10"},
			WebRTCSTUNURLs:  []string{"stun:stun.l.google.com:19302"},
		},
	}
	sess := srv.getOrCreateSession("inst-diag")
	sess.setBehavior(SessionBehaviorConfig{EnableVoiceCalls: true, RejectCalls: false})

	mux := srv.buildMux()
	rec := httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/calls/diagnostics", nil))
	if rec.Code != http.StatusOK {
		t.Fatalf("esperado 200 em diagnostics configurado, obteve %d", rec.Code)
	}
	var diag struct {
		WebRTCUDPPort      int                      `json:"webrtc_udp_port"`
		WebRTCPublicIPs    []string                 `json:"webrtc_public_ips"`
		STUNURLs           []string                 `json:"stun_urls"`
		UDPConfigured      bool                     `json:"udp_configured"`
		PublicIPConfigured bool                     `json:"public_ip_configured"`
		Sessions           []SessionVoiceDiagnostic `json:"sessions"`
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &diag); err != nil {
		t.Fatalf("JSON inválido em diagnostics configurado: %v", err)
	}
	if !diag.UDPConfigured || !diag.PublicIPConfigured || diag.WebRTCUDPPort != 34790 {
		t.Fatalf("esperado WebRTC configurado, obteve %+v", diag)
	}
	if len(diag.Sessions) != 1 || diag.Sessions[0].InstanceID != "inst-diag" || !diag.Sessions[0].EnableVoiceCalls {
		t.Fatalf("sessão inesperada em diagnostics: %+v", diag.Sessions)
	}
}
