# Política de Segurança

## Reportando uma Vulnerabilidade

Se você descobrir uma vulnerabilidade de segurança no **SoftForge**, por favor **não abra uma issue pública**.

Em vez disso, reporte de forma privada pelo recurso **Private Vulnerability Reporting** do GitHub: aba `Security` → `Advisories` → `Report a vulnerability`. O relato fica visível apenas para os mantenedores até a correção ser publicada.

Inclua no relato, sempre que possível:
- Descrição clara da vulnerabilidade e impacto estimado;
- Passos para reproduzir ou prova de conceito (PoC);
- Versão/commit afetado e sugestões de mitigação, se houver.

## Boas Práticas de Deploy

- Nunca versione arquivos `.env`, `.env.prod`, chaves privadas ou dumps de banco de dados.
- Em produção, defina valores fortes e exclusivos para `SECRET_KEY`, `POSTGRES_PASSWORD`, `WHATSAPP_WEBHOOK_SECRET` e credenciais OAuth.
- Mantenha a API atrás de proxy reverso com TLS (HTTPS) e `ENVIRONMENT=production` (que ativa fail-fast para segredos padrão e validações de segurança).
