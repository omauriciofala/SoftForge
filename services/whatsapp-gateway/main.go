package main

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"database/sql"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"

	_ "github.com/lib/pq"
	"github.com/skip2/go-qrcode"
	"go.mau.fi/whatsmeow"
	waE2E "go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/store"
	"go.mau.fi/whatsmeow/store/sqlstore"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	waLog "go.mau.fi/whatsmeow/util/log"
	"google.golang.org/protobuf/proto"
	_ "modernc.org/sqlite"
)

// Config guarda as configurações do Gateway
type Config struct {
	Port          string
	DBDialect     string
	DBURI         string
	WebhookURL    string
	WebhookSecret string
}

// InstanceSession gerencia o cliente whatsmeow de uma instância específica
type InstanceSession struct {
	InstanceID string
	Client     *whatsmeow.Client
	QRCode     string
	QRBase64   string
	Status     string // "disconnected", "qr_ready", "connected", "error"
	Phone      string
	mu         sync.RWMutex
}

// GatewayServer é o servidor central do WhatsApp Gateway
type GatewayServer struct {
	config          Config
	container       *sqlstore.Container
	db              *sql.DB
	sessions        sync.Map // key: instanceID (string), value: *InstanceSession
	groupCache      sync.Map // key: groupJID (string), value: groupMeta
	avatarMissCache sync.Map // key: jid (string), value: time.Time (expireAt)
	logger          waLog.Logger
}

type groupMeta struct {
	Subject          string
	ParticipantCount int
}

func main() {
	cfg := Config{
		Port:          getEnv("PORT", "8085"),
		DBDialect:     getEnv("DB_DIALECT", "sqlite"),
		DBURI:         getEnv("DB_URI", "file:sessions.db?_pragma=foreign_keys(1)&_pragma=busy_timeout(10000)&_pragma=journal_mode(WAL)&_pragma=synchronous(NORMAL)"),
		WebhookURL:    getEnv("WEBHOOK_URL", "http://127.0.0.1:8002/api/v1/whatsapp/webhook"),
		WebhookSecret: getEnv("WEBHOOK_SECRET", "whatsapp-webhook-secret-dev"),
	}

	logger := waLog.Stdout("Gateway", "INFO", true)
	logger.Infof("Iniciando WhatsApp Gateway com dialect=%s", cfg.DBDialect)

	dbLog := waLog.Stdout("Database", "WARN", true)
	var container *sqlstore.Container
	var rawDB *sql.DB
	var err error

	if strings.Contains(cfg.DBDialect, "sqlite") {
		if !strings.Contains(cfg.DBURI, "busy_timeout") {
			sep := "?"
			if strings.Contains(cfg.DBURI, "?") {
				sep = "&"
			}
			cfg.DBURI += sep + "_pragma=busy_timeout(15000)&_pragma=journal_mode(WAL)&_pragma=synchronous(NORMAL)&_pragma=foreign_keys(1)"
		}
		// Inicializa SQLite via pure-Go (modernc.org/sqlite)
		db, openErr := sql.Open("sqlite", cfg.DBURI)
		if openErr != nil {
			log.Fatalf("Falha ao abrir banco SQLite: %v", openErr)
		}
		rawDB = db

		// Configura pragmas essenciais para evitar concorrência e 'database is locked' (SQLITE_BUSY)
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
		// Inicializa PostgreSQL
		var openErr error
		rawDB, openErr = sql.Open(cfg.DBDialect, cfg.DBURI)
		if openErr == nil {
			_, _ = rawDB.Exec(`CREATE TABLE IF NOT EXISTS instance_sessions (
				instance_id TEXT PRIMARY KEY,
				jid TEXT NOT NULL
			);`)
		}
		container, err = sqlstore.New(context.Background(), cfg.DBDialect, cfg.DBURI, dbLog)
		if err != nil {
			log.Fatalf("Falha ao inicializar sqlstore do whatsmeow: %v", err)
		}
	}

	server := &GatewayServer{
		config:    cfg,
		container: container,
		db:        rawDB,
		logger:    logger,
	}

	// Restaura sessões ativas previamente pareadas do SQLite
	server.restoreSessions()

	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", server.handleHealth)
	mux.HandleFunc("POST /api/sessions", server.handleStartSession)
	mux.HandleFunc("GET /api/sessions/{id}/status", server.handleGetStatus)
	mux.HandleFunc("GET /api/sessions/{id}/qr", server.handleGetQR)
	mux.HandleFunc("DELETE /api/sessions/{id}", server.handleDisconnect)
	mux.HandleFunc("POST /api/sessions/{id}/messages", server.handleSendMessage)
	mux.HandleFunc("POST /api/sessions/{id}/sync", server.handleSyncSession)
	mux.HandleFunc("GET /api/sessions/{id}/avatar", server.handleGetAvatar)

	_ = os.MkdirAll(getMediaRootDir(), 0755)
	_ = os.MkdirAll(filepath.Join(getMediaRootDir(), "avatars"), 0755)
	_ = os.MkdirAll("media", 0755)
	mux.HandleFunc("GET /media/", server.handleServeMedia)

	httpServer := &http.Server{
		Addr:         ":" + cfg.Port,
		Handler:      loggingMiddleware(mux),
		ReadTimeout:  15 * time.Second,
		WriteTimeout: 30 * time.Second,
	}

	// Graceful shutdown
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

// ---------------------------------
// Handlers HTTP
// ---------------------------------

func (s *GatewayServer) handleHealth(w http.ResponseWriter, r *http.Request) {
	respondJSON(w, http.StatusOK, map[string]any{
		"status":    "healthy",
		"service":   "whatsapp-gateway",
		"timestamp": time.Now().UTC().Format(time.RFC3339),
	})
}

type StartSessionRequest struct {
	InstanceID string `json:"instance_id"`
}

func (s *GatewayServer) handleStartSession(w http.ResponseWriter, r *http.Request) {
	var req StartSessionRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil || req.InstanceID == "" {
		respondError(w, http.StatusBadRequest, "Parâmetro 'instance_id' é obrigatório")
		return
	}

	session := s.getOrCreateSession(req.InstanceID)
	session.mu.Lock()
	defer session.mu.Unlock()

	// Se o cliente já estiver autenticado (logado), retorna status connected
	if session.Client != nil && session.Client.IsLoggedIn() {
		respondJSON(w, http.StatusOK, map[string]any{
			"instance_id": req.InstanceID,
			"status":      "connected",
			"phone":       session.Phone,
			"qr_code":     nil,
		})
		return
	}

	// Se o cliente já estiver conectado com QR code ativo e válido, retorna o QR code atual imediatamente
	if session.Client != nil && session.Client.IsConnected() && session.QRCode != "" && session.QRBase64 != "" {
		respondJSON(w, http.StatusOK, map[string]any{
			"instance_id": req.InstanceID,
			"status":      "qr_ready",
			"qr_code":     session.QRCode,
			"qr_base64":   session.QRBase64,
		})
		return
	}

	// Se já havia um cliente conectado, desconecta em background sem travar a requisição
	if session.Client != nil {
		oldClient := session.Client
		session.Client = nil
		go func() {
			oldClient.Disconnect()
		}()
	}

	// Cria novo device store limpo para este pareamento
	deviceStore := s.container.NewDevice()

	clientLog := waLog.Stdout(fmt.Sprintf("Client-%s", req.InstanceID), "INFO", true)
	client := whatsmeow.NewClient(deviceStore, clientLog)
	session.Client = client

	// Registrar event handler do whatsmeow
	client.AddEventHandler(func(rawEv any) {
		s.handleWhatsAppEvent(session, rawEv)
	})

	// Obter canal de QR code antes de conectar
	qrChan, _ := client.GetQRChannel(context.Background())
	err := client.Connect()
	if err != nil {
		respondError(w, http.StatusInternalServerError, fmt.Sprintf("Falha ao conectar cliente: %v", err))
		return
	}

	firstQRReceived := make(chan bool, 1)

	go func() {
		for evt := range qrChan {
			switch evt.Event {
			case "code":
				session.mu.Lock()
				session.QRCode = evt.Code
				session.Status = "qr_ready"

				// Gera imagem PNG em Base64
				pngBytes, err := qrcode.Encode(evt.Code, qrcode.Medium, 256)
				if err == nil {
					session.QRBase64 = "data:image/png;base64," + base64.StdEncoding.EncodeToString(pngBytes)
				}
				session.mu.Unlock()

				select {
				case firstQRReceived <- true:
				default:
				}

				// Notifica SoftForge via Webhook
				s.sendWebhook("whatsapp.instance.qr_ready", map[string]any{
					"instance_id": session.InstanceID,
					"qr_code":     session.QRCode,
					"qr_base64":   session.QRBase64,
				})

			case "success":
				session.mu.Lock()
				session.Status = "connected"
				session.QRCode = ""
				session.QRBase64 = ""
				if session.Client != nil && session.Client.Store.ID != nil {
					session.Phone = session.Client.Store.ID.User
				}
				session.mu.Unlock()

				s.sendWebhook("whatsapp.instance.connected", map[string]any{
					"instance_id": session.InstanceID,
					"phone":       session.Phone,
					"status":      "connected",
				})

			case "timeout":
				session.mu.Lock()
				// Só limpa se este client ainda for o ativo para evitar que sessão anterior sobrescreva a nova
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

	// Aguarda o primeiro QR code chegar (até 3 segundos)
	select {
	case <-firstQRReceived:
	case <-time.After(3 * time.Second):
	}

	session.Status = "qr_ready"
	respondJSON(w, http.StatusOK, map[string]any{
		"instance_id": req.InstanceID,
		"status":      "qr_ready",
		"qr_code":     session.QRCode,
		"qr_base64":   session.QRBase64,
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

	// SÓ retorna "connected" se o cliente whatsmeow estiver autenticado (IsLoggedIn)
	status := "disconnected"
	if sess.Client != nil && sess.Client.IsLoggedIn() {
		status = "connected"
	} else if sess.QRCode != "" {
		status = "qr_ready"
	} else if sess.Status != "" {
		status = sess.Status
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"instance_id": instanceID,
		"status":      status,
		"phone":       sess.Phone,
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

	// Se tem código QR mas por algum motivo a base64 estiver vazia, gera sob demanda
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
		respondJSON(w, http.StatusOK, map[string]any{"status": "disconnected"})
		return
	}

	sess := val.(*InstanceSession)
	sess.mu.Lock()
	defer sess.mu.Unlock()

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

	respondJSON(w, http.StatusOK, map[string]any{
		"instance_id": instanceID,
		"status":      "disconnected",
	})
}

type SendMessageRequest struct {
	To          string `json:"to"`
	Message     string `json:"message"`
	MediaType   string `json:"media_type,omitempty"` // "image", "video", "audio", "document"
	MediaData   string `json:"media_data,omitempty"` // Base64 ou URL HTTP
	Filename    string `json:"filename,omitempty"`
	MimeType    string `json:"mimetype,omitempty"`
	Caption     string `json:"caption,omitempty"`
	IsVoiceNote bool   `json:"is_voice_note,omitempty"` // PTT se áudio
}

func (s *GatewayServer) handleSendMessage(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	var req SendMessageRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil || req.To == "" || (req.Message == "" && req.MediaData == "") {
		respondError(w, http.StatusBadRequest, "Destinatário ('to') e conteúdo ('message' ou 'media_data') são obrigatórios")
		return
	}

	sess := s.getOrRestoreSession(instanceID)
	sess.mu.Lock()
	client := sess.Client
	if client != nil && client.Store != nil && client.Store.ID != nil && !client.IsConnected() {
		s.logger.Infof("handleSendMessage: cliente %s desconectado do WebSocket; reconectando...", instanceID)
		if err := client.Connect(); err != nil {
			s.logger.Warnf("handleSendMessage: falha ao reconectar cliente %s: %v", instanceID, err)
		}
	}
	sess.mu.Unlock()

	if client == nil || client.Store == nil || client.Store.ID == nil {
		respondError(w, http.StatusServiceUnavailable, "Cliente WhatsApp não está autenticado nem pareado")
		return
	}

	cleanedTo := strings.TrimSpace(req.To)
	var recipientJID types.JID

	if strings.Contains(cleanedTo, "@") {
		var err error
		recipientJID, err = types.ParseJID(cleanedTo)
		if err != nil {
			respondError(w, http.StatusBadRequest, fmt.Sprintf("JID inválido: %v", err))
			return
		}
	} else {
		digitsOnly := cleanPhoneNumber(cleanedTo)

		// 1. Verifica se digitsOnly é um LID conhecido na tabela whatsmeow_lid_map
		var isLID bool
		if s.db != nil {
			var dummy string
			err := s.db.QueryRow("SELECT pn FROM whatsmeow_lid_map WHERE lid = ?", digitsOnly).Scan(&dummy)
			if err == nil {
				isLID = true
			}
		}

		if isLID || (len(digitsOnly) >= 14 && !strings.HasPrefix(digitsOnly, "55")) {
			recipientJID = types.NewJID(digitsOnly, types.HiddenUserServer)
		} else {
			recipientJID = types.NewJID(digitsOnly, types.DefaultUserServer)
		}
	}

	var mediaBytes []byte
	if req.MediaType != "" && req.MediaType != "text" && req.MediaData != "" {
		if strings.HasPrefix(req.MediaData, "http://") || strings.HasPrefix(req.MediaData, "https://") {
			httpResp, err := http.Get(req.MediaData)
			if err == nil {
				mediaBytes, _ = io.ReadAll(httpResp.Body)
				_ = httpResp.Body.Close()
			}
		} else {
			rawB64 := req.MediaData
			if idx := strings.Index(rawB64, ","); idx != -1 {
				rawB64 = rawB64[idx+1:]
			}
			var err error
			mediaBytes, err = base64.StdEncoding.DecodeString(rawB64)
			if err != nil {
				respondError(w, http.StatusBadRequest, fmt.Sprintf("Base64 de mídia inválido: %v", err))
				return
			}
		}
	}

	var msg *waE2E.Message
	var savedMediaURL string

	if len(mediaBytes) > 0 {
		var uploadType whatsmeow.MediaType
		switch req.MediaType {
		case "image":
			uploadType = whatsmeow.MediaImage
			if req.MimeType == "" {
				req.MimeType = "image/jpeg"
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

		uploaded, err := client.Upload(context.Background(), mediaBytes, uploadType)
		if err != nil {
			s.logger.Errorf("Erro no upload de mídia para o WhatsApp: %v", err)
			respondError(w, http.StatusInternalServerError, fmt.Sprintf("Erro no upload de mídia: %v", err))
			return
		}

		captionText := req.Caption
		if captionText == "" && req.Message != "" {
			captionText = req.Message
		}

		switch req.MediaType {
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
				},
			}
		}

		if req.Filename == "" {
			req.Filename = fmt.Sprintf("out_%d", time.Now().UnixNano())
		}
		safeOutName := sanitizeFilename(req.Filename)
		instDir := filepath.Join(getMediaRootDir(), instanceID)
		_ = os.MkdirAll(instDir, 0755)
		localFile := filepath.Join(instDir, safeOutName)
		if err := os.WriteFile(localFile, mediaBytes, 0644); err == nil {
			savedMediaURL = fmt.Sprintf("http://localhost:%s/media/%s/%s", s.config.Port, instanceID, safeOutName)
		}
	} else {
		msg = &waE2E.Message{
			Conversation: proto.String(req.Message),
		}
	}

	resp, err := client.SendMessage(context.Background(), recipientJID, msg)
	if err != nil {
		s.logger.Errorf("Erro ao enviar mensagem para %s (%s): %v", cleanedTo, recipientJID, err)
		respondError(w, http.StatusInternalServerError, fmt.Sprintf("Erro ao enviar mensagem: %v", err))
		return
	}

	s.logger.Infof("Mensagem enviada com sucesso para %s (ID: %s)", recipientJID, resp.ID)
	respondJSON(w, http.StatusOK, map[string]any{
		"message_id": resp.ID,
		"status":     "sent",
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

	// 1. Busca todos os grupos dos quais o número participa
	var groupsPayload []map[string]any
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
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
			groupsPayload = append(groupsPayload, map[string]any{
				"group_jid":         g.JID.String(),
				"subject":           subject,
				"description":       g.GroupTopic.Topic,
				"participant_count": pCount,
			})
		}
	} else {
		s.logger.Warnf("handleSyncSession: falha ao buscar grupos via GetJoinedGroups para %s: %v", instanceID, err)
	}

	// 2. Busca os contatos sincronizados em whatsmeow_contacts
	var contactsPayload []map[string]any
	if s.db != nil {
		ourJID := client.Store.ID.String()
		type rawContact struct {
			theirJID  string
			fullName  string
			firstName string
			pushName  string
			bizName   string
		}
		var rawList []rawContact
		rows, qErr := s.db.Query(`
			SELECT their_jid, COALESCE(full_name, ''), COALESCE(first_name, ''), COALESCE(push_name, ''), COALESCE(business_name, '')
			FROM whatsmeow_contacts
			WHERE our_jid = ?
			  AND (COALESCE(full_name, '') != '' OR COALESCE(first_name, '') != '' OR COALESCE(push_name, '') != '' OR COALESCE(business_name, '') != '')
			LIMIT 2500
		`, ourJID)
		if qErr == nil {
			for rows.Next() {
				var rc rawContact
				if err := rows.Scan(&rc.theirJID, &rc.fullName, &rc.firstName, &rc.pushName, &rc.bizName); err == nil {
					rawList = append(rawList, rc)
				}
			}
			_ = rows.Close()
		}

		for _, rc := range rawList {
			parsedJID, pErr := types.ParseJID(rc.theirJID)
			if pErr != nil || parsedJID.Server == types.GroupServer || parsedJID.Server == types.BroadcastServer {
				continue
			}
			phone := s.resolvePhoneFromJID(parsedJID)
			if phone == "" {
				continue
			}
			bestName := strings.TrimSpace(rc.fullName)
			if bestName == "" {
				bestName = strings.TrimSpace(rc.firstName)
			}
			if bestName == "" {
				bestName = strings.TrimSpace(rc.bizName)
			}
			if bestName == "" {
				bestName = strings.TrimSpace(rc.pushName)
			}
			if bestName == "" {
				continue
			}
			contactsPayload = append(contactsPayload, map[string]any{
				"phone":        phone,
				"contact_name": bestName,
			})
		}
	}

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
	if jid.Server == types.HiddenUserServer && s.db != nil {
		var pn string
		_ = s.db.QueryRow("SELECT pn FROM whatsmeow_lid_map WHERE lid = ?", jid.User).Scan(&pn)
		if pn != "" {
			return pn
		}
	}
	return jid.User
}

func (s *GatewayServer) resolveContactName(sess *InstanceSession, peerJID types.JID, fallbackPushName string) string {
	push := strings.TrimSpace(fallbackPushName)
	if s.db != nil && sess != nil && sess.Client != nil && sess.Client.Store != nil && sess.Client.Store.ID != nil {
		ourJID := sess.Client.Store.ID.String()
		var fullName, firstName, pushName, bizName string
		err := s.db.QueryRow(`
			SELECT COALESCE(full_name, ''), COALESCE(first_name, ''), COALESCE(push_name, ''), COALESCE(business_name, '')
			FROM whatsmeow_contacts
			WHERE our_jid = ? AND (their_jid = ? OR their_jid LIKE ?)
			LIMIT 1
		`, ourJID, peerJID.String(), peerJID.User+"@%").Scan(&fullName, &firstName, &pushName, &bizName)
		if err == nil {
			for _, candidate := range []string{fullName, firstName, bizName, pushName} {
				if c := strings.TrimSpace(candidate); c != "" {
					return c
				}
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

func getMediaRootDir() string {
	if info, err := os.Stat("/app/data"); err == nil && info.IsDir() {
		return "/app/data/media"
	}
	return "media"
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
	if _, err := os.Stat(primaryPath); err == nil {
		http.ServeFile(w, r, primaryPath)
		return
	}
	fallbackPath := filepath.Join("media", relPath)
	if _, err := os.Stat(fallbackPath); err == nil {
		http.ServeFile(w, r, fallbackPath)
		return
	}
	http.NotFound(w, r)
}

// unwrapMessage desembala mensagens aninhadas no WhatsApp (efêmeras, visualização única, editadas, DeviceSent, etc.)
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
		_ = aud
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
		_ = sticker
		return "[Figurinha]", "image"
	}
	text := msg.GetConversation()
	if text == "" && msg.ExtendedTextMessage != nil {
		text = msg.ExtendedTextMessage.GetText()
	}
	if text == "" && msg.GetContactMessage() != nil {
		text = fmt.Sprintf("👤 Contato: %s", msg.GetContactMessage().GetDisplayName())
	}
	if text == "" && msg.GetLocationMessage() != nil {
		loc := msg.GetLocationMessage()
		if loc.GetName() != "" {
			text = fmt.Sprintf("📍 %s", loc.GetName())
		} else {
			text = fmt.Sprintf("📍 Localização (https://maps.google.com/?q=%f,%f)", loc.GetDegreesLatitude(), loc.GetDegreesLongitude())
		}
	}
	return strings.TrimSpace(text), "text"
}

func (s *GatewayServer) handleWhatsAppEvent(sess *InstanceSession, rawEv any) {
	switch evt := rawEv.(type) {
	case *events.PairSuccess:
		// Celular escaneou o QR code com sucesso!
		sess.mu.Lock()
		sess.Status = "connected"
		sess.Phone = evt.ID.User
		sess.QRCode = ""
		sess.QRBase64 = ""
		sess.mu.Unlock()

		if s.db != nil {
			_, _ = s.db.Exec("INSERT OR REPLACE INTO instance_sessions (instance_id, jid) VALUES (?, ?)", sess.InstanceID, evt.ID.String())
		}

		s.sendWebhook("whatsapp.instance.connected", map[string]any{
			"instance_id": sess.InstanceID,
			"phone":       sess.Phone,
			"status":      "connected",
		})

	case *events.Connected:
		// Em whatsmeow, *events.Connected dispara quando o WebSocket abre.
		// SÓ é considerado "connected" se o cliente de fato estiver autenticado (IsLoggedIn)!
		if sess.Client != nil && sess.Client.Store.ID != nil && sess.Client.IsLoggedIn() {
			sess.mu.Lock()
			sess.Status = "connected"
			sess.Phone = sess.Client.Store.ID.User
			sess.QRCode = ""
			sess.QRBase64 = ""
			sess.mu.Unlock()

			if s.db != nil {
				_, _ = s.db.Exec("INSERT OR REPLACE INTO instance_sessions (instance_id, jid) VALUES (?, ?)", sess.InstanceID, sess.Client.Store.ID.String())
			}

			s.sendWebhook("whatsapp.instance.connected", map[string]any{
				"instance_id": sess.InstanceID,
				"phone":       sess.Phone,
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

	case *events.HistorySync:
		if evt.Data == nil {
			return
		}
		pushMap := make(map[string]string)
		for _, pn := range evt.Data.GetPushnames() {
			if pn.GetID() != "" && pn.GetPushname() != "" {
				pushMap[pn.GetID()] = pn.GetPushname()
			}
		}

		var convPayloads []map[string]any
		var groupPayloads []map[string]any

		for _, conv := range evt.Data.GetConversations() {
			chatID := conv.GetID()
			if chatID == "" || strings.Contains(chatID, "status@broadcast") || strings.Contains(chatID, "@newsletter") {
				continue
			}
			chatJID, err := types.ParseJID(chatID)
			if err != nil || chatJID.Server == types.BroadcastServer {
				continue
			}

			var msgsOut []map[string]any
			histMsgs := conv.GetMessages()
			startIdx := 0
			if len(histMsgs) > 20 {
				startIdx = len(histMsgs) - 20
			}
			for _, hm := range histMsgs[startIdx:] {
				webMsg := hm.GetMessage()
				if webMsg == nil || webMsg.GetMessage() == nil {
					continue
				}
				unwrappedHist := unwrapMessage(webMsg.GetMessage())
				txt, mType := extractPlainText(unwrappedHist)
				if txt == "" && mType == "" {
					continue
				}
				ts := time.Now().UTC()
				if webMsg.GetMessageTimestamp() > 0 {
					ts = time.Unix(int64(webMsg.GetMessageTimestamp()), 0).UTC()
				}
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

				var histMediaURL string
				var histFilename string
				var histMimetype string
				if unwrappedHist != nil && sess.Client != nil {
					dlCtx, dlCancel := context.WithTimeout(context.Background(), 4*time.Second)
					if doc := unwrappedHist.GetDocumentMessage(); doc != nil {
						histMimetype = doc.GetMimetype()
						if histMimetype == "" {
							histMimetype = "application/octet-stream"
						}
						histFilename = strings.TrimSpace(doc.GetFileName())
						if histFilename == "" {
							histFilename = strings.TrimSpace(doc.GetTitle())
						}
						if histFilename == "" {
							histFilename = fmt.Sprintf("%s.bin", msgID)
						}
						if data, dlErr := sess.Client.Download(dlCtx, doc); dlErr == nil && len(data) > 0 {
							safeDisk := sanitizeFilename(histFilename)
							dir := filepath.Join(getMediaRootDir(), sess.InstanceID)
							_ = os.MkdirAll(dir, 0755)
							if wErr := os.WriteFile(filepath.Join(dir, safeDisk), data, 0644); wErr == nil {
								histMediaURL = fmt.Sprintf("http://localhost:%s/media/%s/%s", s.config.Port, sess.InstanceID, safeDisk)
							}
						}
					}
					dlCancel()
				}

				msgEntry := map[string]any{
					"message_id":  msgID,
					"content":     txt,
					"media_type":  mType,
					"is_from_me":  isFromMe,
					"sender_jid":  senderParticipant,
					"sender_name": webMsg.GetPushName(),
					"timestamp":   ts.Format(time.RFC3339),
				}
				if histMediaURL != "" {
					msgEntry["media_url"] = histMediaURL
				}
				if histFilename != "" {
					msgEntry["media_filename"] = histFilename
				}
				if histMimetype != "" {
					msgEntry["media_mimetype"] = histMimetype
				}
				msgsOut = append(msgsOut, msgEntry)
			}

			if chatJID.Server == types.GroupServer {
				subject := strings.TrimSpace(conv.GetName())
				if subject == "" {
					subject = chatJID.String()
				}
				groupPayloads = append(groupPayloads, map[string]any{
					"group_jid":         chatJID.String(),
					"subject":           subject,
					"participant_count": len(conv.GetParticipant()),
					"messages":          msgsOut,
				})
			} else {
				phone := s.resolvePhoneFromJID(chatJID)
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
				if cName == "" {
					cName = s.resolveContactName(sess, chatJID, "")
				}
				convPayloads = append(convPayloads, map[string]any{
					"phone":        phone,
					"contact_name": cName,
					"messages":     msgsOut,
				})
			}
		}

		// Envia em lotes para não sobrecarregar o payload HTTP
		const batchSize = 25
		for i := 0; i < len(convPayloads); i += batchSize {
			end := i + batchSize
			if end > len(convPayloads) {
				end = len(convPayloads)
			}
			s.sendWebhook("whatsapp.history.sync", map[string]any{
				"instance_id":   sess.InstanceID,
				"conversations": convPayloads[i:end],
			})
		}
		for i := 0; i < len(groupPayloads); i += batchSize {
			end := i + batchSize
			if end > len(groupPayloads) {
				end = len(groupPayloads)
			}
			s.sendWebhook("whatsapp.history.sync", map[string]any{
				"instance_id": sess.InstanceID,
				"groups":      groupPayloads[i:end],
			})
		}

	case *events.Message:
		// Ignora status@broadcast e newsletters
		if evt.Info.Chat.Server == types.BroadcastServer || evt.Info.Chat.User == "status" || strings.Contains(evt.Info.Chat.String(), "@newsletter") {
			return
		}

		msg := unwrapMessage(evt.Message)
		if msg == nil {
			return
		}

		// Ignora mensagens de protocolo interno (sync, chaves, revoke) para não criar mensagens vazias
		if msg.GetProtocolMessage() != nil || msg.GetSenderKeyDistributionMessage() != nil {
			s.logger.Debugf("Mensagem de protocolo interno/sender-key ignorada (ID: %s)", evt.Info.ID)
			return
		}

		// Ignora cabeçalhos/metadados de lote de álbum de mídia (as fotos/vídeos chegam em seguida como mensagens separadas)
		if msg.GetAlbumMessage() != nil {
			s.logger.Debugf("Metadados de álbum de mídia ignorados (ID: %s)", evt.Info.ID)
			return
		}

		// Ignora reações com emoji para não poluir o chat com balão vazio "[Text]"
		if reaction := msg.GetReactionMessage(); reaction != nil {
			targetID := ""
			if reaction.GetKey() != nil {
				targetID = reaction.GetKey().GetID()
			}
			s.logger.Infof("Reação recebida [%s] para mensagem %s (de %s)", reaction.GetText(), targetID, evt.Info.Sender.User)
			return
		}

		var text string
		var mediaType string
		var mediaURL string
		var filename string
		var mimetype string
		var mediaBytes []byte

		if img := msg.GetImageMessage(); img != nil {
			mediaType = "image"
			text = img.GetCaption()
			mimetype = img.GetMimetype()
			if mimetype == "" {
				mimetype = "image/jpeg"
			}
			filename = fmt.Sprintf("%s.jpg", evt.Info.ID)
			if sess.Client != nil {
				data, err := sess.Client.Download(context.Background(), img)
				if err == nil {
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
			if sess.Client != nil {
				data, err := sess.Client.Download(context.Background(), vid)
				if err == nil {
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
			if sess.Client != nil {
				data, err := sess.Client.Download(context.Background(), aud)
				if err == nil {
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
			if sess.Client != nil {
				data, err := sess.Client.Download(context.Background(), doc)
				if err == nil {
					mediaBytes = data
				} else {
					s.logger.Warnf("Falha ao baixar documento %s (ID: %s): %v", filename, evt.Info.ID, err)
				}
			}
		} else if sticker := msg.GetStickerMessage(); sticker != nil {
			mediaType = "image"
			mimetype = sticker.GetMimetype()
			if mimetype == "" {
				mimetype = "image/webp"
			}
			filename = fmt.Sprintf("%s.webp", evt.Info.ID)
			if sess.Client != nil {
				data, err := sess.Client.Download(context.Background(), sticker)
				if err == nil {
					mediaBytes = data
				}
			}
		} else {
			text = msg.GetConversation()
			if text == "" && msg.ExtendedTextMessage != nil {
				text = msg.ExtendedTextMessage.GetText()
			}
			if text == "" && msg.GetContactMessage() != nil {
				text = fmt.Sprintf("👤 Contato: %s", msg.GetContactMessage().GetDisplayName())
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
			s.logger.Debugf("Mensagem recebida sem conteúdo visível ignorada (ID: %s, From: %s)", evt.Info.ID, evt.Info.Sender.User)
			return
		}

		if len(mediaBytes) > 0 {
			safeDiskName := sanitizeFilename(filename)
			dir := filepath.Join(getMediaRootDir(), sess.InstanceID)
			_ = os.MkdirAll(dir, 0755)
			filePath := filepath.Join(dir, safeDiskName)
			if err := os.WriteFile(filePath, mediaBytes, 0644); err == nil {
				mediaURL = fmt.Sprintf("http://localhost:%s/media/%s/%s", s.config.Port, sess.InstanceID, safeDiskName)
			}
		}

		// Se for mensagem de Grupo (@g.us), encaminha para o evento de grupo do Conversa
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
				"instance_id":       sess.InstanceID,
				"message_id":        evt.Info.ID,
				"group_jid":         evt.Info.Chat.String(),
				"group_name":        gMeta.Subject,
				"participant_count": gMeta.ParticipantCount,
				"sender_jid":        evt.Info.Sender.String(),
				"sender_phone":      senderPhone,
				"sender_name":       senderName,
				"is_from_me":        evt.Info.IsFromMe,
				"content":           text,
				"timestamp":         evt.Info.Timestamp.Format(time.RFC3339),
			}
			if mediaType != "" {
				grpPayload["media_type"] = mediaType
				grpPayload["media_url"] = mediaURL
				grpPayload["media_filename"] = filename
				grpPayload["media_mimetype"] = mimetype
			}
			s.logger.Infof("Encaminhando mensagem de GRUPO %s (%s) de %s para webhook", gMeta.Subject, evt.Info.Chat.String(), senderPhone)
			s.sendWebhook("whatsapp.group_message.received", grpPayload)
			return
		}

		// Conversa 1:1 (Direta)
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
			"instance_id":  sess.InstanceID,
			"message_id":   evt.Info.ID,
			"from_phone":   from,
			"contact_name": contactName,
			"is_from_me":   evt.Info.IsFromMe,
			"content":      text,
			"timestamp":    evt.Info.Timestamp.Format(time.RFC3339),
		}
		if mediaType != "" {
			payload["media_type"] = mediaType
			payload["media_url"] = mediaURL
			payload["media_filename"] = filename
			payload["media_mimetype"] = mimetype
			payload["media_size_bytes"] = len(mediaBytes)
		}

		s.logger.Infof("Encaminhando mensagem 1:1 (%s, is_from_me=%v, tipo=%s, texto=%q) para webhook", from, evt.Info.IsFromMe, mediaType, text)
		s.sendWebhook("whatsapp.message.received", payload)
	}
}

func (s *GatewayServer) sendWebhook(eventType string, payload map[string]any) {
	if s.config.WebhookURL == "" {
		return
	}

	body := map[string]any{
		"event":     eventType,
		"payload":   payload,
		"timestamp": time.Now().UTC().Format(time.RFC3339),
	}

	jsonBytes, err := json.Marshal(body)
	if err != nil {
		s.logger.Errorf("Erro ao serializar webhook: %v", err)
		return
	}

	mac := hmac.New(sha256.New, []byte(s.config.WebhookSecret))
	mac.Write(jsonBytes)
	signature := hex.EncodeToString(mac.Sum(nil))

	go func() {
		req, err := http.NewRequest("POST", s.config.WebhookURL, bytes.NewReader(jsonBytes))
		if err != nil {
			s.logger.Errorf("Erro criando requisição de webhook: %v", err)
			return
		}
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("X-Webhook-Signature", signature)
		req.Header.Set("User-Agent", "SoftForge-WhatsApp-Gateway/1.0")

		client := &http.Client{Timeout: 5 * time.Second}
		resp, err := client.Do(req)
		if err != nil {
			s.logger.Warnf("Falha ao entregar webhook para %s: %v", s.config.WebhookURL, err)
			return
		}
		defer resp.Body.Close()
	}()
}

// ---------------------------------
// Helpers & Session Restoration
// ---------------------------------

func (s *GatewayServer) restoreSessions() {
	devices, err := s.container.GetAllDevices(context.Background())
	if err != nil || len(devices) == 0 {
		return
	}

	s.logger.Infof("Encontrados %d dispositivo(s) salvos no banco. Restaurando conexões...", len(devices))
	for _, d := range devices {
		if d.ID == nil {
			continue
		}

		var instanceID string
		if s.db != nil {
			_ = s.db.QueryRow("SELECT instance_id FROM instance_sessions WHERE jid = ?", d.ID.String()).Scan(&instanceID)
			if instanceID == "" {
				_ = s.db.QueryRow("SELECT instance_id FROM instance_sessions WHERE jid LIKE ?", "%"+d.ID.User+"%").Scan(&instanceID)
			}
		}

		// Se só existe 1 device salvo e não tem mapping ainda (pareamento anterior)
		if instanceID == "" && len(devices) == 1 {
			instanceID = "54d5c5e6-71ef-4fa9-a68e-c90811502421"
		}

		if instanceID != "" {
			clientLog := waLog.Stdout(fmt.Sprintf("Client-%s", instanceID), "INFO", true)
			client := whatsmeow.NewClient(d, clientLog)
			sess := &InstanceSession{
				InstanceID: instanceID,
				Client:     client,
				Status:     "connected",
				Phone:      d.ID.User,
			}
			client.AddEventHandler(func(rawEv any) {
				s.handleWhatsAppEvent(sess, rawEv)
			})

			go func(c *whatsmeow.Client, iID string, user string) {
				if err := c.Connect(); err != nil {
					s.logger.Errorf("Erro ao reconectar sessão restaurada %s: %v", iID, err)
				} else {
					s.logger.Infof("Sessão %s (+%s) restaurada e conectada ao WhatsApp com sucesso!", iID, user)
				}
			}(client, instanceID, d.ID.User)

			s.sessions.Store(instanceID, sess)
			if s.db != nil {
				_, _ = s.db.Exec("INSERT OR REPLACE INTO instance_sessions (instance_id, jid) VALUES (?, ?)", instanceID, d.ID.String())
			}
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

	// Tenta restaurar dispositivo associado do container APENAS se houver mapeamento prévio
	devices, err := s.container.GetAllDevices(context.Background())
	if err == nil && len(devices) > 0 {
		var matchedDevice *store.Device
		var savedJID string
		if s.db != nil {
			_ = s.db.QueryRow("SELECT jid FROM instance_sessions WHERE instance_id = ?", instanceID).Scan(&savedJID)
		}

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
	actual, _ := s.sessions.LoadOrStore(instanceID, sess)
	return actual.(*InstanceSession)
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
	if cleaned == "" {
		return "unknown"
	}
	return cleaned
}

func (s *GatewayServer) handleGetAvatar(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	rawTarget := strings.TrimSpace(r.URL.Query().Get("jid"))
	if instanceID == "" || rawTarget == "" {
		w.WriteHeader(http.StatusNoContent)
		return
	}

	avatarsDir := filepath.Join(getMediaRootDir(), "avatars")
	_ = os.MkdirAll(avatarsDir, 0755)

	var candidateFiles []string
	var candidateJIDs []types.JID

	if strings.HasSuffix(rawTarget, "@g.us") {
		candidateFiles = append(candidateFiles, safeAvatarSegment(rawTarget)+".jpg", sanitizeFilename(rawTarget)+".jpg")
		if parsed, err := types.ParseJID(rawTarget); err == nil {
			candidateJIDs = append(candidateJIDs, parsed)
		}
	} else {
		cleaned := strings.TrimPrefix(strings.TrimPrefix(rawTarget, "evogo:"), "+")
		cleaned = strings.TrimSuffix(cleaned, "@s.whatsapp.net")
		if strings.HasSuffix(cleaned, "@lid") {
			lidUser := strings.TrimSuffix(cleaned, "@lid")
			if s.db != nil {
				var pn string
				if err := s.db.QueryRow("SELECT pn FROM whatsmeow_lid_map WHERE lid = ?", lidUser).Scan(&pn); err == nil && pn != "" {
					cleaned = pn
				}
			}
		}

		digits := cleanPhoneNumber(cleaned)
		if len(digits) >= 10 && len(digits) <= 18 {
			for _, v := range expandBrPhoneVariants(digits) {
				jidStr := v + "@s.whatsapp.net"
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
			candidateFiles = append(candidateFiles, safeAvatarSegment(rawTarget)+".jpg", sanitizeFilename(rawTarget)+".jpg")
			if parsed, err := types.ParseJID(rawTarget); err == nil {
				candidateJIDs = append(candidateJIDs, parsed)
			}
		}
	}

	// 1. Verifica se já existe em disco (/app/data/media/avatars/)
	for _, fname := range candidateFiles {
		fullPath := filepath.Join(avatarsDir, fname)
		if info, err := os.Stat(fullPath); err == nil && !info.IsDir() && info.Size() > 100 {
			w.Header().Set("Content-Type", "image/jpeg")
			w.Header().Set("Cache-Control", "public, max-age=86400")
			http.ServeFile(w, r, fullPath)
			return
		}
	}

	if len(candidateJIDs) == 0 {
		w.WriteHeader(http.StatusNoContent)
		return
	}

	primaryKey := candidateJIDs[0].String()
	if expVal, ok := s.avatarMissCache.Load(primaryKey); ok {
		if expTime, okCast := expVal.(time.Time); okCast && time.Now().Before(expTime) {
			w.WriteHeader(http.StatusNoContent)
			return
		}
	}

	sess := s.getOrRestoreSession(instanceID)
	sess.mu.RLock()
	client := sess.Client
	sess.mu.RUnlock()

	if client == nil || client.Store == nil || client.Store.ID == nil || !client.IsLoggedIn() {
		w.WriteHeader(http.StatusNoContent)
		return
	}

	ctx, cancel := context.WithTimeout(r.Context(), 6*time.Second)
	defer cancel()

	for _, targetJID := range candidateJIDs {
		picInfo, err := client.GetProfilePictureInfo(ctx, targetJID, &whatsmeow.GetProfilePictureParams{
			Preview: true,
		})
		if (err != nil || picInfo == nil || picInfo.URL == "") && err == nil {
			picInfo, _ = client.GetProfilePictureInfo(ctx, targetJID, &whatsmeow.GetProfilePictureParams{
				Preview: false,
			})
		}
		if picInfo != nil && picInfo.URL != "" {
			reqImg, reqErr := http.NewRequestWithContext(ctx, http.MethodGet, picInfo.URL, nil)
			if reqErr == nil {
				respImg, httpErr := http.DefaultClient.Do(reqImg)
				if httpErr == nil && respImg != nil {
					imgBytes, readErr := io.ReadAll(respImg.Body)
					_ = respImg.Body.Close()
					if readErr == nil && len(imgBytes) > 100 {
						outName := safeAvatarSegment(targetJID.String()) + ".jpg"
						outPath := filepath.Join(avatarsDir, outName)
						_ = os.WriteFile(outPath, imgBytes, 0644)
						w.Header().Set("Content-Type", "image/jpeg")
						w.Header().Set("Cache-Control", "public, max-age=86400")
						w.WriteHeader(http.StatusOK)
						_, _ = w.Write(imgBytes)
						return
					}
				}
			}
		}
	}

	// Cache negativo por 15 minutos quando o contato não possui foto pública
	s.avatarMissCache.Store(primaryKey, time.Now().Add(15*time.Minute))
	w.WriteHeader(http.StatusNoContent)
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
