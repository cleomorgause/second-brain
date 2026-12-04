"""Serviço de auditoria e governança do Segundo Cérebro (sb-lint)."""

import contextlib
import re
from pathlib import Path

from pydantic import BaseModel, Field

from second_brain.adapters.obsidian import ObsidianVaultAdapter, slugify_to_kebab_case
from second_brain.core.models import (
    PERSONAL_ONLY_PREFIXES,
    WORK_ONLY_PREFIXES,
    NoteScope,
    NoteType,
    ParaCategory,
)

WIKILINK_PATTERN = re.compile(r"(!?)\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|[^\]]+)?\]\]")
NOTION_HASH_PATTERN = re.compile(r"[0-9a-f]{32}$", re.IGNORECASE)


class VaultLintReport(BaseModel):
    """Relatório estruturado da auditoria de saúde do cofre."""

    total_notes: int = 0
    dirty_filenames: list[str] = Field(default_factory=list)
    incomplete_frontmatter: list[str] = Field(default_factory=list)
    scope_leaks: list[str] = Field(default_factory=list)
    broken_wikilinks: list[str] = Field(default_factory=list)
    orphan_notes: list[str] = Field(default_factory=list)
    index_synced: bool = True
    indexed_count: int = 0
    fixes_applied: list[str] = Field(default_factory=list)

    @property
    def has_issues(self) -> bool:
        """Indica se qualquer inconsistência foi detectada."""
        return any(
            [
                self.dirty_filenames,
                self.incomplete_frontmatter,
                self.scope_leaks,
                self.broken_wikilinks,
                self.orphan_notes,
                not self.index_synced,
            ]
        )


class VaultLintService:
    """Executa verificações de integridade, conexões Zettelkasten e isolamento de escopo."""

    def __init__(self, obsidian_adapter: ObsidianVaultAdapter) -> None:
        self.obsidian = obsidian_adapter

    def run_audit(self, auto_fix: bool = False) -> VaultLintReport:
        """Audita as notas do cofre e aplica correções seguras quando solicitado."""
        report = VaultLintReport()
        vault_path = self.obsidian.vault_path

        audited_categories = (
            ParaCategory.DIARIOS,
            ParaCategory.PROJECTS,
            ParaCategory.AREAS,
            ParaCategory.RESOURCES,
        )
        notes = []
        for cat in audited_categories:
            notes.extend(self.obsidian.list_notes_in_category(cat))

        report.total_notes = len(notes)

        # Conjunto de alvos válidos para resolução de [[wikilinks]]
        known_targets: set[str] = set()
        for note in notes:
            known_targets.add(note.file_path.stem.lower())
            with contextlib.suppress(ValueError):
                rel = note.file_path.resolve().relative_to(vault_path).with_suffix("").as_posix()
                known_targets.add(rel.lower())

        attach_dir = self.obsidian.get_category_path(ParaCategory.ATTACHMENTS)
        if attach_dir.exists():
            for att in attach_dir.rglob("*"):
                if att.is_file():
                    known_targets.add(att.name.lower())
                    with contextlib.suppress(ValueError):
                        rel_att = att.resolve().relative_to(vault_path).as_posix()
                        known_targets.add(rel_att.lower())

        incoming_links: dict[str, int] = {n.file_path.stem.lower(): 0 for n in notes}

        for note in notes:
            rel_posix = note.file_path.name
            with contextlib.suppress(ValueError):
                rel_posix = note.file_path.resolve().relative_to(vault_path).as_posix()
            rel_lower = rel_posix.lower()

            # 1. Nomenclatura suja (espaços, acentos ou hash Notion)
            stem = note.file_path.stem
            expected_stem = slugify_to_kebab_case(stem)
            if stem != expected_stem or NOTION_HASH_PATTERN.search(stem):
                report.dirty_filenames.append(rel_posix)

            # 2. Frontmatter completo (presença de tags e resumo/campos básicos)
            raw_text = note.file_path.read_text(encoding="utf-8")
            if not raw_text.lstrip().startswith("---"):
                report.incomplete_frontmatter.append(f"{rel_posix} (sem YAML frontmatter)")
            elif not note.metadata.tags:
                report.incomplete_frontmatter.append(f"{rel_posix} (sem tags)")

            # 3. Isolamento work vs personal
            if note.metadata.scope == NoteScope.PERSONAL and any(
                rel_lower.startswith(prefix) for prefix in WORK_ONLY_PREFIXES
            ):
                report.scope_leaks.append(
                    f"{rel_posix} (scope: personal em diretório corporativo/wiki)"
                )
            elif note.metadata.scope == NoteScope.WORK and any(
                rel_lower.startswith(prefix) for prefix in PERSONAL_ONLY_PREFIXES
            ):
                report.scope_leaks.append(f"{rel_posix} (scope: work em diretório pessoal/diário)")

            # 4. Análise de [[wikilinks]] no corpo e na propriedade related
            combined_link_sources = [note.content, *note.metadata.related]
            for source_text in combined_link_sources:
                for is_embed, raw_target in WIKILINK_PATTERN.findall(source_text):
                    target = raw_target.strip().lower()
                    if not target:
                        continue
                    target_no_md = target[:-3] if target.endswith(".md") else target
                    target_stem = Path(target_no_md).name

                    if (
                        target in known_targets
                        or target_no_md in known_targets
                        or target_stem in known_targets
                    ):
                        if (
                            target_stem in incoming_links
                            and target_stem != note.file_path.stem.lower()
                        ):
                            incoming_links[target_stem] += 1
                    elif not is_embed:
                        report.broken_wikilinks.append(f"{rel_posix} -> [[{raw_target}]]")

        # 5. Notas órfãs em Estudos e Projetos
        for note in notes:
            if note.metadata.type not in (NoteType.ESTUDO, NoteType.PROJETO):
                continue
            stem_l = note.file_path.stem.lower()
            if incoming_links.get(stem_l, 0) == 0 and not note.metadata.related:
                with contextlib.suppress(ValueError):
                    rel_posix = note.file_path.resolve().relative_to(vault_path).as_posix()
                    report.orphan_notes.append(rel_posix)

        # 6. Sincronização do 99-sistema/index.md
        current_index = self.obsidian.read_index()
        missing_from_index = [
            n
            for n in notes
            if n.file_path.resolve().relative_to(vault_path).with_suffix("").as_posix()
            not in current_index
        ]
        report.index_synced = bool(current_index) and len(missing_from_index) == 0

        if auto_fix:
            indexed_count = self.obsidian.rebuild_index()
            report.indexed_count = indexed_count
            report.index_synced = True
            report.fixes_applied.append(
                f"99-sistema/index.md reconstruído com {indexed_count} entradas."
            )
            self.obsidian.append_log(
                "LINT",
                f"Auditoria concluída: {report.total_notes} notas verificadas, "
                f"{len(report.broken_wikilinks)} links quebrados, "
                f"{len(report.scope_leaks)} vazamentos de escopo, "
                f"{indexed_count} entradas no index.",
            )
            report.fixes_applied.append("Registro gravado em 99-sistema/log.md.")

        return report
