package main

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"database/sql"
	"encoding/base64"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"log/slog"
	"mime"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	_ "github.com/lib/pq"
	"github.com/pion/webrtc/v4"
	"github.com/skip2/go-qrcode"
	"go.mau.fi/whatsmeow"
	waE2E "go.mau.fi/whatsmeow/proto/waE2E"
	waHistorySync "go.mau.fi/whatsmeow/proto/waHistorySync"
	"go.mau.fi/whatsmeow/store"
	"go.mau.fi/whatsmeow/store/sqlstore"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	waLog "go.mau.fi/whatsmeow/util/log"
	"google.golang.org/protobuf/proto"
	_ "modernc.org/sqlite"
)

// isAnimatedWebP detecta chunks ANIM/ANMF dentro de um contêiner RIFF/WEBP.
func isAnimatedWebP(data []byte) bool {
	if len(data) < 16 {
		return false
	}
	if string(data[:4]) != "RIFF" || string(data[8:12]) != "WEBP" {
		return false
	}
	pos := 12
	total := len(data)
	for pos+8 <= total {
		chunkID := string(data[pos : pos+4])
		chunkSize := int(binary.LittleEndian.Uint32(data[pos+4 : pos+8]))
		if chunkID == "ANIM" || chunkID == "ANMF" {
			return true
		}
		if chunkSize < 0 {
			break
		}
		pos += 8 + chunkSize + (chunkSize & 1)
	}
	return false
}

// Config guarda as configurações do Gateway
type Config struct {
	Port              string
	DBDialect         string
	DBURI             string
	SQLiteMigratePath string
	WebhookURL        string
	WebhookSecret     string
	WebRTCUDPPort     int
	WebRTCPublicIPs   []string
	WebRTCSTUNURLs    []string
	CallMaxPerSession int
	CallGraceSeconds  int
}

// SessionBehaviorConfig guarda preferências em tempo real de presença, chamadas, status e grupos da conexão.
type SessionBehaviorConfig struct {
	AlwaysOnline       bool   `json:"always_online"`
	RejectCalls        bool   `json:"reject_calls"`
	RejectCallsMessage string `json:"reject_calls_message"`
	EnableVoiceCalls   bool   `json:"enable_voice_calls"`
	AutoViewStatus     bool   `json:"auto_view_status"`
	IgnoreGroups       bool   `json:"ignore_groups"`
}

// InstanceSession gerencia o cliente whatsmeow de uma instância específica
type InstanceSession struct {
	InstanceID string
	Client     *whatsmeow.Client
	calls      *SessionCallController
	QRCode     string
	QRBase64   string
	Status     string // "disconnected", "qr_ready", "connected", "error"
	Phone      string
	Behavior   SessionBehaviorConfig
	mu         sync.RWMutex
}

func (s *InstanceSession) getBehavior() SessionBehaviorConfig {
	if s == nil {
		return SessionBehaviorConfig{}
	}
	s.mu.RLock()
	defer s.mu.RUnlock()
	return s.Behavior
}

func (s *InstanceSession) setBehavior(cfg SessionBehaviorConfig) {
	if s == nil {
		return
	}
	s.mu.Lock()
	s.Behavior = cfg
	s.mu.Unlock()
}

// GatewayServer é o servidor central do WhatsApp Gateway
type GatewayServer struct {
	config            Config
	container         *sqlstore.Container
	db                *sql.DB
	sessions          sync.Map // key: instanceID (string), value: *InstanceSession
	restoreMu         sync.Mutex
	historySyncMu     sync.Mutex
	groupCache        sync.Map // key: groupJID (string), value: groupMeta
	avatarMissCache   sync.Map // key: jid (string), value: time.Time (expireAt)
	mediaRetryWaiters sync.Map // key: messageID (string), value: chan *events.MediaRetry
	webrtcMu           sync.Mutex
	webrtcAPI          *webrtc.API
	webrtcCfg          webrtc.Configuration
	behaviorMu         sync.RWMutex
	behaviorStore      map[string]SessionBehaviorConfig
	behaviorConfigPath string
	callLog            *slog.Logger
	logger             waLog.Logger
}

func (s *GatewayServer) resolveBehaviorConfigPath() string {
	if s == nil {
		return ""
	}
	if p := strings.TrimSpace(s.behaviorConfigPath); p != "" {
		return p
	}
	if p := strings.TrimSpace(s.config.SQLiteMigratePath); p != "" {
		return filepath.Join(filepath.Dir(p), "behavior_configs.json")
	}
	return ""
}

func (s *GatewayServer) loadBehaviorConfigs() {
	if s == nil {
		return
	}
	path := s.resolveBehaviorConfigPath()
	s.behaviorMu.Lock()
	defer s.behaviorMu.Unlock()
	if s.behaviorStore == nil {
		s.behaviorStore = make(map[string]SessionBehaviorConfig)
	}
	if path == "" {
		return
	}
	data, err := os.ReadFile(path)
	if err != nil {
		if !os.IsNotExist(err) && s.logger != nil {
			s.logger.Warnf("Aviso ao ler %s: %v", path, err)
		}
		return
	}
	if len(strings.TrimSpace(string(data))) == 0 {
		return
	}
	loaded := make(map[string]SessionBehaviorConfig)
	if err := json.Unmarshal(data, &loaded); err != nil {
		if s.logger != nil {
			s.logger.Warnf("Aviso ao parsear %s: %v", path, err)
		}
		return
	}
	for k, v := range loaded {
		if strings.TrimSpace(k) != "" {
			s.behaviorStore[k] = v
		}
	}
	if s.logger != nil {
		s.logger.Infof("Preferências de comportamento carregadas (%d instância(s)) de %s", len(loaded), path)
	}
}

func (s *GatewayServer) getPersistedBehavior(instanceID string) (SessionBehaviorConfig, bool) {
	if s == nil || strings.TrimSpace(instanceID) == "" {
		return SessionBehaviorConfig{}, false
	}
	s.behaviorMu.RLock()
	defer s.behaviorMu.RUnlock()
	if s.behaviorStore == nil {
		return SessionBehaviorConfig{}, false
	}
	cfg, ok := s.behaviorStore[instanceID]
	return cfg, ok
}

func (s *GatewayServer) listPersistedBehaviors() map[string]SessionBehaviorConfig {
	out := make(map[string]SessionBehaviorConfig)
	if s == nil {
		return out
	}
	s.behaviorMu.RLock()
	defer s.behaviorMu.RUnlock()
	for k, v := range s.behaviorStore {
		out[k] = v
	}
	return out
}

func (s *GatewayServer) saveSessionBehavior(instanceID string, cfg SessionBehaviorConfig) error {
	if s == nil || strings.TrimSpace(instanceID) == "" {
		return nil
	}
	path := s.resolveBehaviorConfigPath()

	s.behaviorMu.Lock()
	if s.behaviorStore == nil {
		s.behaviorStore = make(map[string]SessionBehaviorConfig)
	}
	s.behaviorStore[instanceID] = cfg
	snapshot := make(map[string]SessionBehaviorConfig, len(s.behaviorStore))
	for k, v := range s.behaviorStore {
		snapshot[k] = v
	}
	s.behaviorMu.Unlock()

	if path == "" {
		return nil
	}
	if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
		return err
	}
	raw, err := json.MarshalIndent(snapshot, "", "  ")
	if err != nil {
		return err
	}
	tmpPath := path + ".tmp"
	if err := os.WriteFile(tmpPath, raw, 0644); err != nil {
		return err
	}
	return os.Rename(tmpPath, path)
}

type groupMeta struct {
	Subject          string
	ParticipantCount int
}

func main() {
	configureWhatsmeowDeviceProps()

	stunURLs := parseCSVEnv("WEBRTC_STUN_URLS", "stun:stun.l.google.com:19302")
	if len(stunURLs) == 1 && strings.EqualFold(stunURLs[0], "none") {
		stunURLs = nil
	}

	cfg := Config{
		Port:              getEnv("PORT", "8085"),
		DBDialect:         getEnv("DB_DIALECT", "sqlite"),
		DBURI:             getEnv("DB_URI", "file:sessions.db?_pragma=foreign_keys(1)&_pragma=busy_timeout(10000)&_pragma=journal_mode(WAL)&_pragma=synchronous(NORMAL)"),
		SQLiteMigratePath: getEnv("SQLITE_MIGRATE_PATH", "/app/data/sessions.db"),
		WebhookURL:        getEnv("WEBHOOK_URL", "http://127.0.0.1:8002/api/v1/whatsapp/webhook"),
		WebhookSecret:     getEnv("WEBHOOK_SECRET", "whatsapp-webhook-secret-dev"),
		WebRTCUDPPort:     getEnvInt("WEBRTC_UDP_PORT", 0),
		WebRTCPublicIPs:   parseCSVEnv("WEBRTC_PUBLIC_IP", ""),
		WebRTCSTUNURLs:    stunURLs,
		CallMaxPerSession: getEnvInt("CALL_MAX_PER_SESSION", 20),
		CallGraceSeconds:  getEnvInt("CALL_GRACE_SECONDS", 15),
	}

	logger := waLog.Stdout("Gateway", "INFO", true)
	logger.Infof("Iniciando WhatsApp Gateway com dialect=%s", cfg.DBDialect)

	dbLog := waLog.Stdout("Database", "WARN", true)
	var container *sqlstore.Container
	var rawDB *sql.DB
	var err error

	if strings.Contains(strings.ToLower(cfg.DBDialect), "sqlite") {
		if !strings.Contains(cfg.DBURI, "busy_timeout") {
			sep := "?"
			if strings.Contains(cfg.DBURI, "?") {
				sep = "&"
			}
			cfg.DBURI += sep + "_pragma=busy_timeout(15000)&_pragma=journal_mode(WAL)&_pragma=synchronous(NORMAL)&_pragma=foreign_keys(1)"
		}
		db, openErr := sql.Open("sqlite", cfg.DBURI)
		if openErr != nil {
			log.Fatalf("Falha ao abrir banco SQLite: %v", openErr)
		}
		rawDB = db

		_, _ = db.Exec("PRAGMA journal_mode=WAL;")
		_, _ = db.Exec("PRAGMA busy_timeout=15000;")
		_, _ = db.Exec("PRAGMA synchronous=NORMAL;")
		_, _ = db.Exec("PRAGMA foreign_keys=ON;")

		container = sqlstore.NewWithDB(db, "sqlite3", dbLog)
		if upgradeErr := container.Upgrade(context.Background()); upgradeErr != nil {
			log.Fatalf("Falha ao atualizar schema do SQLite: %v", upgradeErr)
		}
		_, _ = db.Exec(`CREATE TABLE IF NOT EXISTS instance_sessions (
			instance_id TEXT PRIMARY KEY,
			jid TEXT NOT NULL
		);`)
	} else {
		// Inicializa PostgreSQL no schema isolado `whatsmeow` (sem poluir o schema public do Alembic)
		schemaURI, schemaErr := ensurePostgresSchema(cfg.DBURI, "whatsmeow")
		if schemaErr != nil {
			logger.Warnf("Aviso ao preparar schema whatsmeow no PostgreSQL: %v", schemaErr)
		} else {
			cfg.DBURI = schemaURI
		}

		db, openErr := sql.Open("postgres", cfg.DBURI)
		if openErr != nil {
			log.Fatalf("Falha ao abrir banco PostgreSQL: %v", openErr)
		}
		db.SetMaxOpenConns(12)
		db.SetMaxIdleConns(4)
		db.SetConnMaxLifetime(30 * time.Minute)
		rawDB = db

		container = sqlstore.NewWithDB(db, "postgres", dbLog)
		if err = container.Upgrade(context.Background()); err != nil {
			log.Fatalf("Falha ao inicializar/atualizar sqlstore PostgreSQL do whatsmeow: %v", err)
		}
		_, _ = rawDB.Exec(`CREATE TABLE IF NOT EXISTS instance_sessions (
			instance_id TEXT PRIMARY KEY,
			jid TEXT NOT NULL
		);`)

		// Importa sessões pré-existentes do SQLite caso o PostgreSQL esteja sendo inicializado pela 1ª vez
		migrateSQLiteToPostgresIfNeeded(rawDB, cfg.SQLiteMigratePath, logger)
	}

	defaultBehaviorPath := filepath.Join(filepath.Dir(cfg.SQLiteMigratePath), "behavior_configs.json")
	server := &GatewayServer{
		config:             cfg,
		container:          container,
		db:                 rawDB,
		behaviorStore:      make(map[string]SessionBehaviorConfig),
		behaviorConfigPath: getEnv("BEHAVIOR_CONFIG_PATH", defaultBehaviorPath),
		callLog:            slog.New(slog.NewTextHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo})),
		logger:             logger,
	}

	server.loadBehaviorConfigs()

	if _, _, rtcErr := server.ensureWebRTCAPI(); rtcErr != nil {
		logger.Warnf("Aviso ao inicializar WebRTC UDP mux (porta=%d): %v", cfg.WebRTCUDPPort, rtcErr)
	} else {
		logger.Infof("WebRTC pronto (udp_port=%d, public_ips=%v, stun=%v)", cfg.WebRTCUDPPort, cfg.WebRTCPublicIPs, cfg.WebRTCSTUNURLs)
	}

	// Restaura sessões ativas previamente pareadas
	server.restoreSessions()

	mux := server.buildMux()

	ensureMediaDir(getMediaRootDir())
	ensureMediaDir(filepath.Join(getMediaRootDir(), "avatars"))
	_ = os.MkdirAll("media", 0755)
	applyMediaOwnerToExistingDirs(getMediaRootDir())

	httpServer := &http.Server{
		Addr:         ":" + cfg.Port,
		Handler:      loggingMiddleware(mux),
		ReadTimeout:  20 * time.Second,
		WriteTimeout: 35 * time.Second,
	}

	stopChan := make(chan os.Signal, 1)
	signal.Notify(stopChan, os.Interrupt, syscall.SIGTERM)

	go func() {
		logger.Infof("WhatsApp Gateway escutando na porta %s", cfg.Port)
		if err := httpServer.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Fatalf("Erro no servidor HTTP: %v", err)
		}
	}()

	<-stopChan
	logger.Infof("Encerrando sessões ativas do whatsmeow...")

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	server.sessions.Range(func(key, value any) bool {
		sess := value.(*InstanceSession)
		server.teardownSessionCalls(sess)
		sess.mu.Lock()
		if sess.Client != nil && sess.Client.IsConnected() {
			sess.Client.Disconnect()
		}
		sess.mu.Unlock()
		return true
	})

	_ = httpServer.Shutdown(ctx)
	logger.Infof("WhatsApp Gateway encerrado com sucesso.")
}

func (s *GatewayServer) buildMux() *http.ServeMux {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", s.handleHealth)
	mux.HandleFunc("GET /api/sessions", s.handleListSessions)
	mux.HandleFunc("POST /api/sessions", s.handleStartSession)
	mux.HandleFunc("GET /api/sessions/{id}/status", s.handleGetStatus)
	mux.HandleFunc("GET /api/sessions/{id}/qr", s.handleGetQR)
	mux.HandleFunc("POST /api/sessions/{id}/reconnect", s.handleReconnectSession)
	mux.HandleFunc("DELETE /api/sessions/{id}", s.handleDisconnect)
	mux.HandleFunc("POST /api/sessions/{id}/messages", s.handleSendMessage)
	mux.HandleFunc("POST /api/sessions/{id}/messages/{message_id}/edit", s.handleEditMessage)
	mux.HandleFunc("POST /api/sessions/{id}/messages/{message_id}/revoke", s.handleRevokeMessage)
	mux.HandleFunc("DELETE /api/sessions/{id}/messages/{message_id}", s.handleRevokeMessage)
	mux.HandleFunc("POST /api/sessions/{id}/reactions", s.handleSendReaction)
	mux.HandleFunc("POST /api/sessions/{id}/presence", s.handleSendPresence)
	mux.HandleFunc("POST /api/sessions/{id}/read", s.handleMarkRead)
	mux.HandleFunc("POST /api/sessions/{id}/config", s.handleUpdateSessionConfig)
	mux.HandleFunc("GET /api/sessions/{id}/groups", s.handleListGroups)
	mux.HandleFunc("POST /api/sessions/{id}/groups", s.handleCreateGroup)
	mux.HandleFunc("GET /api/sessions/{id}/groups/{group_jid}", s.handleGetGroupInfo)
	mux.HandleFunc("PATCH /api/sessions/{id}/groups/{group_jid}", s.handleUpdateGroupSubject)
	mux.HandleFunc("POST /api/sessions/{id}/groups/{group_jid}/participants", s.handleAddGroupParticipants)
	mux.HandleFunc("POST /api/sessions/{id}/check-whatsapp", s.handleCheckWhatsApp)
	mux.HandleFunc("POST /api/sessions/{id}/sync", s.handleSyncSession)
	mux.HandleFunc("POST /api/sessions/{id}/history-sync", s.handleHistorySyncOnDemand)
	mux.HandleFunc("POST /api/sessions/{id}/download-media", s.handleDownloadRawMedia)
	mux.HandleFunc("GET /api/sessions/{id}/avatar", s.handleGetAvatar)
	mux.HandleFunc("GET /api/calls", s.handleListAllCalls)
	mux.HandleFunc("GET /api/calls/diagnostics", s.handleCallsDiagnostics)
	mux.HandleFunc("GET /api/sessions/{id}/calls", s.handleListSessionCalls)
	mux.HandleFunc("POST /api/sessions/{id}/calls/outbound", s.handleOutboundCall)
	mux.HandleFunc("POST /api/sessions/{id}/calls/{call_id}/sdp", s.handleCallSDP)
	mux.HandleFunc("POST /api/sessions/{id}/calls/{call_id}/accept", s.handleAcceptCall)
	mux.HandleFunc("POST /api/sessions/{id}/calls/{call_id}/reject", s.handleRejectCall)
	mux.HandleFunc("POST /api/sessions/{id}/calls/{call_id}/end", s.handleEndCall)
	mux.HandleFunc("POST /api/sessions/{id}/calls/{call_id}/mute", s.handleMuteCall)
	mux.HandleFunc("GET /media/", s.handleServeMedia)
	return mux
}

// ---------------------------------
// Handlers HTTP Principais
// ---------------------------------

func (s *GatewayServer) handleHealth(w http.ResponseWriter, r *http.Request) {
	respondJSON(w, http.StatusOK, map[string]any{
		"status":          "healthy",
		"service":         "whatsapp-gateway",
		"dialect":         s.config.DBDialect,
		"webrtc_udp_port": s.config.WebRTCUDPPort,
		"active_calls":    len(s.snapshotAllCalls()),
		"timestamp":       time.Now().UTC().Format(time.RFC3339),
	})
}

func (s *GatewayServer) handleListSessions(w http.ResponseWriter, r *http.Request) {
	for instID := range s.listSavedInstanceSessions() {
		if _, loaded := s.sessions.Load(instID); !loaded {
			_ = s.getOrRestoreSession(instID)
		}
	}

	sessionsOut := make(map[string]map[string]any)
	s.sessions.Range(func(key, value any) bool {
		instID, okKey := key.(string)
		sess, okVal := value.(*InstanceSession)
		if !okKey || !okVal || instID == "" {
			return true
		}

		sess.mu.RLock()
		connected := false
		loggedIn := false
		jidStr := ""
		pushName := ""
		if sess.Client != nil {
			connected = sess.Client.IsConnected()
			loggedIn = sess.Client.IsLoggedIn()
			if sess.Client.Store != nil {
				if sess.Client.Store.ID != nil {
					jidStr = sess.Client.Store.ID.String()
				}
				pushName = sess.Client.Store.PushName
			}
		}
		status := "disconnected"
		if loggedIn {
			status = "connected"
		} else if sess.QRCode != "" && connected {
			status = "qr_ready"
		}
		phoneCopy := sess.Phone
		sess.mu.RUnlock()

		sessionsOut[instID] = map[string]any{
			"instance_id": instID,
			"status":      status,
			"connected":   connected,
			"logged_in":   loggedIn,
			"phone":       phoneCopy,
			"jid":         jidStr,
			"name":        pushName,
		}
		return true
	})

	pairedDevices := 0
	if s.container != nil {
		if devs, err := s.container.GetAllDevices(r.Context()); err == nil {
			pairedDevices = len(devs)
		}
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"sessions":       sessionsOut,
		"paired_devices": pairedDevices,
	})
}

type StartSessionRequest struct {
	InstanceID string                 `json:"instance_id"`
	Config     *SessionBehaviorConfig `json:"config,omitempty"`
}

func (s *GatewayServer) applyIdlePresence(sess *InstanceSession) {
	if sess == nil {
		return
	}
	sess.mu.RLock()
	client := sess.Client
	alwaysOnline := sess.Behavior.AlwaysOnline
	sess.mu.RUnlock()
	if client == nil || !client.IsConnected() {
		return
	}
	presence := types.PresenceUnavailable
	if alwaysOnline {
		presence = types.PresenceAvailable
	}
	_ = client.SendPresence(context.Background(), presence)
}

func (s *GatewayServer) handleStartSession(w http.ResponseWriter, r *http.Request) {
	var req StartSessionRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil || req.InstanceID == "" {
		respondError(w, http.StatusBadRequest, "Parâmetro 'instance_id' é obrigatório")
		return
	}

	session := s.getOrCreateSession(req.InstanceID)
	if req.Config != nil {
		session.setBehavior(*req.Config)
		if err := s.saveSessionBehavior(req.InstanceID, *req.Config); err != nil && s.logger != nil {
			s.logger.Warnf("Aviso ao persistir comportamento da sessão %s: %v", req.InstanceID, err)
		}
	}
	session.mu.Lock()

	if session.Client != nil && session.Client.IsLoggedIn() {
		jidStr := ""
		if session.Client.Store != nil && session.Client.Store.ID != nil {
			jidStr = session.Client.Store.ID.String()
		}
		phoneCopy := session.Phone
		session.mu.Unlock()
		respondJSON(w, http.StatusOK, map[string]any{
			"instance_id": req.InstanceID,
			"status":      "connected",
			"phone":       phoneCopy,
			"jid":         jidStr,
			"qr_code":     nil,
		})
		return
	}

	if session.Client != nil && session.Client.IsConnected() && session.QRCode != "" && session.QRBase64 != "" {
		qrCodeCopy := session.QRCode
		qrBase64Copy := session.QRBase64
		session.mu.Unlock()
		respondJSON(w, http.StatusOK, map[string]any{
			"instance_id": req.InstanceID,
			"status":      "qr_ready",
			"qr_code":     qrCodeCopy,
			"qr_base64":   qrBase64Copy,
		})
		return
	}

	if session.Client != nil {
		oldClient := session.Client
		oldCalls := session.calls
		session.Client = nil
		session.calls = nil
		go func() {
			if oldCalls != nil {
				oldCalls.Teardown()
			}
			oldClient.Disconnect()
		}()
	}

	deviceStore := s.container.NewDevice()
	clientLog := waLog.Stdout(fmt.Sprintf("Client-%s", req.InstanceID), "INFO", true)
	client := whatsmeow.NewClient(deviceStore, clientLog)
	session.Client = client
	session.calls = newSessionCallController(s, session.InstanceID, client)
	session.Status = "qr_ready"

	client.AddEventHandler(func(rawEv any) {
		s.handleWhatsAppEvent(session, rawEv)
	})

	qrChan, _ := client.GetQRChannel(context.Background())
	err := client.Connect()
	if err != nil {
		session.mu.Unlock()
		respondError(w, http.StatusInternalServerError, fmt.Sprintf("Falha ao conectar cliente: %v", err))
		return
	}

	firstQRReceived := make(chan bool, 1)
	session.mu.Unlock()

	go func() {
		for evt := range qrChan {
			switch evt.Event {
			case "code":
				var qrBase64Local string
				if pngBytes, encErr := qrcode.Encode(evt.Code, qrcode.Medium, 256); encErr == nil {
					qrBase64Local = "data:image/png;base64," + base64.StdEncoding.EncodeToString(pngBytes)
				}
				session.mu.Lock()
				session.QRCode = evt.Code
				session.Status = "qr_ready"
				if qrBase64Local != "" {
					session.QRBase64 = qrBase64Local
				} else {
					qrBase64Local = session.QRBase64
				}
				session.mu.Unlock()

				select {
				case firstQRReceived <- true:
				default:
				}

				s.sendWebhook("whatsapp.instance.qr_ready", map[string]any{
					"instance_id": session.InstanceID,
					"qr_code":     evt.Code,
					"qr_base64":   qrBase64Local,
				})

			case "success":
				jidStr := ""
				phoneLocal := ""
				session.mu.Lock()
				session.Status = "connected"
				session.QRCode = ""
				session.QRBase64 = ""
				if session.Client != nil && session.Client.Store.ID != nil {
					session.Phone = session.Client.Store.ID.User
					phoneLocal = session.Phone
					jidStr = session.Client.Store.ID.String()
				}
				cRef := session.Client
				session.mu.Unlock()

				if jidStr != "" {
					s.upsertInstanceSession(session.InstanceID, jidStr)
				}
				if cRef != nil {
					s.applyIdlePresence(session)
				}

				s.sendWebhook("whatsapp.instance.connected", map[string]any{
					"instance_id": session.InstanceID,
					"phone":       phoneLocal,
					"jid":         jidStr,
					"status":      "connected",
				})

			case "timeout":
				session.mu.Lock()
				if session.Client == client {
					session.Status = "disconnected"
					session.QRCode = ""
					session.QRBase64 = ""
				}
				session.mu.Unlock()

				s.sendWebhook("whatsapp.instance.disconnected", map[string]any{
					"instance_id": session.InstanceID,
					"status":      "disconnected",
					"reason":      "qr_timeout",
				})
			}
		}
	}()

	select {
	case <-firstQRReceived:
	case <-time.After(3 * time.Second):
	}

	session.mu.RLock()
	outStatus := session.Status
	if outStatus == "" {
		outStatus = "qr_ready"
	}
	outQR := session.QRCode
	outQRB64 := session.QRBase64
	session.mu.RUnlock()

	respondJSON(w, http.StatusOK, map[string]any{
		"instance_id": req.InstanceID,
		"status":      outStatus,
		"qr_code":     outQR,
		"qr_base64":   outQRB64,
	})
}

func (s *GatewayServer) handleGetStatus(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	if instanceID == "" {
		respondError(w, http.StatusBadRequest, "ID da instância ausente")
		return
	}

	sess := s.getOrRestoreSession(instanceID)
	sess.mu.RLock()
	defer sess.mu.RUnlock()

	status := "disconnected"
	connected := false
	loggedIn := false
	jidStr := ""
	pushName := ""

	if sess.Client != nil {
		connected = sess.Client.IsConnected()
		loggedIn = sess.Client.IsLoggedIn()
		if sess.Client.Store != nil {
			if sess.Client.Store.ID != nil {
				jidStr = sess.Client.Store.ID.String()
			}
			pushName = sess.Client.Store.PushName
		}
	}

	if loggedIn {
		status = "connected"
	} else if sess.QRCode != "" {
		status = "qr_ready"
	} else if sess.Status != "" {
		status = sess.Status
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"instance_id": instanceID,
		"status":      status,
		"connected":   connected,
		"logged_in":   loggedIn,
		"phone":       sess.Phone,
		"jid":         jidStr,
		"name":        pushName,
	})
}

func (s *GatewayServer) handleGetQR(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	val, ok := s.sessions.Load(instanceID)
	if !ok {
		respondError(w, http.StatusNotFound, "Instância não encontrada ou sessão não iniciada")
		return
	}

	sess := val.(*InstanceSession)
	sess.mu.RLock()
	qrCode := sess.QRCode
	qrBase64 := sess.QRBase64
	status := sess.Status
	sess.mu.RUnlock()

	if qrCode != "" && qrBase64 == "" {
		pngBytes, err := qrcode.Encode(qrCode, qrcode.Medium, 256)
		if err == nil {
			qrBase64 = "data:image/png;base64," + base64.StdEncoding.EncodeToString(pngBytes)
			sess.mu.Lock()
			sess.QRBase64 = qrBase64
			sess.mu.Unlock()
		}
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"instance_id": instanceID,
		"status":      status,
		"qr_code":     qrCode,
		"qr_base64":   qrBase64,
	})
}

func (s *GatewayServer) handleDisconnect(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	val, ok := s.sessions.Load(instanceID)
	if !ok {
		s.deleteInstanceSessionRow(instanceID)
		respondJSON(w, http.StatusOK, map[string]any{"status": "disconnected"})
		return
	}

	sess := val.(*InstanceSession)
	s.teardownSessionCalls(sess)
	sess.mu.Lock()
	defer sess.mu.Unlock()

	if sess.calls != nil {
		oldCalls := sess.calls
		sess.calls = nil
		go oldCalls.Teardown()
	}

	if sess.Client != nil {
		if sess.Client.IsConnected() {
			sess.Client.Disconnect()
		}
		_ = sess.Client.Logout(context.Background())
		if sess.Client.Store != nil {
			_ = s.container.DeleteDevice(context.Background(), sess.Client.Store)
		}
		sess.Client = nil
	}
	sess.Status = "disconnected"
	sess.Phone = ""
	sess.QRCode = ""
	sess.QRBase64 = ""
	s.sessions.Delete(instanceID)
	s.deleteInstanceSessionRow(instanceID)

	respondJSON(w, http.StatusOK, map[string]any{
		"instance_id": instanceID,
		"status":      "disconnected",
	})
}

type SendMessageRequest struct {
	To                string   `json:"to"`
	Message           string   `json:"message"`
	MediaType         string   `json:"media_type,omitempty"` // "image", "video", "audio", "document", "sticker"
	MediaData         string   `json:"media_data,omitempty"` // Base64 ou URL HTTP
	Filename          string   `json:"filename,omitempty"`
	MimeType          string   `json:"mimetype,omitempty"`
	Caption           string   `json:"caption,omitempty"`
	IsVoiceNote       bool     `json:"is_voice_note,omitempty"`
	QuotedMessageID   string   `json:"quoted_message_id,omitempty"`
	QuotedParticipant string   `json:"quoted_participant,omitempty"`
	QuotedText        string   `json:"quoted_text,omitempty"`
	MentionedJIDs     []string `json:"mentioned_jids,omitempty"`
	MentionAll        bool     `json:"mention_all,omitempty"`
}

func classifyGroupSendError(err error) (code string, message string, isForbidden bool) {
	if err == nil {
		return "", "", false
	}
	lowerErr := strings.ToLower(err.Error())
	if strings.Contains(lowerErr, "not-in-group") ||
		strings.Contains(lowerErr, "not a participant") ||
		strings.Contains(lowerErr, "not participant") ||
		strings.Contains(lowerErr, "401") ||
		strings.Contains(lowerErr, "404") {
		return "not_participant", "Você não pode enviar mensagens porque não participa mais deste grupo.", true
	}
	if strings.Contains(lowerErr, "403") ||
		strings.Contains(lowerErr, "forbidden") ||
		strings.Contains(lowerErr, "not-authorized") ||
		strings.Contains(lowerErr, "not authorized") ||
		strings.Contains(lowerErr, "announce") {
		return "admins_only", "Somente administradores podem enviar mensagens neste grupo.", true
	}
	return "", "", false
}

func (s *GatewayServer) handleSendMessage(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	var req SendMessageRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil || req.To == "" || (req.Message == "" && req.MediaData == "") {
		respondError(w, http.StatusBadRequest, "Destinatário ('to') e conteúdo ('message' ou 'media_data') são obrigatórios")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}

	recipientJID, err := s.parseRecipientTarget(req.To)
	if err != nil {
		respondError(w, http.StatusBadRequest, fmt.Sprintf("JID inválido: %v", err))
		return
	}

	ctxInfo := s.buildContextInfo(
		r.Context(),
		client,
		recipientJID,
		req.QuotedMessageID,
		req.QuotedParticipant,
		req.QuotedText,
		req.MentionedJIDs,
		req.MentionAll,
	)

	var mediaBytes []byte
	if req.MediaType != "" && req.MediaType != "text" && req.MediaData != "" {
		if strings.HasPrefix(req.MediaData, "http://") || strings.HasPrefix(req.MediaData, "https://") {
			fetchedBytes, fetchErr := fetchSafeExternalMedia(r.Context(), req.MediaData, 50*1024*1024)
			if fetchErr != nil {
				respondError(w, http.StatusBadRequest, fmt.Sprintf("Falha ao baixar URL de mídia com segurança: %v", fetchErr))
				return
			}
			mediaBytes = fetchedBytes
		} else {
			rawB64 := req.MediaData
			if idx := strings.Index(rawB64, ","); idx != -1 {
				rawB64 = rawB64[idx+1:]
			}
			var decErr error
			mediaBytes, decErr = base64.StdEncoding.DecodeString(rawB64)
			if decErr != nil {
				respondError(w, http.StatusBadRequest, fmt.Sprintf("Base64 de mídia inválido: %v", decErr))
				return
			}
		}
	}

	var msg *waE2E.Message
	var savedMediaURL string

	if len(mediaBytes) > 0 {
		req.Filename, req.MimeType = resolveOutboundMediaMeta(
			req.MediaType,
			req.Filename,
			req.MimeType,
			req.IsVoiceNote,
			mediaBytes,
		)
		var uploadType whatsmeow.MediaType
		switch req.MediaType {
		case "image", "sticker":
			uploadType = whatsmeow.MediaImage
			if req.MimeType == "" {
				if req.MediaType == "sticker" {
					req.MimeType = "image/webp"
				} else {
					req.MimeType = "image/jpeg"
				}
			}
		case "video":
			uploadType = whatsmeow.MediaVideo
			if req.MimeType == "" {
				req.MimeType = "video/mp4"
			}
		case "audio":
			uploadType = whatsmeow.MediaAudio
			if req.MimeType == "" {
				req.MimeType = "audio/ogg; codecs=opus"
			}
		default:
			uploadType = whatsmeow.MediaDocument
			if req.MimeType == "" {
				req.MimeType = "application/octet-stream"
			}
		}

		uploaded, upErr := client.Upload(r.Context(), mediaBytes, uploadType)
		if upErr != nil {
			s.logger.Errorf("Erro no upload de mídia para o WhatsApp: %v", upErr)
			respondError(w, http.StatusInternalServerError, fmt.Sprintf("Erro no upload de mídia: %v", upErr))
			return
		}

		captionText := req.Caption
		if captionText == "" && req.Message != "" {
			captionText = req.Message
		}

		switch req.MediaType {
		case "sticker":
			isAnim := isAnimatedWebP(mediaBytes)
			msg = &waE2E.Message{
				StickerMessage: &waE2E.StickerMessage{
					URL:           proto.String(uploaded.URL),
					DirectPath:    proto.String(uploaded.DirectPath),
					MediaKey:      uploaded.MediaKey,
					Mimetype:      proto.String(req.MimeType),
					FileEncSHA256: uploaded.FileEncSHA256,
					FileSHA256:    uploaded.FileSHA256,
					FileLength:    proto.Uint64(uploaded.FileLength),
					Width:         proto.Uint32(512),
					Height:        proto.Uint32(512),
					IsAnimated:    proto.Bool(isAnim),
					ContextInfo:   ctxInfo,
				},
			}
		case "image":
			msg = &waE2E.Message{
				ImageMessage: &waE2E.ImageMessage{
					URL:           proto.String(uploaded.URL),
					DirectPath:    proto.String(uploaded.DirectPath),
					MediaKey:      uploaded.MediaKey,
					Mimetype:      proto.String(req.MimeType),
					FileEncSHA256: uploaded.FileEncSHA256,
					FileSHA256:    uploaded.FileSHA256,
					FileLength:    proto.Uint64(uploaded.FileLength),
					Caption:       proto.String(captionText),
					ContextInfo:   ctxInfo,
				},
			}
		case "video":
			msg = &waE2E.Message{
				VideoMessage: &waE2E.VideoMessage{
					URL:           proto.String(uploaded.URL),
					DirectPath:    proto.String(uploaded.DirectPath),
					MediaKey:      uploaded.MediaKey,
					Mimetype:      proto.String(req.MimeType),
					FileEncSHA256: uploaded.FileEncSHA256,
					FileSHA256:    uploaded.FileSHA256,
					FileLength:    proto.Uint64(uploaded.FileLength),
					Caption:       proto.String(captionText),
					ContextInfo:   ctxInfo,
				},
			}
		case "audio":
			msg = &waE2E.Message{
				AudioMessage: &waE2E.AudioMessage{
					URL:           proto.String(uploaded.URL),
					DirectPath:    proto.String(uploaded.DirectPath),
					MediaKey:      uploaded.MediaKey,
					Mimetype:      proto.String(req.MimeType),
					FileEncSHA256: uploaded.FileEncSHA256,
					FileSHA256:    uploaded.FileSHA256,
					FileLength:    proto.Uint64(uploaded.FileLength),
					PTT:           proto.Bool(req.IsVoiceNote),
					ContextInfo:   ctxInfo,
				},
			}
		default:
			msg = &waE2E.Message{
				DocumentMessage: &waE2E.DocumentMessage{
					URL:           proto.String(uploaded.URL),
					DirectPath:    proto.String(uploaded.DirectPath),
					MediaKey:      uploaded.MediaKey,
					Mimetype:      proto.String(req.MimeType),
					FileEncSHA256: uploaded.FileEncSHA256,
					FileSHA256:    uploaded.FileSHA256,
					FileLength:    proto.Uint64(uploaded.FileLength),
					Title:         proto.String(req.Filename),
					FileName:      proto.String(req.Filename),
					Caption:       proto.String(captionText),
					ContextInfo:   ctxInfo,
				},
			}
		}

		if req.Filename == "" {
			req.Filename = fmt.Sprintf("out_%d", time.Now().UnixNano())
		}
		safeOutName := sanitizeFilename(req.Filename)
		safeInstID := sanitizeFilename(instanceID)
		if instDir, okDir := resolveSafePathUnder(getMediaRootDir(), safeInstID); okDir {
			ensureMediaDir(instDir)
			if localFile, okFile := resolveSafePathUnder(instDir, safeOutName); okFile {
				if err := os.WriteFile(localFile, mediaBytes, 0644); err == nil {
					savedMediaURL = fmt.Sprintf("http://localhost:%s/media/%s/%s", s.config.Port, safeInstID, safeOutName)
				}
			}
		}
	} else if ctxInfo != nil {
		msg = &waE2E.Message{
			ExtendedTextMessage: &waE2E.ExtendedTextMessage{
				Text:        proto.String(req.Message),
				ContextInfo: ctxInfo,
			},
		}
	} else {
		msg = &waE2E.Message{
			Conversation: proto.String(req.Message),
		}
	}

	resp, err := client.SendMessage(r.Context(), recipientJID, msg)
	if err != nil {
		s.logger.Errorf("Erro ao enviar mensagem para %s (%s): %v", req.To, recipientJID, err)
		if recipientJID.Server == types.GroupServer {
			if code, msgText, isForbidden := classifyGroupSendError(err); isForbidden {
				respondJSON(w, http.StatusForbidden, map[string]any{
					"error": msgText,
					"code":  code,
				})
				return
			}
		}
		respondError(w, http.StatusInternalServerError, fmt.Sprintf("Erro ao enviar mensagem: %v", err))
		return
	}

	s.logger.Infof("Mensagem enviada com sucesso para %s (ID: %s)", recipientJID, resp.ID)
	respondJSON(w, http.StatusOK, map[string]any{
		"message_id": resp.ID,
		"status":     "sent",
		"jid":        recipientJID.String(),
		"timestamp":  resp.Timestamp.Format(time.RFC3339),
		"media_url":  savedMediaURL,
		"media_type": req.MediaType,
	})
}

func (s *GatewayServer) handleSyncSession(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	if instanceID == "" {
		respondError(w, http.StatusBadRequest, "ID da instância ausente")
		return
	}

	sess := s.getOrRestoreSession(instanceID)
	sess.mu.RLock()
	client := sess.Client
	sess.mu.RUnlock()

	if client == nil || client.Store == nil || client.Store.ID == nil || !client.IsLoggedIn() {
		respondError(w, http.StatusServiceUnavailable, "Sessão do WhatsApp não está conectada")
		return
	}

	var groupsPayload []map[string]any
	ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
	defer cancel()

	if !client.IsConnected() {
		_ = client.Connect()
	}

	joinedGroups, err := client.GetJoinedGroups(ctx)
	if err == nil {
		for _, g := range joinedGroups {
			subject := strings.TrimSpace(g.GroupName.Name)
			if subject == "" {
				subject = g.JID.String()
			}
			pCount := len(g.Participants)
			s.groupCache.Store(g.JID.String(), groupMeta{
				Subject:          subject,
				ParticipantCount: pCount,
			})
			isAnnounce, meIsAdmin, isParticipant := s.resolveGroupPermissionMeta(client, g)
			groupsPayload = append(groupsPayload, map[string]any{
				"group_jid":         g.JID.String(),
				"subject":           subject,
				"description":       g.GroupTopic.Topic,
				"participant_count": pCount,
				"is_announce":       isAnnounce,
				"me_is_admin":       meIsAdmin,
				"is_participant":    isParticipant,
			})
		}
	} else {
		s.logger.Warnf("handleSyncSession: falha ao buscar grupos via GetJoinedGroups para %s: %v", instanceID, err)
	}

	contactsPayload := s.querySyncedContacts(client.Store.ID.String())

	respondJSON(w, http.StatusOK, map[string]any{
		"status":         "synced",
		"instance_id":    instanceID,
		"groups_count":   len(groupsPayload),
		"contacts_count": len(contactsPayload),
		"groups":         groupsPayload,
		"contacts":       contactsPayload,
	})
}

func (s *GatewayServer) resolvePhoneFromJID(jid types.JID) string {
	if jid.User == "" {
		return ""
	}
	if jid.Server == types.HiddenUserServer {
		if pn := s.lookupPNFromLID(jid.User); pn != "" {
			return pn
		}
	}
	return jid.User
}

func (s *GatewayServer) resolveContactName(sess *InstanceSession, peerJID types.JID, fallbackPushName string) string {
	push := strings.TrimSpace(fallbackPushName)
	if sess != nil {
		sess.mu.RLock()
		c := sess.Client
		sess.mu.RUnlock()
		if c != nil && c.Store != nil && c.Store.ID != nil {
			if best := s.lookupContactBestName(c.Store.ID.String(), peerJID); best != "" {
				return best
			}
		}
	}
	return push
}

func (s *GatewayServer) resolveGroupMeta(sess *InstanceSession, groupJID types.JID) groupMeta {
	key := groupJID.String()
	if cached, ok := s.groupCache.Load(key); ok {
		return cached.(groupMeta)
	}
	meta := groupMeta{
		Subject:          key,
		ParticipantCount: 0,
	}
	if sess != nil && sess.Client != nil {
		ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
		defer cancel()
		info, err := sess.Client.GetGroupInfo(ctx, groupJID)
		if err == nil && info != nil {
			if name := strings.TrimSpace(info.GroupName.Name); name != "" {
				meta.Subject = name
			}
			meta.ParticipantCount = len(info.Participants)
			s.groupCache.Store(key, meta)
		}
	}
	return meta
}

// ---------------------------------
// Eventos do whatsmeow e Webhooks
// ---------------------------------

// mediaDirOwner lê MEDIA_OWNER_UID/MEDIA_OWNER_GID: dono das pastas de mídia, para que a API e o worker
// (uid 10001, sem root) possam remover do cache as mídias já confirmadas no acervo.
func mediaDirOwner() (int, int, bool) {
	uid, errU := strconv.Atoi(strings.TrimSpace(os.Getenv("MEDIA_OWNER_UID")))
	gid, errG := strconv.Atoi(strings.TrimSpace(os.Getenv("MEDIA_OWNER_GID")))
	if errU != nil || errG != nil || uid < 0 || gid < 0 {
		return 0, 0, false
	}
	return uid, gid, true
}

// ensureMediaDir cria a pasta de mídia e aplica o dono configurado (os arquivos seguem 0644, só leitura).
func ensureMediaDir(dir string) {
	_ = os.MkdirAll(dir, 0755)
	if uid, gid, ok := mediaDirOwner(); ok {
		if err := os.Chown(dir, uid, gid); err != nil {
			log.Printf("[Media] Falha ao ajustar dono de %s: %v", dir, err)
		}
	}
}

// applyMediaOwnerToExistingDirs ajusta o dono das pastas de instância já existentes (um nível).
func applyMediaOwnerToExistingDirs(root string) {
	if _, _, ok := mediaDirOwner(); !ok {
		return
	}
	entries, err := os.ReadDir(root)
	if err != nil {
		return
	}
	for _, entry := range entries {
		if entry.IsDir() {
			ensureMediaDir(filepath.Join(root, entry.Name()))
		}
	}
}

func getMediaRootDir() string {
	if custom := strings.TrimSpace(os.Getenv("MEDIA_ROOT_DIR")); custom != "" {
		return custom
	}
	if info, err := os.Stat("/app/data"); err == nil && info.IsDir() {
		return "/app/data/media"
	}
	return "media"
}

var outboundExtToMime = map[string]string{
	".pdf":  "application/pdf",
	".doc":  "application/msword",
	".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
	".xls":  "application/vnd.ms-excel",
	".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
	".ppt":  "application/vnd.ms-powerpoint",
	".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
	".odt":  "application/vnd.oasis.opendocument.text",
	".ods":  "application/vnd.oasis.opendocument.spreadsheet",
	".odp":  "application/vnd.oasis.opendocument.presentation",
	".csv":  "text/csv",
	".txt":  "text/plain",
	".md":   "text/markdown",
	".rtf":  "application/rtf",
	".json": "application/json",
	".xml":  "application/xml",
	".html": "text/html",
	".htm":  "text/html",
	".zip":  "application/zip",
	".rar":  "application/vnd.rar",
	".7z":   "application/x-7z-compressed",
	".tar":  "application/x-tar",
	".gz":   "application/gzip",
	".dwg":  "application/acad",
	".dxf":  "application/dxf",
	".kml":  "application/vnd.google-earth.kml+xml",
	".kmz":  "application/vnd.google-earth.kmz",
	".ofx":  "application/x-ofx",
	".pfx":  "application/x-pkcs12",
	".p12":  "application/x-pkcs12",
	".cer":  "application/pkix-cert",
	".crt":  "application/x-x509-ca-cert",
	".apk":  "application/vnd.android.package-archive",
	".sql":  "application/sql",
	".jpg":  "image/jpeg",
	".jpeg": "image/jpeg",
	".png":  "image/png",
	".webp": "image/webp",
	".gif":  "image/gif",
	".svg":  "image/svg+xml",
	".heic": "image/heic",
	".mp4":  "video/mp4",
	".m4v":  "video/mp4",
	".mov":  "video/quicktime",
	".webm": "video/webm",
	".ogg":  "audio/ogg",
	".opus": "audio/ogg",
	".mp3":  "audio/mpeg",
	".wav":  "audio/wav",
	".m4a":  "audio/mp4",
	".aac":  "audio/aac",
}

var outboundMimeToExt = map[string]string{
	"application/pdf":                                                           ".pdf",
	"application/x-pdf":                                                         ".pdf",
	"application/msword":                                                        ".doc",
	"application/vnd.openxmlformats-officedocument.wordprocessingml.document":   ".docx",
	"application/vnd.ms-excel":                                                  ".xls",
	"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":         ".xlsx",
	"application/vnd.ms-powerpoint":                                             ".ppt",
	"application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
	"application/vnd.oasis.opendocument.text":                                   ".odt",
	"application/vnd.oasis.opendocument.spreadsheet":                            ".ods",
	"application/vnd.oasis.opendocument.presentation":                           ".odp",
	"text/csv":                                                                  ".csv",
	"application/csv":                                                           ".csv",
	"text/plain":                                                                ".txt",
	"text/markdown":                                                             ".md",
	"application/rtf":                                                           ".rtf",
	"text/rtf":                                                                  ".rtf",
	"application/json":                                                          ".json",
	"application/xml":                                                           ".xml",
	"text/xml":                                                                  ".xml",
	"text/html":                                                                 ".html",
	"application/zip":                                                           ".zip",
	"application/x-zip-compressed":                                              ".zip",
	"application/vnd.rar":                                                       ".rar",
	"application/x-rar-compressed":                                              ".rar",
	"application/x-7z-compressed":                                               ".7z",
	"application/x-tar":                                                         ".tar",
	"application/gzip":                                                          ".gz",
	"application/x-gzip":                                                        ".gz",
	"application/acad":                                                          ".dwg",
	"image/vnd.dwg":                                                             ".dwg",
	"application/dxf":                                                           ".dxf",
	"image/vnd.dxf":                                                             ".dxf",
	"application/vnd.google-earth.kml+xml":                                      ".kml",
	"application/vnd.google-earth.kmz":                                      ".kmz",
	"application/x-ofx":                                                         ".ofx",
	"application/x-pkcs12":                                                      ".pfx",
	"application/pkix-cert":                                                     ".cer",
	"application/x-x509-ca-cert":                                                ".crt",
	"application/vnd.android.package-archive":                                   ".apk",
	"application/sql":                                                           ".sql",
	"image/jpeg":                                                                ".jpg",
	"image/png":                                                                 ".png",
	"image/webp":                                                                ".webp",
	"image/gif":                                                                 ".gif",
	"image/svg+xml":                                                             ".svg",
	"image/heic":                                                                ".heic",
	"video/mp4":                                                                 ".mp4",
	"video/webm":                                                                ".webm",
	"video/quicktime":                                                           ".mov",
	"audio/ogg":                                                                 ".ogg",
	"audio/opus":                                                                ".ogg",
	"audio/mpeg":                                                                ".mp3",
	"audio/wav":                                                                 ".wav",
	"audio/x-wav":                                                               ".wav",
	"audio/mp4":                                                                 ".m4a",
	"audio/aac":                                                                 ".aac",
}

func isGenericMimeType(raw string) bool {
	base := strings.ToLower(strings.TrimSpace(strings.SplitN(raw, ";", 2)[0]))
	switch base {
	case "", "application/octet-stream", "binary/octet-stream", "application/unknown", "application/x-download":
		return true
	default:
		return false
	}
}

func detectMimeFromMagicBytes(data []byte) string {
	if len(data) == 0 {
		return ""
	}
	if bytes.HasPrefix(data, []byte("%PDF-")) {
		return "application/pdf"
	}
	if bytes.HasPrefix(data, []byte{0x89, 'P', 'N', 'G', '\r', '\n', 0x1a, '\n'}) {
		return "image/png"
	}
	if bytes.HasPrefix(data, []byte{0xff, 0xd8, 0xff}) {
		return "image/jpeg"
	}
	if bytes.HasPrefix(data, []byte("GIF87a")) || bytes.HasPrefix(data, []byte("GIF89a")) {
		return "image/gif"
	}
	if len(data) >= 12 && bytes.Equal(data[:4], []byte("RIFF")) {
		if bytes.Equal(data[8:12], []byte("WEBP")) {
			return "image/webp"
		}
		if bytes.Equal(data[8:12], []byte("WAVE")) {
			return "audio/wav"
		}
	}
	if bytes.HasPrefix(data, []byte("OggS")) {
		return "audio/ogg"
	}
	if bytes.HasPrefix(data, []byte("ID3")) || (len(data) >= 2 && data[0] == 0xff && (data[1]&0xe0) == 0xe0) {
		return "audio/mpeg"
	}
	if bytes.HasPrefix(data, []byte{'R', 'a', 'r', '!', 0x1a, 0x07}) {
		return "application/vnd.rar"
	}
	if bytes.HasPrefix(data, []byte{0x37, 0x7a, 0xbc, 0xaf, 0x27, 0x1c}) {
		return "application/x-7z-compressed"
	}
	if bytes.HasPrefix(data, []byte{'P', 'K', 0x03, 0x04}) {
		limit := len(data)
		if limit > 8192 {
			limit = 8192
		}
		head := data[:limit]
		switch {
		case bytes.Contains(head, []byte("word/")):
			return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
		case bytes.Contains(head, []byte("xl/")):
			return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
		case bytes.Contains(head, []byte("ppt/")):
			return "application/vnd.openxmlformats-officedocument.presentationml.presentation"
		default:
			return "application/zip"
		}
	}
	detected := strings.SplitN(http.DetectContentType(data), ";", 2)[0]
	if !isGenericMimeType(detected) {
		return strings.TrimSpace(detected)
	}
	return ""
}

func defaultExtensionForMime(mimeType, mediaType string) string {
	base := strings.ToLower(strings.TrimSpace(strings.SplitN(mimeType, ";", 2)[0]))
	if ext, ok := outboundMimeToExt[base]; ok {
		return ext
	}
	if ext := strings.ToLower(strings.TrimSpace(mimeType)); strings.Contains(ext, "pdf") {
		return ".pdf"
	}
	if exts, err := mime.ExtensionsByType(base); err == nil && len(exts) > 0 {
		for _, e := range exts {
			if e != ".bin" {
				return e
			}
		}
	}
	switch strings.ToLower(strings.TrimSpace(mediaType)) {
	case "sticker":
		return ".webp"
	case "image":
		return ".jpg"
	case "video":
		return ".mp4"
	case "audio":
		return ".ogg"
	default:
		return ".bin"
	}
}

func resolveOutboundMediaMeta(mediaType, rawFilename, rawMimeType string, isVoiceNote bool, mediaBytes []byte) (string, string) {
	cleanName := strings.TrimSpace(rawFilename)
	effMime := strings.TrimSpace(rawMimeType)

	if isGenericMimeType(effMime) {
		effMime = ""
		if cleanName != "" {
			ext := strings.ToLower(filepath.Ext(cleanName))
			if mapped, ok := outboundExtToMime[ext]; ok {
				effMime = mapped
			} else if ext != "" {
				if m := mime.TypeByExtension(ext); m != "" {
					cand := strings.TrimSpace(strings.SplitN(m, ";", 2)[0])
					if !isGenericMimeType(cand) {
						effMime = cand
					}
				}
			}
		}
		if effMime == "" && len(mediaBytes) > 0 {
			effMime = detectMimeFromMagicBytes(mediaBytes)
		}
	} else {
		effMime = strings.TrimSpace(strings.SplitN(effMime, ";", 2)[0])
	}

	mt := strings.ToLower(strings.TrimSpace(mediaType))
	if effMime == "" {
		switch mt {
		case "sticker":
			effMime = "image/webp"
		case "image":
			effMime = "image/jpeg"
		case "video":
			effMime = "video/mp4"
		case "audio":
			effMime = "audio/ogg; codecs=opus"
		default:
			effMime = "application/octet-stream"
		}
	} else if mt == "audio" && isVoiceNote && (strings.Contains(effMime, "ogg") || strings.Contains(effMime, "opus")) {
		effMime = "audio/ogg; codecs=opus"
	}

	extForMime := defaultExtensionForMime(effMime, mt)
	if cleanName == "" {
		prefix := mt
		if prefix == "" || prefix == "text" {
			prefix = "arquivo"
		}
		cleanName = fmt.Sprintf("%s_%d%s", prefix, time.Now().UnixNano(), extForMime)
	} else {
		curExt := strings.ToLower(filepath.Ext(cleanName))
		if curExt == "" {
			cleanName = cleanName + extForMime
		} else if curExt == ".bin" && !isGenericMimeType(effMime) {
			stem := strings.TrimSuffix(cleanName, filepath.Ext(cleanName))
			if stem == "" {
				stem = "arquivo"
			}
			cleanName = stem + extForMime
		}
	}

	return cleanName, effMime
}

func sanitizeFilename(name string) string {
	cleaned := strings.TrimSpace(name)
	if cleaned == "" {
		return fmt.Sprintf("file_%d.bin", time.Now().UnixNano())
	}
	replacer := strings.NewReplacer(
		"/", "_",
		"\\", "_",
		"?", "_",
		"#", "_",
		"%", "_",
		"\"", "",
		"'", "",
	)
	cleaned = replacer.Replace(cleaned)
	if cleaned == "" || cleaned == "." || cleaned == ".." {
		return fmt.Sprintf("file_%d.bin", time.Now().UnixNano())
	}
	return cleaned
}

func (s *GatewayServer) handleServeMedia(w http.ResponseWriter, r *http.Request) {
	relPath := strings.TrimPrefix(r.URL.Path, "/media/")
	relPath = filepath.Clean(relPath)
	if strings.Contains(relPath, "..") {
		http.Error(w, "Invalid path", http.StatusBadRequest)
		return
	}
	primaryPath := filepath.Join(getMediaRootDir(), relPath)
	if info, err := os.Stat(primaryPath); err == nil && !info.IsDir() {
		http.ServeFile(w, r, primaryPath)
		return
	}
	fallbackPath := filepath.Join("media", relPath)
	if info, err := os.Stat(fallbackPath); err == nil && !info.IsDir() {
		http.ServeFile(w, r, fallbackPath)
		return
	}
	http.NotFound(w, r)
}

func unwrapMessage(msg *waE2E.Message) *waE2E.Message {
	if msg == nil {
		return nil
	}
	for {
		if dsm := msg.GetDeviceSentMessage(); dsm != nil && dsm.GetMessage() != nil {
			msg = dsm.GetMessage()
			continue
		}
		if eph := msg.GetEphemeralMessage(); eph != nil && eph.GetMessage() != nil {
			msg = eph.GetMessage()
			continue
		}
		if vo := msg.GetViewOnceMessage(); vo != nil && vo.GetMessage() != nil {
			msg = vo.GetMessage()
			continue
		}
		if vo2 := msg.GetViewOnceMessageV2(); vo2 != nil && vo2.GetMessage() != nil {
			msg = vo2.GetMessage()
			continue
		}
		if vo2e := msg.GetViewOnceMessageV2Extension(); vo2e != nil && vo2e.GetMessage() != nil {
			msg = vo2e.GetMessage()
			continue
		}
		if docCap := msg.GetDocumentWithCaptionMessage(); docCap != nil && docCap.GetMessage() != nil {
			msg = docCap.GetMessage()
			continue
		}
		if edited := msg.GetEditedMessage(); edited != nil && edited.GetMessage() != nil {
			msg = edited.GetMessage()
			continue
		}
		if acm := msg.GetAssociatedChildMessage(); acm != nil && acm.GetMessage() != nil {
			msg = acm.GetMessage()
			continue
		}
		if gmm := msg.GetGroupMentionedMessage(); gmm != nil && gmm.GetMessage() != nil {
			msg = gmm.GetMessage()
			continue
		}
		if bim := msg.GetBotInvokeMessage(); bim != nil && bim.GetMessage() != nil {
			msg = bim.GetMessage()
			continue
		}
		break
	}
	return msg
}

func extractContextMetadata(msg *waE2E.Message) (quotedID string, quotedParticipant string, quotedText string, mentioned []string) {
	if msg == nil {
		return "", "", "", nil
	}
	var ci *waE2E.ContextInfo
	if msg.ExtendedTextMessage != nil {
		ci = msg.ExtendedTextMessage.GetContextInfo()
	} else if msg.ImageMessage != nil {
		ci = msg.ImageMessage.GetContextInfo()
	} else if msg.VideoMessage != nil {
		ci = msg.VideoMessage.GetContextInfo()
	} else if msg.AudioMessage != nil {
		ci = msg.AudioMessage.GetContextInfo()
	} else if msg.DocumentMessage != nil {
		ci = msg.DocumentMessage.GetContextInfo()
	} else if msg.StickerMessage != nil {
		ci = msg.StickerMessage.GetContextInfo()
	}
	if ci == nil {
		return "", "", "", nil
	}
	quotedID = strings.TrimSpace(ci.GetStanzaID())
	quotedParticipant = strings.TrimSpace(ci.GetParticipant())
	if qm := ci.GetQuotedMessage(); qm != nil {
		quotedText, _ = extractPlainText(qm)
	}
	mentioned = ci.GetMentionedJID()
	return quotedID, quotedParticipant, quotedText, mentioned
}

func extractMediaCaption(msg *waE2E.Message) string {
	msg = unwrapMessage(msg)
	if msg == nil {
		return ""
	}
	if img := msg.GetImageMessage(); img != nil {
		return strings.TrimSpace(img.GetCaption())
	}
	if vid := msg.GetVideoMessage(); vid != nil {
		return strings.TrimSpace(vid.GetCaption())
	}
	if doc := msg.GetDocumentMessage(); doc != nil {
		return strings.TrimSpace(doc.GetCaption())
	}
	return ""
}

func extractAlbumID(rawMsg *waE2E.Message, unwrapped *waE2E.Message) string {
	candidates := make([]*waE2E.Message, 0, 8)
	cur := rawMsg
	for depth := 0; cur != nil && depth < 10; depth++ {
		candidates = append(candidates, cur)
		if dsm := cur.GetDeviceSentMessage(); dsm != nil && dsm.GetMessage() != nil {
			cur = dsm.GetMessage()
			continue
		}
		if eph := cur.GetEphemeralMessage(); eph != nil && eph.GetMessage() != nil {
			cur = eph.GetMessage()
			continue
		}
		if vo := cur.GetViewOnceMessage(); vo != nil && vo.GetMessage() != nil {
			cur = vo.GetMessage()
			continue
		}
		if vo2 := cur.GetViewOnceMessageV2(); vo2 != nil && vo2.GetMessage() != nil {
			cur = vo2.GetMessage()
			continue
		}
		if vo2e := cur.GetViewOnceMessageV2Extension(); vo2e != nil && vo2e.GetMessage() != nil {
			cur = vo2e.GetMessage()
			continue
		}
		if docCap := cur.GetDocumentWithCaptionMessage(); docCap != nil && docCap.GetMessage() != nil {
			cur = docCap.GetMessage()
			continue
		}
		if edited := cur.GetEditedMessage(); edited != nil && edited.GetMessage() != nil {
			cur = edited.GetMessage()
			continue
		}
		if acm := cur.GetAssociatedChildMessage(); acm != nil && acm.GetMessage() != nil {
			candidates = append(candidates, acm.GetMessage())
			cur = acm.GetMessage()
			continue
		}
		if gmm := cur.GetGroupMentionedMessage(); gmm != nil && gmm.GetMessage() != nil {
			cur = gmm.GetMessage()
			continue
		}
		if bim := cur.GetBotInvokeMessage(); bim != nil && bim.GetMessage() != nil {
			cur = bim.GetMessage()
			continue
		}
		break
	}
	if unwrapped != nil {
		candidates = append(candidates, unwrapped)
	}
	for _, cand := range candidates {
		if cand == nil {
			continue
		}
		mci := cand.GetMessageContextInfo()
		if mci == nil {
			continue
		}
		assoc := mci.GetMessageAssociation()
		if assoc == nil || assoc.GetAssociationType() != waE2E.MessageAssociation_MEDIA_ALBUM {
			continue
		}
		if pk := assoc.GetParentMessageKey(); pk != nil {
			if pid := strings.TrimSpace(pk.GetID()); pid != "" {
				return pid
			}
		}
	}
	return ""
}

func extractPlainText(msg *waE2E.Message) (string, string) {
	msg = unwrapMessage(msg)
	if msg == nil {
		return "", ""
	}
	if msg.GetProtocolMessage() != nil || msg.GetAlbumMessage() != nil || msg.GetReactionMessage() != nil || msg.GetSenderKeyDistributionMessage() != nil {
		return "", ""
	}
	if img := msg.GetImageMessage(); img != nil {
		return strings.TrimSpace(img.GetCaption()), "image"
	}
	if vid := msg.GetVideoMessage(); vid != nil {
		return strings.TrimSpace(vid.GetCaption()), "video"
	}
	if aud := msg.GetAudioMessage(); aud != nil {
		return "[Áudio]", "audio"
	}
	if doc := msg.GetDocumentMessage(); doc != nil {
		capText := strings.TrimSpace(doc.GetCaption())
		fName := strings.TrimSpace(doc.GetFileName())
		if fName == "" {
			fName = strings.TrimSpace(doc.GetTitle())
		}
		if capText == "" {
			capText = fName
		}
		if capText == "" {
			capText = "Documento.pdf"
		}
		return capText, "document"
	}
	if sticker := msg.GetStickerMessage(); sticker != nil {
		return "[Figurinha]", "sticker"
	}
	text := msg.GetConversation()
	if text == "" && msg.ExtendedTextMessage != nil {
		text = msg.ExtendedTextMessage.GetText()
	}
	if text == "" && (msg.GetContactMessage() != nil || msg.GetContactsArrayMessage() != nil) {
		text = formatWhatsAppContactMessage(msg)
	}
	if text == "" && msg.GetLocationMessage() != nil {
		loc := msg.GetLocationMessage()
		if loc.GetName() != "" {
			text = fmt.Sprintf("📍 %s", loc.GetName())
		} else {
			text = fmt.Sprintf("📍 Localização (https://maps.google.com/?q=%f,%f)", loc.GetDegreesLatitude(), loc.GetDegreesLongitude())
		}
	}
	if text == "" && msg.GetPollCreationMessage() != nil {
		text = fmt.Sprintf("📊 Enquete: %s", msg.GetPollCreationMessage().GetName())
	} else if text == "" && msg.GetPollCreationMessageV2() != nil {
		text = fmt.Sprintf("📊 Enquete: %s", msg.GetPollCreationMessageV2().GetName())
	} else if text == "" && msg.GetPollCreationMessageV3() != nil {
		text = fmt.Sprintf("📊 Enquete: %s", msg.GetPollCreationMessageV3().GetName())
	}
	if text == "" && msg.GetButtonsResponseMessage() != nil {
		text = msg.GetButtonsResponseMessage().GetSelectedDisplayText()
	}
	if text == "" && msg.GetListResponseMessage() != nil {
		text = msg.GetListResponseMessage().GetTitle()
	}
	if text == "" && msg.GetTemplateButtonReplyMessage() != nil {
		text = msg.GetTemplateButtonReplyMessage().GetSelectedDisplayText()
	}
	trimmed := strings.TrimSpace(text)
	if trimmed == "" {
		return "", ""
	}
	return trimmed, "text"
}

func (s *GatewayServer) handleWhatsAppEvent(sess *InstanceSession, rawEv any) {
	switch evt := rawEv.(type) {
	case *events.PairSuccess:
		sess.mu.Lock()
		sess.Status = "connected"
		sess.Phone = evt.ID.User
		sess.QRCode = ""
		sess.QRBase64 = ""
		sess.mu.Unlock()

		s.upsertInstanceSession(sess.InstanceID, evt.ID.String())
		if sess.Client != nil {
			s.applyIdlePresence(sess)
		}

		s.sendWebhook("whatsapp.instance.connected", map[string]any{
			"instance_id": sess.InstanceID,
			"phone":       sess.Phone,
			"jid":         evt.ID.String(),
			"status":      "connected",
		})

	case *events.Connected:
		if sess.Client != nil && sess.Client.Store.ID != nil && sess.Client.IsLoggedIn() {
			jidStr := sess.Client.Store.ID.String()
			sess.mu.Lock()
			sess.Status = "connected"
			sess.Phone = sess.Client.Store.ID.User
			sess.QRCode = ""
			sess.QRBase64 = ""
			sess.mu.Unlock()

			s.upsertInstanceSession(sess.InstanceID, jidStr)
			s.applyIdlePresence(sess)

			s.sendWebhook("whatsapp.instance.connected", map[string]any{
				"instance_id": sess.InstanceID,
				"phone":       sess.Phone,
				"jid":         jidStr,
				"status":      "connected",
			})
		}

	case *events.LoggedOut:
		sess.mu.Lock()
		sess.Status = "disconnected"
		sess.Phone = ""
		sess.QRCode = ""
		sess.QRBase64 = ""
		sess.mu.Unlock()

		s.sendWebhook("whatsapp.instance.disconnected", map[string]any{
			"instance_id": sess.InstanceID,
			"status":      "disconnected",
			"reason":      evt.Reason.String(),
		})

	case *events.StreamReplaced:
		s.logger.Warnf("Sessão %s teve stream substituído por outra conexão", sess.InstanceID)
		sess.mu.Lock()
		sess.Status = "disconnected"
		sess.mu.Unlock()
		s.sendWebhook("whatsapp.instance.disconnected", map[string]any{
			"instance_id": sess.InstanceID,
			"status":      "disconnected",
			"reason":      "stream_replaced",
		})

	case *events.Receipt:
		if len(evt.MessageIDs) == 0 {
			return
		}
		receiptStatus := "delivered"
		switch evt.Type {
		case types.ReceiptTypeRead, types.ReceiptTypeReadSelf:
			receiptStatus = "read"
		case types.ReceiptTypePlayed, types.ReceiptTypePlayedSelf:
			receiptStatus = "played"
		case types.ReceiptTypeSender:
			receiptStatus = "sent"
		}
		ids := make([]string, 0, len(evt.MessageIDs))
		for _, mid := range evt.MessageIDs {
			ids = append(ids, string(mid))
		}
		s.sendWebhook("whatsapp.message.receipt", map[string]any{
			"instance_id":  sess.InstanceID,
			"chat_jid":     evt.Chat.String(),
			"sender_jid":   evt.Sender.String(),
			"phone":        s.resolvePhoneFromJID(evt.Chat),
			"is_group":     evt.IsGroup,
			"message_ids":  ids,
			"status":       receiptStatus,
			"receipt_type": string(evt.Type),
			"timestamp":    evt.Timestamp.Format(time.RFC3339),
		})

	case *events.ChatPresence:
		stateStr := string(evt.State)
		if evt.State == types.ChatPresenceComposing && evt.Media == types.ChatPresenceMediaAudio {
			stateStr = "recording"
		}
		s.sendWebhook("whatsapp.chat.presence", map[string]any{
			"instance_id": sess.InstanceID,
			"chat_jid":    evt.Chat.String(),
			"sender_jid":  evt.Sender.String(),
			"phone":       s.resolvePhoneFromJID(evt.Sender),
			"is_group":    evt.IsGroup,
			"state":       stateStr,
			"media":       string(evt.Media),
		})

	case *events.Picture:
		avatarsDir := filepath.Join(getMediaRootDir(), "avatars")
		_ = os.Remove(filepath.Join(avatarsDir, safeAvatarSegment(evt.JID.String())+".jpg"))
		_ = os.Remove(filepath.Join(avatarsDir, safeAvatarSegment(evt.JID.String())+".full.jpg"))
		s.avatarMissCache.Delete(evt.JID.String())
		s.avatarMissCache.Delete("full:" + evt.JID.String())
		s.sendWebhook("whatsapp.picture.updated", map[string]any{
			"instance_id": sess.InstanceID,
			"jid":         evt.JID.String(),
			"removed":     evt.Remove,
			"picture_id":  evt.PictureID,
			"timestamp":   evt.Timestamp.Format(time.RFC3339),
		})

	case *events.GroupInfo:
		if evt.Announce != nil || len(evt.Promote) > 0 || len(evt.Demote) > 0 || len(evt.Leave) > 0 || len(evt.Join) > 0 || evt.Name != nil || evt.Topic != nil {
			go s.handleGroupInfoEvent(sess, evt)
		}

	case *events.HistorySync:
		if evt.Data == nil {
			return
		}
		go s.processHistorySyncEvent(sess, evt.Data)

	case *events.MediaRetry:
		s.dispatchMediaRetryEvent(evt)

	case *events.OfflineSyncPreview:
		sess.mu.RLock()
		ctrl := sess.calls
		sess.mu.RUnlock()
		if ctrl != nil {
			ctrl.armReplayWindow()
		}

	case *events.OfflineSyncCompleted:
		sess.mu.RLock()
		ctrl := sess.calls
		sess.mu.RUnlock()
		if ctrl != nil {
			ctrl.clearReplayWindow()
		}

	case *events.CallOffer:
		callerJID := evt.CallCreator
		if callerJID.IsEmpty() {
			callerJID = evt.From
		}
		phoneJID := callerJID
		if phoneJID.Server == types.HiddenUserServer && !evt.CallCreatorAlt.IsEmpty() {
			phoneJID = evt.CallCreatorAlt
		}
		mediaType := "audio"
		if evt.Data != nil {
			if _, ok := evt.Data.GetOptionalChildByTag("video"); ok {
				mediaType = "video"
			}
		}
		beh := sess.getBehavior()
		autoReplySent := ""
		sess.mu.RLock()
		cRef := sess.Client
		callCtrl := sess.calls
		sess.mu.RUnlock()
		if beh.RejectCalls && cRef != nil {
			if err := cRef.RejectCall(context.Background(), evt.From, evt.CallID); err != nil {
				s.logger.Warnf("Falha ao recusar chamada %s: %v", evt.CallID, err)
			}
			if msgTxt := strings.TrimSpace(beh.RejectCallsMessage); msgTxt != "" && evt.GroupJID.IsEmpty() {
				replyJID := phoneJID.ToNonAD()
				if replyJID.IsEmpty() {
					replyJID = callerJID.ToNonAD()
				}
				if !replyJID.IsEmpty() {
					sendCtx, cancel := context.WithTimeout(context.Background(), 6*time.Second)
					_, sendErr := cRef.SendMessage(sendCtx, replyJID, &waE2E.Message{
						Conversation: proto.String(msgTxt),
					})
					cancel()
					if sendErr == nil {
						autoReplySent = msgTxt
					}
				}
			}
		}
		s.sendWebhook("whatsapp.call.received", map[string]any{
			"instance_id":        sess.InstanceID,
			"call_id":            evt.CallID,
			"from_jid":           callerJID.ToNonAD().String(),
			"from_phone":         s.resolvePhoneFromJID(phoneJID),
			"group_jid":          evt.GroupJID.String(),
			"is_group":           !evt.GroupJID.IsEmpty(),
			"media":              mediaType,
			"rejected":           beh.RejectCalls,
			"auto_reply_message": autoReplySent,
			"timestamp":          evt.Timestamp.Format(time.RFC3339),
		})
		// Encaminha ao motor de voz 1:1 somente quando habilitado, sem reject_calls, áudio e não-grupo.
		if !beh.RejectCalls && beh.EnableVoiceCalls && mediaType == "audio" && evt.GroupJID.IsEmpty() && callCtrl != nil {
			callCtrl.HandleOffer(context.Background(), evt.From, evt.Data, evt.Timestamp)
		}

	case *events.CallAccept:
		sess.mu.RLock()
		callCtrl := sess.calls
		sess.mu.RUnlock()
		if callCtrl != nil {
			callCtrl.HandleAccept(context.Background(), evt.From, evt.Data)
		}

	case *events.CallTransport:
		sess.mu.RLock()
		callCtrl := sess.calls
		sess.mu.RUnlock()
		if callCtrl != nil {
			callCtrl.HandleTransport(context.Background(), evt.From, evt.Data)
		}

	case *events.CallRelayLatency:
		sess.mu.RLock()
		callCtrl := sess.calls
		sess.mu.RUnlock()
		if callCtrl != nil {
			callCtrl.HandleRelayLatency(context.Background(), evt.From, evt.Data)
		}

	case *events.CallTerminate:
		sess.mu.RLock()
		callCtrl := sess.calls
		sess.mu.RUnlock()
		if callCtrl != nil {
			callCtrl.HandleTerminate(evt.From, evt.Data)
		}

	case *events.CallReject:
		sess.mu.RLock()
		callCtrl := sess.calls
		sess.mu.RUnlock()
		if callCtrl != nil {
			callCtrl.HandleTerminate(evt.From, evt.Data)
		}

	case *events.UnknownCallEvent:
		if evt.Node != nil {
			if _, ok := evt.Node.GetOptionalChildByTag("mute_v2"); ok {
				sess.mu.RLock()
				callCtrl := sess.calls
				sess.mu.RUnlock()
				if callCtrl != nil {
					callCtrl.HandleMute(evt.Node)
				}
			}
		}

	case *events.Message:
		if strings.Contains(evt.Info.Chat.String(), "@newsletter") {
			return
		}
		if evt.Info.Chat.Server == types.BroadcastServer || evt.Info.Chat.User == "status" {
			if !evt.Info.IsFromMe && sess.getBehavior().AutoViewStatus {
				sess.mu.RLock()
				cRef := sess.Client
				sess.mu.RUnlock()
				if cRef != nil {
					msgID := evt.Info.ID
					chatJID := evt.Info.Chat
					senderJID := evt.Info.Sender
					go func() {
						time.Sleep(2 * time.Second)
						ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
						defer cancel()
						_ = cRef.MarkRead(ctx, []types.MessageID{msgID}, time.Now(), chatJID, senderJID)
					}()
				}
			}
			return
		}
		if evt.Info.IsGroup && sess.getBehavior().IgnoreGroups {
			return
		}

		msg := unwrapMessage(evt.Message)
		if msg == nil {
			return
		}

		if msg.GetSenderKeyDistributionMessage() != nil || msg.GetAlbumMessage() != nil {
			return
		}

		// ProtocolMessage: Edição de mensagem ou Exclusão para todos (Revoke)
		if pm := msg.GetProtocolMessage(); pm != nil {
			targetKey := pm.GetKey()
			targetID := ""
			if targetKey != nil {
				targetID = targetKey.GetID()
			}
			if pm.GetType() == waE2E.ProtocolMessage_REVOKE && targetID != "" {
				s.sendWebhook("whatsapp.message.revoked", map[string]any{
					"instance_id":        sess.InstanceID,
					"chat_jid":           evt.Info.Chat.String(),
					"sender_jid":         evt.Info.Sender.String(),
					"phone":              s.resolvePhoneFromJID(evt.Info.Chat),
					"is_group":           evt.Info.IsGroup,
					"is_from_me":         evt.Info.IsFromMe,
					"revoked_message_id": targetID,
					"timestamp":          evt.Info.Timestamp.Format(time.RFC3339),
				})
			} else if pm.GetType() == waE2E.ProtocolMessage_MESSAGE_EDIT && pm.GetEditedMessage() != nil && targetID != "" {
				editedTxt, _ := extractPlainText(pm.GetEditedMessage())
				s.sendWebhook("whatsapp.message.edited", map[string]any{
					"instance_id":       sess.InstanceID,
					"chat_jid":          evt.Info.Chat.String(),
					"sender_jid":        evt.Info.Sender.String(),
					"phone":             s.resolvePhoneFromJID(evt.Info.Chat),
					"is_group":          evt.Info.IsGroup,
					"is_from_me":        evt.Info.IsFromMe,
					"edited_message_id": targetID,
					"new_content":       editedTxt,
					"timestamp":         evt.Info.Timestamp.Format(time.RFC3339),
				})
			}
			return
		}

		// Reações com emoji
		if reaction := msg.GetReactionMessage(); reaction != nil {
			targetID := ""
			if reaction.GetKey() != nil {
				targetID = reaction.GetKey().GetID()
			}
			if targetID != "" {
				s.sendWebhook("whatsapp.message.reaction", map[string]any{
					"instance_id":       sess.InstanceID,
					"chat_jid":          evt.Info.Chat.String(),
					"sender_jid":        evt.Info.Sender.String(),
					"sender_phone":      s.resolvePhoneFromJID(evt.Info.Sender),
					"is_group":          evt.Info.IsGroup,
					"is_from_me":        evt.Info.IsFromMe,
					"target_message_id": targetID,
					"emoji":             reaction.GetText(),
					"timestamp":         evt.Info.Timestamp.Format(time.RFC3339),
				})
			}
			return
		}

		quotedID, quotedParticipant, quotedText, mentionedJIDs := extractContextMetadata(msg)
		explicitCaption := extractMediaCaption(msg)
		albumID := extractAlbumID(evt.Message, msg)

		var text string
		var mediaType string
		var mediaURL string
		var filename string
		var mimetype string
		var mediaBytes []byte
		var rawMediaInfo map[string]any

		if img := msg.GetImageMessage(); img != nil {
			mediaType = "image"
			text = img.GetCaption()
			mimetype = img.GetMimetype()
			if mimetype == "" {
				mimetype = "image/jpeg"
			}
			filename = fmt.Sprintf("%s.jpg", evt.Info.ID)
			rawMediaInfo = map[string]any{
				"direct_path":     img.GetDirectPath(),
				"media_key":       base64.StdEncoding.EncodeToString(img.GetMediaKey()),
				"file_enc_sha256": base64.StdEncoding.EncodeToString(img.GetFileEncSHA256()),
				"file_sha256":     base64.StdEncoding.EncodeToString(img.GetFileSHA256()),
				"file_length":     img.GetFileLength(),
				"mimetype":        mimetype,
			}
			if sess.Client != nil {
				if data, err := sess.Client.Download(context.Background(), img); err == nil {
					mediaBytes = data
				}
			}
		} else if vid := msg.GetVideoMessage(); vid != nil {
			mediaType = "video"
			text = vid.GetCaption()
			mimetype = vid.GetMimetype()
			if mimetype == "" {
				mimetype = "video/mp4"
			}
			filename = fmt.Sprintf("%s.mp4", evt.Info.ID)
			rawMediaInfo = map[string]any{
				"direct_path":     vid.GetDirectPath(),
				"media_key":       base64.StdEncoding.EncodeToString(vid.GetMediaKey()),
				"file_enc_sha256": base64.StdEncoding.EncodeToString(vid.GetFileEncSHA256()),
				"file_sha256":     base64.StdEncoding.EncodeToString(vid.GetFileSHA256()),
				"file_length":     vid.GetFileLength(),
				"mimetype":        mimetype,
			}
			// Evita travar memória em vídeos gigantes (> 25 MB) em grupos
			maxAutoBytes := uint64(25 * 1024 * 1024)
			if sess.Client != nil && (!evt.Info.IsGroup || vid.GetFileLength() <= maxAutoBytes) {
				if data, err := sess.Client.Download(context.Background(), vid); err == nil {
					mediaBytes = data
				}
			}
		} else if aud := msg.GetAudioMessage(); aud != nil {
			mediaType = "audio"
			mimetype = aud.GetMimetype()
			if mimetype == "" {
				mimetype = "audio/ogg"
			}
			filename = fmt.Sprintf("%s.ogg", evt.Info.ID)
			rawMediaInfo = map[string]any{
				"direct_path":     aud.GetDirectPath(),
				"media_key":       base64.StdEncoding.EncodeToString(aud.GetMediaKey()),
				"file_enc_sha256": base64.StdEncoding.EncodeToString(aud.GetFileEncSHA256()),
				"file_sha256":     base64.StdEncoding.EncodeToString(aud.GetFileSHA256()),
				"file_length":     aud.GetFileLength(),
				"mimetype":        mimetype,
				"ptt":             aud.GetPTT(),
			}
			if sess.Client != nil {
				if data, err := sess.Client.Download(context.Background(), aud); err == nil {
					mediaBytes = data
				}
			}
		} else if doc := msg.GetDocumentMessage(); doc != nil {
			mediaType = "document"
			text = strings.TrimSpace(doc.GetCaption())
			mimetype = doc.GetMimetype()
			if mimetype == "" {
				mimetype = "application/octet-stream"
			}
			filename = strings.TrimSpace(doc.GetFileName())
			if filename == "" {
				filename = strings.TrimSpace(doc.GetTitle())
			}
			if filename == "" {
				filename = fmt.Sprintf("%s.bin", evt.Info.ID)
			}
			if text == "" {
				text = filename
			}
			rawMediaInfo = map[string]any{
				"direct_path":     doc.GetDirectPath(),
				"media_key":       base64.StdEncoding.EncodeToString(doc.GetMediaKey()),
				"file_enc_sha256": base64.StdEncoding.EncodeToString(doc.GetFileEncSHA256()),
				"file_sha256":     base64.StdEncoding.EncodeToString(doc.GetFileSHA256()),
				"file_length":     doc.GetFileLength(),
				"mimetype":        mimetype,
				"filename":        filename,
			}
			if sess.Client != nil {
				if data, err := sess.Client.Download(context.Background(), doc); err == nil {
					mediaBytes = data
				} else {
					s.logger.Warnf("Falha ao baixar documento %s (ID: %s): %v", filename, evt.Info.ID, err)
				}
			}
		} else if sticker := msg.GetStickerMessage(); sticker != nil {
			mediaType = "sticker"
			mimetype = sticker.GetMimetype()
			if mimetype == "" {
				mimetype = "image/webp"
			}
			filename = fmt.Sprintf("%s.webp", evt.Info.ID)
			rawMediaInfo = map[string]any{
				"direct_path":     sticker.GetDirectPath(),
				"media_key":       base64.StdEncoding.EncodeToString(sticker.GetMediaKey()),
				"file_enc_sha256": base64.StdEncoding.EncodeToString(sticker.GetFileEncSHA256()),
				"file_sha256":     base64.StdEncoding.EncodeToString(sticker.GetFileSHA256()),
				"file_length":     sticker.GetFileLength(),
				"mimetype":        mimetype,
			}
			if sess.Client != nil {
				if data, err := sess.Client.Download(context.Background(), sticker); err == nil {
					mediaBytes = data
				}
			}
		} else {
			text = msg.GetConversation()
			if text == "" && msg.ExtendedTextMessage != nil {
				text = msg.ExtendedTextMessage.GetText()
			}
			if text == "" && (msg.GetContactMessage() != nil || msg.GetContactsArrayMessage() != nil) {
				text = formatWhatsAppContactMessage(msg)
			}
			if text == "" && msg.GetLocationMessage() != nil {
				loc := msg.GetLocationMessage()
				if loc.GetName() != "" {
					text = fmt.Sprintf("📍 %s", loc.GetName())
				} else {
					text = fmt.Sprintf("📍 Localização (https://maps.google.com/?q=%f,%f)", loc.GetDegreesLatitude(), loc.GetDegreesLongitude())
				}
			}
			if text == "" && msg.GetPollCreationMessage() != nil {
				text = fmt.Sprintf("📊 Enquete: %s", msg.GetPollCreationMessage().GetName())
			} else if text == "" && msg.GetPollCreationMessageV2() != nil {
				text = fmt.Sprintf("📊 Enquete: %s", msg.GetPollCreationMessageV2().GetName())
			} else if text == "" && msg.GetPollCreationMessageV3() != nil {
				text = fmt.Sprintf("📊 Enquete: %s", msg.GetPollCreationMessageV3().GetName())
			}
			if text == "" && msg.GetButtonsResponseMessage() != nil {
				text = msg.GetButtonsResponseMessage().GetSelectedDisplayText()
			}
			if text == "" && msg.GetListResponseMessage() != nil {
				text = msg.GetListResponseMessage().GetTitle()
			}
			if text == "" && msg.GetTemplateButtonReplyMessage() != nil {
				text = msg.GetTemplateButtonReplyMessage().GetSelectedDisplayText()
			}
		}

		text = strings.TrimSpace(text)
		if text == "" && mediaType == "" && len(mediaBytes) == 0 {
			return
		}

		if len(mediaBytes) > 0 {
			diskRaw := filename
			if evt.Info.ID != "" && !strings.HasPrefix(diskRaw, evt.Info.ID) {
				diskRaw = fmt.Sprintf("%s_%s", evt.Info.ID, diskRaw)
			}
			safeDiskName := sanitizeFilename(diskRaw)
			dir := filepath.Join(getMediaRootDir(), sess.InstanceID)
			ensureMediaDir(dir)
			filePath := filepath.Join(dir, safeDiskName)
			if err := os.WriteFile(filePath, mediaBytes, 0644); err == nil {
				mediaURL = fmt.Sprintf("http://localhost:%s/media/%s/%s", s.config.Port, sess.InstanceID, safeDiskName)
			}
		}

		if evt.Info.IsGroup || evt.Info.Chat.Server == types.GroupServer {
			gMeta := s.resolveGroupMeta(sess, evt.Info.Chat)
			senderPhone := s.resolvePhoneFromJID(evt.Info.Sender)
			senderName := s.resolveContactName(sess, evt.Info.Sender, evt.Info.PushName)
			if evt.Info.IsFromMe {
				senderName = "Você"
			} else if senderName == "" {
				senderName = senderPhone
			}

			grpPayload := map[string]any{
				"instance_id":        sess.InstanceID,
				"message_id":         evt.Info.ID,
				"group_jid":          evt.Info.Chat.String(),
				"group_name":         gMeta.Subject,
				"participant_count":  gMeta.ParticipantCount,
				"sender_jid":         evt.Info.Sender.String(),
				"sender_phone":       senderPhone,
				"sender_name":        senderName,
				"is_from_me":         evt.Info.IsFromMe,
				"content":            text,
				"quoted_message_id":  quotedID,
				"quoted_participant": quotedParticipant,
				"quoted_text":        quotedText,
				"mentioned_jids":     mentionedJIDs,
				"timestamp":          evt.Info.Timestamp.Format(time.RFC3339),
			}
			if mediaType != "" {
				grpPayload["media_type"] = mediaType
				grpPayload["media_url"] = mediaURL
				grpPayload["media_filename"] = filename
				grpPayload["media_mimetype"] = mimetype
				grpPayload["raw_media_info"] = rawMediaInfo
				grpPayload["caption"] = explicitCaption
				if albumID != "" {
					grpPayload["album_id"] = albumID
				}
			}
			s.sendWebhook("whatsapp.group_message.received", grpPayload)
			return
		}

		peerJID := evt.Info.Sender
		if evt.Info.IsFromMe {
			peerJID = evt.Info.Chat
		} else if peerJID.Server == types.HiddenUserServer && evt.Info.Chat.Server == types.DefaultUserServer {
			peerJID = evt.Info.Chat
		}

		from := s.resolvePhoneFromJID(peerJID)
		if from == "" {
			from = s.resolvePhoneFromJID(evt.Info.Chat)
		}

		fallbackPush := ""
		if !evt.Info.IsFromMe {
			fallbackPush = evt.Info.PushName
		}
		contactName := s.resolveContactName(sess, peerJID, fallbackPush)

		payload := map[string]any{
			"instance_id":        sess.InstanceID,
			"message_id":         evt.Info.ID,
			"chat_jid":           evt.Info.Chat.String(),
			"sender_jid":         evt.Info.Sender.String(),
			"from_phone":         from,
			"contact_name":       contactName,
			"is_from_me":         evt.Info.IsFromMe,
			"content":            text,
			"quoted_message_id":  quotedID,
			"quoted_participant": quotedParticipant,
			"quoted_text":        quotedText,
			"mentioned_jids":     mentionedJIDs,
			"timestamp":          evt.Info.Timestamp.Format(time.RFC3339),
		}
		if mediaType != "" {
			payload["media_type"] = mediaType
			payload["media_url"] = mediaURL
			payload["media_filename"] = filename
			payload["media_mimetype"] = mimetype
			payload["media_size_bytes"] = len(mediaBytes)
			payload["raw_media_info"] = rawMediaInfo
			payload["caption"] = explicitCaption
			if albumID != "" {
				payload["album_id"] = albumID
			}
		}

		s.sendWebhook("whatsapp.message.received", payload)
	}
}

const (
	maxHistoryVideoAutoBytes    = uint64(15 * 1024 * 1024) // 15 MB para vídeos no HistorySync
	maxHistoryDocumentAutoBytes = uint64(50 * 1024 * 1024) // 50 MB para documentos no HistorySync
	historyDownloadConcurrency  = 4
	maxMessagesPerHistoryChunk  = 50
	historyWebhookBatchSize     = 2
)

type historyMediaSpec struct {
	mediaType    string
	filename     string
	mimetype     string
	rawMediaInfo map[string]any
	downloadable whatsmeow.DownloadableMessage
	maxBytes     uint64
}

func extractHistoryMediaSpec(msg *waE2E.Message, msgID string) *historyMediaSpec {
	if msg == nil {
		return nil
	}
	safeID := strings.TrimSpace(msgID)
	if safeID == "" {
		safeID = "hist"
	}

	if img := msg.GetImageMessage(); img != nil {
		mime := img.GetMimetype()
		if mime == "" {
			mime = "image/jpeg"
		}
		return &historyMediaSpec{
			mediaType: "image",
			filename:  fmt.Sprintf("%s.jpg", safeID),
			mimetype:  mime,
			rawMediaInfo: map[string]any{
				"direct_path":     img.GetDirectPath(),
				"media_key":       base64.StdEncoding.EncodeToString(img.GetMediaKey()),
				"file_enc_sha256": base64.StdEncoding.EncodeToString(img.GetFileEncSHA256()),
				"file_sha256":     base64.StdEncoding.EncodeToString(img.GetFileSHA256()),
				"file_length":     img.GetFileLength(),
				"mimetype":        mime,
			},
			downloadable: img,
			maxBytes:     maxHistoryDocumentAutoBytes,
		}
	}
	if vid := msg.GetVideoMessage(); vid != nil {
		mime := vid.GetMimetype()
		if mime == "" {
			mime = "video/mp4"
		}
		var dl whatsmeow.DownloadableMessage
		if vid.GetFileLength() <= maxHistoryVideoAutoBytes {
			dl = vid
		}
		return &historyMediaSpec{
			mediaType: "video",
			filename:  fmt.Sprintf("%s.mp4", safeID),
			mimetype:  mime,
			rawMediaInfo: map[string]any{
				"direct_path":     vid.GetDirectPath(),
				"media_key":       base64.StdEncoding.EncodeToString(vid.GetMediaKey()),
				"file_enc_sha256": base64.StdEncoding.EncodeToString(vid.GetFileEncSHA256()),
				"file_sha256":     base64.StdEncoding.EncodeToString(vid.GetFileSHA256()),
				"file_length":     vid.GetFileLength(),
				"mimetype":        mime,
			},
			downloadable: dl,
			maxBytes:     maxHistoryVideoAutoBytes,
		}
	}
	if aud := msg.GetAudioMessage(); aud != nil {
		mime := aud.GetMimetype()
		if mime == "" {
			mime = "audio/ogg"
		}
		return &historyMediaSpec{
			mediaType: "audio",
			filename:  fmt.Sprintf("%s.ogg", safeID),
			mimetype:  mime,
			rawMediaInfo: map[string]any{
				"direct_path":     aud.GetDirectPath(),
				"media_key":       base64.StdEncoding.EncodeToString(aud.GetMediaKey()),
				"file_enc_sha256": base64.StdEncoding.EncodeToString(aud.GetFileEncSHA256()),
				"file_sha256":     base64.StdEncoding.EncodeToString(aud.GetFileSHA256()),
				"file_length":     aud.GetFileLength(),
				"mimetype":        mime,
				"ptt":             aud.GetPTT(),
			},
			downloadable: aud,
			maxBytes:     maxHistoryDocumentAutoBytes,
		}
	}
	if doc := msg.GetDocumentMessage(); doc != nil {
		mime := doc.GetMimetype()
		if mime == "" {
			mime = "application/octet-stream"
		}
		fname := strings.TrimSpace(doc.GetFileName())
		if fname == "" {
			fname = strings.TrimSpace(doc.GetTitle())
		}
		if fname == "" {
			fname = fmt.Sprintf("%s.bin", safeID)
		}
		var dl whatsmeow.DownloadableMessage
		if doc.GetFileLength() <= maxHistoryDocumentAutoBytes {
			dl = doc
		}
		return &historyMediaSpec{
			mediaType: "document",
			filename:  fname,
			mimetype:  mime,
			rawMediaInfo: map[string]any{
				"direct_path":     doc.GetDirectPath(),
				"media_key":       base64.StdEncoding.EncodeToString(doc.GetMediaKey()),
				"file_enc_sha256": base64.StdEncoding.EncodeToString(doc.GetFileEncSHA256()),
				"file_sha256":     base64.StdEncoding.EncodeToString(doc.GetFileSHA256()),
				"file_length":     doc.GetFileLength(),
				"mimetype":        mime,
				"filename":        fname,
			},
			downloadable: dl,
			maxBytes:     maxHistoryDocumentAutoBytes,
		}
	}
	if sticker := msg.GetStickerMessage(); sticker != nil {
		mime := sticker.GetMimetype()
		if mime == "" {
			mime = "image/webp"
		}
		return &historyMediaSpec{
			mediaType: "sticker",
			filename:  fmt.Sprintf("%s.webp", safeID),
			mimetype:  mime,
			rawMediaInfo: map[string]any{
				"direct_path":     sticker.GetDirectPath(),
				"media_key":       base64.StdEncoding.EncodeToString(sticker.GetMediaKey()),
				"file_enc_sha256": base64.StdEncoding.EncodeToString(sticker.GetFileEncSHA256()),
				"file_sha256":     base64.StdEncoding.EncodeToString(sticker.GetFileSHA256()),
				"file_length":     sticker.GetFileLength(),
				"mimetype":        mime,
			},
			downloadable: sticker,
			maxBytes:     maxHistoryDocumentAutoBytes,
		}
	}
	return nil
}

func (s *GatewayServer) resolveHistoryConversationIdentity(chatJID types.JID, conv *waHistorySync.Conversation) string {
	if chatJID.Server != types.HiddenUserServer {
		if phone := s.resolvePhoneFromJID(chatJID); phone != "" {
			return phone
		}
	} else {
		if pn := s.lookupPNFromLID(chatJID.User); pn != "" {
			return pn
		}
		if conv != nil && strings.TrimSpace(conv.GetPnJID()) != "" {
			if pnJID, err := types.ParseJID(strings.TrimSpace(conv.GetPnJID())); err == nil && pnJID.User != "" {
				return pnJID.User
			}
		}
		if chatJID.User != "" {
			return chatJID.String()
		}
	}
	return ""
}

func (s *GatewayServer) buildHistorySyncPayloads(
	sess *InstanceSession,
	data *waHistorySync.HistorySync,
) (convPayloads []map[string]any, groupPayloads []map[string]any) {
	if data == nil {
		return nil, nil
	}

	var client *whatsmeow.Client
	var instanceID string
	if sess != nil {
		sess.mu.RLock()
		client = sess.Client
		instanceID = sess.InstanceID
		sess.mu.RUnlock()
	}

	pushMap := make(map[string]string)
	for _, pn := range data.GetPushnames() {
		if pn.GetID() != "" && pn.GetPushname() != "" {
			pushMap[pn.GetID()] = pn.GetPushname()
		}
	}

	type pendingDownload struct {
		entry map[string]any
		msgID string
		spec  *historyMediaSpec
	}
	var downloads []pendingDownload

	for _, conv := range data.GetConversations() {
		chatID := conv.GetID()
		if chatID == "" || strings.Contains(chatID, "status@broadcast") || strings.Contains(chatID, "@newsletter") {
			continue
		}
		chatJID, err := types.ParseJID(chatID)
		if err != nil || chatJID.Server == types.BroadcastServer {
			continue
		}

		type orderedMsg struct {
			tsUnix int64
			entry  map[string]any
			dl     *pendingDownload
		}
		var ordered []orderedMsg

		for _, hm := range conv.GetMessages() {
			webMsg := hm.GetMessage()
			if webMsg == nil || webMsg.GetMessage() == nil {
				continue
			}
			unwrappedHist := unwrapMessage(webMsg.GetMessage())
			txt, mType := extractPlainText(unwrappedHist)
			if txt == "" && mType == "" {
				continue
			}

			var tsUnix int64
			if webMsg.GetMessageTimestamp() > 0 {
				tsUnix = int64(webMsg.GetMessageTimestamp())
			} else {
				tsUnix = time.Now().UTC().Unix()
			}
			ts := time.Unix(tsUnix, 0).UTC()

			isFromMe := false
			msgID := ""
			if webMsg.GetKey() != nil {
				isFromMe = webMsg.GetKey().GetFromMe()
				msgID = webMsg.GetKey().GetID()
			}
			senderParticipant := webMsg.GetParticipant()
			if senderParticipant == "" && webMsg.GetKey() != nil {
				senderParticipant = webMsg.GetKey().GetParticipant()
			}

			quotedID, quotedParticipant, quotedText, mentionedJIDs := extractContextMetadata(unwrappedHist)
			explicitCaption := extractMediaCaption(unwrappedHist)
			albumID := extractAlbumID(webMsg.GetMessage(), unwrappedHist)
			mediaSpec := extractHistoryMediaSpec(unwrappedHist, msgID)

			msgEntry := map[string]any{
				"message_id":  msgID,
				"content":     txt,
				"media_type":  mType,
				"is_from_me":  isFromMe,
				"sender_jid":  senderParticipant,
				"sender_name": webMsg.GetPushName(),
				"timestamp":   ts.Format(time.RFC3339),
			}
			if mType != "" || mediaSpec != nil {
				msgEntry["caption"] = explicitCaption
			}
			if albumID != "" {
				msgEntry["album_id"] = albumID
			}
			if quotedID != "" {
				msgEntry["quoted_message_id"] = quotedID
			}
			if quotedParticipant != "" {
				msgEntry["quoted_participant"] = quotedParticipant
			}
			if quotedText != "" {
				msgEntry["quoted_text"] = quotedText
			}
			if len(mentionedJIDs) > 0 {
				msgEntry["mentioned_jids"] = mentionedJIDs
			}

			var pd *pendingDownload
			if mediaSpec != nil {
				msgEntry["media_type"] = mediaSpec.mediaType
				msgEntry["media_filename"] = mediaSpec.filename
				msgEntry["media_mimetype"] = mediaSpec.mimetype
				if len(mediaSpec.rawMediaInfo) > 0 {
					msgEntry["raw_media_info"] = mediaSpec.rawMediaInfo
				}
				if mediaSpec.downloadable != nil && client != nil {
					pd = &pendingDownload{
						entry: msgEntry,
						msgID: msgID,
						spec:  mediaSpec,
					}
				}
			}

			ordered = append(ordered, orderedMsg{
				tsUnix: tsUnix,
				entry:  msgEntry,
				dl:     pd,
			})
		}

		// Garante ordem cronológica (mais antiga -> mais recente) sem truncar histórico
		sort.SliceStable(ordered, func(i, j int) bool {
			return ordered[i].tsUnix < ordered[j].tsUnix
		})

		msgsOut := make([]map[string]any, 0, len(ordered))
		for _, item := range ordered {
			msgsOut = append(msgsOut, item.entry)
			if item.dl != nil {
				downloads = append(downloads, *item.dl)
			}
		}

		if chatJID.Server == types.GroupServer {
			subject := strings.TrimSpace(conv.GetName())
			if subject == "" {
				subject = chatJID.String()
			}
			if len(msgsOut) == 0 {
				groupPayloads = append(groupPayloads, map[string]any{
					"group_jid":         chatJID.String(),
					"subject":           subject,
					"participant_count": len(conv.GetParticipant()),
					"messages":          msgsOut,
				})
			} else {
				for start := 0; start < len(msgsOut); start += maxMessagesPerHistoryChunk {
					end := start + maxMessagesPerHistoryChunk
					if end > len(msgsOut) {
						end = len(msgsOut)
					}
					groupPayloads = append(groupPayloads, map[string]any{
						"group_jid":         chatJID.String(),
						"subject":           subject,
						"participant_count": len(conv.GetParticipant()),
						"messages":          msgsOut[start:end],
					})
				}
			}
		} else {
			phone := s.resolveHistoryConversationIdentity(chatJID, conv)
			if phone == "" {
				continue
			}
			cName := strings.TrimSpace(conv.GetName())
			if cName == "" {
				cName = strings.TrimSpace(conv.GetDisplayName())
			}
			if cName == "" {
				cName = pushMap[chatJID.String()]
			}
			if cName == "" && strings.TrimSpace(conv.GetPnJID()) != "" {
				cName = pushMap[strings.TrimSpace(conv.GetPnJID())]
			}
			if cName == "" {
				cName = s.resolveContactName(sess, chatJID, "")
			}

			if len(msgsOut) == 0 {
				convPayloads = append(convPayloads, map[string]any{
					"phone":        phone,
					"chat_jid":     chatJID.String(),
					"contact_name": cName,
					"messages":     msgsOut,
				})
			} else {
				for start := 0; start < len(msgsOut); start += maxMessagesPerHistoryChunk {
					end := start + maxMessagesPerHistoryChunk
					if end > len(msgsOut) {
						end = len(msgsOut)
					}
					convPayloads = append(convPayloads, map[string]any{
						"phone":        phone,
						"chat_jid":     chatJID.String(),
						"contact_name": cName,
						"messages":     msgsOut[start:end],
					})
				}
			}
		}
	}

	if len(downloads) > 0 && client != nil && instanceID != "" {
		dir := filepath.Join(getMediaRootDir(), instanceID)
		ensureMediaDir(dir)

		sem := make(chan struct{}, historyDownloadConcurrency)
		var wg sync.WaitGroup
		var entryMu sync.Mutex

		for _, job := range downloads {
			sem <- struct{}{}
			wg.Add(1)
			go func(j pendingDownload) {
				defer wg.Done()
				defer func() { <-sem }()

				dlCtx, dlCancel := context.WithTimeout(context.Background(), 15*time.Second)
				defer dlCancel()

				data, dlErr := client.Download(dlCtx, j.spec.downloadable)
				if dlErr != nil || len(data) == 0 {
					return
				}
				if j.spec.maxBytes > 0 && uint64(len(data)) > j.spec.maxBytes {
					return
				}

				diskRaw := j.spec.filename
				if j.msgID != "" && !strings.HasPrefix(diskRaw, j.msgID) {
					diskRaw = fmt.Sprintf("%s_%s", j.msgID, diskRaw)
				}
				safeDisk := sanitizeFilename(diskRaw)
				if wErr := os.WriteFile(filepath.Join(dir, safeDisk), data, 0644); wErr == nil {
					mediaURL := fmt.Sprintf("http://localhost:%s/media/%s/%s", s.config.Port, instanceID, safeDisk)
					entryMu.Lock()
					j.entry["media_url"] = mediaURL
					j.entry["media_size_bytes"] = len(data)
					entryMu.Unlock()
				}
			}(job)
		}
		wg.Wait()
	}

	return convPayloads, groupPayloads
}

func (s *GatewayServer) processHistorySyncEvent(sess *InstanceSession, data *waHistorySync.HistorySync) {
	if sess == nil || data == nil {
		return
	}
	s.historySyncMu.Lock()
	defer s.historySyncMu.Unlock()

	syncType := data.GetSyncType().String()
	s.logger.Infof(
		"Processando HistorySync (%s) para instância %s (%d conversas brutas)...",
		syncType,
		sess.InstanceID,
		len(data.GetConversations()),
	)

	convPayloads, groupPayloads := s.buildHistorySyncPayloads(sess, data)

	for i := 0; i < len(convPayloads); i += historyWebhookBatchSize {
		end := i + historyWebhookBatchSize
		if end > len(convPayloads) {
			end = len(convPayloads)
		}
		s.sendWebhookSync("whatsapp.history.sync", map[string]any{
			"instance_id":   sess.InstanceID,
			"sync_type":     syncType,
			"conversations": convPayloads[i:end],
		}, 45*time.Second)
	}
	for i := 0; i < len(groupPayloads); i += historyWebhookBatchSize {
		end := i + historyWebhookBatchSize
		if end > len(groupPayloads) {
			end = len(groupPayloads)
		}
		s.sendWebhookSync("whatsapp.history.sync", map[string]any{
			"instance_id": sess.InstanceID,
			"sync_type":   syncType,
			"groups":      groupPayloads[i:end],
		}, 45*time.Second)
	}

	s.logger.Infof(
		"HistorySync (%s) concluído para instância %s: %d lotes 1:1 e %d lotes de grupo entregues.",
		syncType,
		sess.InstanceID,
		len(convPayloads),
		len(groupPayloads),
	)
}

func (s *GatewayServer) sendWebhookSync(eventType string, payload map[string]any, timeout time.Duration) {
	if s.config.WebhookURL == "" {
		return
	}
	if timeout <= 0 {
		timeout = 10 * time.Second
	}

	body := map[string]any{
		"event":     eventType,
		"payload":   payload,
		"timestamp": time.Now().UTC().Format(time.RFC3339),
	}

	jsonBytes, err := json.Marshal(body)
	if err != nil {
		s.logger.Errorf("Erro ao serializar webhook (%s): %v", eventType, err)
		return
	}

	mac := hmac.New(sha256.New, []byte(s.config.WebhookSecret))
	mac.Write(jsonBytes)
	signature := hex.EncodeToString(mac.Sum(nil))

	req, err := http.NewRequest("POST", s.config.WebhookURL, bytes.NewReader(jsonBytes))
	if err != nil {
		s.logger.Errorf("Erro criando requisição de webhook (%s): %v", eventType, err)
		return
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Webhook-Signature", signature)
	req.Header.Set("User-Agent", "SoftForge-WhatsApp-Gateway/2.0")

	client := &http.Client{Timeout: timeout}
	resp, err := client.Do(req)
	if err != nil {
		s.logger.Warnf("Falha ao entregar webhook (%s) para %s: %v", eventType, s.config.WebhookURL, err)
		return
	}
	defer func() {
		_, _ = io.Copy(io.Discard, resp.Body)
		_ = resp.Body.Close()
	}()
	if resp.StatusCode >= 400 {
		s.logger.Warnf("Webhook (%s) retornou status HTTP %d em %s", eventType, resp.StatusCode, s.config.WebhookURL)
	}
}

func (s *GatewayServer) sendWebhook(eventType string, payload map[string]any) {
	if s.config.WebhookURL == "" {
		return
	}
	go s.sendWebhookSync(eventType, payload, 12*time.Second)
}

// ---------------------------------
// Helpers & Session Restoration
// ---------------------------------

func (s *GatewayServer) restoreSessions() {
	s.restoreMu.Lock()
	defer s.restoreMu.Unlock()

	devices, err := s.container.GetAllDevices(context.Background())
	if err != nil || len(devices) == 0 {
		return
	}

	s.logger.Infof("Encontrados %d dispositivo(s) salvos no banco. Restaurando conexões...", len(devices))
	for _, d := range devices {
		if d.ID == nil {
			continue
		}

		instanceID := s.lookupInstanceIDByDeviceJID(d.ID.String(), d.ID.User)
		if instanceID != "" {
			clientLog := waLog.Stdout(fmt.Sprintf("Client-%s", instanceID), "INFO", true)
			client := whatsmeow.NewClient(d, clientLog)
			sess := &InstanceSession{
				InstanceID: instanceID,
				Client:     client,
				Status:     "connected",
				Phone:      d.ID.User,
			}
			if persisted, ok := s.getPersistedBehavior(instanceID); ok {
				sess.Behavior = persisted
			}
			s.bindSessionCallController(sess, client)
			client.AddEventHandler(func(rawEv any) {
				s.handleWhatsAppEvent(sess, rawEv)
			})

			go func(c *whatsmeow.Client, sRef *InstanceSession, iID string, user string) {
				if err := c.Connect(); err != nil {
					s.logger.Errorf("Erro ao reconectar sessão restaurada %s: %v", iID, err)
				} else {
					s.applyIdlePresence(sRef)
					s.logger.Infof("Sessão %s (+%s) restaurada e conectada ao WhatsApp com sucesso!", iID, user)
				}
			}(client, sess, instanceID, d.ID.User)

			s.sessions.Store(instanceID, sess)
			s.upsertInstanceSession(instanceID, d.ID.String())
		}
	}
}

func (s *GatewayServer) getOrRestoreSession(instanceID string) *InstanceSession {
	val, ok := s.sessions.Load(instanceID)
	if ok {
		sess := val.(*InstanceSession)
		sess.mu.Lock()
		if sess.Client != nil && sess.Client.Store != nil && sess.Client.Store.ID != nil && !sess.Client.IsConnected() {
			s.logger.Infof("Cliente %s desconectado; tentando reconectar...", instanceID)
			_ = sess.Client.Connect()
		}
		sess.mu.Unlock()
		return sess
	}

	s.restoreMu.Lock()
	defer s.restoreMu.Unlock()

	if val, ok := s.sessions.Load(instanceID); ok {
		return val.(*InstanceSession)
	}

	devices, err := s.container.GetAllDevices(context.Background())
	if err == nil && len(devices) > 0 {
		var matchedDevice *store.Device
		savedJID := s.lookupSavedJIDByInstanceID(instanceID)
		if savedJID != "" {
			for _, d := range devices {
				if d.ID != nil && (d.ID.String() == savedJID || strings.Contains(savedJID, d.ID.User)) {
					matchedDevice = d
					break
				}
			}
		}

		if matchedDevice != nil && matchedDevice.ID != nil {
			clientLog := waLog.Stdout(fmt.Sprintf("Client-%s", instanceID), "INFO", true)
			client := whatsmeow.NewClient(matchedDevice, clientLog)
			sess := &InstanceSession{
				InstanceID: instanceID,
				Client:     client,
				Status:     "connected",
				Phone:      matchedDevice.ID.User,
			}
			if persisted, ok := s.getPersistedBehavior(instanceID); ok {
				sess.Behavior = persisted
			}
			s.bindSessionCallController(sess, client)
			client.AddEventHandler(func(rawEv any) {
				s.handleWhatsAppEvent(sess, rawEv)
			})
			_ = client.Connect()
			s.sessions.Store(instanceID, sess)
			return sess
		}
	}

	return s.getOrCreateSession(instanceID)
}

func (s *GatewayServer) getOrCreateSession(instanceID string) *InstanceSession {
	val, ok := s.sessions.Load(instanceID)
	if ok {
		return val.(*InstanceSession)
	}

	sess := &InstanceSession{
		InstanceID: instanceID,
		Status:     "disconnected",
	}
	if persisted, ok := s.getPersistedBehavior(instanceID); ok {
		sess.Behavior = persisted
	}
	actual, _ := s.sessions.LoadOrStore(instanceID, sess)
	return actual.(*InstanceSession)
}

func formatStampPhoneNumber(raw string) string {
	digits := cleanPhoneNumber(raw)
	if digits == "" {
		return ""
	}
	local := digits
	if strings.HasPrefix(digits, "55") && (len(digits) == 12 || len(digits) == 13) {
		local = digits[2:]
	}
	if len(local) == 11 {
		return fmt.Sprintf("%s %s %s-%s", local[0:2], local[2:3], local[3:7], local[7:11])
	}
	if len(local) == 10 {
		return fmt.Sprintf("%s %s-%s", local[0:2], local[2:6], local[6:10])
	}
	return "+" + digits
}

func extractPhoneAndNameFromVCard(vcard string) (string, string) {
	if strings.TrimSpace(vcard) == "" {
		return "", ""
	}
	var fallbackName string
	var phoneDigits string
	for _, rawLine := range strings.Split(vcard, "\n") {
		line := strings.TrimSpace(strings.TrimSuffix(rawLine, "\r"))
		if line == "" {
			continue
		}
		upper := strings.ToUpper(line)
		if fallbackName == "" && strings.HasPrefix(upper, "FN:") {
			fallbackName = strings.TrimSpace(line[3:])
			continue
		}
		colonIdx := strings.IndexByte(line, ':')
		if colonIdx < 0 {
			continue
		}
		propHead := strings.ToUpper(line[:colonIdx])
		isTelProp := propHead == "TEL" ||
			strings.HasPrefix(propHead, "TEL;") ||
			strings.HasSuffix(propHead, ".TEL") ||
			strings.Contains(propHead, ".TEL;")
		if !isTelProp || phoneDigits != "" {
			continue
		}
		if waIdx := strings.Index(propHead, "WAID="); waIdx >= 0 {
			rest := line[waIdx+5 : colonIdx]
			if semiIdx := strings.IndexByte(rest, ';'); semiIdx >= 0 {
				rest = rest[:semiIdx]
			}
			if d := cleanPhoneNumber(rest); len(d) >= 8 {
				phoneDigits = d
				continue
			}
		}
		if d := cleanPhoneNumber(line[colonIdx+1:]); len(d) >= 8 {
			phoneDigits = d
		}
	}
	return phoneDigits, fallbackName
}

func formatSingleContactStamp(c *waE2E.ContactMessage) string {
	if c == nil {
		return ""
	}
	name := strings.TrimSpace(c.GetDisplayName())
	rawPhone, vcardName := extractPhoneAndNameFromVCard(c.GetVcard())
	if name == "" {
		name = vcardName
	}
	formattedPhone := formatStampPhoneNumber(rawPhone)
	if name == "" && formattedPhone == "" {
		return ""
	}
	if name == "" {
		name = formattedPhone
	}
	if formattedPhone != "" {
		return fmt.Sprintf("*Nome:* %s\n*Tel.:* %s", name, formattedPhone)
	}
	return fmt.Sprintf("*Nome:* %s", name)
}

func formatWhatsAppContactMessage(msg *waE2E.Message) string {
	if msg == nil {
		return ""
	}
	if cm := msg.GetContactMessage(); cm != nil {
		return formatSingleContactStamp(cm)
	}
	if cam := msg.GetContactsArrayMessage(); cam != nil {
		var blocks []string
		for _, item := range cam.GetContacts() {
			if formatted := formatSingleContactStamp(item); formatted != "" {
				blocks = append(blocks, formatted)
			}
		}
		return strings.Join(blocks, "\n\n")
	}
	return ""
}

func cleanPhoneNumber(phone string) string {
	cleaned := strings.Map(func(r rune) rune {
		if r >= '0' && r <= '9' {
			return r
		}
		return -1
	}, phone)
	return cleaned
}

func expandBrPhoneVariants(digits string) []string {
	clean := cleanPhoneNumber(digits)
	if clean == "" {
		return nil
	}
	variants := []string{clean}
	if strings.HasPrefix(clean, "55") {
		if len(clean) == 13 && clean[4] == '9' {
			variants = append(variants, clean[:4]+clean[5:])
		} else if len(clean) == 12 {
			variants = append(variants, clean[:4]+"9"+clean[4:])
		}
	}
	return variants
}

func safeAvatarSegment(val string) string {
	cleaned := strings.Map(func(r rune) rune {
		if (r >= 'a' && r <= 'z') || (r >= 'A' && r <= 'Z') || (r >= '0' && r <= '9') || r == '.' || r == '_' || r == '-' || r == '@' {
			return r
		}
		return '_'
	}, strings.TrimSpace(val))
	if cleaned == "" || cleaned == "." || cleaned == ".." {
		return "unknown"
	}
	return cleaned
}

func (s *GatewayServer) resolveAvatarCandidates(rawTarget string) (fullCandidateFiles, candidateFiles []string, candidateJIDs []types.JID) {
	if strings.Contains(rawTarget, "@") {
		if parsed, err := types.ParseJID(strings.TrimSpace(rawTarget)); err == nil && parsed.User != "" {
			rawTarget = parsed.ToNonAD().String()
		}
	}
	if strings.HasSuffix(rawTarget, "@g.us") {
		fullCandidateFiles = append(fullCandidateFiles, safeAvatarSegment(rawTarget)+".full.jpg", sanitizeFilename(rawTarget)+".full.jpg")
		candidateFiles = append(candidateFiles, safeAvatarSegment(rawTarget)+".jpg", sanitizeFilename(rawTarget)+".jpg")
		if parsed, err := types.ParseJID(rawTarget); err == nil {
			candidateJIDs = append(candidateJIDs, parsed)
		}
		return fullCandidateFiles, candidateFiles, candidateJIDs
	}

	cleaned := strings.TrimPrefix(stripChannelTargetPrefix(rawTarget), "+")
	cleaned = strings.TrimSuffix(cleaned, "@s.whatsapp.net")
	if strings.HasSuffix(cleaned, "@lid") {
		lidUser := strings.TrimSuffix(cleaned, "@lid")
		if pn := s.lookupPNFromLID(lidUser); pn != "" {
			cleaned = pn
		} else {
			fullCandidateFiles = append(fullCandidateFiles, safeAvatarSegment(cleaned)+".full.jpg", sanitizeFilename(cleaned)+".full.jpg")
			candidateFiles = append(candidateFiles, safeAvatarSegment(cleaned)+".jpg", sanitizeFilename(cleaned)+".jpg")
			if parsed, err := types.ParseJID(cleaned); err == nil {
				candidateJIDs = append(candidateJIDs, parsed)
			}
			return fullCandidateFiles, candidateFiles, candidateJIDs
		}
	}

	digits := cleanPhoneNumber(cleaned)
	if len(digits) >= 10 && len(digits) <= 18 {
		for _, v := range expandBrPhoneVariants(digits) {
			jidStr := v + "@s.whatsapp.net"
			fullCandidateFiles = append(
				fullCandidateFiles,
				safeAvatarSegment(jidStr)+".full.jpg",
				safeAvatarSegment(v)+".full.jpg",
				sanitizeFilename(jidStr)+".full.jpg",
				sanitizeFilename(v)+".full.jpg",
			)
			candidateFiles = append(
				candidateFiles,
				safeAvatarSegment(jidStr)+".jpg",
				safeAvatarSegment(v)+".jpg",
				sanitizeFilename(jidStr)+".jpg",
				sanitizeFilename(v)+".jpg",
			)
			if len(v) <= 15 {
				candidateJIDs = append(candidateJIDs, types.NewJID(v, types.DefaultUserServer))
			}
		}
	} else if strings.Contains(rawTarget, "@") {
		fullCandidateFiles = append(fullCandidateFiles, safeAvatarSegment(rawTarget)+".full.jpg", sanitizeFilename(rawTarget)+".full.jpg")
		candidateFiles = append(candidateFiles, safeAvatarSegment(rawTarget)+".jpg", sanitizeFilename(rawTarget)+".jpg")
		if parsed, err := types.ParseJID(rawTarget); err == nil {
			candidateJIDs = append(candidateJIDs, parsed)
		}
	}
	return fullCandidateFiles, candidateFiles, candidateJIDs
}

func downloadProfilePictureBytes(ctx context.Context, picURL string) ([]byte, bool) {
	reqImg, err := http.NewRequestWithContext(ctx, http.MethodGet, picURL, nil)
	if err != nil {
		return nil, false
	}
	respImg, err := http.DefaultClient.Do(reqImg)
	if err != nil || respImg == nil {
		return nil, false
	}
	defer respImg.Body.Close()
	if respImg.StatusCode != http.StatusOK {
		return nil, false
	}
	imgBytes, err := io.ReadAll(io.LimitReader(respImg.Body, 10<<20))
	if err != nil || len(imgBytes) <= 100 {
		return nil, false
	}
	return imgBytes, true
}

func resolveSafePathUnder(baseDir string, elem string) (string, bool) {
	cleanElem := strings.TrimSpace(elem)
	if cleanElem == "" || cleanElem == "." || cleanElem == ".." || strings.ContainsAny(cleanElem, "/\\") || strings.Contains(cleanElem, "..") {
		return "", false
	}
	absBase, err := filepath.Abs(baseDir)
	if err != nil {
		return "", false
	}
	absTarget, err := filepath.Abs(filepath.Join(absBase, cleanElem))
	if err != nil {
		return "", false
	}
	if !strings.HasPrefix(absTarget, absBase+string(os.PathSeparator)) {
		return "", false
	}
	return absTarget, true
}

func serveCachedAvatarFile(w http.ResponseWriter, r *http.Request, avatarsDir string, candidates []string) bool {
	for _, fname := range candidates {
		fullPath, ok := resolveSafePathUnder(avatarsDir, fname)
		if !ok {
			continue
		}
		if info, err := os.Stat(fullPath); err == nil && !info.IsDir() && info.Size() > 100 {
			w.Header().Set("Content-Type", "image/jpeg")
			w.Header().Set("Cache-Control", "public, max-age=86400")
			http.ServeFile(w, r, fullPath)
			return true
		}
	}
	return false
}

func (s *GatewayServer) handleGetAvatar(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	rawTarget := strings.TrimSpace(r.URL.Query().Get("jid"))
	fullParam := strings.ToLower(strings.TrimSpace(r.URL.Query().Get("full")))
	wantFull := fullParam == "1" || fullParam == "true"
	if instanceID == "" || rawTarget == "" {
		w.WriteHeader(http.StatusNoContent)
		return
	}

	avatarsDir := filepath.Join(getMediaRootDir(), "avatars")
	_ = os.MkdirAll(avatarsDir, 0755)

	fullCandidateFiles, candidateFiles, candidateJIDs := s.resolveAvatarCandidates(rawTarget)

	serveExistingList := candidateFiles
	if wantFull {
		serveExistingList = fullCandidateFiles
	}
	if serveCachedAvatarFile(w, r, avatarsDir, serveExistingList) {
		return
	}

	if len(candidateJIDs) > 0 {
		primaryKey := candidateJIDs[0].String()
		missKey := primaryKey
		if wantFull {
			missKey = "full:" + primaryKey
		}

		missAllowed := true
		if expVal, ok := s.avatarMissCache.Load(missKey); ok {
			if expTime, okCast := expVal.(time.Time); okCast && time.Now().Before(expTime) {
				missAllowed = false
			}
		}

		if missAllowed {
			sess := s.getOrRestoreSession(instanceID)
			sess.mu.RLock()
			client := sess.Client
			sess.mu.RUnlock()

			if client != nil && client.Store != nil && client.Store.ID != nil && client.IsLoggedIn() {
				ctx, cancel := context.WithTimeout(r.Context(), 6*time.Second)
				defer cancel()

				for _, targetJID := range candidateJIDs {
					picInfo, err := client.GetProfilePictureInfo(ctx, targetJID.ToNonAD(), &whatsmeow.GetProfilePictureParams{
						Preview: !wantFull,
					})
					if err != nil || picInfo == nil || picInfo.URL == "" {
						picInfo, _ = client.GetProfilePictureInfo(ctx, targetJID, &whatsmeow.GetProfilePictureParams{
							Preview: wantFull,
						})
					}

					if picInfo != nil && picInfo.URL != "" {
						if imgBytes, ok := downloadProfilePictureBytes(ctx, picInfo.URL); ok {
							extSuffix := ".jpg"
							if wantFull {
								extSuffix = ".full.jpg"
							}
							outPath := filepath.Join(avatarsDir, safeAvatarSegment(targetJID.String())+extSuffix)
							_ = os.WriteFile(outPath, imgBytes, 0644)
							w.Header().Set("Content-Type", "image/jpeg")
							w.Header().Set("Cache-Control", "public, max-age=86400")
							w.WriteHeader(http.StatusOK)
							_, _ = w.Write(imgBytes)
							return
						}
					}
				}
				s.avatarMissCache.Store(missKey, time.Now().Add(15*time.Minute))
			}
		}
	}

	// Fallback: se solicitou full=1 mas a sessão está desconectada ou sem foto HD distinta, entrega o cache padrão
	if wantFull && serveCachedAvatarFile(w, r, avatarsDir, candidateFiles) {
		return
	}

	w.WriteHeader(http.StatusNoContent)
}

func (s *GatewayServer) handleGroupInfoEvent(sess *InstanceSession, evt *events.GroupInfo) {
	if sess == nil || evt == nil {
		return
	}
	sess.mu.RLock()
	client := sess.Client
	sess.mu.RUnlock()
	if client == nil || !client.IsLoggedIn() {
		return
	}

	payload := map[string]any{
		"instance_id": sess.InstanceID,
		"group_jid":   evt.JID.String(),
		"timestamp":   evt.Timestamp.Format(time.RFC3339),
	}
	if evt.Name != nil && strings.TrimSpace(evt.Name.Name) != "" {
		payload["subject"] = strings.TrimSpace(evt.Name.Name)
	}
	if evt.Topic != nil {
		payload["description"] = evt.Topic.Topic
	}

	for _, leftJID := range evt.Leave {
		if s.isOwnJIDMatch(client, leftJID) {
			payload["is_participant"] = false
			payload["me_is_admin"] = false
			s.sendWebhook("whatsapp.group.updated", payload)
			return
		}
	}

	ctx, cancel := context.WithTimeout(context.Background(), 6*time.Second)
	defer cancel()

	gInfo, err := client.GetGroupInfo(ctx, evt.JID)
	if err == nil && gInfo != nil {
		isAnnounce, meIsAdmin, isParticipant := s.resolveGroupPermissionMeta(client, gInfo)
		if evt.Announce != nil {
			isAnnounce = evt.Announce.IsAnnounce
		}
		subject := strings.TrimSpace(gInfo.GroupName.Name)
		if subject == "" {
			if sName, ok := payload["subject"].(string); ok && sName != "" {
				subject = sName
			} else {
				subject = evt.JID.String()
			}
		}
		pCount := len(gInfo.Participants)
		s.groupCache.Store(evt.JID.String(), groupMeta{
			Subject:          subject,
			ParticipantCount: pCount,
		})
		payload["subject"] = subject
		payload["description"] = gInfo.GroupTopic.Topic
		payload["participant_count"] = pCount
		payload["is_announce"] = isAnnounce
		payload["me_is_admin"] = meIsAdmin
		payload["is_participant"] = isParticipant
		s.sendWebhook("whatsapp.group.updated", payload)
		return
	}

	if err != nil {
		if code, _, isForbidden := classifyGroupSendError(err); isForbidden && code == "not_participant" {
			payload["is_participant"] = false
			payload["me_is_admin"] = false
			s.sendWebhook("whatsapp.group.updated", payload)
			return
		}
	}

	if evt.Announce != nil {
		payload["is_announce"] = evt.Announce.IsAnnounce
		s.sendWebhook("whatsapp.group.updated", payload)
	}
}

func respondJSON(w http.ResponseWriter, statusCode int, data any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(statusCode)
	_ = json.NewEncoder(w).Encode(data)
}

func respondError(w http.ResponseWriter, statusCode int, message string) {
	respondJSON(w, statusCode, map[string]string{
		"error": message,
	})
}

func loggingMiddleware(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		start := time.Now()
		next.ServeHTTP(w, r)
		log.Printf("[%s] %s %s - %v", r.Method, r.URL.Path, r.RemoteAddr, time.Since(start))
	})
}

func getEnv(key, defaultVal string) string {
	if val := os.Getenv(key); val != "" {
		return val
	}
	return defaultVal
}

func getEnvInt(key string, defaultVal int) int {
	val := strings.TrimSpace(os.Getenv(key))
	if val == "" {
		return defaultVal
	}
	parsed, err := strconv.Atoi(val)
	if err != nil {
		return defaultVal
	}
	return parsed
}

func parseCSVEnv(key, defaultVal string) []string {
	raw := strings.TrimSpace(os.Getenv(key))
	if raw == "" {
		raw = defaultVal
	}
	if raw == "" {
		return nil
	}
	parts := strings.Split(raw, ",")
	out := make([]string, 0, len(parts))
	for _, p := range parts {
		if trimmed := strings.TrimSpace(p); trimmed != "" {
			out = append(out, trimmed)
		}
	}
	return out
}
