"""Testes para o servidor MCP local e comandos CLI v2 do Second Brain."""

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from mcp.types import CallToolResult
from typer.testing import CliRunner

from second_brain.adapters.obsidian import ObsidianVaultAdapter
from second_brain.cli import app
from second_brain.core.models import NoteScope, NoteType, ParaCategory, TriageResult
from second_brain.mcp.server import create_mcp_server


@pytest.fixture
def anyio_backend() -> str:
    """Fixa o backend assíncrono exclusivamente no asyncio."""
    return "asyncio"


@pytest.fixture
def temp_vault(tmp_path: Path) -> ObsidianVaultAdapter:
    """Fixture que fornece um ObsidianVaultAdapter v2 isolado para testes."""
    adapter = ObsidianVaultAdapter(vault_path=tmp_path)
    adapter.initialize_vault_structure()
    return adapter


@pytest.fixture
def mock_triage_service() -> MagicMock:
    """Fixture com um serviço de triagem simulado para v2."""
    service = MagicMock()
    service.triage_note.return_value = TriageResult(
        suggested_title="Projeto IA Second Brain",
        suggested_category=ParaCategory.PROJECTS,
        suggested_type=NoteType.PROJETO,
        suggested_scope=NoteScope.WORK,
        suggested_subpath="02-projetos/work",
        suggested_tags=["ai", "python"],
        suggested_related=["[[mcp-server]]"],
        summary="Desenvolvimento de um assistente de segundo cérebro.",
        reasoning="Possui objetivo claro e executável.",
        action_items=["Implementar servidor MCP", "Testar ferramentas"],
    )
    service.answer_question.return_value = "Resposta baseada em [[guia-de-estudos-python]]."
    return service


@pytest.mark.anyio
async def test_mcp_capture_note(temp_vault: ObsidianVaultAdapter) -> None:
    """Testa se a ferramenta capture_note salva a anotação na Inbox corretamente."""
    server = create_mcp_server(adapter=temp_vault)

    result = await server.call_tool(
        "capture_note",
        {
            "title": "Primeira Ideia MCP",
            "content": "Conteúdo teste para MCP.",
            "tags": ["#teste", "mcp"],
            "scope": "work",
        },
    )

    assert isinstance(result, CallToolResult)
    assert result.is_error is False
    assert "Primeira Ideia MCP" in str(result.content)

    inbox_notes = temp_vault.list_notes_in_category(ParaCategory.INBOX)
    assert len(inbox_notes) == 1
    assert inbox_notes[0].metadata.title == "Primeira Ideia MCP"
    assert inbox_notes[0].metadata.scope == NoteScope.WORK
    assert inbox_notes[0].metadata.tags == ["teste", "mcp"]


@pytest.mark.anyio
async def test_mcp_list_notes(temp_vault: ObsidianVaultAdapter) -> None:
    """Testa a listagem geral e filtrada por categoria/escopo no servidor MCP."""
    server = create_mcp_server(adapter=temp_vault)

    note_inbox = temp_vault.create_inbox_note(
        "Nota Inbox", "Texto Inbox", tags=["rapido"], scope=NoteScope.WORK
    )
    temp_vault.move_note(
        note_inbox,
        ParaCategory.RESOURCES,
        new_filename="Recurso Importante",
        target_subpath="04-estudos-e-wiki/conceitos",
    )
    temp_vault.create_inbox_note("Outra Inbox", "Texto Outra", scope=NoteScope.PERSONAL)

    all_res = await server.call_tool("list_notes", {})
    assert isinstance(all_res, CallToolResult)
    assert all_res.is_error is False
    assert all_res.structured_content is not None
    structured_all: list[dict[str, Any]] = all_res.structured_content["result"]
    assert len(structured_all) == 2

    resources_res = await server.call_tool("list_notes", {"category": "Resources"})
    assert isinstance(resources_res, CallToolResult)
    assert resources_res.structured_content is not None
    structured_resources: list[dict[str, Any]] = resources_res.structured_content["result"]
    assert len(structured_resources) == 1
    assert structured_resources[0]["title"] == "Nota Inbox"
    assert structured_resources[0]["category"] == ParaCategory.RESOURCES.value

    work_res = await server.call_tool("list_notes", {"scope": "work"})
    assert isinstance(work_res, CallToolResult)
    assert work_res.structured_content is not None
    assert len(work_res.structured_content["result"]) == 1

    invalid_res = await server.call_tool("list_notes", {"category": "Inexistente"})
    assert isinstance(invalid_res, CallToolResult)
    assert invalid_res.structured_content is not None
    structured_invalid: list[dict[str, Any]] = invalid_res.structured_content["result"]
    assert "error" in structured_invalid[0]


@pytest.mark.anyio
async def test_mcp_read_note(temp_vault: ObsidianVaultAdapter) -> None:
    """Testa a leitura de uma anotação pelo título ou nome de arquivo."""
    server = create_mcp_server(adapter=temp_vault)

    temp_vault.create_inbox_note(
        title="Guia de Estudos Python",
        content="## Tópicos:\n- Tipagem estrita\n- FastMCP/MCPServer",
        tags=["estudo", "python"],
    )

    read_res = await server.call_tool("read_note", {"title": "Guia de Estudos Python"})
    assert isinstance(read_res, CallToolResult)
    assert read_res.structured_content is not None
    data: dict[str, Any] = dict(read_res.structured_content)
    assert data["title"] == "Guia de Estudos Python"
    assert "FastMCP/MCPServer" in data["content"]

    read_md_res = await server.call_tool("read_note", {"title": "Guia de Estudos Python.md"})
    assert isinstance(read_md_res, CallToolResult)
    assert read_md_res.structured_content is not None
    assert dict(read_md_res.structured_content)["title"] == "Guia de Estudos Python"

    missing_res = await server.call_tool("read_note", {"title": "Nota Que Nao Existe"})
    assert isinstance(missing_res, CallToolResult)
    assert missing_res.structured_content is not None
    assert "error" in dict(missing_res.structured_content)


@pytest.mark.anyio
async def test_mcp_triage_search_query_and_lint(
    temp_vault: ObsidianVaultAdapter, mock_triage_service: MagicMock
) -> None:
    """Testa triagem v2, busca, consulta e auditoria via servidor MCP."""
    server = create_mcp_server(adapter=temp_vault, triage_service=mock_triage_service)

    empty_res = await server.call_tool("triage_inbox", {})
    assert isinstance(empty_res, CallToolResult)
    assert empty_res.structured_content is not None
    assert empty_res.structured_content["result"] == []

    temp_vault.create_inbox_note(
        title="segundo cerebro mcp",
        content="fazer servidor mcp usando mcp 2.x e python",
        tags=["brain"],
    )

    triage_res = await server.call_tool("triage_inbox", {})
    assert isinstance(triage_res, CallToolResult)
    assert triage_res.structured_content is not None
    reports: list[dict[str, Any]] = triage_res.structured_content["result"]
    assert len(reports) == 1
    assert reports[0]["status"] == "success"
    assert reports[0]["subpath"] == "02-projetos/work"
    assert reports[0]["category"] == ParaCategory.PROJECTS.value

    assert len(temp_vault.list_notes_in_category(ParaCategory.INBOX)) == 0
    projects_notes = temp_vault.list_notes_in_category(ParaCategory.PROJECTS)
    assert len(projects_notes) == 1
    assert projects_notes[0].metadata.ai_processed is True

    search_res = await server.call_tool("search_notes", {"query": "servidor mcp", "scope": "work"})
    assert isinstance(search_res, CallToolResult)
    assert search_res.structured_content is not None
    assert len(search_res.structured_content["result"]) == 1

    query_res = await server.call_tool("query_vault", {"question": "Como fazer servidor MCP?"})
    assert isinstance(query_res, CallToolResult)
    assert query_res.structured_content is not None
    assert "Resposta baseada" in query_res.structured_content["answer"]

    lint_res = await server.call_tool("lint_vault", {"auto_fix": True})
    assert isinstance(lint_res, CallToolResult)
    assert lint_res.structured_content is not None
    assert lint_res.structured_content["total_notes"] == 1
    assert lint_res.structured_content["index_synced"] is True


def test_cli_commands_registered() -> None:
    """Verifica se os comandos CLI v2 estão registrados corretamente."""
    runner = CliRunner()
    for args in (
        ["mcp-serve", "--help"],
        ["search", "--help"],
        ["query", "--help"],
        ["lint", "--help"],
        ["organize-files", "--help"],
    ):
        result = runner.invoke(app, args)
        assert result.exit_code == 0
