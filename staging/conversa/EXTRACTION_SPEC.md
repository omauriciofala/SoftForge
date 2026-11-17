# Especificação de Extração Funcional, Domínio e ETL de Migração (`conversa`)
> **Sistema de Origem:** `conversa.redepronta.com` (Vocero CRM)  
> **Status:** `Migrado` & `ETL Homologado`  
> **Fatia Vertical de Destino no SoftForge:** `apps/api/src/slices/conversa/`  
> **Features Frontend no SoftForge (`appId: "conversa"`):** `/app/conversa/*` (`conversa_inbox`, `conversa_groups`, `conversa_social`, `conversa_pipeline`, `conversa_contacts`, `conversa_bookings`, `conversa_agent`, `conversa_results`, `whatsapp`)  

---

## 1. Identificação do Sistema Legado

- **Nome do Projeto/Módulo:** `conversa` (`conversa.redepronta.com`)
- **Origem / Repositório Original:** `/var/www/conversa.redepronta.com` (`vocero-crm-local`)
- **Stack Original do Legado:** TypeScript / Bun + Hono + Drizzle ORM + PostgreSQL 16
- **Acervo de Arquivos Legado (`/var/repo/`):** `/var/repo/conversa/` e `/var/repo/softforge.redepronta.com/uploads/`
- **Framework de UI Original:** SPA customizada (substituída 100% pelo Design System Canônico Tabler do SoftForge em `DESIGN.md`).
- **Data da Migração:** `2026-10-30`

---

## 2. Glossário de Domínio (Linguagem Ubíqua — Skill `domain-modeling`)

| Termo Canônico | Definição de Negócio e Invariantes | Sinônimos Rejeitados |
| :--- | :--- | :--- |
| **Contato Omnichannel (`wa_identity`)** | Cliente ou lead identificado univocamente por `(workspace_id, channel, wa_identity)`. Quando `name_source='manual'`, o nome nunca é sobrescrito por `profile_name` de webhooks inbound. | *Usuário Solto*, *Lead Duplicado* |
| **Ficha de Qualificação (`ficha` JSONB)** | Dicionário dinâmico de atributos extraídos pela IA ou preenchidos pelo operador; atualizações via `PUT /contacts/{id}/ficha` fazem merge campo a campo onde `null` remove a chave. | *Observação Estática* |
| **Janela de 24h & Template HSM** | Regra oficial da Meta: se `last_inbound_at` > 24h (ou ausente) em canal `whatsapp`, o envio de texto livre retorna `400 WINDOW_24H_CLOSED`, exigindo `message_type='template'`. | *Disparo Livre Fora da Janela* |
| **Lead & Evento Auditado de Estágio** | Oportunidade comercial no Pipeline Kanban (`novo`, `qualificado`, `agendado`, `proposta`, `ganho`, `perdido`). Toda transição gera um `ConversaLeadStageEvent` imutável e preenche `closed_at` em `ganho`/`perdido`. | *Card sem Histórico* |
| **Compromisso Anti-Conflito (`Booking`)** | Agendamento vinculado a um especialista com verificação determinística de sobreposição (`starts_at < existing.ends_at AND ends_at > existing.starts_at`), retornando `409 BOOKING_SLOT_CONFLICT`. | *Evento Duplo* |
| **Laboratório de IA & Juiz LLM (`is_test`)** | Bateria de simulação controlada com persona sintética avaliada por nota de 0 a 100 (`judge_score`). Registros com `is_test=True` são estritamente isolados das métricas reais do funil. | *Teste em Produção* |
| **Atribuição Meta CAPI (`ctwa_clid`)** | Rastreamento do identificador Click-to-WhatsApp (`ctwa_clid`) desde o anúncio até os eventos de conversão (`Lead`, `QualifiedLead`, `Schedule`, `Purchase`) enviados à Meta Conversions API. | *Pixel Desconectado* |

---

## 3. Matriz de De-Para de Dados e ETL (`etl_migrate.py`)

| Tabela Legada (Drizzle) | Tabela SoftForge (`models.py`) | Chave Antiga → UUIDv5 | Migração Alembic |
| :--- | :--- | :--- | :--- |
| `whatsapp_credentials` / `meta_credentials` | `conversa_channel_connections` | `legacy_to_uuid("channel", id)` | `0022_add_conversa_phase2_slices` |
| `template` | `conversa_templates` | `legacy_to_uuid("template", id)` | `0022_add_conversa_phase2_slices` |
| `contact` | `conversa_contacts` | `legacy_to_uuid("contact", id)` | `0022_add_conversa_phase2_slices` |
| `conversation` | `conversa_threads` | `legacy_to_uuid("thread", id)` | `0022_add_conversa_phase2_slices` |
| `message` | `conversa_thread_messages` | `legacy_to_uuid("message", id)` | `0022_add_conversa_phase2_slices` |
| `whatsapp_group` | `conversa_whatsapp_groups` | `legacy_to_uuid("group", id)` | `0022_add_conversa_phase2_slices` |
| `whatsapp_group_message` | `conversa_whatsapp_group_messages` | `legacy_to_uuid("group_msg", id)` | `0022_add_conversa_phase2_slices` |
| `social_post` | `conversa_social_posts` | `legacy_to_uuid("social_post", id)` | `0022_add_conversa_phase2_slices` |
| `social_interaction` | `conversa_social_interactions` | `legacy_to_uuid("social_inter", id)` | `0022_add_conversa_phase2_slices` |
| `lead` | `conversa_leads` | `legacy_to_uuid("lead", id)` | `0023_add_conversa_phase3_slices` |
| `lead_stage_event` | `conversa_lead_stage_events` | `legacy_to_uuid("stage_event", id)` | `0023_add_conversa_phase3_slices` |
| `booking` | `conversa_bookings` | `legacy_to_uuid("booking", id)` | `0023_add_conversa_phase3_slices` |
| `agent_profile` | `conversa_agent_configs` | `legacy_to_uuid("agent_cfg", id)` | `0023_add_conversa_phase3_slices` |
| `agent_test_run` | `conversa_lab_runs` | `legacy_to_uuid("lab_run", id)` | `0023_add_conversa_phase3_slices` |
| `conversion_event` | `conversa_capi_events` | `legacy_to_uuid("capi_event", id)` | `0023_add_conversa_phase3_slices` |

---

## 4. Checklist de Validação Final

- [x] Fatia vertical implementada em `apps/api/src/slices/conversa/` com 15 tabelas (`0022` e `0023`).
- [x] 9 Views Frontend nativas no App `Conversa` (`/app/conversa/*`) 100% conformes com `DESIGN.md` (`sf audit-design`).
- [x] Auditoria de conformidade aprovada: `python tools/scripts/reverse_engineering.py audit --slice conversa`.
- [x] Contratos exportados: `python tools/scripts/export_openapi.py`.
- [x] Testes e guardrails 100% aprovados: `python tools/scripts/verify.py`.
- [x] `Glossario.md` e relatórios sincronizados no Obsidian (`5. Agêntico/Projetos/softforge.redepronta.com/`).
