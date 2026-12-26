package main

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"testing"

	waCommon "go.mau.fi/whatsmeow/proto/waCommon"
	waCompanionReg "go.mau.fi/whatsmeow/proto/waCompanionReg"
	waE2E "go.mau.fi/whatsmeow/proto/waE2E"
	waHistorySync "go.mau.fi/whatsmeow/proto/waHistorySync"
	waWeb "go.mau.fi/whatsmeow/proto/waWeb"
	"go.mau.fi/whatsmeow/store"
	"go.mau.fi/whatsmeow/store/sqlstore"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	waLog "go.mau.fi/whatsmeow/util/log"
	"go.mau.fi/whatsmeow"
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
		[]string{"wpp:5511911112222", "5511911112222@s.whatsapp.net", "113624114811014:2@lid"},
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
	if got := normalizeMentionJIDString("113624114811014:2@lid"); got != "113624114811014@lid" {
		t.Fatalf("normalização @lid com device falhou: %q", got)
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

func TestHandleGetAvatarFullAndFallback(t *testing.T) {
	tmpDir := t.TempDir()
	t.Setenv("MEDIA_ROOT_DIR", tmpDir)

	avatarsDir := filepath.Join(tmpDir, "avatars")
	if err := os.MkdirAll(avatarsDir, 0755); err != nil {
		t.Fatalf("falha ao criar pasta avatars: %v", err)
	}

	gw := newTestGateway(t)
	gw.upsertInstanceSession("inst-av", "559985383744:1@s.whatsapp.net")
	mux := gw.buildMux()

	previewBytes := []byte("PREVIEW_JPEG_" + strings.Repeat("P", 160))
	fullBytes := []byte("FULLHD_JPEG_" + strings.Repeat("F", 220))
	baseName := safeAvatarSegment("559985383744@s.whatsapp.net")

	// 1. Apenas .jpg em disco e sessão desconectada: full=1 deve fazer fallback para .jpg
	if err := os.WriteFile(filepath.Join(avatarsDir, baseName+".jpg"), previewBytes, 0644); err != nil {
		t.Fatalf("erro ao gravar preview .jpg: %v", err)
	}

	reqFallback := httptest.NewRequest(
		http.MethodGet,
		"/api/sessions/inst-av/avatar?jid=559985383744@s.whatsapp.net&full=1",
		nil,
	)
	recFallback := httptest.NewRecorder()
	mux.ServeHTTP(recFallback, reqFallback)
	if recFallback.Code != http.StatusOK {
		t.Fatalf("esperado 200 no fallback de avatar full=1, obteve %d", recFallback.Code)
	}
	if string(recFallback.Body.Bytes()) != string(previewBytes) {
		t.Fatalf("esperado conteúdo do preview no fallback offline, obteve %d bytes", recFallback.Body.Len())
	}

	// 2. Com .full.jpg em disco: full=1 prioriza .full.jpg enquanto sem full entrega .jpg
	if err := os.WriteFile(filepath.Join(avatarsDir, baseName+".full.jpg"), fullBytes, 0644); err != nil {
		t.Fatalf("erro ao gravar .full.jpg: %v", err)
	}

	reqFull := httptest.NewRequest(
		http.MethodGet,
		"/api/sessions/inst-av/avatar?jid=559985383744&full=1",
		nil,
	)
	recFull := httptest.NewRecorder()
	mux.ServeHTTP(recFull, reqFull)
	if recFull.Code != http.StatusOK || string(recFull.Body.Bytes()) != string(fullBytes) {
		t.Fatalf("esperado 200 com .full.jpg em full=1, code=%d len=%d", recFull.Code, recFull.Body.Len())
	}

	reqThumb := httptest.NewRequest(
		http.MethodGet,
		"/api/sessions/inst-av/avatar?jid=559985383744",
		nil,
	)
	recThumb := httptest.NewRecorder()
	mux.ServeHTTP(recThumb, reqThumb)
	if recThumb.Code != http.StatusOK || string(recThumb.Body.Bytes()) != string(previewBytes) {
		t.Fatalf("esperado 200 com .jpg padrão sem full=1, code=%d len=%d", recThumb.Code, recThumb.Body.Len())
	}

	// 3. JID @lid sem telefone mapeado deve resolver como @lid (não @s.whatsapp.net)
	lidBytes := []byte("LID_AVATAR_" + strings.Repeat("L", 160))
	lidBase := safeAvatarSegment("999888777666@lid")
	if err := os.WriteFile(filepath.Join(avatarsDir, lidBase+".jpg"), lidBytes, 0644); err != nil {
		t.Fatalf("erro ao gravar avatar @lid: %v", err)
	}
	_, _, lidJIDs := gw.resolveAvatarCandidates("999888777666@lid")
	if len(lidJIDs) != 1 || lidJIDs[0].Server != types.HiddenUserServer {
		t.Fatalf("esperado JID @lid preservado em HiddenUserServer, obteve %+v", lidJIDs)
	}
	reqLID := httptest.NewRequest(
		http.MethodGet,
		"/api/sessions/inst-av/avatar?jid=999888777666@lid&full=1",
		nil,
	)
	recLID := httptest.NewRecorder()
	mux.ServeHTTP(recLID, reqLID)
	if recLID.Code != http.StatusOK || string(recLID.Body.Bytes()) != string(lidBytes) {
		t.Fatalf("esperado 200 no fallback de avatar @lid, code=%d", recLID.Code)
	}

	// 4. downloadProfilePictureBytes rejeita HTTP != 200 (evita envenenar cache com HTML 403/404)
	srv403 := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusForbidden)
		_, _ = w.Write([]byte(strings.Repeat("Error 403 Forbidden from CDN ", 10)))
	}))
	defer srv403.Close()
	if _, ok := downloadProfilePictureBytes(context.Background(), srv403.URL); ok {
		t.Fatal("esperado rejeição de download quando CDN retorna HTTP 403")
	}
	if safeAvatarSegment("..") != "unknown" || safeAvatarSegment(".") != "unknown" {
		t.Fatal("safeAvatarSegment deve bloquear '.' e '..'")
	}

	// 5. JID com sufixo de dispositivo (:14@s.whatsapp.net) deve normalizar para @s.whatsapp.net sem concatenar :14 no telefone
	_, adFiles, adJIDs := gw.resolveAvatarCandidates("559491234567:14@s.whatsapp.net")
	if len(adJIDs) == 0 || adJIDs[0].User != "559491234567" || adJIDs[0].Device != 0 {
		t.Fatalf("esperado normalização de AD JID para usuário 559491234567, obteve %+v (files=%v)", adJIDs, adFiles)
	}

	// 6. POST /api/sessions/{id}/config deve atualizar comportamento em memória sem exigir sessão conectada
	cfgBody := strings.NewReader(`{"always_online":true,"reject_calls":true,"reject_calls_message":"Recusada","auto_view_status":true,"ignore_groups":true}`)
	reqCfg := httptest.NewRequest(http.MethodPost, "/api/sessions/inst-av/config", cfgBody)
	recCfg := httptest.NewRecorder()
	mux.ServeHTTP(recCfg, reqCfg)
	if recCfg.Code != http.StatusOK {
		t.Fatalf("esperado 200 ao configurar comportamento da sessão, obteve %d (%s)", recCfg.Code, recCfg.Body.String())
	}
	beh := gw.getOrCreateSession("inst-av").getBehavior()
	if !beh.AlwaysOnline || !beh.RejectCalls || !beh.AutoViewStatus || !beh.IgnoreGroups || beh.RejectCallsMessage != "Recusada" {
		t.Fatalf("comportamento não foi persistido corretamente na sessão: %+v", beh)
	}

	// 7. buildMarkReadLastKey preenche Participant quando é grupo e há senderJID, mas não em DM
	grpJID := types.NewJID("12036304958", types.GroupServer)
	senderJID := types.NewJID("5594988887777", types.DefaultUserServer)
	senderJID.Device = 3
	grpKey := buildMarkReadLastKey(grpJID, senderJID, []types.MessageID{"MSG_G1", "MSG_G2"})
	if grpKey == nil || grpKey.GetID() != "MSG_G2" || grpKey.GetRemoteJID() != "12036304958@g.us" || grpKey.GetParticipant() != "5594988887777@s.whatsapp.net" {
		t.Fatalf("buildMarkReadLastKey de grupo incorreta: %+v", grpKey)
	}
	dmKey := buildMarkReadLastKey(types.NewJID("5594988887777", types.DefaultUserServer), senderJID, []types.MessageID{"MSG_DM1"})
	if dmKey == nil || dmKey.Participant != nil {
		t.Fatalf("buildMarkReadLastKey de DM não deve preencher Participant: %+v", dmKey)
	}

	// 8. extractMediaCaption não confunde nome de arquivo com legenda, e extractAlbumID lê MessageAssociation_MEDIA_ALBUM
	docSemLegenda := &waE2E.Message{
		DocumentMessage: &waE2E.DocumentMessage{
			FileName: proto.String("orcamento_obra.pdf"),
		},
	}
	if capDocEmpty := extractMediaCaption(docSemLegenda); capDocEmpty != "" {
		t.Fatalf("documento sem legenda deve retornar caption vazia, obteve %q", capDocEmpty)
	}
	txtDoc, typeDoc := extractPlainText(docSemLegenda)
	if txtDoc != "orcamento_obra.pdf" || typeDoc != "document" {
		t.Fatalf("extractPlainText esperado filename 'orcamento_obra.pdf', obteve %q (%s)", txtDoc, typeDoc)
	}

	docComLegenda := &waE2E.Message{
		DocumentMessage: &waE2E.DocumentMessage{
			FileName: proto.String("orcamento_obra.pdf"),
			Caption:  proto.String("  Segue contrato assinado  "),
		},
	}
	if capDoc := extractMediaCaption(docComLegenda); capDoc != "Segue contrato assinado" {
		t.Fatalf("esperado caption 'Segue contrato assinado', obteve %q", capDoc)
	}

	assocType := waE2E.MessageAssociation_MEDIA_ALBUM
	imgChild := &waE2E.Message{
		ImageMessage: &waE2E.ImageMessage{
			Caption: proto.String("Fotos da obra"),
		},
	}
	rawAlbumWrapped := &waE2E.Message{
		MessageContextInfo: &waE2E.MessageContextInfo{
			MessageAssociation: &waE2E.MessageAssociation{
				AssociationType: &assocType,
				ParentMessageKey: &waCommon.MessageKey{
					ID: proto.String("ALBUM_PARENT_123"),
				},
			},
		},
		AssociatedChildMessage: &waE2E.FutureProofMessage{
			Message: imgChild,
		},
	}
	unwrappedImg := unwrapMessage(rawAlbumWrapped)
	if aid := extractAlbumID(rawAlbumWrapped, unwrappedImg); aid != "ALBUM_PARENT_123" {
		t.Fatalf("esperado album_id 'ALBUM_PARENT_123', obteve %q", aid)
	}
	if capImg := extractMediaCaption(unwrappedImg); capImg != "Fotos da obra" {
		t.Fatalf("esperado caption 'Fotos da obra' na imagem do álbum, obteve %q", capImg)
	}
}

func TestSelfQuoteParticipantAndGroupRenameValidation(t *testing.T) {
	gw := newTestGateway(t)
	groupJID := types.NewJID("120363049581111", types.GroupServer)

	ciSelf := gw.buildContextInfo(
		context.Background(),
		nil,
		groupJID,
		"3EB0SELFQUOTE",
		"self",
		"Minha mensagem anterior",
		nil,
		false,
	)
	if ciSelf == nil || ciSelf.GetStanzaID() != "3EB0SELFQUOTE" {
		t.Fatalf("esperado ContextInfo válido para citação própria")
	}
	if ciSelf.GetParticipant() != "" {
		t.Fatalf("não deve emitir participante sintético quando cliente não tem Store.ID, obteve %q", ciSelf.GetParticipant())
	}

	ciSoftforge := gw.buildContextInfo(
		context.Background(),
		nil,
		groupJID,
		"3EB0SFQUOTE",
		"operator@softforge",
		"Outra mensagem",
		nil,
		false,
	)
	if ciSoftforge == nil || ciSoftforge.GetParticipant() != "" {
		t.Fatalf("não deve emitir operator@softforge no ContextInfo, obteve %v", ciSoftforge)
	}

	mux := gw.buildMux()

	reqBadJID := httptest.NewRequest(
		http.MethodPatch,
		"/api/sessions/inst-abc/groups/5511999998888@s.whatsapp.net",
		strings.NewReader(`{"subject":"Novo Nome"}`),
	)
	recBadJID := httptest.NewRecorder()
	mux.ServeHTTP(recBadJID, reqBadJID)
	if recBadJID.Code != http.StatusBadRequest {
		t.Fatalf("esperado 400 para JID não-grupo, obteve %d", recBadJID.Code)
	}

	reqEmptySubject := httptest.NewRequest(
		http.MethodPatch,
		"/api/sessions/inst-abc/groups/120363049581111@g.us",
		strings.NewReader(`{"subject":"   "}`),
	)
	recEmptySubject := httptest.NewRecorder()
	mux.ServeHTTP(recEmptySubject, reqEmptySubject)
	if recEmptySubject.Code != http.StatusBadRequest {
		t.Fatalf("esperado 400 para nome vazio do grupo, obteve %d", recEmptySubject.Code)
	}
}

func TestFormatWhatsAppContactMessageVCard(t *testing.T) {
	singleMobile := &waE2E.Message{
		ContactMessage: &waE2E.ContactMessage{
			DisplayName: proto.String("Maria Silva"),
			Vcard: proto.String(
				"BEGIN:VCARD\nVERSION:3.0\nFN:Maria Silva\nTEL;type=CELL;waid=5531999887766:+55 31 99988-7766\nEND:VCARD",
			),
		},
	}
	gotMobile := formatWhatsAppContactMessage(singleMobile)
	wantMobile := "*Nome:* Maria Silva\n*Tel.:* 31 9 9988-7766"
	if gotMobile != wantMobile {
		t.Fatalf("carimbo celular divergente:\nwant: %q\ngot:  %q", wantMobile, gotMobile)
	}

	landlineNoWaid := &waE2E.Message{
		ContactMessage: &waE2E.ContactMessage{
			DisplayName: proto.String("Matriz BH"),
			Vcard: proto.String(
				"BEGIN:VCARD\nVERSION:3.0\nitem1.TEL:+55 (31) 3344-5566\nEND:VCARD",
			),
		},
	}
	gotLandline := formatWhatsAppContactMessage(landlineNoWaid)
	wantLandline := "*Nome:* Matriz BH\n*Tel.:* 31 3344-5566"
	if gotLandline != wantLandline {
		t.Fatalf("carimbo fixo divergente:\nwant: %q\ngot:  %q", wantLandline, gotLandline)
	}

	multiContacts := &waE2E.Message{
		ContactsArrayMessage: &waE2E.ContactsArrayMessage{
			Contacts: []*waE2E.ContactMessage{
				singleMobile.GetContactMessage(),
				landlineNoWaid.GetContactMessage(),
			},
		},
	}
	gotMulti := formatWhatsAppContactMessage(multiContacts)
	wantMulti := wantMobile + "\n\n" + wantLandline
	if gotMulti != wantMulti {
		t.Fatalf("carimbo múltiplo divergente:\nwant: %q\ngot:  %q", wantMulti, gotMulti)
	}
}

func TestResolveOutboundMediaMetaPreservesExtensionsAndPDF(t *testing.T) {
	// 1. PDF com filename e sem mimetype (causa clássica de envio como BIN)
	fname, mime := resolveOutboundMediaMeta("document", "contrato_obra.pdf", "", false, []byte("%PDF-1.7\n"))
	if fname != "contrato_obra.pdf" || mime != "application/pdf" {
		t.Fatalf("PDF sem mime esperava (contrato_obra.pdf, application/pdf), obteve (%q, %q)", fname, mime)
	}

	// 2. PDF enviado como application/octet-stream pelo remetente
	fnameBinMime, mimeBinMime := resolveOutboundMediaMeta("document", "orcamento.pdf", "application/octet-stream", false, []byte("%PDF-1.4\n"))
	if fnameBinMime != "orcamento.pdf" || mimeBinMime != "application/pdf" {
		t.Fatalf("PDF octet-stream esperava (orcamento.pdf, application/pdf), obteve (%q, %q)", fnameBinMime, mimeBinMime)
	}

	// 3. PDF sem extensão no filename detectado por magic bytes %PDF-
	fnameNoExt, mimeNoExt := resolveOutboundMediaMeta("document", "documento_anexo", "", false, []byte("%PDF-1.7\n1 0 obj"))
	if fnameNoExt != "documento_anexo.pdf" || mimeNoExt != "application/pdf" {
		t.Fatalf("PDF sem extensão esperava (documento_anexo.pdf, application/pdf), obteve (%q, %q)", fnameNoExt, mimeNoExt)
	}

	// 4. Arquivo terminado em .bin cujo conteúdo real é PDF -> corrige para .pdf
	fnameDotBin, mimeDotBin := resolveOutboundMediaMeta("document", "relatorio.bin", "", false, []byte("%PDF-1.5\n"))
	if fnameDotBin != "relatorio.pdf" || mimeDotBin != "application/pdf" {
		t.Fatalf(".bin com PDF real esperava (relatorio.pdf, application/pdf), obteve (%q, %q)", fnameDotBin, mimeDotBin)
	}

	// 5. Demais formatos corporativos e engenharia (XLSX, DOCX, ZIP, RAR, CSV, DWG)
	cases := []struct {
		name     string
		wantMime string
	}{
		{"medicao.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
		{"proposta.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
		{"projeto.zip", "application/zip"},
		{"pacote.rar", "application/vnd.rar"},
		{"planilha.csv", "text/csv"},
		{"planta_baixa.dwg", "application/acad"},
	}
	for _, tc := range cases {
		gotName, gotMime := resolveOutboundMediaMeta("document", tc.name, "", false, []byte{0x01, 0x02})
		if gotName != tc.name || gotMime != tc.wantMime {
			t.Fatalf("caso %s esperava (%q, %q), obteve (%q, %q)", tc.name, tc.name, tc.wantMime, gotName, gotMime)
		}
	}
}

func TestCheckWhatsAppAndGroupManagementValidation(t *testing.T) {
	if got := normalizePhoneForWhatsAppCheck("(31) 99988-7766"); got != "+5531999887766" {
		t.Fatalf("esperado +5531999887766, obteve %q", got)
	}
	if got := normalizePhoneForWhatsAppCheck("(55) 99988-7766"); got != "+5555999887766" {
		t.Fatalf("esperado +5555999887766 para DDD 55, obteve %q", got)
	}
	if got := normalizePhoneForWhatsAppCheck("+14155552671"); got != "+14155552671" {
		t.Fatalf("esperado +14155552671, obteve %q", got)
	}
	if got := normalizePhoneForWhatsAppCheck("123"); got != "" {
		t.Fatalf("esperado string vazia para número curto, obteve %q", got)
	}

	gw := newTestGateway(t)
	mux := gw.buildMux()

	reqEmptyCheck := httptest.NewRequest(
		http.MethodPost,
		"/api/sessions/inst-abc/check-whatsapp",
		strings.NewReader(`{"phones":[]}`),
	)
	recEmptyCheck := httptest.NewRecorder()
	mux.ServeHTTP(recEmptyCheck, reqEmptyCheck)
	if recEmptyCheck.Code != http.StatusBadRequest {
		t.Fatalf("check-whatsapp vazio esperava 400, obteve %d", recEmptyCheck.Code)
	}

	reqValidCheckDisconnected := httptest.NewRequest(
		http.MethodPost,
		"/api/sessions/inst-abc/check-whatsapp",
		strings.NewReader(`{"phones":["31999887766"]}`),
	)
	recValidCheckDisconnected := httptest.NewRecorder()
	mux.ServeHTTP(recValidCheckDisconnected, reqValidCheckDisconnected)
	if recValidCheckDisconnected.Code != http.StatusServiceUnavailable {
		t.Fatalf("check-whatsapp desconectado esperava 503, obteve %d", recValidCheckDisconnected.Code)
	}

	reqCreateEmptyParts := httptest.NewRequest(
		http.MethodPost,
		"/api/sessions/inst-abc/groups",
		strings.NewReader(`{"subject":"Projeto Alpha","participants":[]}`),
	)
	recCreateEmptyParts := httptest.NewRecorder()
	mux.ServeHTTP(recCreateEmptyParts, reqCreateEmptyParts)
	if recCreateEmptyParts.Code != http.StatusBadRequest {
		t.Fatalf("create-group sem participantes esperava 400, obteve %d", recCreateEmptyParts.Code)
	}

	reqCreateGroupAsParticipant := httptest.NewRequest(
		http.MethodPost,
		"/api/sessions/inst-abc/groups",
		strings.NewReader(`{"subject":"Projeto Alpha","participants":["120363049581111@g.us"]}`),
	)
	recCreateGroupAsParticipant := httptest.NewRecorder()
	mux.ServeHTTP(recCreateGroupAsParticipant, reqCreateGroupAsParticipant)
	if recCreateGroupAsParticipant.Code != http.StatusBadRequest {
		t.Fatalf("create-group com JID de grupo esperava 400, obteve %d", recCreateGroupAsParticipant.Code)
	}

	reqAddBadGroup := httptest.NewRequest(
		http.MethodPost,
		"/api/sessions/inst-abc/groups/5511999998888@s.whatsapp.net/participants",
		strings.NewReader(`{"participants":["5531999887766@s.whatsapp.net"]}`),
	)
	recAddBadGroup := httptest.NewRecorder()
	mux.ServeHTTP(recAddBadGroup, reqAddBadGroup)
	if recAddBadGroup.Code != http.StatusBadRequest {
		t.Fatalf("add-participants em JID não-grupo esperava 400, obteve %d", recAddBadGroup.Code)
	}

	reqAddValidDisconnected := httptest.NewRequest(
		http.MethodPost,
		"/api/sessions/inst-abc/groups/120363049581111@g.us/participants",
		strings.NewReader(`{"participants":["5531999887766@s.whatsapp.net"]}`),
	)
	recAddValidDisconnected := httptest.NewRecorder()
	mux.ServeHTTP(recAddValidDisconnected, reqAddValidDisconnected)
	if recAddValidDisconnected.Code != http.StatusServiceUnavailable {
		t.Fatalf("add-participants desconectado esperava 503, obteve %d", recAddValidDisconnected.Code)
	}
}

func TestDownloadRawMediaRequestAndMediaRetryWaiterDispatch(t *testing.T) {
	rawPayload := `{
		"direct_path": "/v/t62.7118-24/abc",
		"media_key": "dGVzdGtleQ==",
		"media_type": "image",
		"chat_jid": "120363000000000103@g.us",
		"sender_jid": "196297336299678@lid",
		"message_id": "4A67AAD1AC2B931A0664",
		"is_from_me": false,
		"allow_media_retry": true
	}`
	var req DownloadRawMediaRequest
	if err := json.Unmarshal([]byte(rawPayload), &req); err != nil {
		t.Fatalf("falha ao deserializar DownloadRawMediaRequest: %v", err)
	}
	if !req.AllowMediaRetry || req.MessageID != "4A67AAD1AC2B931A0664" || req.ChatJID != "120363000000000103@g.us" || req.SenderJID != "196297336299678@lid" {
		t.Fatalf("campos de MediaRetry incorretos após unmarshal: %+v", req)
	}

	gw := newTestGateway(t)
	ch := make(chan *events.MediaRetry, 1)
	gw.mediaRetryWaiters.Store("MSG_RETRY_01", ch)
	defer gw.mediaRetryWaiters.Delete("MSG_RETRY_01")

	evt := &events.MediaRetry{
		MessageID: types.MessageID("MSG_RETRY_01"),
		FromMe:    false,
	}
	gw.dispatchMediaRetryEvent(evt)

	select {
	case got := <-ch:
		if got == nil || string(got.MessageID) != "MSG_RETRY_01" {
			t.Fatalf("evento MediaRetry incorreto: %+v", got)
		}
	default:
		t.Fatal("esperado recebimento do evento MediaRetry no canal waiter")
	}

	// Evento sem waiter não deve bloquear nem gerar panic
	gw.dispatchMediaRetryEvent(&events.MediaRetry{MessageID: types.MessageID("MSG_UNKNOWN")})
	gw.dispatchMediaRetryEvent(nil)
}

func TestIsAnimatedWebP(t *testing.T) {
	staticWebP := []byte("RIFF\x1a\x00\x00\x00WEBPVP8 \x0e\x00\x00\x000\x01\x00\x9d\x01*\x01\x00\x01\x00\x02\x004%\xa4\x00")
	if isAnimatedWebP(staticWebP) {
		t.Fatal("WebP estático não deve ser detectado como animado")
	}

	animWebP := []byte("RIFF\x20\x00\x00\x00WEBPVP8X\x0a\x00\x00\x00\x02\x00\x00\x00\x00\x00\x00\x00\x00\x00ANIM\x06\x00\x00\x00\x00\x00\x00\x00\x00\x00")
	if !isAnimatedWebP(animWebP) {
		t.Fatal("WebP com chunk ANIM deveria ser detectado como animado")
	}

	if isAnimatedWebP([]byte("not-a-webp")) {
		t.Fatal("Buffer inválido não deve ser detectado como WebP animado")
	}
}

func TestResolveGroupPermissionMetaAndSendErrorClassification(t *testing.T) {
	gw := newTestGateway(t)
	idJID := types.NewJID("559985383744", types.DefaultUserServer)
	lidJID := types.NewJID("113624114811014", types.HiddenUserServer)
	client := &whatsmeow.Client{
		Store: &store.Device{
			ID:  &idJID,
			LID: lidJID,
		},
	}

	gAnnounceMember := &types.GroupInfo{
		GroupAnnounce: types.GroupAnnounce{IsAnnounce: true},
		Participants: []types.GroupParticipant{
			{JID: types.NewJID("559999990001", types.DefaultUserServer), IsAdmin: true},
			{JID: lidJID, IsAdmin: false, IsSuperAdmin: false},
		},
	}
	isAnn, isAdm, isPart := gw.resolveGroupPermissionMeta(client, gAnnounceMember)
	if !isAnn || isAdm || !isPart {
		t.Fatalf("membro em grupo announce esperava (true, false, true), obteve (%v, %v, %v)", isAnn, isAdm, isPart)
	}

	gAnnounceAdmin := &types.GroupInfo{
		GroupAnnounce: types.GroupAnnounce{IsAnnounce: true},
		Participants: []types.GroupParticipant{
			{JID: idJID, IsAdmin: true, IsSuperAdmin: false},
		},
	}
	isAnn, isAdm, isPart = gw.resolveGroupPermissionMeta(client, gAnnounceAdmin)
	if !isAnn || !isAdm || !isPart {
		t.Fatalf("admin em grupo announce esperava (true, true, true), obteve (%v, %v, %v)", isAnn, isAdm, isPart)
	}

	gAnnounceSuperAdmin := &types.GroupInfo{
		GroupAnnounce: types.GroupAnnounce{IsAnnounce: true},
		Participants: []types.GroupParticipant{
			{JID: lidJID, IsAdmin: false, IsSuperAdmin: true},
		},
	}
	isAnn, isAdm, isPart = gw.resolveGroupPermissionMeta(client, gAnnounceSuperAdmin)
	if !isAnn || !isAdm || !isPart {
		t.Fatalf("super-admin em grupo announce esperava (true, true, true), obteve (%v, %v, %v)", isAnn, isAdm, isPart)
	}

	gOpen := &types.GroupInfo{
		GroupAnnounce: types.GroupAnnounce{IsAnnounce: false},
		Participants: []types.GroupParticipant{
			{JID: idJID, IsAdmin: false},
		},
	}
	isAnn, isAdm, isPart = gw.resolveGroupPermissionMeta(client, gOpen)
	if isAnn || isAdm || !isPart {
		t.Fatalf("membro em grupo aberto esperava (false, false, true), obteve (%v, %v, %v)", isAnn, isAdm, isPart)
	}

	gNotMember := &types.GroupInfo{
		GroupAnnounce: types.GroupAnnounce{IsAnnounce: true},
		Participants: []types.GroupParticipant{
			{JID: types.NewJID("559999990001", types.DefaultUserServer), IsAdmin: true},
		},
	}
	isAnn, isAdm, isPart = gw.resolveGroupPermissionMeta(client, gNotMember)
	if !isAnn || isAdm || isPart {
		t.Fatalf("instância fora do grupo esperava (true, false, false), obteve (%v, %v, %v)", isAnn, isAdm, isPart)
	}

	if !gw.isOwnJIDMatch(client, lidJID) {
		t.Fatal("esperado isOwnJIDMatch verdadeiro para ownLID")
	}
	if gw.isOwnJIDMatch(client, types.NewJID("5511999990000", types.DefaultUserServer)) {
		t.Fatal("esperado isOwnJIDMatch falso para terceiro")
	}

	if code, _, ok := classifyGroupSendError(fmt.Errorf("server returned 403 forbidden")); !ok || code != "admins_only" {
		t.Fatalf("erro 403 deveria classificar admins_only, obteve (%q, %v)", code, ok)
	}
	if code, _, ok := classifyGroupSendError(fmt.Errorf("not-in-group (404)")); !ok || code != "not_participant" {
		t.Fatalf("erro not-in-group deveria classificar not_participant, obteve (%q, %v)", code, ok)
	}
	if _, _, ok := classifyGroupSendError(fmt.Errorf("timeout exceeded")); ok {
		t.Fatal("erro genérico de rede não deve ser classificado como forbidden")
	}
}


func TestEnsureMediaDirAppliesConfiguredOwner(t *testing.T) {
	root := t.TempDir()
	existing := filepath.Join(root, "inst-antiga")
	if err := os.MkdirAll(existing, 0755); err != nil {
		t.Fatal(err)
	}

	// Sem configuração: só cria a pasta, sem chown
	t.Setenv("MEDIA_OWNER_UID", "")
	t.Setenv("MEDIA_OWNER_GID", "")
	if _, _, ok := mediaDirOwner(); ok {
		t.Fatal("dono não deveria estar configurado")
	}
	ensureMediaDir(filepath.Join(root, "sem-dono"))
	if info, err := os.Stat(filepath.Join(root, "sem-dono")); err != nil || !info.IsDir() {
		t.Fatalf("pasta não criada: %v", err)
	}

	// Com configuração (uid/gid do próprio processo, permitido sem root)
	uid, gid := os.Getuid(), os.Getgid()
	t.Setenv("MEDIA_OWNER_UID", strconv.Itoa(uid))
	t.Setenv("MEDIA_OWNER_GID", strconv.Itoa(gid))
	nova := filepath.Join(root, "inst-nova")
	ensureMediaDir(nova)
	applyMediaOwnerToExistingDirs(root)
	for _, dir := range []string{nova, existing} {
		info, err := os.Stat(dir)
		if err != nil {
			t.Fatal(err)
		}
		st := info.Sys().(*syscall.Stat_t)
		if int(st.Uid) != uid || int(st.Gid) != gid {
			t.Fatalf("%s com dono %d:%d, esperado %d:%d", dir, st.Uid, st.Gid, uid, gid)
		}
	}

	t.Setenv("MEDIA_OWNER_UID", "abc")
	if _, _, ok := mediaDirOwner(); ok {
		t.Fatal("uid inválido não deveria ser aceito")
	}
}
