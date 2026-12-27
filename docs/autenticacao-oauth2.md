# Autenticação Social & OAuth2 (Google e GitHub)

> **Login seguro com um clique, vínculo explícito em Minha Conta (`/conta/seguranca`), login OAuth exclusivo para contas vinculadas e suporte a desenvolvimento 100% offline.**

---

## 1. Visão Geral da Arquitetura

O SoftForge implementa autenticação social via **OAuth2 Authorization Code Flow** com foco em privacidade, segurança e flexibilidade:

- **Provedores Nativos:** Suporte pré-configurado para **Google** e **GitHub**.
- **Vínculo Explícito e Login Exclusivo para Contas Vinculadas:** Para **Google**, o vínculo da conta social é feito **explicitamente** pelo usuário autenticado em **Minha Conta → Segurança** (`/conta/seguranca` via `mode="link"`), persistindo `provider_email` em `oauth_accounts` (Alembic `0082_add_oauth_account_provider_email`). O login social via `mode="login"` é **exclusivo para contas previamente vinculadas** — tentativas com contas Google sem vínculo prévio em `oauth_accounts` são rejeitadas com `HTTP 403` / redirecionamento de erro controlado, sem criação implícita de usuário.
- **Tabela Dedicada `oauth_accounts`:** Suporta múltiplos provedores vinculados à mesma conta de usuário (`User`), com `provider_user_id` único por provedor e coluna `provider_email` para exibição segura e auditoria do vínculo.
- **Senhas Opcionais:** Usuários com provedor social possuem `hashed_password` opcional e podem gerenciar ou desvincular o provedor Google diretamente em `/conta/seguranca`.
- **Segurança de Tokens:** Emissão de cookies `HttpOnly` com `SameSite=Lax` e `Secure`, além de tokens JWT no payload quando `response_mode="json"` é solicitado.
- **Mock Offline Transparente:** Em desenvolvimento local ou testes sem internet, códigos com prefixo `mock-` ou a ausência de chaves client secret ativam automaticamente o mock de perfil sem falhas de conexão.

---

## 2. Diagrama de Sequência do Fluxo OAuth2

```mermaid
sequenceDiagram
    autonumber
    actor Usuario as Usuário / Browser
    participant Web as Frontend (React + Vite)
    participant API as API SoftForge (/auth)
    participant Provedor as Google / GitHub
    participant DB as Banco PostgreSQL

    Usuario->>Web: Clica em "Vincular Google" (/conta/seguranca) ou "Entrar com Google"
    Web->>API: GET /api/v1/auth/me/oauth/google/authorize (link) ou /oauth/google/authorize (login)
    API-->>Web: Retorna authorization_url e state CSRF (mode=link | login)
    Web->>Provedor: Redireciona usuário para tela de consentimento
    Provedor-->>Web: Redireciona de volta com ?code=...&state=...
    Web->>API: GET /api/v1/auth/oauth/google/callback?code=...&state=...
    API->>Provedor: Troca code por token e busca perfil (ou Mock offline)
    Provedor-->>API: Retorna email, provider_user_id, avatar_url, nome
    alt mode == "link" (usuário autenticado)
        API->>DB: Grava vínculo e provider_email em oauth_accounts para o usuário atual
        API-->>Web: Redireciona para /conta/seguranca com status de vínculo atualizado
    else mode == "login"
        API->>DB: Busca vínculo existente em oauth_accounts (provider_user_id)
        alt Conta vinculada encontrada
            API->>DB: Gera refresh_token de sessão
            API-->>Web: Emite cookies HttpOnly SSO e redireciona para destino seguro (ou JSON)
        else Conta não vinculada
            API-->>Web: Rejeita login (HTTP 403 / redirect para /login com erro)
        end
    end
```

---

## 3. Endpoints Disponíveis

### `GET /api/v1/auth/oauth/providers`
Lista os provedores OAuth habilitados no ambiente (`OAuthProvidersListResponse`).

---

### `GET /api/v1/auth/oauth/{provider}/authorize`
Gera a URL segura de autorização para login (`mode="login"`) com estado CSRF criptográfico.

- **Parâmetros de Rota:** `provider` (`google` ou `github`).
- **Query Params:** `redirect_uri` / `next` (opcional, para retorno seguro pós-login), `response_mode` (`"redirect"` padrão ou `"json"`).
- **Resposta:**
  ```json
  {
    "authorization_url": "https://accounts.google.com/o/oauth2/v2/auth?client_id=...&redirect_uri=...&state=...",
    "state": "random_secure_csrf_token_string",
    "provider": "google"
  }
  ```

---

### `GET /api/v1/auth/me/oauth/{provider}/authorize`
Inicia o fluxo autenticado de **vínculo explícito** (`mode="link"`) a partir de `/conta/seguranca`.

- **Parâmetros de Rota:** `provider` (`google` ou `github`).
- **Query Params:** `redirect_uri` (opcional, padrão `/conta/seguranca`), `response_mode` (`"redirect"` padrão ou `"json"`).
- **Resposta:** `OAuthAuthorizeResponse` com `state` contendo contexto autenticado do usuário vinculante.

---

### `DELETE /api/v1/auth/me/oauth/{provider}`
Remove o vínculo do provedor OAuth da conta autenticada e retorna o resumo atualizado de segurança (`UserSecuritySummaryResponse`).

---

### `GET /api/v1/auth/oauth/{provider}/callback`
Recebe o código de autorização após consentimento do usuário, valida o CSRF e troca por informações do perfil:

- **`mode="link"`:** Persiste `provider_email` e `provider_user_id` em `oauth_accounts` para o usuário autenticado e redireciona para `/conta/seguranca`.
- **`mode="login"`:** Exige vínculo prévio em `oauth_accounts`. Quando válido, emite os cookies `HttpOnly` SSO e redireciona para o destino seguro (incluindo redirecionamento SSO para o **Conversa** ou subdomínios `.exemplo.com`), ou retorna o payload JSON (`access_token`, `refresh_token`, `user`) quando `response_mode="json"`:
  ```json
  {
    "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6...",
    "refresh_token": "def456...",
    "token_type": "bearer",
    "user": {
      "id": "c1f7a08b-...",
      "email": "usuario@gmail.com",
      "full_name": "Usuário Google",
      "avatar_url": "https://lh3.googleusercontent.com/a/...",
      "is_active": true,
      "is_superuser": false,
      "created_at": "2026-10-06T07:00:00Z"
    },
    "is_new_user": false
  }
  ```

---

## 4. Configuração de Variáveis de Ambiente

No arquivo `apps/api/.env`:

```env
# URL base do Frontend para redirects pós-login
FRONTEND_URL=http://localhost:5173

# Domínio pai opcional para SSO cross-subdomain via cookies HttpOnly (ex.: .exemplo.com)
# Se omitido, é inferido automaticamente de X-Forwarded-Host / Host em subdomínios seguros
AUTH_COOKIE_DOMAIN=

# Google OAuth2 Credentials (Google Cloud Console)
GOOGLE_CLIENT_ID=seu_client_id_google.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=seu_client_secret_google

# GitHub OAuth App Credentials (GitHub Developer Settings)
GITHUB_CLIENT_ID=seu_github_client_id
GITHUB_CLIENT_SECRET=seu_github_client_secret
```

> **Dica para Desenvolvimento Offline:** Se nenhuma variável de OAuth for preenchida, o sistema entra automaticamente em modo Mock. Qualquer requisição com `code=mock-google-qualquercoisa` autentica com sucesso gerando perfis de teste de forma instantânea.

---

## 5. SSO Cross-Subdomain (Cookies `HttpOnly` Compartilhados)

A partir da release `v1.1.35` (ampliada em `v1.1.42` com o fluxo Google SSO), o módulo `apps/api/src/slices/auth/cookies.py` centraliza a emissão, leitura e revogação de cookies `HttpOnly` para habilitar **SSO transparente entre subdomínios** do mesmo domínio pai (por exemplo, entre `sf.exemplo.com`, `docs.exemplo.com` e o subdomínio do **Conversa**):

- **Resolução Automática de Domínio Pai:** Quando `AUTH_COOKIE_DOMAIN` não está definido, a API infere o domínio compartilhado a partir de `X-Forwarded-Host`/`Host` (ex.: `.exemplo.com`, `.apps.exemplo.com` ou sufixos compostos como `.com.br`), mantendo cookies *host-only* em `localhost`, `testserver` e endereços IP.
- **Isolamento Automático Produção vs. Desenvolvimento:** Fora de produção (`settings.is_production == False`) em subdomínios compartilhados ou hosts `dev-*`, os cookies usam nomes segregados (`sf_dev_access_token` e `sf_dev_refresh_token`) em vez de `access_token` e `refresh_token`, impedindo colisão de sessão entre `dev-*` e produção no mesmo navegador.
- **Limpeza Dupla Anti-Colisão:** Ao emitir cookies com escopo de domínio pai, cookies *host-only* legados são removidos automaticamente; no logout (`clear_auth_cookies`), os cookies são limpos tanto no host atual quanto no domínio pai.
- **Abertura Contextual Autenticada e Redirecionamento SSO:** Tanto o login Google via `.exemplo.com` (incluindo redirect SSO para o **Conversa**) quanto o fluxo `Abrir Portal Docs` sincronizam os cookies `HttpOnly` compartilhados antes de redirecionar para subdomínios como `/estantes/<slug>`, `/livros/<slug>`, `/developers` ou home em `docs.exemplo.com`, garantindo navegação já autenticada entre apps.
