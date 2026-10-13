# SoftForge — WhatsApp Gateway (whatsmeow)

Microserviço sidecar autônomo em Go para integração de instâncias WhatsApp Web utilizando a biblioteca de alto desempenho [whatsmeow](https://github.com/tulir/whatsmeow).

---

## 1. Características Técnicas

- **Ultra-leve:** Consome ~20MB a 50MB de memória RAM por instância (sem emulação pesada de navegador).
- **Multi-Instância Concorrente:** Gerenciamento seguro via `sync.Map` e goroutines para eventos.
- **Persistência de Sessão:** Armazena chaves de criptografia e estado em SQLite ou PostgreSQL.
- **Geração de QR Code:** Retorna código cru e imagem Base64 PNG diretamente no payload.
- **Webhooks Seguros:** Dispara notificações de eventos com assinatura criptográfica HMAC-SHA256 para o SoftForge.

---

## 2. Endpoints da API HTTP

| Método | Rota | Descrição |
| :--- | :--- | :--- |
| `GET` | `/health` | Checagem de vitalidade do serviço |
| `POST` | `/api/sessions` | Inicia pareamento para `instance_id` e retorna QR Code |
| `GET` | `/api/sessions/{id}/status` | Obtém o status da sessão (`connected`, `qr_ready`, `disconnected`) |
| `GET` | `/api/sessions/{id}/qr` | Obtém o QR Code atual |
| `DELETE` | `/api/sessions/{id}` | Desconecta e faz logout da sessão |
| `POST` | `/api/sessions/{id}/messages` | Envia mensagem de texto |

---

## 3. Como Executar

### Via Docker:
```bash
docker build -t softforge-whatsapp-gateway ./services/whatsapp-gateway
docker run -p 8085:8085 -e WEBHOOK_URL=http://host.docker.internal:8000/api/v1/whatsapp/webhook softforge-whatsapp-gateway
```

### Localmente (com Go 1.23+ instalado):
```bash
cd services/whatsapp-gateway
go mod tidy
go run main.go
```
