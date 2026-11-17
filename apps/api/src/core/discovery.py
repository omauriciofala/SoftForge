"""Descoberta automática das fatias verticais.

O framework (upstream) mantém seus slices em `src/slices/`; o produto (downstream) adiciona os
seus em `src/app_slices/`. Nenhum dos dois precisa editar `main.py` para registrar rotas ou models,
o que elimina conflitos de merge ao sincronizar o produto com o SoftForge.
"""

import importlib
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

from fastapi import APIRouter

# Ordem de registro: primeiro o framework, depois o produto; dentro de cada pacote, alfabética.
SLICE_PACKAGES: tuple[str, ...] = ("src.slices", "src.app_slices")
BASE_DIR = Path(__file__).resolve().parent.parent.parent  # apps/api


def iter_slice_modules(
    module_name: str,
    packages: tuple[str, ...] = SLICE_PACKAGES,
    base_dir: Path = BASE_DIR,
) -> Iterator[ModuleType]:
    """Importa `<pacote>.<slice>.<module_name>` de cada slice que tiver esse arquivo."""
    seen: dict[str, str] = {}
    for package in packages:
        package_dir = base_dir.joinpath(*package.split("."))
        if not package_dir.is_dir():
            continue
        for item in sorted(package_dir.iterdir(), key=lambda p: p.name):
            if not (item.is_dir() and (item / f"{module_name}.py").exists()):
                continue
            if item.name in seen and seen[item.name] != package:
                raise RuntimeError(
                    f"Slice '{item.name}' existe em '{seen[item.name]}' e em '{package}'. "
                    "Renomeie o slice do produto para evitar colisão de rotas e tabelas."
                )
            seen[item.name] = package
            yield importlib.import_module(f"{package}.{item.name}.{module_name}")


def discover_routers(
    packages: tuple[str, ...] = SLICE_PACKAGES,
    base_dir: Path = BASE_DIR,
) -> list[APIRouter]:
    """Retorna o `router` exportado por cada `router.py` de slice, em ordem determinística."""
    routers: list[APIRouter] = []
    for module in iter_slice_modules("router", packages, base_dir):
        router = getattr(module, "router", None)
        if not isinstance(router, APIRouter):
            raise RuntimeError(f"{module.__name__} precisa expor `router: APIRouter`.")
        routers.append(router)
    return routers


def discover_extra_routers(
    packages: tuple[str, ...] = SLICE_PACKAGES,
    base_dir: Path = BASE_DIR,
) -> list[tuple[str, APIRouter]]:
    """Retorna listas opcionais `extra_routers: list[tuple[str, APIRouter]]` exportadas pelos slices."""
    extra: list[tuple[str, APIRouter]] = []
    for module in iter_slice_modules("router", packages, base_dir):
        items = getattr(module, "extra_routers", None)
        if not items:
            continue
        for prefix, r in items:
            if not isinstance(prefix, str) or not isinstance(r, APIRouter):
                raise RuntimeError(
                    f"{module.__name__}.extra_routers deve conter tuplas `(prefix: str, router: APIRouter)`."
                )
            extra.append((prefix, r))
    return extra


def discover_mcp_modules(
    packages: tuple[str, ...] = SLICE_PACKAGES,
    base_dir: Path = BASE_DIR,
) -> list[ModuleType]:
    """Retorna os módulos `mcp.py` de todas as fatias que expõem TOOLS_DEFINITIONS e execute_slice_tool."""
    modules: list[ModuleType] = []
    for module in iter_slice_modules("mcp", packages, base_dir):
        if hasattr(module, "TOOLS_DEFINITIONS") and hasattr(module, "execute_slice_tool"):
            modules.append(module)
    return modules
