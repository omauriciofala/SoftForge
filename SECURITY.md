# Política de Segurança

## Reportando uma Vulnerabilidade

Se você descobrir uma vulnerabilidade de segurança no **SoftForge**, por favor **não abra uma issue pública**.

Este repositório é privado: abra uma **issue interna** com o label `security` e restrinja os detalhes sensíveis (credenciais, tokens, dados pessoais) ao mínimo necessário.

Inclua no relato, sempre que possível:
- Descrição clara da vulnerabilidade e impacto estimado;
- Passos para reproduzir ou prova de conceito (PoC);
- Versão/commit afetado e sugestões de mitigação, se houver.

## Boas Práticas de Deploy

- Nunca versione arquivos `.env`, `.env.prod`, chaves privadas ou dumps de banco de dados.
- Em produção, defina valores fortes e exclusivos para `SECRET_KEY`, `POSTGRES_PASSWORD`, `WHATSAPP_WEBHOOK_SECRET` e credenciais OAuth.
- Mantenha a API atrás de proxy reverso com TLS (HTTPS) e `ENVIRONMENT=production` (que ativa fail-fast para segredos padrão e validações de segurança).
