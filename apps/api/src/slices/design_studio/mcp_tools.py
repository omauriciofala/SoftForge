"""Re-exporta as ferramentas MCP do `design_studio` (`mcp.py`) para compatibilidade de contrato."""

from src.slices.design_studio.mcp import (
    SLICE_MCP_META,
    TOOLS_DEFINITIONS,
    execute_slice_tool,
)

__all__ = ["SLICE_MCP_META", "TOOLS_DEFINITIONS", "execute_slice_tool"]
