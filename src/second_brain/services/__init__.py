"""Camada de serviços do Second Brain."""

from typing import TYPE_CHECKING, Any

from second_brain.services.ai_triage import AITriageService
from second_brain.services.lint import VaultLintReport, VaultLintService

if TYPE_CHECKING:
    from second_brain.services.sync import SyncDirection, SyncReport, SyncService

__all__ = [
    "AITriageService",
    "SyncDirection",
    "SyncReport",
    "SyncService",
    "VaultLintReport",
    "VaultLintService",
]


def __getattr__(name: str) -> Any:
    """Carrega serviços de sincronização opcional sob demanda."""
    if name in {"SyncDirection", "SyncReport", "SyncService"}:
        from second_brain.services import sync

        return getattr(sync, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
