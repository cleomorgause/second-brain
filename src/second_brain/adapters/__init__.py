"""Adaptadores de armazenamento e integrações externas (Obsidian e Notion opcional)."""

from typing import TYPE_CHECKING, Any

from second_brain.adapters.obsidian import ObsidianVaultAdapter

if TYPE_CHECKING:
    from second_brain.adapters.notion import NotionAdapter

__all__ = ["NotionAdapter", "ObsidianVaultAdapter"]


def __getattr__(name: str) -> Any:
    """Carrega NotionAdapter sob demanda para manter o módulo opcional."""
    if name == "NotionAdapter":
        from second_brain.adapters.notion import NotionAdapter

        return NotionAdapter
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
