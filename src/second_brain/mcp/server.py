"""Servidor MCP (Model Context Protocol) para integração com o Second Brain (v2)."""

import contextlib
from typing import Any

from mcp.server.mcpserver import MCPServer

from second_brain.adapters.obsidian import ObsidianVaultAdapter
from second_brain.config import settings
from second_brain.core.models import (
    NoteScope,
    NoteType,
    ParaCategory,
    PrivacyLevel,
    parse_para_category,
)
from second_brain.services.ai_triage import AITriageService
from second_brain.services.lint import VaultLintService


def _parse_scope_opt(raw_scope: str | None) -> NoteScope | None:
    if not raw_scope:
        return None
    try:
        return NoteScope(raw_scope.strip().lower())
    except ValueError:
        return None


def _parse_type_opt(raw_type: str | None) -> NoteType | None:
    if not raw_type:
        return None
    try:
        return NoteType(raw_type.strip().lower())
    except ValueError:
        return None


def create_mcp_server(
    adapter: ObsidianVaultAdapter | None = None,
    triage_service: AITriageService | None = None,
) -> MCPServer:
    """Cria e configura uma instância do servidor MCP com as ferramentas v2 do Second Brain."""
    vault_adapter = adapter or ObsidianVaultAdapter(settings.resolved_vault_path)
    ai_service = triage_service or AITriageService()

    server = MCPServer(
        name="second-brain",
        description="Servidor MCP local para gerenciamento, busca, auditoria e triagem do Segundo Cérebro (Obsidian v2)",
        version="0.2.0",
    )

    @server.tool()
    def capture_note(
        title: str,
        content: str = "",
        tags: list[str] | None = None,
        scope: str = "personal",
    ) -> str:
        """Captura uma nova anotação rápida e a salva na caixa de entrada (00-inbox).

        Args:
            title: Título ou assunto principal da anotação.
            content: Conteúdo em Markdown da anotação.
            tags: Lista opcional de tags sem o caractere '#'.
            scope: Escopo de privacidade ('personal' ou 'work').
        """
        vault_adapter.initialize_vault_structure()
        cleaned_tags = [t.strip().lstrip("#") for t in (tags or []) if t.strip()]
        parsed_scope = _parse_scope_opt(scope) or NoteScope.PERSONAL
        privacy = (
            PrivacyLevel.PRIVATE if parsed_scope == NoteScope.PERSONAL else PrivacyLevel.PUBLIC
        )
        note = vault_adapter.create_inbox_note(
            title=title,
            content=content,
            tags=cleaned_tags,
            privacy=privacy,
            scope=parsed_scope,
        )
        return (
            f"Nota '{note.metadata.title}' capturada com sucesso na Inbox ({note.file_path.name})."
        )

    @server.tool()
    def list_notes(
        category: str | None = None,
        scope: str | None = None,
    ) -> list[dict[str, Any]]:
        """Lista anotações do cofre, filtrando opcionalmente por categoria e escopo.

        Args:
            category: Categoria opcional ('00-inbox', '01-diarios', '02-projetos', '03-areas', '04-estudos-e-wiki' ou nomes v1).
            scope: Filtro opcional de escopo ('work' ou 'personal').
        """
        vault_adapter.initialize_vault_structure()
        scope_filter = _parse_scope_opt(scope)
        if scope and scope_filter is None:
            return [{"error": f"Escopo '{scope}' inválido. Use 'work' ou 'personal'."}]

        if category:
            normalized = category.strip().lower()
            parsed = parse_para_category(normalized, default=ParaCategory.INBOX)
            matching_categories = [
                c
                for c in ParaCategory
                if normalized in c.value.lower() or normalized in c.name.lower() or c == parsed
            ]
            # Se parse_para_category caiu no default INBOX mas a string não remete a inbox
            if (
                parsed == ParaCategory.INBOX
                and "inbox" not in normalized
                and not any(
                    normalized in c.value.lower() or normalized in c.name.lower()
                    for c in ParaCategory
                )
            ):
                matching_categories = []

            if not matching_categories:
                return [
                    {
                        "error": (
                            f"Categoria '{category}' inválida. Use uma das opções: "
                            f"{', '.join(c.value for c in ParaCategory)}"
                        )
                    }
                ]
            notes = vault_adapter.list_notes_in_category(matching_categories[0])
        else:
            notes = vault_adapter.list_all_notes()

        results: list[dict[str, Any]] = []
        for note in notes:
            if scope_filter and note.metadata.scope != scope_filter:
                continue
            rel_path = note.file_path.name
            with contextlib.suppress(ValueError):
                rel_path = note.file_path.resolve().relative_to(vault_adapter.vault_path).as_posix()
            results.append(
                {
                    "title": note.metadata.title,
                    "category": note.metadata.category.value,
                    "type": note.metadata.type.value,
                    "scope": note.metadata.scope.value,
                    "status": note.metadata.status.value,
                    "tags": note.metadata.tags,
                    "privacy": note.metadata.privacy.value,
                    "summary": note.metadata.summary,
                    "ai_processed": note.metadata.ai_processed,
                    "file_name": note.file_path.name,
                    "relative_path": rel_path,
                    "updated_at": note.metadata.updated_at.isoformat(),
                }
            )
        return results

    @server.tool()
    def read_note(
        title: str,
    ) -> dict[str, Any]:
        """Lê o conteúdo completo e todos os metadados de uma anotação pelo título ou arquivo."""
        vault_adapter.initialize_vault_structure()
        note = vault_adapter.find_note_by_title(title)

        if not note:
            return {"error": f"Nota com título ou arquivo '{title}' não foi encontrada no cofre."}

        return {
            "title": note.metadata.title,
            "category": note.metadata.category.value,
            "type": note.metadata.type.value,
            "scope": note.metadata.scope.value,
            "status": note.metadata.status.value,
            "related": note.metadata.related,
            "tags": note.metadata.tags,
            "privacy": note.metadata.privacy.value,
            "created_at": note.metadata.created_at.isoformat(),
            "updated_at": note.metadata.updated_at.isoformat(),
            "summary": note.metadata.summary,
            "ai_processed": note.metadata.ai_processed,
            "extra": note.metadata.extra,
            "file_path": str(note.file_path),
            "content": note.content,
        }

    @server.tool()
    def triage_inbox() -> list[dict[str, Any]]:
        """Executa a triagem com IA em todas as notas pendentes na Inbox (arquitetura v2)."""
        vault_adapter.initialize_vault_structure()
        inbox_notes = vault_adapter.list_notes_in_category(ParaCategory.INBOX)

        if not inbox_notes:
            return []

        index_context = vault_adapter.read_index()
        triage_reports: list[dict[str, Any]] = []

        for note in inbox_notes:
            original_title = note.metadata.title
            try:
                result = ai_service.triage_note(note, index_context=index_context)

                note.metadata.title = result.suggested_title
                note.metadata.type = result.suggested_type
                note.metadata.scope = result.suggested_scope
                note.metadata.status = result.suggested_status
                note.metadata.privacy = (
                    PrivacyLevel.PRIVATE
                    if result.suggested_scope == NoteScope.PERSONAL
                    else PrivacyLevel.PUBLIC
                )
                combined_tags = sorted(set(note.metadata.tags + result.suggested_tags))
                note.metadata.tags = combined_tags
                note.metadata.related = sorted(
                    set(note.metadata.related + result.suggested_related)
                )
                note.metadata.summary = result.summary
                note.metadata.ai_processed = True

                moved = vault_adapter.move_note(
                    note=note,
                    target_category=result.suggested_category,
                    new_filename=result.suggested_title,
                    target_subpath=result.suggested_subpath or None,
                )

                triage_reports.append(
                    {
                        "status": "success",
                        "original_title": original_title,
                        "suggested_title": result.suggested_title,
                        "category": result.suggested_category.value,
                        "type": result.suggested_type.value,
                        "scope": result.suggested_scope.value,
                        "subpath": moved.file_path.parent.relative_to(
                            vault_adapter.vault_path
                        ).as_posix(),
                        "tags": combined_tags,
                        "related": note.metadata.related,
                        "summary": result.summary,
                        "reasoning": result.reasoning,
                        "action_items": result.action_items,
                    }
                )
            except Exception as exc:
                triage_reports.append(
                    {
                        "status": "error",
                        "original_title": original_title,
                        "error": str(exc),
                    }
                )

        return triage_reports

    @server.tool()
    def search_notes(
        query: str,
        scope: str | None = None,
        note_type: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Busca notas relevantes por palavras-chave no título, tags, resumo e conteúdo."""
        vault_adapter.initialize_vault_structure()
        notes = vault_adapter.search_notes(
            query=query,
            scope=_parse_scope_opt(scope),
            note_type=_parse_type_opt(note_type),
            limit=limit,
        )
        results: list[dict[str, Any]] = []
        for note in notes:
            rel_path = note.file_path.name
            with contextlib.suppress(ValueError):
                rel_path = note.file_path.resolve().relative_to(vault_adapter.vault_path).as_posix()
            results.append(
                {
                    "title": note.metadata.title,
                    "type": note.metadata.type.value,
                    "scope": note.metadata.scope.value,
                    "tags": note.metadata.tags,
                    "summary": note.metadata.summary,
                    "relative_path": rel_path,
                }
            )
        return results

    @server.tool()
    def query_vault(
        question: str,
        scope: str | None = None,
    ) -> dict[str, Any]:
        """Consulta o Segundo Cérebro usando IA com base nas notas relevantes e no index.md."""
        vault_adapter.initialize_vault_structure()
        scope_filter = _parse_scope_opt(scope)
        matches = vault_adapter.search_notes(query=question, scope=scope_filter, limit=6)
        if not matches:
            matches = vault_adapter.search_notes(query="", scope=scope_filter, limit=6)
        answer = ai_service.answer_question(
            question=question,
            context_notes=matches,
            index_content=vault_adapter.read_index(),
        )
        return {
            "question": question,
            "sources": [n.file_path.stem for n in matches],
            "answer": answer,
        }

    @server.tool()
    def lint_vault(auto_fix: bool = False) -> dict[str, Any]:
        """Executa auditoria de saúde, links quebrados, órfãs e vazamento de escopo no cofre."""
        vault_adapter.initialize_vault_structure()
        linter = VaultLintService(vault_adapter)
        report = linter.run_audit(auto_fix=auto_fix)
        return report.model_dump()

    @server.tool()
    def organize_inbox_attachments(
        target_subpath: str = "04-estudos-e-wiki/entidades",
        scope: str = "work",
    ) -> list[dict[str, str]]:
        """Move arquivos não-Markdown da Inbox para 98-anexos/ e cria notas índice em Markdown."""
        vault_adapter.initialize_vault_structure()
        parsed_scope = _parse_scope_opt(scope) or NoteScope.WORK
        note_type = (
            NoteType.PROJETO
            if target_subpath.startswith("02-projetos")
            else NoteType.AREA
            if target_subpath.startswith("03-areas")
            else NoteType.ESTUDO
        )
        results: list[dict[str, str]] = []
        for attach_path in vault_adapter.list_inbox_attachments():
            moved_path, companion = vault_adapter.ingest_attachment(
                file_path=attach_path,
                target_note_subpath=target_subpath,
                note_type=note_type,
                scope=parsed_scope,
            )
            results.append(
                {
                    "attachment": moved_path.relative_to(vault_adapter.vault_path).as_posix(),
                    "companion_note": companion.file_path.relative_to(
                        vault_adapter.vault_path
                    ).as_posix(),
                }
            )
        return results

    return server


_default_mcp_server: MCPServer | None = None


def get_default_mcp_server() -> MCPServer:
    """Retorna ou inicializa a instância singleton do servidor MCP."""
    global _default_mcp_server
    if _default_mcp_server is None:
        _default_mcp_server = create_mcp_server()
    return _default_mcp_server


def __getattr__(name: str) -> Any:
    if name == "mcp_server":
        return get_default_mcp_server()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


if __name__ == "__main__":
    get_default_mcp_server().run(transport="stdio")
