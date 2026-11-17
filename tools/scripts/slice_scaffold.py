import argparse
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BACKEND_TEMPLATES = {
    "__init__.py": '"""{cap_name} vertical slice."""\n',
    "models.py": '''import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from src.core.database import Base


class {cap_singular}(Base):
    __tablename__ = "{name}"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
''',
    "schemas.py": '''import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class {cap_singular}Create(BaseModel):
    title: str = Field(min_length=2, max_length=150, description="Título do registro")
    description: str | None = Field(default=None, max_length=1000)


class {cap_singular}Update(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=150)
    description: str | None = None
    is_active: bool | None = None


class {cap_singular}Response(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    title: str
    description: str | None
    is_active: bool
    created_at: datetime
''',
    "service.py": '''import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.errors import NotFoundException
from src.{package}.{name}.models import {cap_singular}
from src.{package}.{name}.schemas import {cap_singular}Create, {cap_singular}Update


async def create_{singular}(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    req: {cap_singular}Create,
) -> {cap_singular}:
    item = {cap_singular}(
        workspace_id=workspace_id,
        title=req.title,
        description=req.description,
    )
    session.add(item)
    await session.flush()
    return item


async def list_{name}(
    session: AsyncSession,
    workspace_id: uuid.UUID,
) -> list[{cap_singular}]:
    stmt = (
        select({cap_singular})
        .where({cap_singular}.workspace_id == workspace_id)
        .order_by({cap_singular}.created_at.desc())
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_{singular}(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
) -> {cap_singular}:
    stmt = select({cap_singular}).where(
        {cap_singular}.id == item_id,
        {cap_singular}.workspace_id == workspace_id,
    )
    result = await session.execute(stmt)
    item = result.scalar_one_or_none()
    if not item:
        raise NotFoundException(message="{cap_singular} não encontrado")
    return item


async def update_{singular}(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    req: {cap_singular}Update,
) -> {cap_singular}:
    item = await get_{singular}(session, workspace_id, item_id)
    if req.title is not None:
        item.title = req.title
    if req.description is not None:
        item.description = req.description
    if req.is_active is not None:
        item.is_active = req.is_active
    await session.flush()
    return item


async def delete_{singular}(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
) -> None:
    item = await get_{singular}(session, workspace_id, item_id)
    await session.delete(item)
    await session.flush()
''',
    "router.py": '''import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.{package}.{name}.schemas import (
    {cap_singular}Create,
    {cap_singular}Response,
    {cap_singular}Update,
)
from src.{package}.{name}.service import (
    create_{singular},
    delete_{singular},
    get_{singular},
    list_{name},
    update_{singular},
)
from src.slices.workspaces.dependencies import require_workspace_role
from src.slices.workspaces.models import WorkspaceMember, WorkspaceRole

router = APIRouter(prefix="/workspaces/{{workspace_id}}/{route_slug}", tags=["{cap_name}"])


@router.post("", response_model={cap_singular}Response, status_code=status.HTTP_201_CREATED)
async def create(
    workspace_id: uuid.UUID,
    req: {cap_singular}Create,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> {cap_singular}Response:
    _ = membership
    item = await create_{singular}(session, workspace_id, req)
    return {cap_singular}Response.model_validate(item)


@router.get("", response_model=list[{cap_singular}Response])
async def list_all(
    workspace_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[{cap_singular}Response]:
    _ = membership
    items = await list_{name}(session, workspace_id)
    return [{cap_singular}Response.model_validate(i) for i in items]


@router.get("/{{item_id}}", response_model={cap_singular}Response)
async def get_by_id(
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.VIEWER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> {cap_singular}Response:
    _ = membership
    item = await get_{singular}(session, workspace_id, item_id)
    return {cap_singular}Response.model_validate(item)


@router.patch("/{{item_id}}", response_model={cap_singular}Response)
async def update(
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    req: {cap_singular}Update,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.MEMBER))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> {cap_singular}Response:
    _ = membership
    item = await update_{singular}(session, workspace_id, item_id, req)
    return {cap_singular}Response.model_validate(item)


@router.delete("/{{item_id}}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(
    workspace_id: uuid.UUID,
    item_id: uuid.UUID,
    membership: Annotated[WorkspaceMember, Depends(require_workspace_role(WorkspaceRole.ADMIN))],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    _ = membership
    await delete_{singular}(session, workspace_id, item_id)
''',
    "mcp.py": '''"""Ferramentas MCP (Model Context Protocol) da fatia {name}."""

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.{package}.{name}.schemas import {cap_singular}Create, {cap_singular}Response
from src.{package}.{name}.service import create_{singular}, get_{singular}, list_{name}

SLICE_MCP_META = {{
    "slice_id": "{name}",
    "slice_label": "{cap_name}",
    "category": "addon",
    "description": "Ferramentas MCP da fatia {cap_name}.",
}}

TOOLS_DEFINITIONS: list[dict[str, Any]] = [
    {{
        "name": "list_{name}",
        "description": "Lista registros da fatia {cap_name} no workspace ativo.",
        "required_scope": "read",
        "inputSchema": {{
            "type": "object",
            "properties": {{}},
        }},
    }},
    {{
        "name": "get_{singular}",
        "description": "Obtém um registro da fatia {cap_name} pelo ID.",
        "required_scope": "read",
        "inputSchema": {{
            "type": "object",
            "properties": {{
                "item_id": {{"type": "string", "description": "UUID do registro"}},
            }},
            "required": ["item_id"],
        }},
    }},
    {{
        "name": "create_{singular}",
        "description": "Cria um novo registro na fatia {cap_name}.",
        "required_scope": "write",
        "inputSchema": {{
            "type": "object",
            "properties": {{
                "title": {{"type": "string", "description": "Título do registro"}},
                "description": {{"type": "string", "description": "Descrição opcional"}},
            }},
            "required": ["title"],
        }},
    }},
]


async def execute_slice_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user: Any = None,
) -> dict[str, Any]:
    _ = user
    if tool_name == "list_{name}":
        items = await list_{name}(session, workspace_id)
        items_payload = [{cap_singular}Response.model_validate(i).model_dump(mode="json") for i in items]
        return {{"content": [{{"type": "text", "text": json.dumps({{"items": items_payload, "total": len(items_payload)}}, indent=2)}}]}}

    if tool_name == "get_{singular}":
        item_id = uuid.UUID(str(arguments["item_id"]))
        item = await get_{singular}(session, workspace_id, item_id)
        item_payload = {cap_singular}Response.model_validate(item).model_dump(mode="json")
        return {{"content": [{{"type": "text", "text": json.dumps(item_payload, indent=2)}}]}}

    if tool_name == "create_{singular}":
        req = {cap_singular}Create(
            title=str(arguments["title"]),
            description=arguments.get("description"),
        )
        item = await create_{singular}(session, workspace_id, req)
        await session.commit()
        created_payload = {cap_singular}Response.model_validate(item).model_dump(mode="json")
        return {{"content": [{{"type": "text", "text": json.dumps(created_payload, indent=2)}}]}}

    return {{"content": [{{"type": "text", "text": f"Tool desconhecida: {{tool_name}}"}}], "isError": True}}
''',
}

FRONTEND_META_TEMPLATE = '''import {{ IconListDetails }} from "@tabler/icons-react";
import type {{ FeatureMetadata }} from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {{
  id: "{name}",
  slug: "{route_slug}",
  label: "{cap_label}",
  icon: IconListDetails,
  exportName: "{cap_name}View",
  category: "addon",
  order: 150,
  showInSidebar: true,
}};
'''

FRONTEND_API_TEMPLATE = '''import {{ AXIOS_INSTANCE }} from "@/lib/api-client";

export interface {cap_singular}Item {{
  id: string;
  workspace_id: string;
  title: string;
  description: string | null;
  is_active: boolean;
  created_at: string;
}}

export interface {cap_singular}CreateInput {{
  title: string;
  description?: string | null;
}}

export interface {cap_singular}UpdateInput {{
  title?: string;
  description?: string | null;
  is_active?: boolean;
}}

export async function list{cap_name}(workspaceId: string): Promise<{cap_singular}Item[]> {{
  const res = await AXIOS_INSTANCE.get<{cap_singular}Item[]>(
    `/api/v1/workspaces/${{workspaceId}}/{route_slug}`
  );
  return Array.isArray(res.data) ? res.data : [];
}}

export async function create{cap_singular}(
  workspaceId: string,
  payload: {cap_singular}CreateInput
): Promise<{cap_singular}Item> {{
  const res = await AXIOS_INSTANCE.post<{cap_singular}Item>(
    `/api/v1/workspaces/${{workspaceId}}/{route_slug}`,
    payload
  );
  return res.data;
}}

export async function update{cap_singular}(
  workspaceId: string,
  itemId: string,
  payload: {cap_singular}UpdateInput
): Promise<{cap_singular}Item> {{
  const res = await AXIOS_INSTANCE.patch<{cap_singular}Item>(
    `/api/v1/workspaces/${{workspaceId}}/{route_slug}/${{itemId}}`,
    payload
  );
  return res.data;
}}

export async function delete{cap_singular}(workspaceId: string, itemId: string): Promise<void> {{
  await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${{workspaceId}}/{route_slug}/${{itemId}}`);
}}
'''

FRONTEND_VIEW_TEMPLATE = '''import React, {{ useMemo, useState }} from "react";
import {{ useMutation, useQuery, useQueryClient }} from "@tanstack/react-query";
import {{ IconEdit, IconTrash }} from "@tabler/icons-react";
import {{ ActionMenu, ActionMenuItem }} from "@/components/ui/action-menu";
import {{ Button }} from "@/components/ui/button";
import {{ ClearableInput }} from "@/components/ui/clearable-input";
import {{ DataTableCard, EmptyState }} from "@/components/ui/data-table-card";
import {{ Modal }} from "@/components/ui/modal";
import {{ ListingFilters, ListingHeader }} from "@/components/ui/page-header";
import {{ Switch }} from "@/components/ui/switch";
import {{ useWorkspaces }} from "@/features/workspaces/WorkspaceContext";
import {{
  type {cap_singular}Item,
  create{cap_singular},
  delete{cap_singular},
  list{cap_name},
  update{cap_singular},
}} from "./{camel_singular}Api";

export {{ FEATURE_META }} from "./meta";

const TABLE_KEY = "{route_slug}-table";

export const {cap_name}View: React.FC = () => {{
  const {{ activeWorkspace }} = useWorkspaces();
  const workspaceId = activeWorkspace?.id ?? "";
  const queryClient = useQueryClient();

  const [search, setSearch] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<{cap_singular}Item | null>(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");

  const queryKey = useMemo(() => ["{name}", workspaceId] as const, [workspaceId]);

  const {{ data: items = [], isLoading }} = useQuery({{
    queryKey,
    queryFn: () => list{cap_name}(workspaceId),
    enabled: Boolean(workspaceId),
  }});

  const saveMutation = useMutation({{
    mutationFn: async () => {{
      const cleanTitle = title.trim();
      const cleanDesc = description.trim() || null;
      if (editingItem) {{
        return update{cap_singular}(workspaceId, editingItem.id, {{
          title: cleanTitle,
          description: cleanDesc,
        }});
      }}
      return create{cap_singular}(workspaceId, {{
        title: cleanTitle,
        description: cleanDesc,
      }});
    }},
    onSuccess: () => {{
      void queryClient.invalidateQueries({{ queryKey }});
      setModalOpen(false);
      setEditingItem(null);
      setTitle("");
      setDescription("");
    }},
  }});

  const toggleMutation = useMutation({{
    mutationFn: ({{ id, next }}: {{ id: string; next: boolean }}) =>
      update{cap_singular}(workspaceId, id, {{ is_active: next }}),
    onSuccess: () => {{
      void queryClient.invalidateQueries({{ queryKey }});
    }},
  }});

  const deleteMutation = useMutation({{
    mutationFn: (itemId: string) => delete{cap_singular}(workspaceId, itemId),
    onSuccess: () => {{
      void queryClient.invalidateQueries({{ queryKey }});
    }},
  }});

  const filteredItems = useMemo(() => {{
    const term = search.trim().toLowerCase();
    if (!term) return items;
    return items.filter(
      (i) =>
        i.title.toLowerCase().includes(term) ||
        (i.description ?? "").toLowerCase().includes(term)
    );
  }}, [items, search]);

  const openCreateModal = () => {{
    setEditingItem(null);
    setTitle("");
    setDescription("");
    setModalOpen(true);
  }};

  const openEditModal = (item: {cap_singular}Item) => {{
    setEditingItem(item);
    setTitle(item.title);
    setDescription(item.description ?? "");
    setModalOpen(true);
  }};

  return (
    <div className="space-y-4">
      <ListingHeader
        title="{cap_label}"
        subtitle="Gestão de registros do módulo."
        primaryActionLabel="Novo Registro"
        onPrimaryAction={{openCreateModal}}
      />

      <ListingFilters
        search={{search}}
        onSearchChange={{setSearch}}
        searchPlaceholder="Filtrar registros..."
        tableKey={{TABLE_KEY}}
      />

      <DataTableCard tableKey={{TABLE_KEY}}>
        {{isLoading ? (
          <div className="py-10 text-center text-xs text-muted-foreground">
            Carregando registros...
          </div>
        ) : filteredItems.length === 0 ? (
          <EmptyState
            title="Nenhum registro encontrado"
            description="Cadastre o primeiro registro para começar."
            actionLabel="Novo Registro"
            onAction={{openCreateModal}}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/40 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="w-10 px-3 py-2.5">Ações</th>
                  <th className="px-3 py-2.5">Título</th>
                  <th className="px-3 py-2.5">Descrição</th>
                  <th className="w-24 px-3 py-2.5">Ativo</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {{filteredItems.map((item) => (
                  <tr key={{item.id}} className="hover:bg-muted/30">
                    <td className="px-3 py-2">
                      <ActionMenu>
                        <ActionMenuItem
                          icon={{<IconEdit size={{14}} />}}
                          label="Editar"
                          onClick={{() => openEditModal(item)}}
                        />
                        <ActionMenuItem
                          icon={{<IconTrash size={{14}} />}}
                          label="Excluir"
                          variant="danger"
                          onClick={{() => deleteMutation.mutate(item.id)}}
                        />
                      </ActionMenu>
                    </td>
                    <td className="px-3 py-2 font-medium text-foreground">{{item.title}}</td>
                    <td className="px-3 py-2 text-muted-foreground">
                      {{item.description || "—"}}
                    </td>
                    <td className="px-3 py-2">
                      <Switch
                        checked={{item.is_active}}
                        onCheckedChange={{(checked) =>
                          toggleMutation.mutate({{ id: item.id, next: checked }})
                        }}
                      />
                    </td>
                  </tr>
                ))}}
              </tbody>
            </table>
          </div>
        )}}
      </DataTableCard>

      <Modal
        open={{modalOpen}}
        onClose={{() => setModalOpen(false)}}
        size="md"
        title={{editingItem ? "Editar Registro" : "Novo Registro"}}
        subtitle="Preencha os campos obrigatórios abaixo."
        footer={{
          <div className="flex w-full items-center justify-end gap-2">
            <Button variant="outline" size="sm" onClick={{() => setModalOpen(false)}}>
              Cancelar
            </Button>
            <Button
              size="sm"
              disabled={{title.trim().length < 2 || saveMutation.isPending}}
              onClick={{() => saveMutation.mutate()}}
            >
              {{saveMutation.isPending ? "Salvando..." : "Salvar"}}
            </Button>
          </div>
        }}
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-foreground">Título *</label>
            <ClearableInput
              value={{title}}
              onChange={{(e) => setTitle(e.target.value)}}
              onClear={{() => setTitle("")}}
              placeholder="Informe o título..."
            />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-foreground">Descrição</label>
            <ClearableInput
              value={{description}}
              onChange={{(e) => setDescription(e.target.value)}}
              onClear={{() => setDescription("")}}
              placeholder="Descrição opcional..."
            />
          </div>
        </div>
      </Modal>
    </div>
  );
}};
'''


def _to_pascal_case(raw: str) -> str:
    parts = [p for p in re.split(r"[_\-\s]+", raw.strip()) if p]
    return "".join(p[:1].upper() + p[1:] for p in parts)


def _to_camel_case(raw: str) -> str:
    pascal = _to_pascal_case(raw)
    return (pascal[:1].lower() + pascal[1:]) if pascal else ""


def _to_human_label(raw: str) -> str:
    parts = [p for p in re.split(r"[_\-\s]+", raw.strip()) if p]
    return " ".join(p.capitalize() for p in parts)


def scaffold_slice(
    name: str,
    app: bool = False,
    backend_only: bool = False,
    root_dir: Path | None = None,
) -> Path | None:
    clean_name = re.sub(r"[^a-z0-9_]", "_", name.lower().strip()).strip("_")
    if not clean_name:
        raise ValueError("Nome de fatia inválido.")

    singular = clean_name[:-1] if clean_name.endswith("s") and len(clean_name) > 2 else clean_name
    cap_name = _to_pascal_case(clean_name)
    cap_singular = _to_pascal_case(singular)
    camel_singular = _to_camel_case(singular)
    cap_label = _to_human_label(clean_name)
    route_slug = clean_name.replace("_", "-")

    package = "app_slices" if app else "slices"
    other_package = "slices" if app else "app_slices"
    effective_root = root_dir or Path(__file__).resolve().parent.parent.parent
    src_dir = effective_root / "apps" / "api" / "src"
    slice_dir = src_dir / package / clean_name
    tests_dir = slice_dir / "tests"
    web_feature_dir = effective_root / "apps" / "web" / "src" / "features" / clean_name

    if slice_dir.exists():
        print(f"⚠️ A fatia '{clean_name}' já existe em {slice_dir}")
        return None
    if (src_dir / other_package / clean_name).exists():
        print(
            f"⚠️ Já existe uma fatia '{clean_name}' em src/{other_package}/. "
            "Escolha outro nome (colisão de rotas/tabelas)."
        )
        return None

    os.makedirs(tests_dir, exist_ok=True)

    subs = {
        "name": clean_name,
        "singular": singular,
        "cap_name": cap_name,
        "cap_singular": cap_singular,
        "camel_singular": camel_singular,
        "cap_label": cap_label,
        "route_slug": route_slug,
        "package": package,
    }

    for filename, tmpl in BACKEND_TEMPLATES.items():
        file_path = slice_dir / filename
        file_path.write_text(tmpl.format(**subs), encoding="utf-8")

    test_file = tests_dir / f"test_{clean_name}_slice.py"
    test_content = f'''import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_{clean_name}_slice_lifecycle(client: AsyncClient) -> None:
    # 1. Registrar usuário e obter token
    reg = await client.post(
        "/api/v1/auth/register",
        json={{"email": "{clean_name}@test.com", "password": "Password123!", "full_name": "{cap_label} Tester"}},
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={{"email": "{clean_name}@test.com", "password": "Password123!"}},
    )
    headers = {{"Authorization": f"Bearer {{login.json()['access_token']}}"}}

    # 2. Criar workspace
    ws_res = await client.post(
        "/api/v1/workspaces",
        json={{"name": "{cap_label} Org", "slug": "{route_slug}-org"}},
        headers=headers,
    )
    workspace_id = ws_res.json()["id"]

    # 3. Criar registro na fatia {clean_name}
    item_res = await client.post(
        f"/api/v1/workspaces/{{workspace_id}}/{route_slug}",
        json={{"title": "Exemplo Inicial de {cap_singular}"}},
        headers=headers,
    )
    assert item_res.status_code == 201

    # 4. Listar registros
    list_res = await client.get(f"/api/v1/workspaces/{{workspace_id}}/{route_slug}", headers=headers)
    assert list_res.status_code == 200
    assert len(list_res.json()) >= 1
'''
    test_file.write_text(test_content, encoding="utf-8")

    if not backend_only:
        os.makedirs(web_feature_dir, exist_ok=True)
        (web_feature_dir / "meta.ts").write_text(
            FRONTEND_META_TEMPLATE.format(**subs), encoding="utf-8"
        )
        (web_feature_dir / f"{camel_singular}Api.ts").write_text(
            FRONTEND_API_TEMPLATE.format(**subs), encoding="utf-8"
        )
        (web_feature_dir / f"{cap_name}View.tsx").write_text(
            FRONTEND_VIEW_TEMPLATE.format(**subs), encoding="utf-8"
        )

    print(f"✨ Fatia vertical backend criada em: {slice_dir}")
    if not backend_only:
        print(f"✨ Feature frontend lazy (meta.ts + *Api.ts + *View.tsx) criada em: {web_feature_dir}")
    print("👉 Autodiscovery ativo (backend: discovery.py | frontend: registry.tsx).")
    migrate_flag = " --app" if app else ""
    print(f'👉 Migração: python tools/scripts/migrate.py makemigrations "add {clean_name}"{migrate_flag}')
    print("👉 Valide com: ./tools/sf-cli/target/release/sf audit-design && python3 tools/scripts/verify.py")
    return slice_dir


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scaffold Fullstack de nova fatia vertical no SoftForge")
    parser.add_argument("--name", help="Nome da fatia no plural em snake_case (ex: invoices, work_orders)")
    parser.add_argument(
        "--app",
        action="store_true",
        help="Cria a fatia em src/app_slices (slice do produto) em vez de src/slices (framework)",
    )
    parser.add_argument(
        "--backend-only",
        action="store_true",
        help="Gera apenas a fatia Python no backend sem criar a pasta em apps/web/src/features/",
    )
    parser.add_argument(
        "--init-ai",
        action="store_true",
        help="Inicializa ou atualiza as diretrizes e skills de IA (.agents/skills, AGENTS.md, etc.)",
    )
    args = parser.parse_args()

    if args.init_ai:
        try:
            from tools.scripts.init_project_ai import sync_ai_guidelines
        except ImportError:
            from init_project_ai import sync_ai_guidelines
        repo_root = Path(__file__).resolve().parent.parent.parent
        sync_ai_guidelines(repo_root)

    if args.name:
        scaffold_slice(args.name, app=args.app, backend_only=args.backend_only)
    elif not args.init_ai:
        parser.print_help()
        sys.exit(1)
