# Fatia: Usuários no App Pessoas, Convites & RBAC (`/pes/usuarios`)

> **Gestão unificada de credenciais e permissões RBAC a partir do Cadastro Único de Pessoas (`/pes/usuarios/*`), com provisionamento imediato por senha inicial ou convite de 7 dias, vínculo 1:1 `PessoasPerson.user_id` e proteção integral do proprietário (`Owner`).**

---

## 1. Visão Geral da Fatia

A seção **Usuários** reside no aplicativo **Pessoas** (`/pes/usuarios/membros`, `/pes/usuarios/convites`, `/pes/usuarios/papeis` e `/pes/usuarios/permissoes`, mantendo redirecionamento automático legado a partir de `/equipe/*`) e conecta o motor RBAC (`apps/api/src/slices/workspaces/`) diretamente ao Cadastro Único de Pessoas (`pessoas_persons`):

- **Provisionamento a partir de Pessoas (2 Modos):**
  1. **Acesso Imediato (Senha Inicial):** Cria (ou vincula) a conta `User`, registra `WorkspaceMember`, associa `pessoas_persons.user_id` (`1:1` por workspace) e marca `is_user = true`.
  2. **Convite Seguro por Token (7 dias):** Emite `WorkspaceInvite` (`secrets.token_urlsafe(32)`) vinculado ao `person_id` correspondente.
- **Ciclo de Vida Bidirecional Pessoa ↔ Usuário:**
  - Bloquear, inativar ou enviar uma Pessoa para a Lixeira suspende imediatamente o acesso do usuário ao Workspace (`HTTP 403 Forbidden`), com trava de proteção que impede auto-bloqueio ou exclusão da Pessoa do `Owner`.
  - Revogar um usuário em `/pes/usuarios/membros` remove a credencial do Workspace e limpa `user_id`/`is_user`, preservando o cadastro civil/comercial da Pessoa intacto.

- **Convites Seguros por Token:** Administradores convidam novos colaboradores informando o e-mail corporativo e o papel inicial (Admin, Member, Viewer). Um token seguro de 32 bytes (`secrets.token_urlsafe(32)`) com validade padrão de 7 dias é gerado.
- **Despacho Assíncrono de E-mail via Arq Worker:** O envio do e-mail com o link de ativação (`/invites/accept?token=...`) é enfileirado no Redis e processado em segundo plano com latência zero para a API.
- **Aceitação Transparente:** O colaborador autenticado aceita o convite via endpoint `/api/v1/workspaces/invites/accept`, sendo automaticamente inserido como membro ativo do workspace.
- **Hierarquia RBAC Rigorosa:**
  - `Owner (4)`: Controle total, gestão de cobrança, transferência de posse e exclusão do workspace.
  - `Admin (3)`: Emissão e revogação de convites, alteração de cargos de membros, gestão de integrações (webhooks e API keys).
  - `Member (2)`: Leitura e escrita em recursos de negócio (projetos, tarefas).
  - `Viewer (1)`: Acesso exclusivamente de leitura.
- **Proteções de Integridade do Workspace:**
  - O proprietário (`Owner`) **nunca pode ser removido** do workspace nem ter seu papel rebaixado por outro membro.
  - A transferência do papel de `Owner` só pode ser realizada pelo próprio `Owner` atual.
  - Tentativas de convidar um e-mail que já é membro ativo são rejeitadas com HTTP 400 Bad Request.
  - Convites pendentes para o mesmo e-mail são renovados com novo token e prazo reiniciado.
- **Rastreabilidade Pericial:** Ações de convite, aceitação, alteração de cargo e remoção disparam eventos auditados (`invite.created`, `invite.accepted`, `member.role_updated`, `member.removed`) e webhooks outbound em tempo real.

---

## 2. Diagrama de Fluxo de Convite e Adesão

```mermaid
sequenceDiagram
    autonumber
    actor Admin as Administrador do Workspace
    participant API as API SoftForge (Workspaces)
    participant DB as Banco PostgreSQL
    participant Redis as Redis (Fila Arq)
    participant Worker as Background Worker
    actor Dev as Convidado (Desenvolvedor)

    Admin->>API: POST /workspaces/{id}/invites (email, role='member')
    API->>DB: Salva WorkspaceInvite (token='...', status='pending', exp=+7d)
    API->>Redis: Enfileira "send_transactional_email_task"
    API-->>Admin: HTTP 201 Created (Convite gerado)

    Worker->>Redis: Desempilha tarefa de e-mail
    Worker->>Dev: Envia e-mail com link contendo token

    Dev->>API: POST /workspaces/invites/accept (token='...')
    API->>DB: Valida expiração e status='pending'
    API->>DB: Insere WorkspaceMember (role='member')
    API->>DB: Atualiza invite (status='accepted', accepted_at=now)
    API-->>Dev: HTTP 200 OK (Membro integrado ao Workspace!)
```

---

## 3. Endpoints da Fatia

| Método | Rota | Descrição | Permissão Mínima |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/workspaces/{workspace_id}/invites` | Emite convite de equipe por e-mail com token de 7 dias | `Admin` |
| `GET` | `/api/v1/workspaces/{workspace_id}/invites` | Lista todos os convites pendentes do workspace | `Admin` |
| `DELETE` | `/api/v1/workspaces/{workspace_id}/invites/{invite_id}` | Revoga imediatamente um convite pendente | `Admin` |
| `POST` | `/api/v1/workspaces/invites/accept` | Aceita um convite de equipe via token criptográfico | `Autenticado` |
| `GET` | `/api/v1/workspaces/{workspace_id}/members` | Lista todos os membros atuais do workspace (com `person_id`, `person_code`, `access_suspended`) | `Viewer` |
| `POST` | `/api/v1/workspaces/{workspace_id}/members` | Provisiona usuário imediato (com `initial_password` opcional e vínculo `person_id`) | `Admin` |
| `PATCH` | `/api/v1/workspaces/{workspace_id}/members/{user_id}` | Altera o cargo RBAC de um membro (e permite reativar acesso suspenso) | `Admin` |
| `POST` | `/api/v1/workspaces/{workspace_id}/members/{user_id}/reset-password` | Redefine administrativamente a senha de acesso do membro | `Admin` |
| `DELETE` | `/api/v1/workspaces/{workspace_id}/members/{user_id}` | Revoga o acesso do membro mantendo o cadastro da Pessoa | `Admin` |

---

## 4. Exemplo de Resposta de Convite

```json
{
  "id": "e932b144-8df6-4e56-9a57-e6eb20199988",
  "workspace_id": "7ca64c12-3211-419b-a0d3-5b8719bc16da",
  "invited_by_user_id": "1ea29b33-4182-411a-82dc-3b4908ef1234",
  "email": "dev@empresa.com",
  "role": "member",
  "status": "pending",
  "token": "d7kF9pLm2nBv8xY0zA4cD6fH1jK3mO5q",
  "expires_at": "2026-10-13T12:00:00Z",
  "accepted_at": null,
  "created_at": "2026-10-06T12:00:00Z"
}
```

---

## 5. Validação Automática & Testes

A suíte de testes determinísticos cobre:
1. **Emissão e Token:** Geração de token único de 32 bytes e definição precisa da validade de 7 dias.
2. **Prevenção de Duplicidade:** Bloqueio imediato (HTTP 400) ao tentar convidar alguém que já é membro ativo.
3. **Aceitação e Integração:** Ativação instantânea da filiação ao workspace com o cargo correto.
4. **Proteção Contra Revogados/Expirados:** Tentativa de aceitar convites revogados ou vencidos retorna erro adequado (404/400).
5. **Governança RBAC:** Garantia de que o `Owner` não pode ser expulso nem rebaixado arbitrariamente.
