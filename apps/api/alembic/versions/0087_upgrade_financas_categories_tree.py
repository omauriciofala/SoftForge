"""Migração Alembic 0087 — Índice hierárquico e Plano de Contas em 3 níveis (Finanças).

Revision ID: 0087_upgrade_financas_categories_tree
Revises: 0086_add_storage_explorer_indexes
Create Date: 2026-12-10 12:05:00.000000
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision: str = "0087_upgrade_financas_categories_tree"
down_revision: str | Sequence[str] | None = "0086_add_storage_explorer_indexes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LEGACY_FLAT_CODES: frozenset[str] = frozenset(
    {
        "1.01",
        "1.02",
        "1.03",
        "1.04",
        "1.05",
        "2.01",
        "2.02",
        "2.03",
        "2.04",
        "2.05",
        "2.06",
        "2.07",
        "2.08",
    }
)

DEFAULT_HIERARCHICAL_CATEGORIES: tuple[tuple[str, str, str, str | None, str], ...] = (
    # Receitas (1.x)
    ("1.1", "RECEITAS OPERACIONAIS", "income", None, "Entradas operacionais principais do negócio."),
    ("1.1.01", "SERVIÇOS E RECORRÊNCIA", "income", "1.1", "Faturamento recorrente, contratos e serviços."),
    ("1.1.01.01", "Mensalidades e Contratos", "income", "1.1.01", "Faturamento recorrente e assinaturas ativas."),
    ("1.1.01.02", "Projetos, Implantações e Consultoria", "income", "1.1.01", "Receitas de escopo fechado e ativações."),
    ("1.1.02", "VENDAS DE PRODUTOS", "income", "1.1", "Comercialização de materiais, hardware e mercadorias."),
    ("1.1.02.01", "Venda de Produtos e Equipamentos", "income", "1.1.02", "Venda direta de equipamentos e insumos."),
    ("1.2", "RECEITAS FINANCEIRAS E OUTRAS", "income", None, "Juros, rendimentos e entradas não operacionais."),
    ("1.2.01", "RECEITAS FINANCEIRAS", "income", "1.2", "Ganhos sobre aplicações, juros e descontos."),
    ("1.2.01.01", "Rendimentos de Aplicações", "income", "1.2.01", "Rentabilidade de contas remuneradas e CDBs."),
    ("1.2.01.02", "Juros e Multas Recebidos", "income", "1.2.01", "Encargos recebidos por atraso de clientes."),
    ("1.2.01.03", "Descontos Obtidos", "income", "1.2.01", "Descontos financeiros concedidos por fornecedores."),
    ("1.2.02", "OUTRAS ENTRADAS", "income", "1.2", "Reembolsos, recuperações e créditos diversos."),
    ("1.2.02.01", "Reembolsos e Recuperações", "income", "1.2.02", "Estornos, devoluções e ressarcimentos."),
    # Despesas (2.x)
    ("2.1", "CUSTOS DIRETOS / VARIÁVEIS", "expense", None, "Custos ligados diretamente à entrega e faturamento."),
    ("2.1.01", "FORNECEDORES E OPERAÇÃO", "expense", "2.1", "Prestadores, materiais e parceiros operacionais."),
    ("2.1.01.01", "Insumos e Materiais", "expense", "2.1.01", "Compras de materiais de operação e estoque."),
    ("2.1.01.02", "Serviços Terceirizados / PJ", "expense", "2.1.01", "Prestadores PJ e mão de obra terceirizada."),
    ("2.1.02", "IMPOSTOS SOBRE FATURAMENTO", "expense", "2.1", "Tributos incidentes sobre receita e serviços."),
    ("2.1.02.01", "Impostos, Taxas e Tributos (DAS / ISS / IRPJ)", "expense", "2.1.02", "Tributos federais, estaduais e municipais."),
    ("2.2", "DESPESAS COM PESSOAL E SÓCIOS", "expense", None, "Folha de pagamento, pró-labore, benefícios e encargos."),
    ("2.2.01", "SALÁRIOS E PRÓ-LABORE", "expense", "2.2", "Remuneração mensal de colaboradores e sócios."),
    ("2.2.01.01", "Salários Mensais", "expense", "2.2.01", "Folha salarial regular de colaboradores."),
    ("2.2.01.02", "Adiantamento Salarial (Vale)", "expense", "2.2.01", "Adiantamentos quinzenais de salário."),
    ("2.2.01.03", "13º Salário", "expense", "2.2.01", "Parcelas e provisões de décimo terceiro salário."),
    ("2.2.01.04", "Férias e 1/3 Constitucional", "expense", "2.2.01", "Pagamento de férias e adicional constitucional."),
    ("2.2.01.05", "Pró-Labore", "expense", "2.2.01", "Retiradas mensais dos sócios administradores."),
    ("2.2.02", "BENEFÍCIOS E ENCARGOS", "expense", "2.2", "Benefícios trabalhistas e guias previdenciárias."),
    ("2.2.02.01", "Vale Refeição / Alimentação (VR / VA)", "expense", "2.2.02", "Recargas de vale-refeição e alimentação."),
    ("2.2.02.02", "Vale Transporte (VT)", "expense", "2.2.02", "Recargas de vale-transporte e auxílio deslocamento."),
    ("2.2.02.03", "FGTS, INSS e Encargos Trabalhistas", "expense", "2.2.02", "Guias mensais de FGTS, INSS e encargos sociais."),
    ("2.3", "DESPESAS ADMINISTRATIVAS E INFRAESTRUTURA", "expense", None, "Despesas fixas de operação, TI, estrutura e frota."),
    ("2.3.01", "OCUPAÇÃO E UTILIDADES", "expense", "2.3", "Despesas de imóveis, energia e conectividade."),
    ("2.3.01.01", "Aluguel e Condomínio", "expense", "2.3.01", "Locação de sede, IPTU e taxa condominial."),
    ("2.3.01.02", "Energia Elétrica, Água e Telecom", "expense", "2.3.01", "Contas de consumo e links de internet/telefonia."),
    ("2.3.02", "TECNOLOGIA E SOFTWARES", "expense", "2.3", "Sistemas, nuvem e assinaturas digitais."),
    ("2.3.02.01", "Cloud, Hospedagem e APIs", "expense", "2.3.02", "Servidores cloud, WhatsApp API, IA e domínios."),
    ("2.3.02.02", "Licenças de Software e ERPs", "expense", "2.3.02", "Assinaturas de softwares corporativos e ferramentas."),
    ("2.3.03", "FROTA E DESLOCAMENTOS", "expense", "2.3", "Mobilidade urbana, manutenção veicular e viagens."),
    ("2.3.03.01", "Combustível e Manutenção de Frota", "expense", "2.3.03", "Abastecimentos, revisões e seguros veiculares."),
    ("2.3.03.02", "Viagens e Hospedagens", "expense", "2.3.03", "Passagens, diárias e deslocamentos a serviço."),
    ("2.4", "DESPESAS COMERCIAIS E MARKETING", "expense", None, "Investimentos em aquisição de clientes e vendas."),
    ("2.4.01", "MARKETING E VENDAS", "expense", "2.4", "Mídia paga, comissões comerciais e eventos."),
    ("2.4.01.01", "Tráfego Pago e Anúncios", "expense", "2.4.01", "Campanhas em Meta Ads, Google Ads e divulgação."),
    ("2.4.01.02", "Comissões e Eventos", "expense", "2.4.01", "Comissionamento de vendas, brindes e feiras."),
    ("2.5", "DESPESAS FINANCEIRAS", "expense", None, "Custos bancários e encargos financeiros."),
    ("2.5.01", "BANCOS E ENCARGOS", "expense", "2.5", "Tarifas de conta, boletos, juros e IOF."),
    ("2.5.01.01", "Tarifas Bancárias, Boletos e PIX", "expense", "2.5.01", "Tarifas de manutenção de conta e compensação."),
    ("2.5.01.02", "Juros, Multas e IOF", "expense", "2.5.01", "Encargos por atraso e impostos sobre operações."),
)


def _index_names(inspector: sa.Inspector, table_name: str) -> set[str]:
    if table_name not in inspector.get_table_names():
        return set()
    return {
        str(idx["name"])
        for idx in inspector.get_indexes(table_name)
        if idx.get("name")
    }


def upgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )

    if not is_online:
        op.create_index(
            "ix_financas_categories_ws_parent",
            "financas_categories",
            ["workspace_id", "parent_id"],
            unique=False,
        )
        return

    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "financas_categories" not in tables:
        return

    if "ix_financas_categories_ws_parent" not in _index_names(inspector, "financas_categories"):
        op.create_index(
            "ix_financas_categories_ws_parent",
            "financas_categories",
            ["workspace_id", "parent_id"],
            unique=False,
        )

    if "financas_entries" not in tables:
        return

    cat_tbl = sa.table(
        "financas_categories",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("workspace_id", sa.Uuid(as_uuid=True)),
        sa.column("code", sa.String(30)),
        sa.column("name", sa.String(140)),
        sa.column("category_type", sa.String(20)),
        sa.column("parent_id", sa.Uuid(as_uuid=True)),
        sa.column("status", sa.Boolean()),
        sa.column("description", sa.Text()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    entry_tbl = sa.table(
        "financas_entries",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("workspace_id", sa.Uuid(as_uuid=True)),
    )

    ws_rows = bind.execute(sa.select(sa.distinct(cat_tbl.c.workspace_id))).scalars().all()
    now = datetime.now(UTC)

    for ws_id in ws_rows:
        entries_count = bind.execute(
            sa.select(sa.func.count(entry_tbl.c.id)).where(entry_tbl.c.workspace_id == ws_id)
        ).scalar()
        if int(entries_count or 0) > 0:
            continue

        existing_cats = bind.execute(
            sa.select(cat_tbl.c.code, cat_tbl.c.parent_id).where(cat_tbl.c.workspace_id == ws_id)
        ).all()
        if not existing_cats:
            continue

        all_flat = all(parent_id is None for _, parent_id in existing_cats)
        codes = {str(code or "").strip() for code, _ in existing_cats}
        if not all_flat or not codes.issubset(LEGACY_FLAT_CODES):
            continue

        bind.execute(sa.delete(cat_tbl).where(cat_tbl.c.workspace_id == ws_id))

        code_to_id: dict[str, uuid.UUID] = {}
        rows_to_insert: list[dict[str, object]] = []
        for code, name, cat_type, parent_code, desc in DEFAULT_HIERARCHICAL_CATEGORIES:
            new_id = uuid.uuid4()
            code_to_id[code] = new_id
            parent_id = code_to_id.get(parent_code) if parent_code else None
            rows_to_insert.append(
                {
                    "id": new_id,
                    "workspace_id": ws_id,
                    "code": code,
                    "name": name,
                    "category_type": cat_type,
                    "parent_id": parent_id,
                    "status": True,
                    "description": desc,
                    "created_at": now,
                    "updated_at": now,
                }
            )
        bind.execute(sa.insert(cat_tbl), rows_to_insert)


def downgrade() -> None:
    bind = op.get_bind()
    is_online = bool(
        getattr(bind, "dialect", None) and not getattr(op.get_context(), "as_sql", False)
    )

    if not is_online:
        op.drop_index("ix_financas_categories_ws_parent", table_name="financas_categories")
        return

    inspector = sa.inspect(bind)
    if "ix_financas_categories_ws_parent" in _index_names(inspector, "financas_categories"):
        op.drop_index("ix_financas_categories_ws_parent", table_name="financas_categories")
