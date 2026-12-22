package main

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/appstate"
	waCommon "go.mau.fi/whatsmeow/proto/waCommon"
	waE2E "go.mau.fi/whatsmeow/proto/waE2E"
	waMmsRetry "go.mau.fi/whatsmeow/proto/waMmsRetry"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	"google.golang.org/protobuf/proto"
)

func stripChannelTargetPrefix(raw string) string {
	cleaned := strings.TrimSpace(raw)
	for {
		idx := strings.IndexByte(cleaned, ':')
		if idx <= 0 {
			break
		}
		head := cleaned[:idx]
		first := head[0]
		isAlpha := (first >= 'a' && first <= 'z') || (first >= 'A' && first <= 'Z')
		if isAlpha && !strings.ContainsRune(head, '@') {
			cleaned = strings.TrimSpace(cleaned[idx+1:])
		} else {
			break
		}
	}
	return cleaned
}

func (s *GatewayServer) parseRecipientTarget(raw string) (types.JID, error) {
	cleaned := stripChannelTargetPrefix(raw)
	if cleaned == "" {
		return types.EmptyJID, fmt.Errorf("destinatário vazio")
	}
	if strings.Contains(cleaned, "@") {
		return types.ParseJID(cleaned)
	}
	digitsOnly := cleanPhoneNumber(cleaned)
	if digitsOnly == "" {
		return types.EmptyJID, fmt.Errorf("destinatário sem dígitos válidos")
	}
	if pn := s.lookupPNFromLID(digitsOnly); pn != "" {
		return types.NewJID(digitsOnly, types.HiddenUserServer), nil
	}
	if len(digitsOnly) >= 14 && !strings.HasPrefix(digitsOnly, "55") {
		return types.NewJID(digitsOnly, types.HiddenUserServer), nil
	}
	return types.NewJID(digitsOnly, types.DefaultUserServer), nil
}

func normalizeMentionJIDString(raw string) string {
	clean := stripChannelTargetPrefix(raw)
	if clean == "" {
		return ""
	}
	if strings.HasSuffix(strings.ToLower(clean), "@lid") {
		userPart := strings.Split(strings.Split(clean, "@")[0], ":")[0]
		userPart = strings.TrimSpace(userPart)
		if userPart != "" {
			return userPart + "@lid"
		}
		return ""
	}
	if strings.Contains(clean, "@") {
		userPart := strings.Split(strings.Split(clean, "@")[0], ":")[0]
		digits := cleanPhoneNumber(userPart)
		if len(digits) >= 8 {
			return digits + "@s.whatsapp.net"
		}
		return ""
	}
	digits := cleanPhoneNumber(clean)
	if len(digits) >= 8 {
		return digits + "@s.whatsapp.net"
	}
	return ""
}

func (s *GatewayServer) buildContextInfo(
	ctx context.Context,
	client *whatsmeow.Client,
	recipientJID types.JID,
	quotedMessageID string,
	quotedParticipant string,
	quotedText string,
	mentionedJIDs []string,
	mentionAll bool,
) *waE2E.ContextInfo {
	qID := strings.TrimSpace(quotedMessageID)
	qPart := strings.TrimSpace(quotedParticipant)

	mentionSet := make(map[string]struct{})
	var finalMentions []string
	for _, m := range mentionedJIDs {
		norm := normalizeMentionJIDString(m)
		if norm != "" {
			if _, exists := mentionSet[norm]; !exists {
				mentionSet[norm] = struct{}{}
				finalMentions = append(finalMentions, norm)
			}
		}
	}

	if mentionAll && recipientJID.Server == types.GroupServer && client != nil {
		gCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
		gInfo, err := client.GetGroupInfo(gCtx, recipientJID)
		cancel()
		if err == nil && gInfo != nil {
			for _, p := range gInfo.Participants {
				pStr := p.JID.ToNonAD().String()
				if pStr != "" {
					if _, exists := mentionSet[pStr]; !exists {
						mentionSet[pStr] = struct{}{}
						finalMentions = append(finalMentions, pStr)
					}
				}
			}
		}
	}

	if qID == "" && len(finalMentions) == 0 {
		return nil
	}

	ci := &waE2E.ContextInfo{}
	if len(finalMentions) > 0 {
		ci.MentionedJID = finalMentions
	}
	if qID != "" {
		ci.StanzaID = proto.String(qID)
		lowerPart := strings.ToLower(qPart)
		if lowerPart == "self" || lowerPart == "me" || strings.HasSuffix(lowerPart, "@softforge") {
			if client != nil && client.Store != nil && client.Store.ID != nil {
				ci.Participant = proto.String(client.Store.ID.ToNonAD().String())
			}
		} else if qPart != "" {
			normPart := normalizeMentionJIDString(qPart)
			if normPart == "" && strings.Contains(qPart, "@") {
				normPart = qPart
			}
			if normPart != "" {
				ci.Participant = proto.String(normPart)
			}
		} else if recipientJID.Server != types.GroupServer {
			ci.Participant = proto.String(recipientJID.ToNonAD().String())
		}
		ci.QuotedMessage = &waE2E.Message{
			Conversation: proto.String(quotedText),
		}
	}
	return ci
}

// POST /api/sessions/{id}/reconnect — Reconecta o WebSocket sem fazer logout
func (s *GatewayServer) handleReconnectSession(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	if instanceID == "" {
		respondError(w, http.StatusBadRequest, "ID da instância ausente")
		return
	}

	sess := s.getOrRestoreSession(instanceID)
	sess.mu.Lock()
	client := sess.Client
	sess.mu.Unlock()

	if client == nil || client.Store == nil || client.Store.ID == nil {
		respondError(w, http.StatusServiceUnavailable, "Sessão não pareada")
		return
	}

	if client.IsConnected() {
		client.Disconnect()
		time.Sleep(250 * time.Millisecond)
	}
	if err := client.Connect(); err != nil {
		respondError(w, http.StatusInternalServerError, fmt.Sprintf("Falha ao reconectar sessão: %v", err))
		return
	}
	s.applyIdlePresence(sess)

	respondJSON(w, http.StatusOK, map[string]any{
		"ok":          true,
		"instance_id": instanceID,
		"status":      "connected",
		"jid":         client.Store.ID.String(),
	})
}

func (s *GatewayServer) ownIdentityTokens(client *whatsmeow.Client) (ownUser string, ownLID string, ownPhone string) {
	if client == nil || client.Store == nil {
		return "", "", ""
	}
	if client.Store.ID != nil {
		ownUser = client.Store.ID.User
		ownPhone = s.resolvePhoneFromJID(*client.Store.ID)
	}
	if client.Store.LID.User != "" {
		ownLID = client.Store.LID.User
	}
	return ownUser, ownLID, ownPhone
}

func (s *GatewayServer) isOwnJIDMatch(client *whatsmeow.Client, candidate types.JID) bool {
	ownUser, ownLID, ownPhone := s.ownIdentityTokens(client)
	if ownUser == "" && ownLID == "" && ownPhone == "" {
		return false
	}
	c := candidate.ToNonAD()
	if c.User == "" {
		return false
	}
	cPhone := s.resolvePhoneFromJID(c)
	return (ownUser != "" && c.User == ownUser) ||
		(ownLID != "" && c.User == ownLID) ||
		(cPhone != "" && ownPhone != "" && cPhone == ownPhone)
}

func (s *GatewayServer) resolveGroupPermissionMeta(client *whatsmeow.Client, gInfo *types.GroupInfo) (isAnnounce bool, meIsAdmin bool, isParticipant bool) {
	if gInfo == nil {
		return false, false, true
	}
	isAnnounce = gInfo.GroupAnnounce.IsAnnounce
	ownUser, ownLID, ownPhone := s.ownIdentityTokens(client)
	if ownUser == "" && ownLID == "" && ownPhone == "" {
		return isAnnounce, false, true
	}
	for _, p := range gInfo.Participants {
		pJID := p.JID.ToNonAD()
		phone := s.resolvePhoneFromJID(pJID)
		if phone == "" && p.PhoneNumber.User != "" {
			phone = cleanPhoneNumber(p.PhoneNumber.User)
		}
		isMe := (ownUser != "" && (pJID.User == ownUser || p.PhoneNumber.User == ownUser)) ||
			(ownLID != "" && (pJID.User == ownLID || p.LID.User == ownLID)) ||
			(phone != "" && ownPhone != "" && phone == ownPhone)
		if isMe {
			isParticipant = true
			if p.IsAdmin || p.IsSuperAdmin {
				meIsAdmin = true
			}
		}
	}
	return isAnnounce, meIsAdmin, isParticipant
}

// GET /api/sessions/{id}/groups — Lista grupos ativos da instância conectada
func (s *GatewayServer) handleListGroups(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	sess := s.getOrRestoreSession(instanceID)
	sess.mu.RLock()
	client := sess.Client
	sess.mu.RUnlock()

	if client == nil || client.Store == nil || client.Store.ID == nil || !client.IsLoggedIn() {
		respondError(w, http.StatusServiceUnavailable, "Sessão do WhatsApp não está conectada")
		return
	}
	if !client.IsConnected() {
		_ = client.Connect()
	}

	ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
	defer cancel()

	joined, err := client.GetJoinedGroups(ctx)
	if err != nil {
		respondError(w, http.StatusBadGateway, fmt.Sprintf("Falha ao listar grupos: %v", err))
		return
	}

	groups := make([]map[string]any, 0, len(joined))
	for _, g := range joined {
		subject := strings.TrimSpace(g.GroupName.Name)
		if subject == "" {
			subject = g.JID.String()
		}
		pCount := len(g.Participants)
		s.groupCache.Store(g.JID.String(), groupMeta{
			Subject:          subject,
			ParticipantCount: pCount,
		})
		participants := make([]map[string]any, 0, pCount)
		for _, p := range g.Participants {
			participants = append(participants, map[string]any{
				"jid":            p.JID.ToNonAD().String(),
				"phone":          s.resolvePhoneFromJID(p.JID),
				"is_admin":       p.IsAdmin,
				"is_super_admin": p.IsSuperAdmin,
			})
		}
		isAnnounce, meIsAdmin, isParticipant := s.resolveGroupPermissionMeta(client, g)
		groups = append(groups, map[string]any{
			"JID":               g.JID.String(),
			"jid":               g.JID.String(),
			"Name":              subject,
			"name":              subject,
			"subject":           subject,
			"description":       g.GroupTopic.Topic,
			"participant_count": pCount,
			"is_announce":       isAnnounce,
			"me_is_admin":       meIsAdmin,
			"is_participant":    isParticipant,
			"participants":      participants,
		})
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"data":   groups,
		"groups": groups,
	})
}

// GET /api/sessions/{id}/groups/{group_jid} — Retorna metadados e participantes reais de um grupo
func (s *GatewayServer) handleGetGroupInfo(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	rawGroupJID, _ := url.PathUnescape(r.PathValue("group_jid"))
	cleanGroup := strings.TrimSpace(rawGroupJID)
	if cleanGroup == "" {
		respondError(w, http.StatusBadRequest, "group_jid é obrigatório")
		return
	}
	if !strings.Contains(cleanGroup, "@") {
		cleanGroup = cleanGroup + "@g.us"
	}
	groupJID, err := types.ParseJID(cleanGroup)
	if err != nil || groupJID.Server != types.GroupServer {
		respondError(w, http.StatusBadRequest, "JID de grupo inválido")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}
	sess := s.getOrRestoreSession(instanceID)

	ctx, cancel := context.WithTimeout(r.Context(), 6*time.Second)
	defer cancel()

	gInfo, err := client.GetGroupInfo(ctx, groupJID)
	if err != nil || gInfo == nil {
		respondError(w, http.StatusBadGateway, fmt.Sprintf("Falha ao consultar participantes do grupo: %v", err))
		return
	}

	ownUser, ownLID, ownPhone := s.ownIdentityTokens(client)
	isAnnounce, meIsAdmin, isParticipant := s.resolveGroupPermissionMeta(client, gInfo)

	subject := strings.TrimSpace(gInfo.GroupName.Name)
	if subject == "" {
		subject = groupJID.String()
	}
	pCount := len(gInfo.Participants)
	s.groupCache.Store(groupJID.String(), groupMeta{
		Subject:          subject,
		ParticipantCount: pCount,
	})

	participants := make([]map[string]any, 0, pCount)
	for _, p := range gInfo.Participants {
		pJID := p.JID.ToNonAD()
		pStr := pJID.String()
		if pStr == "" {
			continue
		}

		lidStr := ""
		if p.LID.User != "" {
			lidStr = p.LID.ToNonAD().String()
		} else if pJID.Server == types.HiddenUserServer {
			lidStr = pStr
		}

		phone := s.resolvePhoneFromJID(pJID)
		if phone == "" && p.PhoneNumber.User != "" {
			phone = cleanPhoneNumber(p.PhoneNumber.User)
		}

		name := s.resolveContactName(sess, pJID, "")
		if name == "" && p.PhoneNumber.User != "" {
			name = s.resolveContactName(sess, p.PhoneNumber, "")
		}
		if name == "" && p.LID.User != "" {
			name = s.resolveContactName(sess, p.LID, "")
		}
		if name == "" {
			name = strings.TrimSpace(p.DisplayName)
		}

		isMe := (ownUser != "" && (pJID.User == ownUser || p.PhoneNumber.User == ownUser)) ||
			(ownLID != "" && (pJID.User == ownLID || p.LID.User == ownLID)) ||
			(phone != "" && ownPhone != "" && phone == ownPhone)

		participants = append(participants, map[string]any{
			"jid":            pStr,
			"lid":            lidStr,
			"phone":          phone,
			"name":           name,
			"is_admin":       p.IsAdmin,
			"is_super_admin": p.IsSuperAdmin,
			"is_me":          isMe,
		})
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"jid":               groupJID.String(),
		"subject":           subject,
		"description":       gInfo.GroupTopic.Topic,
		"participant_count": pCount,
		"is_announce":       isAnnounce,
		"me_is_admin":       meIsAdmin,
		"is_participant":    isParticipant,
		"participants":      participants,
	})
}

type UpdateGroupSubjectRequest struct {
	Subject string `json:"subject"`
}

// PATCH /api/sessions/{id}/groups/{group_jid} — Altera o assunto oficial do grupo no WhatsApp via SetGroupName
func (s *GatewayServer) handleUpdateGroupSubject(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	rawGroupJID, _ := url.PathUnescape(r.PathValue("group_jid"))
	cleanGroup := strings.TrimSpace(rawGroupJID)
	if cleanGroup == "" {
		respondError(w, http.StatusBadRequest, "group_jid é obrigatório")
		return
	}
	if !strings.Contains(cleanGroup, "@") {
		cleanGroup = cleanGroup + "@g.us"
	}
	groupJID, err := types.ParseJID(cleanGroup)
	if err != nil || groupJID.Server != types.GroupServer {
		respondError(w, http.StatusBadRequest, "JID de grupo inválido")
		return
	}

	var req UpdateGroupSubjectRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		respondError(w, http.StatusBadRequest, "Payload JSON inválido")
		return
	}
	subject := strings.TrimSpace(req.Subject)
	subjectRunes := len([]rune(subject))
	if subjectRunes == 0 || subjectRunes > 100 {
		respondError(w, http.StatusBadRequest, "O nome do grupo deve ter entre 1 e 100 caracteres")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}

	ctx, cancel := context.WithTimeout(r.Context(), 10*time.Second)
	defer cancel()

	if err := client.SetGroupName(ctx, groupJID, subject); err != nil {
		lowerErr := strings.ToLower(err.Error())
		if strings.Contains(lowerErr, "403") || strings.Contains(lowerErr, "forbidden") || strings.Contains(lowerErr, "not-authorized") {
			respondError(w, http.StatusForbidden, "Sem permissão no WhatsApp para renomear este grupo (apenas administradores).")
			return
		}
		respondError(w, http.StatusBadGateway, fmt.Sprintf("Falha ao renomear grupo no WhatsApp: %v", err))
		return
	}

	pCount := 0
	if cached, ok := s.groupCache.Load(groupJID.String()); ok {
		if gm, okMeta := cached.(groupMeta); okMeta {
			pCount = gm.ParticipantCount
		}
	}
	s.groupCache.Store(groupJID.String(), groupMeta{
		Subject:          subject,
		ParticipantCount: pCount,
	})

	respondJSON(w, http.StatusOK, map[string]any{
		"ok":      true,
		"jid":     groupJID.String(),
		"subject": subject,
	})
}

type CheckWhatsAppRequest struct {
	Phones []string `json:"phones"`
}

type CreateGroupRequest struct {
	Subject      string   `json:"subject"`
	Participants []string `json:"participants"`
}

type AddGroupParticipantsRequest struct {
	Participants []string `json:"participants"`
}

func normalizePhoneForWhatsAppCheck(raw string) string {
	trimmed := strings.TrimSpace(raw)
	digits := cleanPhoneNumber(trimmed)
	if len(digits) < 8 || len(digits) > 15 {
		return ""
	}
	if !strings.HasPrefix(trimmed, "+") && (len(digits) == 10 || len(digits) == 11) {
		digits = "55" + digits
	}
	return "+" + digits
}

func formatGroupParticipantErrorReason(code int) string {
	switch code {
	case 403:
		return "Configuração de privacidade do contato exige convite para entrar em grupos."
	case 408:
		return "Contato saiu recentemente do grupo e não pode ser readicionado agora."
	case 409:
		return "Contato já participa deste grupo."
	default:
		return fmt.Sprintf("Não foi possível adicionar o contato (código WhatsApp %d).", code)
	}
}

func (s *GatewayServer) parseParticipantJIDs(rawParticipants []string) ([]types.JID, error) {
	seen := make(map[string]struct{}, len(rawParticipants))
	jids := make([]types.JID, 0, len(rawParticipants))
	for _, raw := range rawParticipants {
		trimmed := strings.TrimSpace(raw)
		if trimmed == "" {
			continue
		}
		if !strings.Contains(trimmed, "@") {
			if plusNormalized := normalizePhoneForWhatsAppCheck(trimmed); plusNormalized != "" {
				trimmed = strings.TrimPrefix(plusNormalized, "+")
			}
		}
		target, err := s.parseRecipientTarget(trimmed)
		if err != nil || target.User == "" || target.Server == types.GroupServer {
			return nil, fmt.Errorf("participante inválido: %q", raw)
		}
		canonical := target.ToNonAD()
		key := canonical.String()
		if _, exists := seen[key]; exists {
			continue
		}
		seen[key] = struct{}{}
		jids = append(jids, canonical)
	}
	return jids, nil
}

// POST /api/sessions/{id}/check-whatsapp — Verifica silenciosamente se telefones possuem conta ativa no WhatsApp
func (s *GatewayServer) handleCheckWhatsApp(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	var req CheckWhatsAppRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		respondError(w, http.StatusBadRequest, "Payload JSON inválido")
		return
	}
	if len(req.Phones) == 0 || len(req.Phones) > 50 {
		respondError(w, http.StatusBadRequest, "Informe entre 1 e 50 telefones para verificação")
		return
	}

	seenQueries := make(map[string]struct{}, len(req.Phones))
	queries := make([]string, 0, len(req.Phones))
	for _, raw := range req.Phones {
		q := normalizePhoneForWhatsAppCheck(raw)
		if q == "" {
			continue
		}
		if _, exists := seenQueries[q]; !exists {
			seenQueries[q] = struct{}{}
			queries = append(queries, q)
		}
	}
	if len(queries) == 0 {
		respondError(w, http.StatusBadRequest, "Nenhum telefone válido informado para verificação")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}

	ctx, cancel := context.WithTimeout(r.Context(), 10*time.Second)
	defer cancel()

	checked, err := client.IsOnWhatsApp(ctx, queries)
	if err != nil {
		respondError(w, http.StatusBadGateway, fmt.Sprintf("Falha ao verificar números no WhatsApp: %v", err))
		return
	}

	results := make([]map[string]any, 0, len(checked))
	for _, item := range checked {
		jidStr := ""
		if item.IsIn && item.JID.User != "" && item.JID.Server != "" {
			jidStr = item.JID.ToNonAD().String()
		}
		phoneDigits := strings.TrimPrefix(item.Query, "+")
		if phoneDigits == "" && item.JID.User != "" {
			phoneDigits = cleanPhoneNumber(item.JID.User)
		}
		results = append(results, map[string]any{
			"query": item.Query,
			"phone": phoneDigits,
			"is_in": item.IsIn,
			"jid":   jidStr,
		})
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"results": results,
	})
}

// POST /api/sessions/{id}/groups — Cria um novo grupo real no WhatsApp via CreateGroup
func (s *GatewayServer) handleCreateGroup(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	var req CreateGroupRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		respondError(w, http.StatusBadRequest, "Payload JSON inválido")
		return
	}

	subject := strings.TrimSpace(req.Subject)
	subjectRunes := len([]rune(subject))
	if subjectRunes == 0 || subjectRunes > 100 {
		respondError(w, http.StatusBadRequest, "O nome do grupo deve ter entre 1 e 100 caracteres")
		return
	}
	if len(req.Participants) == 0 || len(req.Participants) > 50 {
		respondError(w, http.StatusBadRequest, "Informe entre 1 e 50 participantes para criar o grupo")
		return
	}

	participantJIDs, err := s.parseParticipantJIDs(req.Participants)
	if err != nil || len(participantJIDs) == 0 {
		respondError(w, http.StatusBadRequest, "Informe ao menos um participante válido para criar o grupo")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}

	ownUser := ""
	if client.Store != nil && client.Store.ID != nil {
		ownUser = client.Store.ID.ToNonAD().User
	}
	if ownUser != "" {
		filtered := make([]types.JID, 0, len(participantJIDs))
		for _, p := range participantJIDs {
			if p.User != ownUser {
				filtered = append(filtered, p)
			}
		}
		participantJIDs = filtered
	}
	if len(participantJIDs) == 0 {
		respondError(w, http.StatusBadRequest, "Informe ao menos um contato externo para criar o grupo")
		return
	}

	ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
	defer cancel()

	gInfo, err := client.CreateGroup(ctx, whatsmeow.ReqCreateGroup{
		Name:         subject,
		Participants: participantJIDs,
	})
	if err != nil || gInfo == nil {
		respondError(w, http.StatusBadGateway, fmt.Sprintf("Falha ao criar grupo no WhatsApp: %v", err))
		return
	}

	finalSubject := strings.TrimSpace(gInfo.GroupName.Name)
	if finalSubject == "" {
		finalSubject = subject
	}
	pCount := len(gInfo.Participants)
	if pCount == 0 {
		pCount = len(participantJIDs) + 1
	}
	s.groupCache.Store(gInfo.JID.String(), groupMeta{
		Subject:          finalSubject,
		ParticipantCount: pCount,
	})

	participants := make([]map[string]any, 0, len(gInfo.Participants))
	failed := make([]map[string]any, 0)
	for _, p := range gInfo.Participants {
		pJID := p.JID.ToNonAD()
		phone := s.resolvePhoneFromJID(pJID)
		if phone == "" && p.PhoneNumber.User != "" {
			phone = cleanPhoneNumber(p.PhoneNumber.User)
		}
		if p.Error != 0 {
			failed = append(failed, map[string]any{
				"jid":    pJID.String(),
				"phone":  phone,
				"code":   p.Error,
				"reason": formatGroupParticipantErrorReason(p.Error),
			})
			continue
		}
		participants = append(participants, map[string]any{
			"jid":            pJID.String(),
			"phone":          phone,
			"is_admin":       p.IsAdmin,
			"is_super_admin": p.IsSuperAdmin,
		})
	}

	respondJSON(w, http.StatusCreated, map[string]any{
		"jid":               gInfo.JID.String(),
		"subject":           finalSubject,
		"description":       gInfo.GroupTopic.Topic,
		"participant_count": pCount,
		"participants":      participants,
		"failed":            failed,
	})
}

// POST /api/sessions/{id}/groups/{group_jid}/participants — Adiciona participantes a um grupo no WhatsApp
func (s *GatewayServer) handleAddGroupParticipants(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	rawGroupJID, _ := url.PathUnescape(r.PathValue("group_jid"))
	cleanGroup := strings.TrimSpace(rawGroupJID)
	if cleanGroup == "" {
		respondError(w, http.StatusBadRequest, "group_jid é obrigatório")
		return
	}
	if !strings.Contains(cleanGroup, "@") {
		cleanGroup = cleanGroup + "@g.us"
	}
	groupJID, err := types.ParseJID(cleanGroup)
	if err != nil || groupJID.Server != types.GroupServer {
		respondError(w, http.StatusBadRequest, "JID de grupo inválido")
		return
	}

	var req AddGroupParticipantsRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		respondError(w, http.StatusBadRequest, "Payload JSON inválido")
		return
	}
	if len(req.Participants) == 0 || len(req.Participants) > 50 {
		respondError(w, http.StatusBadRequest, "Informe entre 1 e 50 participantes para adicionar")
		return
	}

	participantJIDs, err := s.parseParticipantJIDs(req.Participants)
	if err != nil || len(participantJIDs) == 0 {
		respondError(w, http.StatusBadRequest, "Nenhum participante válido informado")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}

	ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
	defer cancel()

	updatedParts, err := client.UpdateGroupParticipants(
		ctx,
		groupJID,
		participantJIDs,
		whatsmeow.ParticipantChangeAdd,
	)
	if err != nil {
		lowerErr := strings.ToLower(err.Error())
		if strings.Contains(lowerErr, "403") || strings.Contains(lowerErr, "forbidden") || strings.Contains(lowerErr, "not-authorized") {
			respondError(w, http.StatusForbidden, "Sem permissão no WhatsApp para adicionar participantes neste grupo (apenas administradores).")
			return
		}
		respondError(w, http.StatusBadGateway, fmt.Sprintf("Falha ao adicionar participantes no grupo: %v", err))
		return
	}

	added := make([]string, 0, len(updatedParts))
	failed := make([]map[string]any, 0)
	for _, p := range updatedParts {
		pJID := p.JID.ToNonAD()
		phone := s.resolvePhoneFromJID(pJID)
		if phone == "" && p.PhoneNumber.User != "" {
			phone = cleanPhoneNumber(p.PhoneNumber.User)
		}
		if p.Error != 0 {
			failed = append(failed, map[string]any{
				"jid":    pJID.String(),
				"phone":  phone,
				"code":   p.Error,
				"reason": formatGroupParticipantErrorReason(p.Error),
			})
			continue
		}
		if pJID.String() != "" {
			added = append(added, pJID.String())
		}
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"ok":     true,
		"jid":    groupJID.String(),
		"added":  added,
		"failed": failed,
	})
}

type ReactionRequest struct {
	To        string `json:"to"`
	MessageID string `json:"message_id"`
	SenderJID string `json:"sender_jid,omitempty"`
	Emoji     string `json:"emoji"`
}

// POST /api/sessions/{id}/reactions — Envia ou remove reação emoji em uma mensagem
func (s *GatewayServer) handleSendReaction(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	var req ReactionRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil || req.To == "" || req.MessageID == "" {
		respondError(w, http.StatusBadRequest, "Parâmetros 'to' e 'message_id' são obrigatórios")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}

	chatJID, err := s.parseRecipientTarget(req.To)
	if err != nil {
		respondError(w, http.StatusBadRequest, err.Error())
		return
	}

	var senderJID types.JID
	if strings.TrimSpace(req.SenderJID) != "" {
		senderJID, _ = s.parseRecipientTarget(req.SenderJID)
	}

	reactionMsg := client.BuildReaction(chatJID, senderJID, types.MessageID(req.MessageID), req.Emoji)
	resp, err := client.SendMessage(r.Context(), chatJID, reactionMsg)
	if err != nil {
		respondError(w, http.StatusInternalServerError, fmt.Sprintf("Erro ao enviar reação: %v", err))
		return
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"ok":         true,
		"message_id": resp.ID,
		"target_id":  req.MessageID,
		"emoji":      req.Emoji,
		"timestamp":  resp.Timestamp.Format(time.RFC3339),
	})
}

type EditMessageRequest struct {
	To   string `json:"to"`
	Text string `json:"text"`
}

// POST /api/sessions/{id}/messages/{message_id}/edit — Edita texto de mensagem enviada
func (s *GatewayServer) handleEditMessage(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	targetMsgID := r.PathValue("message_id")
	var req EditMessageRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil || req.To == "" || strings.TrimSpace(req.Text) == "" || targetMsgID == "" {
		respondError(w, http.StatusBadRequest, "Parâmetros 'to', 'message_id' e 'text' são obrigatórios")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}

	chatJID, err := s.parseRecipientTarget(req.To)
	if err != nil {
		respondError(w, http.StatusBadRequest, err.Error())
		return
	}

	editPayload := client.BuildEdit(chatJID, types.MessageID(targetMsgID), &waE2E.Message{
		Conversation: proto.String(req.Text),
	})
	resp, err := client.SendMessage(r.Context(), chatJID, editPayload)
	if err != nil {
		respondError(w, http.StatusInternalServerError, fmt.Sprintf("Erro ao editar mensagem: %v", err))
		return
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"ok":                true,
		"message_id":        resp.ID,
		"edited_message_id": targetMsgID,
		"timestamp":         resp.Timestamp.Format(time.RFC3339),
	})
}

type RevokeMessageRequest struct {
	To        string `json:"to"`
	SenderJID string `json:"sender_jid,omitempty"`
}

// POST /api/sessions/{id}/messages/{message_id}/revoke — Apaga mensagem para todos
func (s *GatewayServer) handleRevokeMessage(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	targetMsgID := r.PathValue("message_id")
	var req RevokeMessageRequest
	_ = json.NewDecoder(r.Body).Decode(&req)
	if req.To == "" {
		req.To = r.URL.Query().Get("to")
	}
	if req.SenderJID == "" {
		req.SenderJID = r.URL.Query().Get("sender_jid")
	}
	if req.To == "" || targetMsgID == "" {
		respondError(w, http.StatusBadRequest, "Parâmetros 'to' e 'message_id' são obrigatórios")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}

	chatJID, err := s.parseRecipientTarget(req.To)
	if err != nil {
		respondError(w, http.StatusBadRequest, err.Error())
		return
	}

	senderJID := types.EmptyJID
	if strings.TrimSpace(req.SenderJID) != "" {
		senderJID, _ = s.parseRecipientTarget(req.SenderJID)
	}

	revokePayload := client.BuildRevoke(chatJID, senderJID, types.MessageID(targetMsgID))
	resp, err := client.SendMessage(r.Context(), chatJID, revokePayload)
	if err != nil {
		respondError(w, http.StatusInternalServerError, fmt.Sprintf("Erro ao apagar mensagem: %v", err))
		return
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"ok":                 true,
		"message_id":         resp.ID,
		"revoked_message_id": targetMsgID,
		"timestamp":          resp.Timestamp.Format(time.RFC3339),
	})
}

type PresenceRequest struct {
	To    string `json:"to"`
	State string `json:"state"` // "composing", "recording", "paused"
}

// POST /api/sessions/{id}/presence — Envia indicador digitando / gravando áudio
func (s *GatewayServer) handleSendPresence(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	var req PresenceRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil || req.To == "" {
		respondError(w, http.StatusBadRequest, "Parâmetro 'to' é obrigatório")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}

	chatJID, err := s.parseRecipientTarget(req.To)
	if err != nil {
		respondError(w, http.StatusBadRequest, err.Error())
		return
	}

	state := types.ChatPresenceComposing
	media := types.ChatPresenceMediaText
	switch strings.ToLower(strings.TrimSpace(req.State)) {
	case "recording", "audio":
		state = types.ChatPresenceComposing
		media = types.ChatPresenceMediaAudio
	case "paused", "stop", "available":
		state = types.ChatPresencePaused
	}

	if state == types.ChatPresencePaused {
		if err := client.SendChatPresence(r.Context(), chatJID, state, media); err != nil {
			respondError(w, http.StatusInternalServerError, fmt.Sprintf("Erro ao enviar presença: %v", err))
			return
		}
		if val, ok := s.sessions.Load(instanceID); ok {
			s.applyIdlePresence(val.(*InstanceSession))
		}
	} else {
		_ = client.SendPresence(r.Context(), types.PresenceAvailable)
		if err := client.SendChatPresence(r.Context(), chatJID, state, media); err != nil {
			respondError(w, http.StatusInternalServerError, fmt.Sprintf("Erro ao enviar presença: %v", err))
			return
		}
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"ok":    true,
		"state": req.State,
	})
}

type MarkReadRequest struct {
	To           string   `json:"to"`
	SenderJID    string   `json:"sender_jid,omitempty"`
	MessageIDs   []string `json:"message_ids"`
	Played       bool     `json:"played,omitempty"`
	MarkChatRead bool     `json:"mark_chat_read,omitempty"`
}

// POST /api/sessions/{id}/read — Confirma leitura / reprodução de mensagens e limpa balão de não lida no aparelho
func buildMarkReadLastKey(chatJID, senderJID types.JID, ids []types.MessageID) *waCommon.MessageKey {
	if len(ids) == 0 {
		return nil
	}
	targetNonAD := chatJID.ToNonAD()
	lastKey := &waCommon.MessageKey{
		RemoteJID: proto.String(targetNonAD.String()),
		FromMe:    proto.Bool(false),
		ID:        proto.String(string(ids[len(ids)-1])),
	}
	if chatJID.Server == types.GroupServer && !senderJID.IsEmpty() {
		lastKey.Participant = proto.String(senderJID.ToNonAD().String())
	}
	return lastKey
}

func (s *GatewayServer) handleMarkRead(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	var req MarkReadRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil || req.To == "" || (len(req.MessageIDs) == 0 && !req.MarkChatRead) {
		respondError(w, http.StatusBadRequest, "Parâmetros 'to' e ('message_ids' ou 'mark_chat_read') são obrigatórios")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}

	chatJID, err := s.parseRecipientTarget(req.To)
	if err != nil {
		respondError(w, http.StatusBadRequest, err.Error())
		return
	}

	senderJID := types.EmptyJID
	if strings.TrimSpace(req.SenderJID) != "" {
		senderJID, _ = s.parseRecipientTarget(req.SenderJID)
	}

	ids := make([]types.MessageID, 0, len(req.MessageIDs))
	for _, rawID := range req.MessageIDs {
		if trimmed := strings.TrimSpace(rawID); trimmed != "" {
			ids = append(ids, types.MessageID(trimmed))
		}
	}

	now := time.Now()
	isGroupChat := chatJID.Server == types.GroupServer
	if len(ids) > 0 {
		if isGroupChat && senderJID.IsEmpty() {
			// Em grupos (@g.us), whatsmeow exige senderJID para client.MarkRead;
			// sem senderJID seguimos direto para SendAppState(BuildMarkChatAsRead) para limpar o balão verde no aparelho.
		} else {
			var errMark error
			if req.Played {
				errMark = client.MarkRead(r.Context(), ids, now, chatJID, senderJID, types.ReceiptTypePlayed)
			} else {
				errMark = client.MarkRead(r.Context(), ids, now, chatJID, senderJID)
			}
			if errMark != nil {
				if isGroupChat {
					s.logger.Warnf("[MarkRead] Aviso não-bloqueante ao enviar MarkRead de grupo para %s: %v", chatJID.String(), errMark)
				} else {
					respondError(w, http.StatusInternalServerError, fmt.Sprintf("Erro ao marcar leitura: %v", errMark))
					return
				}
			}
		}
	}

	appStateSynced := false
	if !req.Played && (req.MarkChatRead || len(ids) > 0) {
		targetNonAD := chatJID.ToNonAD()
		lastKey := buildMarkReadLastKey(chatJID, senderJID, ids)
		if errApp := client.SendAppState(r.Context(), appstate.BuildMarkChatAsRead(targetNonAD, true, now, lastKey)); errApp != nil {
			s.logger.Warnf("[MarkRead] Aviso não-bloqueante ao sincronizar AppState MarkChatAsRead para %s: %v", targetNonAD.String(), errApp)
		} else {
			appStateSynced = true
		}
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"ok":               true,
		"count":            len(ids),
		"app_state_synced": appStateSynced,
	})
}

// POST /api/sessions/{id}/config — Atualiza preferências em tempo real de presença, chamadas, status e grupos
func (s *GatewayServer) handleUpdateSessionConfig(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	if strings.TrimSpace(instanceID) == "" {
		respondError(w, http.StatusBadRequest, "ID da instância ausente")
		return
	}
	var cfg SessionBehaviorConfig
	if err := json.NewDecoder(r.Body).Decode(&cfg); err != nil {
		respondError(w, http.StatusBadRequest, "Payload JSON inválido")
		return
	}

	var sess *InstanceSession
	if val, ok := s.sessions.Load(instanceID); ok {
		sess = val.(*InstanceSession)
	} else {
		sess = s.getOrCreateSession(instanceID)
	}
	sess.setBehavior(cfg)
	if err := s.saveSessionBehavior(instanceID, cfg); err != nil && s.logger != nil {
		s.logger.Warnf("Aviso ao persistir comportamento da sessão %s: %v", instanceID, err)
	}
	s.applyIdlePresence(sess)

	respondJSON(w, http.StatusOK, map[string]any{
		"ok":     true,
		"config": cfg,
	})
}

type HistorySyncOnDemandRequest struct {
	Count       int `json:"count"`
	MessageInfo struct {
		Chat      string `json:"Chat"`
		Sender    string `json:"Sender"`
		IsFromMe  bool   `json:"IsFromMe"`
		IsGroup   bool   `json:"IsGroup"`
		ID        string `json:"ID"`
		Timestamp string `json:"Timestamp"`
	} `json:"messageInfo"`
	ChatJID   string `json:"chat_jid"`
	SenderJID string `json:"sender_jid"`
	MessageID string `json:"message_id"`
	IsFromMe  bool   `json:"is_from_me"`
	Timestamp string `json:"timestamp"`
}

// POST /api/sessions/{id}/history-sync — Solicita lote de histórico sob demanda ao aparelho principal
func (s *GatewayServer) handleHistorySyncOnDemand(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	var req HistorySyncOnDemandRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		respondError(w, http.StatusBadRequest, "Payload JSON inválido")
		return
	}

	chatStr := strings.TrimSpace(req.MessageInfo.Chat)
	if chatStr == "" {
		chatStr = strings.TrimSpace(req.ChatJID)
	}
	if chatStr == "" {
		respondError(w, http.StatusBadRequest, "Chat JID obrigatório")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}

	chatJID, err := s.parseRecipientTarget(chatStr)
	if err != nil {
		respondError(w, http.StatusBadRequest, err.Error())
		return
	}

	senderStr := strings.TrimSpace(req.MessageInfo.Sender)
	if senderStr == "" {
		senderStr = strings.TrimSpace(req.SenderJID)
	}
	senderJID := chatJID
	if senderStr != "" {
		if parsed, pErr := s.parseRecipientTarget(senderStr); pErr == nil {
			senderJID = parsed
		}
	}

	msgID := strings.TrimSpace(req.MessageInfo.ID)
	if msgID == "" {
		msgID = strings.TrimSpace(req.MessageID)
	}
	if msgID == "" {
		msgID = "3EB00000000000000000"
	}

	tsStr := strings.TrimSpace(req.MessageInfo.Timestamp)
	if tsStr == "" {
		tsStr = strings.TrimSpace(req.Timestamp)
	}
	ts := time.Now().UTC()
	if tsStr != "" {
		if parsedTS, tErr := time.Parse(time.RFC3339, tsStr); tErr == nil {
			ts = parsedTS
		}
	}

	count := req.Count
	if count <= 0 || count > 200 {
		count = 50
	}

	isFromMe := req.MessageInfo.IsFromMe || req.IsFromMe
	isGroup := req.MessageInfo.IsGroup || chatJID.Server == types.GroupServer

	info := &types.MessageInfo{
		MessageSource: types.MessageSource{
			Chat:     chatJID,
			Sender:   senderJID,
			IsFromMe: isFromMe,
			IsGroup:  isGroup,
		},
		ID:        types.MessageID(msgID),
		Timestamp: ts,
	}

	syncReqMsg := client.BuildHistorySyncRequest(info, count)
	resp, err := client.SendPeerMessage(r.Context(), syncReqMsg)
	if err != nil {
		respondError(w, http.StatusInternalServerError, fmt.Sprintf("Falha ao solicitar history-sync: %v", err))
		return
	}

	respondJSON(w, http.StatusOK, map[string]any{
		"ok":         true,
		"request_id": resp.ID,
		"count":      count,
	})
}

type DownloadRawMediaRequest struct {
	DirectPath      string `json:"direct_path"`
	MediaKeyB64     string `json:"media_key"`
	FileEncSHA256   string `json:"file_enc_sha256"`
	FileSHA256      string `json:"file_sha256"`
	FileLength      uint64 `json:"file_length"`
	MediaType       string `json:"media_type"`
	MimeType        string `json:"mimetype"`
	ChatJID         string `json:"chat_jid"`
	SenderJID       string `json:"sender_jid"`
	MessageID       string `json:"message_id"`
	IsFromMe        bool   `json:"is_from_me"`
	AllowMediaRetry bool   `json:"allow_media_retry"`
}

func (s *GatewayServer) dispatchMediaRetryEvent(evt *events.MediaRetry) {
	if evt == nil || evt.MessageID == "" {
		return
	}
	if val, ok := s.mediaRetryWaiters.Load(string(evt.MessageID)); ok {
		if ch, okCh := val.(chan *events.MediaRetry); okCh {
			select {
			case ch <- evt:
			default:
			}
		}
	}
}

func (s *GatewayServer) attemptMediaRetryDownload(
	ctx context.Context,
	client *whatsmeow.Client,
	req DownloadRawMediaRequest,
	encHash []byte,
	fileHash []byte,
	mediaKey []byte,
	wmType whatsmeow.MediaType,
	mmsType string,
) ([]byte, string, int, string, string) {
	chatJID, err := s.parseRecipientTarget(req.ChatJID)
	if err != nil {
		return nil, "", http.StatusBadGateway, "invalid_chat_jid", fmt.Sprintf("ChatJID inválido para MediaRetry: %v", err)
	}
	senderJID := chatJID
	if rawSender := strings.TrimSpace(req.SenderJID); rawSender != "" {
		if parsedSender, sErr := s.parseRecipientTarget(rawSender); sErr == nil {
			senderJID = parsedSender
		}
	}
	msgID := strings.TrimSpace(req.MessageID)
	info := &types.MessageInfo{
		MessageSource: types.MessageSource{
			Chat:     chatJID,
			Sender:   senderJID,
			IsFromMe: req.IsFromMe,
			IsGroup:  chatJID.Server == types.GroupServer,
		},
		ID: types.MessageID(msgID),
	}

	waiterCh := make(chan *events.MediaRetry, 1)
	s.mediaRetryWaiters.Store(msgID, waiterCh)
	defer s.mediaRetryWaiters.Delete(msgID)

	retryCtx, retryCancel := context.WithTimeout(ctx, 15*time.Second)
	defer retryCancel()
	if err := client.SendMediaRetryReceipt(retryCtx, info, mediaKey); err != nil {
		return nil, "", http.StatusBadGateway, "send_failed", fmt.Sprintf("Falha ao enviar MediaRetryReceipt: %v", err)
	}

	timer := time.NewTimer(15 * time.Second)
	defer timer.Stop()

	var evt *events.MediaRetry
	select {
	case evt = <-waiterCh:
	case <-timer.C:
		return nil, "", http.StatusGatewayTimeout, "timeout", "Timeout aguardando resposta MediaRetry do aparelho"
	case <-ctx.Done():
		return nil, "", http.StatusGatewayTimeout, "canceled", "Requisição cancelada durante MediaRetry"
	}

	if evt == nil || evt.Error != nil {
		code := 0
		if evt != nil && evt.Error != nil {
			code = evt.Error.Code
		}
		return nil, "", http.StatusGone, "error", fmt.Sprintf("Aparelho retornou erro no MediaRetry (code=%d)", code)
	}

	retryData, decErr := whatsmeow.DecryptMediaRetryNotification(evt, mediaKey)
	if decErr != nil || retryData == nil {
		return nil, "", http.StatusGone, "decrypt_error", fmt.Sprintf("Falha ao descriptografar resposta MediaRetry: %v", decErr)
	}
	if retryData.GetResult() != waMmsRetry.MediaRetryNotification_SUCCESS {
		return nil, "", http.StatusGone, "not_found", fmt.Sprintf("Mídia indisponível no aparelho (%s)", retryData.GetResult().String())
	}
	newPath := strings.TrimSpace(retryData.GetDirectPath())
	if newPath == "" {
		return nil, "", http.StatusGone, "not_found", "MediaRetry retornou direct_path vazio"
	}

	data, dlErr := client.DownloadMediaWithPath(ctx, newPath, encHash, fileHash, mediaKey, wmType, mmsType, len(fileHash) == 0)
	if dlErr != nil {
		return nil, "", http.StatusBadGateway, "download_failed", fmt.Sprintf("Falha ao baixar mídia após MediaRetry: %v", dlErr)
	}
	return data, newPath, http.StatusOK, "rescued", ""
}

// POST /api/sessions/{id}/download-media — Descriptografa mídia E2E sob demanda via DownloadMediaWithPath
func (s *GatewayServer) handleDownloadRawMedia(w http.ResponseWriter, r *http.Request) {
	instanceID := r.PathValue("id")
	var req DownloadRawMediaRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil || req.DirectPath == "" || req.MediaKeyB64 == "" {
		respondError(w, http.StatusBadRequest, "Parâmetros 'direct_path' e 'media_key' são obrigatórios")
		return
	}

	client, err := s.requireAuthenticatedClient(instanceID)
	if err != nil {
		respondError(w, http.StatusServiceUnavailable, err.Error())
		return
	}

	mediaKey, err := base64.StdEncoding.DecodeString(req.MediaKeyB64)
	if err != nil {
		respondError(w, http.StatusBadRequest, "media_key base64 inválido")
		return
	}
	encHash, _ := base64.StdEncoding.DecodeString(req.FileEncSHA256)
	fileHash, _ := base64.StdEncoding.DecodeString(req.FileSHA256)

	wmType := whatsmeow.MediaDocument
	mmsType := "document"
	switch strings.ToLower(strings.TrimSpace(req.MediaType)) {
	case "image", "sticker":
		wmType = whatsmeow.MediaImage
		mmsType = "image"
	case "video":
		wmType = whatsmeow.MediaVideo
		mmsType = "video"
	case "audio":
		wmType = whatsmeow.MediaAudio
		mmsType = "audio"
	}

	ctx, cancel := context.WithTimeout(r.Context(), 55*time.Second)
	defer cancel()

	rescuedViaRetry := false
	newDirectPath := ""
	data, err := client.DownloadMediaWithPath(ctx, req.DirectPath, encHash, fileHash, mediaKey, wmType, mmsType, len(fileHash) == 0)
	if err != nil {
		if req.AllowMediaRetry && strings.TrimSpace(req.MessageID) != "" && strings.TrimSpace(req.ChatJID) != "" {
			retryBytes, retryPath, statusCode, retryStatus, retryMsg := s.attemptMediaRetryDownload(
				ctx, client, req, encHash, fileHash, mediaKey, wmType, mmsType,
			)
			if statusCode != http.StatusOK {
				respondJSON(w, statusCode, map[string]any{
					"error":              retryMsg,
					"media_retry_status": retryStatus,
				})
				return
			}
			data = retryBytes
			newDirectPath = retryPath
			rescuedViaRetry = true
		} else {
			respondError(w, http.StatusBadGateway, fmt.Sprintf("Falha ao descriptografar mídia: %v", err))
			return
		}
	}

	mime := req.MimeType
	if mime == "" {
		mime = "application/octet-stream"
	}

	respBody := map[string]any{
		"data_base64":       base64.StdEncoding.EncodeToString(data),
		"mimetype":          mime,
		"size_bytes":        len(data),
		"rescued_via_retry": rescuedViaRetry,
	}
	if newDirectPath != "" {
		respBody["new_direct_path"] = newDirectPath
	}
	respondJSON(w, http.StatusOK, respBody)
}

func (s *GatewayServer) requireAuthenticatedClient(instanceID string) (*whatsmeow.Client, error) {
	sess := s.getOrRestoreSession(instanceID)
	sess.mu.Lock()
	client := sess.Client
	if client != nil && client.Store != nil && client.Store.ID != nil && !client.IsConnected() {
		_ = client.Connect()
	}
	sess.mu.Unlock()

	if client == nil || client.Store == nil || client.Store.ID == nil {
		return nil, fmt.Errorf("cliente WhatsApp não está autenticado nem pareado")
	}
	return client, nil
}

func isRestrictedMediaIP(ip net.IP) bool {
	if ip == nil {
		return true
	}
	return ip.IsLoopback() ||
		ip.IsPrivate() ||
		ip.IsLinkLocalUnicast() ||
		ip.IsLinkLocalMulticast() ||
		ip.IsMulticast() ||
		ip.IsUnspecified()
}

func validateExternalMediaURL(ctx context.Context, rawURL string) error {
	parsed, err := url.Parse(strings.TrimSpace(rawURL))
	if err != nil || (parsed.Scheme != "http" && parsed.Scheme != "https") {
		return fmt.Errorf("URL de mídia inválida")
	}
	host := strings.ToLower(strings.TrimSpace(parsed.Hostname()))
	if host == "" || !strings.Contains(host, ".") || host == "localhost" || strings.HasSuffix(host, ".local") || strings.HasSuffix(host, ".internal") {
		return fmt.Errorf("host de mídia restrito (proteção SSRF)")
	}
	if ip := net.ParseIP(host); ip != nil {
		if isRestrictedMediaIP(ip) {
			return fmt.Errorf("IP de destino restrito (proteção SSRF)")
		}
		return nil
	}
	addrs, lookupErr := net.DefaultResolver.LookupIPAddr(ctx, host)
	if lookupErr != nil || len(addrs) == 0 {
		return fmt.Errorf("não foi possível resolver host de mídia: %v", lookupErr)
	}
	for _, addr := range addrs {
		if isRestrictedMediaIP(addr.IP) {
			return fmt.Errorf("endereço resolvido restrito (proteção SSRF)")
		}
	}
	return nil
}

func fetchSafeExternalMedia(ctx context.Context, rawURL string, maxBytes int64) ([]byte, error) {
	if err := validateExternalMediaURL(ctx, rawURL); err != nil {
		return nil, err
	}
	safeDialer := &net.Dialer{Timeout: 8 * time.Second}
	transport := &http.Transport{
		DialContext: func(dialCtx context.Context, network, addr string) (net.Conn, error) {
			h, p, err := net.SplitHostPort(addr)
			if err != nil {
				return nil, err
			}
			ips, err := net.DefaultResolver.LookupIPAddr(dialCtx, h)
			if err != nil || len(ips) == 0 {
				return nil, fmt.Errorf("falha DNS para %s", h)
			}
			for _, ipAddr := range ips {
				if isRestrictedMediaIP(ipAddr.IP) {
					return nil, fmt.Errorf("conexão bloqueada para IP interno (SSRF)")
				}
			}
			return safeDialer.DialContext(dialCtx, network, net.JoinHostPort(ips[0].IP.String(), p))
		},
	}
	httpClient := &http.Client{
		Timeout:   15 * time.Second,
		Transport: transport,
		CheckRedirect: func(req *http.Request, via []*http.Request) error {
			if len(via) >= 3 {
				return fmt.Errorf("excesso de redirecionamentos")
			}
			return validateExternalMediaURL(req.Context(), req.URL.String())
		},
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, rawURL, nil)
	if err != nil {
		return nil, err
	}
	resp, err := httpClient.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, fmt.Errorf("servidor de mídia retornou HTTP %d", resp.StatusCode)
	}
	limited := io.LimitReader(resp.Body, maxBytes+1)
	data, err := io.ReadAll(limited)
	if err != nil {
		return nil, err
	}
	if int64(len(data)) > maxBytes {
		return nil, fmt.Errorf("mídia excede o limite máximo de %d bytes", maxBytes)
	}
	return data, nil
}
