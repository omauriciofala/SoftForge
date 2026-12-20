package main

import (
	"context"
	"strings"
	"time"

	voipsignaling "github.com/softforge/whatsapp-gateway/internal/voip/signaling"
	"go.mau.fi/whatsmeow"
	waBinary "go.mau.fi/whatsmeow/binary"
	"go.mau.fi/whatsmeow/types"
)

const staleCallOfferMaxAge = 60 * time.Second

// whatsmeowCallSocket adapta o *whatsmeow.Client existente ao contrato voipsignaling.Socket
// sem fazer fork da biblioteca e sem duplicar a sessão QR Code.
type whatsmeowCallSocket struct {
	cli *whatsmeow.Client
}

func newWhatsmeowCallSocket(cli *whatsmeow.Client) *whatsmeowCallSocket {
	return &whatsmeowCallSocket{cli: cli}
}

var _ voipsignaling.Socket = (*whatsmeowCallSocket)(nil)

func (s *whatsmeowCallSocket) di() *whatsmeow.DangerousInternalClient {
	return s.cli.DangerousInternals()
}

func (s *whatsmeowCallSocket) OwnPN() types.JID {
	return s.di().GetOwnID()
}

func (s *whatsmeowCallSocket) OwnLID() types.JID {
	return s.di().GetOwnLID()
}

func (s *whatsmeowCallSocket) AccountDeviceIdentityNode() (waBinary.Node, bool) {
	if s.cli == nil || s.cli.Store == nil || s.cli.Store.Account == nil {
		return waBinary.Node{}, false
	}
	return s.di().MakeDeviceIdentityNode(), true
}

func (s *whatsmeowCallSocket) SendNode(ctx context.Context, node waBinary.Node) error {
	return s.di().SendNode(ctx, node)
}

func (s *whatsmeowCallSocket) Query(ctx context.Context, node waBinary.Node) (*waBinary.Node, error) {
	id, _ := node.Attrs["id"].(string)
	if id == "" {
		return nil, s.di().SendNode(ctx, node)
	}
	di := s.di()
	ch := di.WaitResponse(id)
	if err := di.SendNode(ctx, node); err != nil {
		di.CancelResponse(id, ch)
		return nil, err
	}
	select {
	case resp := <-ch:
		return resp, nil
	case <-time.After(15 * time.Second):
		di.CancelResponse(id, ch)
		return nil, nil
	case <-ctx.Done():
		di.CancelResponse(id, ch)
		return nil, ctx.Err()
	}
}

func (s *whatsmeowCallSocket) GetUSyncDevices(ctx context.Context, jids []types.JID) ([]types.JID, error) {
	return s.cli.GetUserDevices(ctx, jids)
}

func (s *whatsmeowCallSocket) AssertSessions(ctx context.Context, jids []types.JID, force bool) error {
	return nil
}

func (s *whatsmeowCallSocket) CreateParticipantNodes(ctx context.Context, devices []types.JID, callKey []byte, encAttrs waBinary.Attrs) ([]waBinary.Node, bool, error) {
	plaintext, err := voipsignaling.EncodeCallKeyMessage(callKey)
	if err != nil {
		return nil, false, err
	}
	id := s.cli.GenerateMessageID()
	return s.di().EncryptMessageForDevices(ctx, devices, id, plaintext, plaintext, encAttrs)
}

func (s *whatsmeowCallSocket) DecryptCallKey(ctx context.Context, from types.JID, encChild *waBinary.Node) ([]byte, error) {
	typ, _ := encChild.Attrs["type"].(string)
	isPreKey := typ == "pkmsg"
	plaintext, _, err := s.di().DecryptDM(ctx, encChild, from, isPreKey, time.Now())
	if err != nil {
		return nil, err
	}
	return voipsignaling.DecodeCallKeyPlaintext(plaintext)
}

func (s *whatsmeowCallSocket) GetTCToken(ctx context.Context, jid types.JID) ([]byte, error) {
	if s.cli == nil || s.cli.Store == nil || s.cli.Store.PrivacyTokens == nil {
		return nil, nil
	}
	for _, cand := range []types.JID{s.ResolveLIDForPN(ctx, jid).ToNonAD(), jid.ToNonAD()} {
		if cand.IsEmpty() {
			continue
		}
		tok, err := s.cli.Store.PrivacyTokens.GetPrivacyToken(ctx, cand)
		if err != nil {
			return nil, err
		}
		if tok != nil && len(tok.Token) > 0 {
			return tok.Token, nil
		}
	}
	return nil, nil
}

func (s *whatsmeowCallSocket) ResolveLIDForPN(ctx context.Context, pn types.JID) types.JID {
	if pn.Server == types.HiddenUserServer {
		return pn
	}
	if s.cli != nil && s.cli.Store != nil && s.cli.Store.LIDs != nil {
		if lid, err := s.cli.Store.LIDs.GetLIDForPN(ctx, pn); err == nil && !lid.IsEmpty() {
			return lid
		}
	}
	if s.cli != nil {
		if info, err := s.cli.GetUserInfo(ctx, []types.JID{pn}); err == nil {
			if lid := info[pn].LID; !lid.IsEmpty() {
				return lid
			}
		}
	}
	return pn
}

func wrapCallNode(from types.JID, inner *waBinary.Node) *waBinary.Node {
	content := make([]waBinary.Node, 0, 1)
	if inner != nil {
		content = append(content, *inner)
	}
	return &waBinary.Node{
		Tag:     "call",
		Attrs:   waBinary.Attrs{"from": from},
		Content: content,
	}
}

// isStaleCallOffer descarta ofertas fantasmas durante janela de replay offline ou mais antigas que 60s.
func isStaleCallOffer(offerTS time.Time, offlineReplaying bool, now time.Time) bool {
	if offlineReplaying {
		return true
	}
	if offerTS.IsZero() {
		return false
	}
	return now.Sub(offerTS) > staleCallOfferMaxAge
}

// resolveOutboundCallJID resolve o JID oficial antes de discar (Lição #6 DeskVoice):
// - Se já vier com @s.whatsapp.net ou @lid, faz parse direto.
// - Se for apenas dígitos, consulta IsOnWhatsApp (cobrindo o 9º dígito BR automaticamente)
//   e cai em parseRecipientTarget apenas como fallback.
func (s *GatewayServer) resolveOutboundCallJID(ctx context.Context, client *whatsmeow.Client, rawTo string) (types.JID, error) {
	cleaned := stripChannelTargetPrefix(rawTo)
	if strings.Contains(cleaned, "@") {
		return types.ParseJID(cleaned)
	}
	digits := cleanPhoneNumber(cleaned)
	if digits != "" && client != nil {
		checkCtx, cancel := context.WithTimeout(ctx, 6*time.Second)
		resp, err := client.IsOnWhatsApp(checkCtx, []string{"+" + digits})
		cancel()
		if err == nil && len(resp) > 0 {
			for _, item := range resp {
				if item.IsIn && !item.JID.IsEmpty() {
					return item.JID.ToNonAD(), nil
				}
			}
		}
	}
	return s.parseRecipientTarget(rawTo)
}
