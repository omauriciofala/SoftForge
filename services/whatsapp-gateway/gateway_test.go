package main

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"testing"

	waCommon "go.mau.fi/whatsmeow/proto/waCommon"
	waCompanionReg "go.mau.fi/whatsmeow/proto/waCompanionReg"
	waE2E "go.mau.fi/whatsmeow/proto/waE2E"
	waHistorySync "go.mau.fi/whatsmeow/proto/waHistorySync"
	waWeb "go.mau.fi/whatsmeow/proto/waWeb"
	"go.mau.fi/whatsmeow/store"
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
		[]string{"wpp:5511911112222", "5511911112222@s.whatsapp.net", "12345@lid"},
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

	reqList := httptest.NewRequest(http.MethodGet, "/api/sessions", nil)
	recList := httptest.NewRecorder()
	mux.ServeHTTP(recList, reqList)
	if recList.Code != http.StatusOK {
		t.Fatalf("status HTTP inesperado em GET /api/sessions: %d", recList.Code)
	}
	var listPayload map[string]any
	if err := json.Unmarshal(recList.Body.Bytes(), &listPayload); err != nil {
		t.Fatalf("json inválido em GET /api/sessions: %v", err)
	}
	sessionsMap, ok := listPayload["sessions"].(map[string]any)
	if !ok {
		t.Fatalf("campo 'sessions' ausente: %v", listPayload)
	}
	instEntry, ok := sessionsMap["inst-abc"].(map[string]any)
	if !ok || instEntry["logged_in"] != false || instEntry["status"] != "disconnected" {
		t.Fatalf("reconciliação de sessão não pareada incorreta: %v", instEntry)
	}
}

func TestConfigureWhatsmeowDevicePropsFullSync(t *testing.T) {
	configureWhatsmeowDeviceProps()
	if !store.DeviceProps.GetRequireFullSync() {
		t.Fatal("esperado RequireFullSync = true")
	}
	if store.DeviceProps.GetOs() != "SoftForge" {
		t.Fatalf("esperado Os = SoftForge, obteve %q", store.DeviceProps.GetOs())
	}
	if store.DeviceProps.GetPlatformType() != waCompanionReg.DeviceProps_DESKTOP {
		t.Fatalf("esperado PlatformType = DESKTOP, obteve %v", store.DeviceProps.GetPlatformType())
	}
	cfg := store.DeviceProps.GetHistorySyncConfig()
	if cfg == nil || cfg.GetFullSyncDaysLimit() != 3650 || !cfg.GetSupportGroupHistory() || !cfg.GetOnDemandReady() {
		t.Fatalf("HistorySyncConfig incompleto: %+v", cfg)
	}
}

func TestHistorySyncNoTruncationChronologicalLIDAndVideoRule(t *testing.T) {
	gw := newTestGateway(t)
	sess := &InstanceSession{InstanceID: "inst-hist"}

	// 125 mensagens enviadas em ordem decrescente (mais nova primeiro) para validar:
	// (a) ausência do truncamento antigo de 50 msgs;
	// (b) ordenação ascendente (mais antiga -> mais recente);
	// (c) fatiamento em chunks de até 100 msgs.
	var msgs []*waHistorySync.HistorySyncMsg
	for i := 125; i >= 1; i-- {
		msgs = append(msgs, &waHistorySync.HistorySyncMsg{
			Message: &waWeb.WebMessageInfo{
				Key: &waCommon.MessageKey{
					ID:     proto.String(fmt.Sprintf("MSG_%03d", i)),
					FromMe: proto.Bool(i%2 == 0),
				},
				MessageTimestamp: proto.Uint64(uint64(1700000000 + i)),
				Message: &waE2E.Message{
					Conversation: proto.String(fmt.Sprintf("Mensagem histórica #%d", i)),
				},
			},
		})
	}

	// Vídeo grande (> 15 MB) deve reter raw_media_info sem download automático,
	// enquanto vídeo <= 15 MB habilita downloadable.
	bigVidSpec := extractHistoryMediaSpec(&waE2E.Message{
		VideoMessage: &waE2E.VideoMessage{
			Caption:    proto.String("Vídeo grande"),
			Mimetype:   proto.String("video/mp4"),
			DirectPath: proto.String("/v/t62.7161-24/big.enc"),
			MediaKey:   []byte("0123456789abcdef0123456789abcdef"),
			FileLength: proto.Uint64(25 * 1024 * 1024),
		},
	}, "VID_BIG")
	if bigVidSpec == nil || bigVidSpec.downloadable != nil || bigVidSpec.rawMediaInfo["direct_path"] == "" {
		t.Fatalf("vídeo > 15MB deveria desativar auto-download mantendo raw_media_info: %+v", bigVidSpec)
	}

	smallVidSpec := extractHistoryMediaSpec(&waE2E.Message{
		VideoMessage: &waE2E.VideoMessage{
			Caption:    proto.String("Vídeo curto"),
			Mimetype:   proto.String("video/mp4"),
			DirectPath: proto.String("/v/t62.7161-24/small.enc"),
			MediaKey:   []byte("0123456789abcdef0123456789abcdef"),
			FileLength: proto.Uint64(5 * 1024 * 1024),
		},
	}, "VID_SMALL")
	if smallVidSpec == nil || smallVidSpec.downloadable == nil {
		t.Fatalf("vídeo <= 15MB deveria habilitar auto-download: %+v", smallVidSpec)
	}

	data := &waHistorySync.HistorySync{
		Conversations: []*waHistorySync.Conversation{
			{
				ID:       proto.String("111222333444@lid"),
				PnJID:    proto.String("559985383744@s.whatsapp.net"),
				Name:     proto.String("Cliente LID Mapeado"),
				Messages: msgs,
			},
			{
				ID:   proto.String("999888777666@lid"),
				Name: proto.String("Cliente LID Puro"),
				Messages: []*waHistorySync.HistorySyncMsg{
					{
						Message: &waWeb.WebMessageInfo{
							Key:              &waCommon.MessageKey{ID: proto.String("LID_ONLY_1")},
							MessageTimestamp: proto.Uint64(1700000999),
							Message:          &waE2E.Message{Conversation: proto.String("Oi via LID puro")},
						},
					},
				},
			},
		},
	}

	convs, groups := gw.buildHistorySyncPayloads(sess, data)
	if len(groups) != 0 {
		t.Fatalf("esperado 0 grupos, obteve %d", len(groups))
	}
	// 125 mensagens = 3 chunks (50 + 50 + 25) + 1 conversa LID pura = 4 chunks
	if len(convs) != 4 {
		t.Fatalf("esperado 4 chunks de conversas (50 + 50 + 25 + 1), obteve %d", len(convs))
	}
	if convs[0]["phone"] != "559985383744" {
		t.Fatalf("esperado PnJID resolvido para 559985383744, obteve %v", convs[0]["phone"])
	}
	chunk1 := convs[0]["messages"].([]map[string]any)
	chunk2 := convs[1]["messages"].([]map[string]any)
	chunk3 := convs[2]["messages"].([]map[string]any)
	if len(chunk1)+len(chunk2)+len(chunk3) != 125 {
		t.Fatalf("nenhuma mensagem pode ser truncada: esperado 125, obteve %d", len(chunk1)+len(chunk2)+len(chunk3))
	}
	if chunk1[0]["message_id"] != "MSG_001" || chunk3[len(chunk3)-1]["message_id"] != "MSG_125" {
		t.Fatalf("ordenação cronológica falhou: first=%v last=%v", chunk1[0]["message_id"], chunk3[len(chunk3)-1]["message_id"])
	}
	if convs[3]["phone"] != "999888777666@lid" {
		t.Fatalf("conversa LID sem PnJID deveria preservar identificador @lid, obteve %v", convs[3]["phone"])
	}
}
