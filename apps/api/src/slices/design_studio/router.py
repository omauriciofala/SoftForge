"""Router raiz da fatia opcional `design_studio` (auto-descoberto por `src/core/discovery.py`)."""

from fastapi import APIRouter

from src.slices.design_studio.dev_bridge_router import dev_bridge_router

router = APIRouter()
router.include_router(dev_bridge_router)
