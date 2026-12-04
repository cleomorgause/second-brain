"""Testes para o adaptador do Obsidian e arquitetura v2 (PARA + Zettelkasten + Anexos)."""

from pathlib import Path

import pytest

from second_brain.adapters.obsidian import ObsidianVaultAdapter
from second_brain.core.models import (
    V2_SUBDIRECTORIES,
    NoteScope,
    NoteType,
    ParaCategory,
    PrivacyLevel,
)
from second_brain.services.lint import VaultLintService


def test_initialize_vault_structure(tmp_path: Path) -> None:
    """Verifica se todas as pastas v2 e arquivos operacionais são criados corretamente."""
    adapter = ObsidianVaultAdapter(tmp_path)
    created = adapter.initialize_vault_structure()

    assert len(created) == len(V2_SUBDIRECTORIES)
    for rel_dir in V2_SUBDIRECTORIES:
        expected_dir = tmp_path / rel_dir
        assert expected_dir.exists()
        assert expected_dir.is_dir()

    assert (tmp_path / "SCHEMA.md").exists()
    assert (tmp_path / "99-sistema" / "index.md").exists()
    assert (tmp_path / "99-sistema" / "log.md").exists()


def test_create_and_parse_inbox_note(tmp_path: Path) -> None:
    """Testa criação de nota rápida na Inbox e a extração fiel do YAML frontmatter v2."""
    adapter = ObsidianVaultAdapter(tmp_path)
    adapter.initialize_vault_structure()

    note = adapter.create_inbox_note(
        title="Estudo sobre Model Context Protocol",
        content="O protocolo MCP padroniza como assistentes de IA acessam ferramentas externas.",
        tags=["ia", "mcp", "estudos"],
        privacy=PrivacyLevel.PRIVATE,
        scope=NoteScope.PERSONAL,
    )

    assert note.file_path.exists()
    assert note.metadata.category == ParaCategory.INBOX
    assert note.metadata.scope == NoteScope.PERSONAL
    assert note.metadata.tags == ["ia", "mcp", "estudos"]

    parsed = adapter.parse_note(note.file_path)
    assert parsed.metadata.title == "Estudo sobre Model Context Protocol"
    assert parsed.metadata.privacy == PrivacyLevel.PRIVATE
    assert parsed.metadata.scope == NoteScope.PERSONAL
    assert "MCP padroniza" in parsed.content


def test_move_note_to_v2_subfolder_updates_index_and_log(tmp_path: Path) -> None:
    """Testa movimentação para subpasta v2 e atualização de index.md e log.md."""
    adapter = ObsidianVaultAdapter(tmp_path)
    adapter.initialize_vault_structure()

    note = adapter.create_inbox_note(
        title="Referência Rápida de Python",
        content="Dicas de tipagem estática com mypy e pydantic.",
        scope=NoteScope.WORK,
        privacy=PrivacyLevel.PUBLIC,
    )
    note.metadata.type = NoteType.ESTUDO
    old_path = note.file_path

    moved_note = adapter.move_note(
        note=note,
        target_category=ParaCategory.RESOURCES,
        new_filename="Guia de Tipagem Python",
        target_subpath="04-estudos-e-wiki/ferramentas-e-stacks",
    )

    assert not old_path.exists()
    assert moved_note.file_path.exists()
    assert moved_note.file_path.name == "guia-de-tipagem-python.md"
    assert (
        moved_note.file_path.parent.relative_to(tmp_path).as_posix()
        == "04-estudos-e-wiki/ferramentas-e-stacks"
    )
    assert "guia-de-tipagem-python" in adapter.read_index()
    assert "[ROUTER]" in (tmp_path / "99-sistema" / "log.md").read_text(encoding="utf-8")


def test_privacy_rule_blocks_personal_note_in_work_folder(tmp_path: Path) -> None:
    """Garante que notas pessoais não possam ser movidas para diretórios corporativos/wiki."""
    adapter = ObsidianVaultAdapter(tmp_path)
    adapter.initialize_vault_structure()

    personal_note = adapter.create_inbox_note(
        title="Reflexão Pessoal",
        content="Registro íntimo.",
        scope=NoteScope.PERSONAL,
    )

    with pytest.raises(ValueError, match="Violação de privacidade"):
        adapter.move_note(
            note=personal_note,
            target_category=ParaCategory.PROJECTS,
            target_subpath="02-projetos/work",
        )


def test_ingest_attachment_creates_companion_note(tmp_path: Path) -> None:
    """Testa a organização de arquivos não-Markdown para 98-anexos/ com nota índice."""
    adapter = ObsidianVaultAdapter(tmp_path)
    adapter.initialize_vault_structure()

    raw_pdf = tmp_path / "00-inbox" / "Relatório Técnico Q4.pdf"
    raw_pdf.write_bytes(b"%PDF-1.4 fake content")

    attachments = adapter.list_inbox_attachments()
    assert len(attachments) == 1

    moved_pdf, companion = adapter.ingest_attachment(
        file_path=raw_pdf,
        target_note_subpath="04-estudos-e-wiki/entidades",
        scope=NoteScope.WORK,
        tags=["relatorio", "pdf"],
    )

    assert not raw_pdf.exists()
    assert moved_pdf.exists()
    assert moved_pdf.name == "relatorio-tecnico-q4.pdf"
    assert "98-anexos/" in moved_pdf.relative_to(tmp_path).as_posix()
    assert companion.file_path.exists()
    assert f"![[{moved_pdf.name}]]" in companion.content


def test_search_and_lint_vault(tmp_path: Path) -> None:
    """Testa busca local e auditoria do cofre (VaultLintService)."""
    adapter = ObsidianVaultAdapter(tmp_path)
    adapter.initialize_vault_structure()

    note = adapter.create_inbox_note(
        title="Arquitetura Hexagonal",
        content="Padrão Ports and Adapters com [[clean-architecture]].",
        tags=["arquitetura"],
        scope=NoteScope.WORK,
    )
    note.metadata.type = NoteType.ESTUDO
    adapter.move_note(
        note,
        target_category=ParaCategory.RESOURCES,
        target_subpath="04-estudos-e-wiki/conceitos",
    )

    results = adapter.search_notes("Hexagonal", scope=NoteScope.WORK)
    assert len(results) == 1
    assert results[0].metadata.title == "Arquitetura Hexagonal"

    linter = VaultLintService(adapter)
    report = linter.run_audit(auto_fix=True)
    assert report.total_notes == 1
    assert report.index_synced is True
    assert len(report.broken_wikilinks) == 1
    assert "clean-architecture" in report.broken_wikilinks[0]
    assert len(report.orphan_notes) == 1
