package main

import (
	"context"
	"database/sql"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	waE2E "go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/store/sqlstore"
	"go.mau.fi/whatsmeow/types"
	waLog "go.mau.fi/whatsmeow/util/log"
	"google.golang.org/protobuf/proto"
)

func newTestGateway(t *testing.T) *GatewayServer {
	t.Helper()
	db, err := sql.Open("sqlite", "file::memory:?cache=shared&_pragma=foreign_keys(1)")
	if err != nil {
		t.Fatalf("falha ao abrir sqlite em memória: %v", err)
	}
	t.Cleanup(func() { _ = db.Close() })

	container := sqlstore.NewWithDB(db, "sqlite3", waLog.Noop)
	if err := container.Upgrade(context.Background()); err != nil {
		t.Fatalf("falha no upgrade sqlstore: %v", err)
	}
	_, _ = db.Exec(`CREATE TABLE IF NOT EXISTS instance_sessions (instance_id TEXT PRIMARY KEY, jid TEXT NOT NULL);`)

	return &GatewayServer{
		config: Config{
			Port:      "8085",
			DBDialect: "sqlite",
		},
		container: container,
		db:        db,
		logger:    waLog.Noop,
	}
}

func TestUnwrapAndContextExtraction(t *testing.T) {
	inner := &waE2E.Message{
		ExtendedTextMessage: &waE2E.ExtendedTextMessage{
			Text: proto.String("Olá @5511999990000 segue resposta"),
			ContextInfo: &waE2E.ContextInfo{
				StanzaID:     proto.String("3EB0QUOTE123"),
				Participant:  proto.String("5511988887777@s.whatsapp.net"),
				MentionedJID: []string{"5511999990000@s.whatsapp.net"},
				QuotedMessage: &waE2E.Message{
					Conversation: proto.String("Mensagem original citada"),
				},
			},
		},
	}
	wrapped := &waE2E.Message{
		EphemeralMessage: &waE2E.FutureProofMessage{
			Message: &waE2E.Message{
				ViewOnceMessageV2: &waE2E.FutureProofMessage{
					Message: inner,
				},
			},
		},
	}

	unwrapped := unwrapMessage(wrapped)
	txt, kind := extractPlainText(unwrapped)
	if txt != "Olá @5511999990000 segue resposta" || kind != "text" {
		t.Fatalf("esperado texto desembalado, obteve txt=%q kind=%q", txt, kind)
	}

	qID, qPart, qTxt, mentions := extractContextMetadata(unwrapped)
	if qID != "3EB0QUOTE123" || qPart != "5511988887777@s.whatsapp.net" || qTxt != "Mensagem original citada" {
		t.Fatalf("metadados de citação incorretos: id=%q part=%q txt=%q", qID, qPart, qTxt)
	}
	if len(mentions) != 1 || mentions[0] != "5511999990000@s.whatsapp.net" {
		t.Fatalf("menções incorretas: %v", mentions)
	}
}

func TestBuildContextInfoAndMentionNormalization(t *testing.T) {
	gw := newTestGateway(t)
	recipient := types.NewJID("5511977776666", types.DefaultUserServer)

	ci := gw.buildContextInfo(
		context.Background(),
		nil,
		recipient,
		"MSG_ORIG_99",
		"",
		"Texto anterior",
		[]string{"evogo:5511911112222", "5511911112222@s.whatsapp.net", "12345@lid"},
		false,
	)
	if ci == nil {
		t.Fatal("esperado ContextInfo preenchido")
	}
	if ci.GetStanzaID() != "MSG_ORIG_99" {
		t.Fatalf("stanzaID incorreto: %q", ci.GetStanzaID())
	}
	if ci.GetParticipant() != "5511977776666@s.whatsapp.net" {
		t.Fatalf("participant padrão DM incorreto: %q", ci.GetParticipant())
	}
	if len(ci.GetMentionedJID()) != 2 {
		t.Fatalf("deduplicação de menções falhou: %v", ci.GetMentionedJID())
	}
}

func TestStoreHelpersAndMuxStatus(t *testing.T) {
	gw := newTestGateway(t)
	gw.upsertInstanceSession("inst-abc", "5511900001111:12@s.whatsapp.net")

	if got := gw.lookupSavedJIDByInstanceID("inst-abc"); got != "5511900001111:12@s.whatsapp.net" {
		t.Fatalf("esperado JID salvo, obteve %q", got)
	}
	if gotInst := gw.lookupInstanceIDByDeviceJID("5511900001111:99@s.whatsapp.net", "5511900001111"); gotInst != "inst-abc" {
		t.Fatalf("lookup por usuário falhou: %q", gotInst)
	}

	mux := gw.buildMux()
	req := httptest.NewRequest(http.MethodGet, "/api/sessions/inst-abc/status", nil)
	rec := httptest.NewRecorder()
	mux.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("status HTTP inesperado: %d", rec.Code)
	}

	var payload map[string]any
	if err := json.Unmarshal(rec.Body.Bytes(), &payload); err != nil {
		t.Fatalf("json inválido: %v", err)
	}
	if payload["status"] != "disconnected" || payload["connected"] != false {
		t.Fatalf("payload inesperado para instância desconectada: %v", payload)
	}
}
