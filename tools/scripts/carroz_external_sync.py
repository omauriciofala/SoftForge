#!/usr/bin/env python3
"""CLI do módulo Carroz — Cadastro em lote e sincronização de Vitrines Externas via Agêntico.

Uso:
  python3 tools/scripts/carroz_external_sync.py enqueue <url1> [url2 ...] [--agent agy] [--auto-daily]
  python3 tools/scripts/carroz_external_sync.py assisted <source_id> --file <snapshot.html|json> [--agent agy]
  python3 tools/scripts/carroz_external_sync.py list

Variáveis de ambiente opcionais:
  SOFTFORGE_API_URL       (padrão: https://sf.redepronta.com)
  SOFTFORGE_API_TOKEN     Token JWT/PAT Bearer do usuário operador
  SOFTFORGE_WORKSPACE_ID  UUID do workspace (se omitido, usa o primeiro workspace acessível)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def _api_request(
    base_url: str,
    token: str,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
) -> Any:
    url = f"{base_url.rstrip('/')}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(f"Erro HTTP {exc.code} em {method} {path}: {body}", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as exc:
        print(f"Falha de conexão em {url}: {exc.reason}", file=sys.stderr)
        sys.exit(1)


def _resolve_workspace_id(base_url: str, token: str, explicit_ws: str | None) -> str:
    if explicit_ws and explicit_ws.strip():
        return explicit_ws.strip()
    workspaces = _api_request(base_url, token, "GET", "/api/v1/workspaces")
    if isinstance(workspaces, dict) and isinstance(workspaces.get("items"), list):
        items = workspaces["items"]
    elif isinstance(workspaces, list):
        items = workspaces
    else:
        items = []
    if not items:
        print(
            "Nenhum workspace encontrado. Informe --workspace-id ou SOFTFORGE_WORKSPACE_ID.",
            file=sys.stderr,
        )
        sys.exit(1)
    return str(items[0]["id"])


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Gerenciar Vitrines Externas do Carroz via API e App Agêntico."
    )
    parser.add_argument(
        "--api-url",
        default=os.getenv("SOFTFORGE_API_URL", "https://sf.redepronta.com"),
        help="URL base da API SoftForge",
    )
    parser.add_argument(
        "--token",
        default=os.getenv("SOFTFORGE_API_TOKEN") or os.getenv("SF_API_TOKEN") or "",
        help="Token Bearer de autenticação (ou SOFTFORGE_API_TOKEN)",
    )
    parser.add_argument(
        "--workspace-id",
        default=os.getenv("SOFTFORGE_WORKSPACE_ID", ""),
        help="UUID do workspace (ou SOFTFORGE_WORKSPACE_ID)",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_enq = sub.add_parser("enqueue", help="Cadastrar URLs em lote e disparar captação no Agêntico")
    p_enq.add_argument("urls", nargs="+", help="Uma ou mais URLs de estoques externos")
    p_enq.add_argument(
        "--agent",
        default="agy",
        choices=["agy", "claude", "codex", "opencode", "hermes"],
        help="Perfil de agente executor no Agêntico",
    )
    p_enq.add_argument(
        "--auto-daily",
        action="store_true",
        help="Ativar sincronização diária automática para as vitrines cadastradas",
    )
    p_enq.add_argument(
        "--no-dispatch",
        action="store_true",
        help="Cadastrar sem despachar imediatamente para o Agêntico",
    )

    p_ass = sub.add_parser(
        "assisted",
        help="Enviar HTML/texto/JSON colado do navegador para importação assistida",
    )
    p_ass.add_argument("source_id", help="UUID da Vitrine Externa")
    p_ass.add_argument("--file", required=True, help="Caminho do arquivo HTML/texto/JSON")
    p_ass.add_argument(
        "--agent",
        default=None,
        choices=["agy", "claude", "codex", "opencode", "hermes"],
        help="Perfil de agente executor opcional",
    )

    sub.add_parser("list", help="Listar Vitrines Externas configuradas")

    p_bf = sub.add_parser(
        "backfill-photos",
        help="Reimportar fotos faltantes dos veículos ativos consultando a external_url",
    )
    p_bf.add_argument("source_id", nargs="?", help="UUID da Vitrine Externa (omitido se --all)")
    p_bf.add_argument(
        "--all",
        action="store_true",
        help="Executar backfill para todas as Vitrines Externas do workspace",
    )
    p_bf.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Máximo de veículos sem foto por vitrine (1 a 500)",
    )

    args = parser.parse_args()
    token = (args.token or "").strip()
    if not token:
        print(
            "Token obrigatório: informe --token <jwt> ou defina SOFTFORGE_API_TOKEN.",
            file=sys.stderr,
        )
        return 1

    ws_id = _resolve_workspace_id(args.api_url, token, args.workspace_id)

    if args.command == "enqueue":
        res = _api_request(
            args.api_url,
            token,
            "POST",
            f"/api/v1/workspaces/{ws_id}/carroz/external-sources/batch",
            payload={
                "urls": args.urls,
                "agent_profile": args.agent,
                "auto_sync_daily": bool(args.auto_daily),
                "dispatch_now": not bool(args.no_dispatch),
            },
        )
        created = res.get("created", [])
        skipped = res.get("skipped_urls", [])
        print(f"Vitrines criadas: {len(created)} | Já existentes/ignoradas: {len(skipped)}")
        for item in created:
            print(
                f"  - {item['id']} | {item['source_url']} | plataforma={item['platform_hint']} "
                f"| status={item['sync_status']} | dev_task={item.get('last_dev_task_code') or '-'}"
            )
        for url in skipped:
            print(f"  * Ignorada (duplicada): {url}")
        return 0

    if args.command == "assisted":
        file_path = Path(args.file)
        if not file_path.is_file():
            print(f"Arquivo não encontrado: {file_path}", file=sys.stderr)
            return 1
        raw_content = file_path.read_text(encoding="utf-8", errors="replace")
        res = _api_request(
            args.api_url,
            token,
            "POST",
            f"/api/v1/workspaces/{ws_id}/carroz/external-sources/{args.source_id}/assisted-import",
            payload={
                "raw_content": raw_content,
                "agent_profile": args.agent,
            },
        )
        print(
            f"Importação assistida enfileirada: source={res['source']['id']} "
            f"| dev_task={res.get('dev_task_code') or '-'} | dispatch={res.get('dispatch_status')}"
        )
        return 0

    if args.command == "list":
        rows = _api_request(
            args.api_url,
            token,
            "GET",
            f"/api/v1/workspaces/{ws_id}/carroz/external-sources",
        )
        if not rows:
            print("Nenhuma Vitrine Externa cadastrada.")
            return 0
        for row in rows:
            name = row.get("name") or "(sem nome)"
            print(
                f"- {row['id']} | {name} | {row['source_url']} | {row['platform_hint']} "
                f"| status={row['sync_status']} | veiculos={row['vehicles_count']} "
                f"| daily={'sim' if row.get('auto_sync_daily') else 'não'} "
                f"| tarefa={row.get('last_dev_task_code') or '-'}"
            )
        return 0

    if args.command == "backfill-photos":
        target_ids: list[str] = []
        if args.all:
            rows = _api_request(
                args.api_url,
                token,
                "GET",
                f"/api/v1/workspaces/{ws_id}/carroz/external-sources",
            )
            target_ids = [str(r["id"]) for r in (rows or [])]
        elif args.source_id:
            target_ids = [args.source_id.strip()]
        else:
            print("Informe <source_id> ou --all.", file=sys.stderr)
            return 1

        for sid in target_ids:
            res = _api_request(
                args.api_url,
                token,
                "POST",
                f"/api/v1/workspaces/{ws_id}/carroz/external-sources/{sid}/backfill-photos",
                payload={"limit": max(1, min(int(args.limit), 500))},
            )
            print(
                f"[{sid}] analisados={res['vehicles_scanned']} | "
                f"atualizados={res['vehicles_updated']} | "
                f"sem_fotos_origem={res['vehicles_without_remote_photos']} | "
                f"fotos_adicionadas={res['photos_added']} | "
                f"falhas={res['photos_failed']}"
            )
            for err in res.get("errors", [])[:5]:
                print(f"    ! {err}")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
