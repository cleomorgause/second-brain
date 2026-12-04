"""Adaptador para o cofre local do Obsidian (v2: PARA + Zettelkasten + Anexos)."""

import contextlib
import re
import shutil
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from second_brain.core.models import (
    PERSONAL_ONLY_PREFIXES,
    V2_SUBDIRECTORIES,
    WORK_ONLY_PREFIXES,
    Note,
    NoteMetadata,
    NoteScope,
    NoteStatus,
    NoteType,
    ParaCategory,
    PrivacyLevel,
    parse_para_category,
)

FRONTMATTER_PATTERN = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)
SYSTEM_IGNORED_FILENAMES = {".ds_store", "thumbs.db", "desktop.ini"}

DEFAULT_SCHEMA_TEMPLATE = """# SCHEMA — Segundo Cérebro (v2)

Consulte a documentação completa em `SCHEMA.md` no repositório `second-brain`.
Pastas principais: `00-inbox/`, `01-diarios/`, `02-projetos/`, `03-areas/`, `04-estudos-e-wiki/`, `98-anexos/`, `99-sistema/`.
Regra de privacidade: notas `scope: personal` nunca devem entrar em pastas corporativas (`02-projetos/work/`, `03-areas/lideranca-e-gestao/`, `03-areas/engenharia-e-automacao/`, `04-estudos-e-wiki/`).
"""

DEFAULT_INDEX_HEADER = """# Índice Mestre do Segundo Cérebro

> Catálogo atualizado automaticamente pelo sistema e pelos agentes (`sb-router`, `sb-lint`).

"""


def slugify_to_kebab_case(text: str) -> str:
    """Converte um título em um nome de arquivo seguro em kebab-case."""
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[/\\:?*\"<>|.]+", "-", normalized)
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", cleaned).strip("-").lower()
    return cleaned or "nota"


def _infer_metadata_from_path(
    rel_path: Path,
) -> tuple[ParaCategory, NoteType, NoteScope]:
    """Infere categoria, tipo e escopo a partir do caminho relativo no cofre."""
    rel_posix = rel_path.as_posix().lower()

    if rel_posix.startswith(("01-diarios", "01-diário")):
        return ParaCategory.DIARIOS, NoteType.DIARIO, NoteScope.PERSONAL
    if rel_posix.startswith(("02-projetos/work", "01-projects")):
        return ParaCategory.PROJECTS, NoteType.PROJETO, NoteScope.WORK
    if rel_posix.startswith("02-projetos/side-projects"):
        return ParaCategory.PROJECTS, NoteType.PROJETO, NoteScope.PERSONAL
    if rel_posix.startswith("02-projetos"):
        return ParaCategory.PROJECTS, NoteType.PROJETO, NoteScope.WORK
    if rel_posix.startswith("03-areas/pessoal"):
        return ParaCategory.AREAS, NoteType.AREA, NoteScope.PERSONAL
    if rel_posix.startswith(("03-areas", "02-areas")):
        return ParaCategory.AREAS, NoteType.AREA, NoteScope.WORK
    if rel_posix.startswith(("04-estudos-e-wiki", "03-resources", "04-archive")):
        return ParaCategory.RESOURCES, NoteType.ESTUDO, NoteScope.WORK
    if rel_posix.startswith("98-anexos"):
        return ParaCategory.ATTACHMENTS, NoteType.ANEXO, NoteScope.WORK
    return ParaCategory.INBOX, NoteType.INBOX, NoteScope.PERSONAL


def _coerce_str_list(value: Any) -> list[str]:
    """Normaliza campos de lista no frontmatter YAML."""
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return [str(value).strip()]


def _parse_datetime_safe(value: Any, fallback: datetime) -> datetime:
    """Converte strings ISO ou datas YAML para datetime com fuso UTC."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str):
        with contextlib.suppress(ValueError):
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return fallback


class ObsidianVaultAdapter:
    """Gerencia leitura, escrita, organização e catálogo de arquivos no cofre Obsidian."""

    def __init__(self, vault_path: Path):
        self.vault_path = vault_path.resolve()

    def initialize_vault_structure(self) -> list[Path]:
        """Cria a estrutura de pastas v2 e os arquivos operacionais se não existirem."""
        created_dirs: list[Path] = []
        for rel_dir in V2_SUBDIRECTORIES:
            dir_path = self.vault_path / rel_dir
            if not dir_path.exists():
                dir_path.mkdir(parents=True, exist_ok=True)
                created_dirs.append(dir_path)

        # Cria SCHEMA.md se não existir no cofre
        schema_target = self.vault_path / "SCHEMA.md"
        if not schema_target.exists():
            repo_schema = Path(__file__).resolve().parents[3] / "SCHEMA.md"
            if repo_schema.exists() and repo_schema.resolve() != schema_target.resolve():
                schema_target.write_text(repo_schema.read_text(encoding="utf-8"), encoding="utf-8")
            else:
                schema_target.write_text(DEFAULT_SCHEMA_TEMPLATE, encoding="utf-8")

        # Cria 99-sistema/index.md e 99-sistema/log.md se não existirem
        index_file = self.vault_path / ParaCategory.SYSTEM.value / "index.md"
        if not index_file.exists():
            index_file.write_text(
                DEFAULT_INDEX_HEADER
                + "## Projetos\n\n## Áreas\n\n## Estudos e Wiki\n\n## Anexos\n",
                encoding="utf-8",
            )

        log_file = self.vault_path / ParaCategory.SYSTEM.value / "log.md"
        if not log_file.exists():
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
            log_file.write_text(
                f"# Log de Operações do Segundo Cérebro\n\n- [{now_str}] [INIT] Estrutura v2 inicializada.\n",
                encoding="utf-8",
            )

        return created_dirs

    def get_category_path(self, category: ParaCategory) -> Path:
        """Retorna o diretório raiz correspondente a uma categoria macro."""
        return self.vault_path / category.value

    def _resolve_safe_subpath(self, relative_dir: str | Path) -> Path:
        """Resolve um subcaminho garantindo que permaneça estritamente dentro do cofre."""
        clean_rel = Path(str(relative_dir).strip().lstrip("/\\"))
        target = (self.vault_path / clean_rel).resolve()
        if target != self.vault_path and self.vault_path not in target.parents:
            raise ValueError(f"Caminho fora dos limites do cofre: {relative_dir}")
        return target

    def validate_scope_destination(self, scope: NoteScope, relative_dir: str | Path) -> None:
        """Impede vazamento de notas pessoais para diretórios corporativos/wiki."""
        rel_posix = Path(relative_dir).as_posix().lower().strip("/")
        if scope == NoteScope.PERSONAL and any(
            rel_posix.startswith(prefix) for prefix in WORK_ONLY_PREFIXES
        ):
            raise ValueError(
                f"Violação de privacidade: notas 'scope: personal' não podem ser movidas para '{rel_posix}'."
            )
        if scope == NoteScope.WORK and any(
            rel_posix.startswith(prefix) for prefix in PERSONAL_ONLY_PREFIXES
        ):
            raise ValueError(
                f"Inconsistência de escopo: o diretório '{rel_posix}' é exclusivo para 'scope: personal'."
            )

    def parse_note(self, file_path: Path) -> Note:
        """Lê um arquivo Markdown e extrai o frontmatter YAML (v2 e v1) e o conteúdo."""
        text = file_path.read_text(encoding="utf-8")
        match = FRONTMATTER_PATTERN.match(text)

        try:
            rel_path = file_path.resolve().relative_to(self.vault_path)
        except ValueError:
            rel_path = Path(file_path.name)

        inferred_cat, inferred_type, inferred_scope = _infer_metadata_from_path(rel_path)
        stat = file_path.stat()
        file_ctime = datetime.fromtimestamp(stat.st_ctime, tz=UTC)
        file_mtime = datetime.fromtimestamp(stat.st_mtime, tz=UTC)

        if match:
            raw_yaml, content = match.groups()
            try:
                loaded = yaml.safe_load(raw_yaml)
                data: dict[str, Any] = loaded if isinstance(loaded, dict) else {}
            except yaml.YAMLError:
                data = {}

            category = parse_para_category(
                str(data["category"]) if "category" in data else None,
                default=inferred_cat,
            )

            try:
                note_type = NoteType(str(data.get("type", inferred_type.value)).strip().lower())
            except ValueError:
                note_type = inferred_type

            try:
                scope = NoteScope(str(data.get("scope", inferred_scope.value)).strip().lower())
            except ValueError:
                scope = inferred_scope

            try:
                status = NoteStatus(str(data.get("status", NoteStatus.ATIVO.value)).strip().lower())
            except ValueError:
                status = NoteStatus.ATIVO

            default_privacy = (
                PrivacyLevel.PRIVATE if scope == NoteScope.PERSONAL else PrivacyLevel.PUBLIC
            )
            try:
                privacy = PrivacyLevel(
                    str(data.get("privacy", default_privacy.value)).strip().lower()
                )
            except ValueError:
                privacy = default_privacy

            created_at = _parse_datetime_safe(data.get("created_at"), file_ctime)
            updated_at = _parse_datetime_safe(
                data.get("updated_at") or data.get("updated"), file_mtime
            )

            raw_date = data.get("date")
            if raw_date is not None:
                date_str = str(raw_date)[:10]
            else:
                date_str = created_at.strftime("%Y-%m-%d")

            known_keys = {
                "title",
                "date",
                "updated",
                "created_at",
                "updated_at",
                "type",
                "scope",
                "status",
                "tags",
                "related",
                "privacy",
                "category",
                "summary",
                "ai_processed",
            }
            metadata = NoteMetadata(
                title=str(data.get("title") or file_path.stem),
                date=date_str,
                created_at=created_at,
                updated_at=updated_at,
                type=note_type,
                scope=scope,
                status=status,
                tags=_coerce_str_list(data.get("tags")),
                related=_coerce_str_list(data.get("related")),
                privacy=privacy,
                category=category,
                summary=str(data.get("summary") or ""),
                ai_processed=bool(data.get("ai_processed", False)),
                extra={k: v for k, v in data.items() if k not in known_keys},
            )
        else:
            metadata = NoteMetadata(
                title=file_path.stem,
                date=file_ctime.strftime("%Y-%m-%d"),
                created_at=file_ctime,
                updated_at=file_mtime,
                type=inferred_type,
                scope=inferred_scope,
                status=NoteStatus.ATIVO,
                privacy=(
                    PrivacyLevel.PRIVATE
                    if inferred_scope == NoteScope.PERSONAL
                    else PrivacyLevel.PUBLIC
                ),
                category=inferred_cat,
            )
            content = text

        return Note(
            file_path=file_path,
            metadata=metadata,
            content=content.strip(),
        )

    def save_note(self, note: Note) -> Path:
        """Salva a nota no disco serializando o frontmatter YAML v2 e o conteúdo Markdown."""
        now_utc = datetime.now(UTC)
        data: dict[str, Any] = {
            "title": note.metadata.title,
            "date": note.metadata.date,
            "updated": now_utc.strftime("%Y-%m-%d"),
            "type": note.metadata.type.value,
            "scope": note.metadata.scope.value,
            "status": note.metadata.status.value,
            "tags": note.metadata.tags,
            "related": note.metadata.related,
            "privacy": note.metadata.privacy.value,
            "category": note.metadata.category.value,
            "summary": note.metadata.summary,
            "ai_processed": note.metadata.ai_processed,
            "created_at": note.metadata.created_at.isoformat(),
            "updated_at": now_utc.isoformat(),
            **note.metadata.extra,
        }

        yaml_str = yaml.dump(data, sort_keys=False, allow_unicode=True).strip()
        file_content = f"---\n{yaml_str}\n---\n\n{note.content}\n"

        note.file_path.parent.mkdir(parents=True, exist_ok=True)
        note.file_path.write_text(file_content, encoding="utf-8")
        return note.file_path

    def create_inbox_note(
        self,
        title: str,
        content: str,
        tags: list[str] | None = None,
        privacy: PrivacyLevel = PrivacyLevel.PRIVATE,
        scope: NoteScope = NoteScope.PERSONAL,
    ) -> Note:
        """Cria uma nova anotação rápida na Inbox com nome em kebab-case seguro."""
        filename = f"{slugify_to_kebab_case(title)}.md"
        inbox_dir = self.get_category_path(ParaCategory.INBOX)
        file_path = inbox_dir / filename

        metadata = NoteMetadata(
            title=title,
            type=NoteType.INBOX,
            scope=scope,
            status=NoteStatus.ATIVO,
            tags=tags or [],
            privacy=privacy,
            category=ParaCategory.INBOX,
        )

        note = Note(file_path=file_path, metadata=metadata, content=content)
        self.save_note(note)
        return note

    def list_notes_in_folder(self, relative_dir: str | Path) -> list[Note]:
        """Lista recursivamente todas as notas Markdown dentro de um subdiretório."""
        folder = self._resolve_safe_subpath(relative_dir)
        if not folder.exists():
            return []

        notes: list[Note] = []
        for file_path in sorted(folder.rglob("*.md")):
            if any(part.startswith(".") for part in file_path.relative_to(self.vault_path).parts):
                continue
            try:
                notes.append(self.parse_note(file_path))
            except Exception:
                continue
        return notes

    def list_notes_in_category(self, category: ParaCategory) -> list[Note]:
        """Lista recursivamente todas as notas dentro de uma categoria macro (v2 e legado v1)."""
        notes = self.list_notes_in_folder(category.value)

        # Compatibilidade para ler pastas legadas v1 caso ainda existam no cofre
        legacy_folders: dict[ParaCategory, str] = {
            ParaCategory.INBOX: "00-Inbox",
            ParaCategory.PROJECTS: "01-Projects",
            ParaCategory.AREAS: "02-Areas",
            ParaCategory.RESOURCES: "03-Resources",
        }
        legacy_name = legacy_folders.get(category)
        if legacy_name and legacy_name != category.value:
            seen_paths = {n.file_path.resolve() for n in notes}
            for legacy_note in self.list_notes_in_folder(legacy_name):
                if legacy_note.file_path.resolve() not in seen_paths:
                    notes.append(legacy_note)
        return notes

    def list_all_notes(self) -> list[Note]:
        """Lista todas as notas de conteúdo do cofre (excluindo 99-sistema e .obsidian)."""
        content_categories = (
            ParaCategory.INBOX,
            ParaCategory.DIARIOS,
            ParaCategory.PROJECTS,
            ParaCategory.AREAS,
            ParaCategory.RESOURCES,
        )
        all_notes: list[Note] = []
        seen_paths: set[Path] = set()
        for category in content_categories:
            for note in self.list_notes_in_category(category):
                resolved = note.file_path.resolve()
                if resolved not in seen_paths:
                    seen_paths.add(resolved)
                    all_notes.append(note)
        return all_notes

    def find_note_by_title(self, title: str) -> Note | None:
        """Busca uma nota no cofre pelo título, stem do arquivo ou slug kebab-case."""
        normalized_query = title.strip().lower()
        if normalized_query.endswith(".md"):
            normalized_query = normalized_query[:-3]
        slug_query = slugify_to_kebab_case(normalized_query)

        for note in self.list_all_notes():
            if (
                note.metadata.title.strip().lower() == normalized_query
                or note.file_path.stem.lower() == normalized_query
                or note.file_path.stem.lower() == slug_query
            ):
                return note
        return None

    def move_note(
        self,
        note: Note,
        target_category: ParaCategory,
        new_filename: str | None = None,
        target_subpath: str | None = None,
    ) -> Note:
        """Move uma nota para o destino v2 validando privacidade, atualizando catálogo e log."""
        relative_dir = target_subpath.strip("/") if target_subpath else target_category.value
        self.validate_scope_destination(note.metadata.scope, relative_dir)

        target_dir = self._resolve_safe_subpath(relative_dir)
        target_dir.mkdir(parents=True, exist_ok=True)

        if new_filename:
            base_name = new_filename[:-3] if new_filename.endswith(".md") else new_filename
            clean_name = slugify_to_kebab_case(base_name)
            final_filename = f"{clean_name}.md"
        else:
            clean_stem = slugify_to_kebab_case(note.file_path.stem)
            final_filename = f"{clean_stem}.md"

        new_file_path = target_dir / final_filename
        old_rel = note.file_path.name
        with contextlib.suppress(ValueError):
            old_rel = note.file_path.resolve().relative_to(self.vault_path).as_posix()

        if note.file_path.exists() and note.file_path.resolve() != new_file_path.resolve():
            note.file_path.unlink()

        note.file_path = new_file_path
        note.metadata.category = target_category
        self.save_note(note)

        if target_category != ParaCategory.INBOX:
            new_rel = new_file_path.resolve().relative_to(self.vault_path).as_posix()
            self.append_log(
                "ROUTER",
                f'"{old_rel}" -> "{new_rel}" (type: {note.metadata.type.value}, scope: {note.metadata.scope.value})',
            )
            self.rebuild_index()

        return note

    # --- Organizador de Arquivos (Anexos não-Markdown) ---

    def list_inbox_attachments(self) -> list[Path]:
        """Lista arquivos não-Markdown na Inbox prontos para organização."""
        inbox_dir = self.get_category_path(ParaCategory.INBOX)
        if not inbox_dir.exists():
            return []

        attachments: list[Path] = []
        for path in sorted(inbox_dir.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() == ".md":
                continue
            if path.name.lower() in SYSTEM_IGNORED_FILENAMES or path.name.startswith("."):
                continue
            attachments.append(path)
        return attachments

    def ingest_attachment(
        self,
        file_path: Path,
        target_note_subpath: str = "04-estudos-e-wiki/entidades",
        title: str | None = None,
        note_type: NoteType = NoteType.ESTUDO,
        scope: NoteScope = NoteScope.WORK,
        tags: list[str] | None = None,
        summary: str = "",
        attachment_subdir: str | None = None,
    ) -> tuple[Path, Note]:
        """Move um arquivo não-Markdown para 98-anexos/ e cria uma nota índice em Markdown."""
        resolved_src = file_path.resolve()
        if not resolved_src.exists() or not resolved_src.is_file():
            raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")

        self.validate_scope_destination(scope, target_note_subpath)

        year_folder = attachment_subdir or datetime.now(UTC).strftime("%Y")
        dest_attach_dir = self._resolve_safe_subpath(
            f"{ParaCategory.ATTACHMENTS.value}/{year_folder}"
        )
        dest_attach_dir.mkdir(parents=True, exist_ok=True)

        clean_stem = slugify_to_kebab_case(resolved_src.stem)
        ext = resolved_src.suffix.lower()
        dest_attach_path = dest_attach_dir / f"{clean_stem}{ext}"

        counter = 1
        while dest_attach_path.exists() and dest_attach_path.resolve() != resolved_src:
            dest_attach_path = dest_attach_dir / f"{clean_stem}-{counter}{ext}"
            counter += 1

        if dest_attach_path.resolve() != resolved_src:
            shutil.move(str(resolved_src), str(dest_attach_path))

        attach_rel = dest_attach_path.resolve().relative_to(self.vault_path).as_posix()
        note_dir = self._resolve_safe_subpath(target_note_subpath)
        note_dir.mkdir(parents=True, exist_ok=True)

        note_title = title or resolved_src.stem.replace("-", " ").replace("_", " ").strip()
        note_filename = f"{slugify_to_kebab_case(note_title)}.md"
        note_path = note_dir / note_filename

        cat = parse_para_category(target_note_subpath.split("/")[0], default=ParaCategory.RESOURCES)
        note_summary = summary or f"Nota índice para o arquivo anexado `{dest_attach_path.name}`."
        note_content = (
            f"## Resumo\n\n{note_summary}\n\n"
            f"## Arquivo Anexado\n\n"
            f"![[{dest_attach_path.name}]]\n\n"
            f"- Caminho no cofre: `{attach_rel}`\n"
        )

        companion_note = Note(
            file_path=note_path,
            metadata=NoteMetadata(
                title=note_title,
                type=note_type,
                scope=scope,
                status=NoteStatus.ATIVO,
                tags=tags or ["anexo"],
                privacy=PrivacyLevel.PRIVATE
                if scope == NoteScope.PERSONAL
                else PrivacyLevel.PUBLIC,
                category=cat,
                summary=note_summary,
                ai_processed=bool(summary),
                extra={"attachment_path": attach_rel},
            ),
            content=note_content,
        )
        self.save_note(companion_note)
        self.append_log(
            "ANEXO",
            f'"{resolved_src.name}" -> "{attach_rel}" + nota "{note_path.relative_to(self.vault_path).as_posix()}"',
        )
        self.rebuild_index()
        return dest_attach_path, companion_note

    # --- Catálogo, Log e Busca ---

    def append_log(self, action_tag: str, message: str) -> None:
        """Adiciona uma entrada cronológica append-only em 99-sistema/log.md."""
        system_dir = self.get_category_path(ParaCategory.SYSTEM)
        system_dir.mkdir(parents=True, exist_ok=True)
        log_file = system_dir / "log.md"
        if not log_file.exists():
            log_file.write_text("# Log de Operações do Segundo Cérebro\n\n", encoding="utf-8")

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        entry = f"- [{timestamp}] [{action_tag.upper()}] {message}\n"
        with log_file.open("a", encoding="utf-8") as fh:
            fh.write(entry)

    def read_index(self) -> str:
        """Lê o conteúdo atual de 99-sistema/index.md."""
        index_file = self.get_category_path(ParaCategory.SYSTEM) / "index.md"
        if not index_file.exists():
            return ""
        return index_file.read_text(encoding="utf-8")

    def rebuild_index(self) -> int:
        """Reconstrói 99-sistema/index.md sincronizado com os arquivos reais do cofre."""
        system_dir = self.get_category_path(ParaCategory.SYSTEM)
        system_dir.mkdir(parents=True, exist_ok=True)
        index_file = system_dir / "index.md"

        sections: list[tuple[str, ParaCategory]] = [
            ("Projetos", ParaCategory.PROJECTS),
            ("Áreas", ParaCategory.AREAS),
            ("Estudos e Wiki", ParaCategory.RESOURCES),
            ("Diários", ParaCategory.DIARIOS),
        ]

        lines: list[str] = [DEFAULT_INDEX_HEADER.rstrip(), ""]
        indexed_count = 0

        for heading, category in sections:
            lines.append(f"## {heading}")
            notes = sorted(
                self.list_notes_in_category(category),
                key=lambda n: n.file_path.as_posix(),
            )
            if not notes:
                lines.append("- _(nenhuma nota ainda)_")
            else:
                for note in notes:
                    indexed_count += 1
                    rel_no_ext = (
                        note.file_path.resolve()
                        .relative_to(self.vault_path)
                        .with_suffix("")
                        .as_posix()
                    )
                    desc = note.metadata.summary or note.metadata.title
                    lines.append(
                        f"- [[{rel_no_ext}|{note.metadata.title}]] (`{note.metadata.scope.value}`) — {desc}"
                    )
            lines.append("")

        attach_dir = self.get_category_path(ParaCategory.ATTACHMENTS)
        lines.append("## Anexos")
        if attach_dir.exists():
            attachments = [
                p
                for p in sorted(attach_dir.rglob("*"))
                if p.is_file() and not p.name.startswith(".")
            ]
            if attachments:
                for att in attachments:
                    rel_att = att.resolve().relative_to(self.vault_path).as_posix()
                    lines.append(f"- [[{rel_att}]]")
            else:
                lines.append("- _(nenhum anexo ainda)_")
        else:
            lines.append("- _(nenhum anexo ainda)_")
        lines.append("")

        index_file.write_text("\n".join(lines), encoding="utf-8")
        return indexed_count

    def search_notes(
        self,
        query: str,
        scope: NoteScope | None = None,
        note_type: NoteType | None = None,
        limit: int = 10,
    ) -> list[Note]:
        """Busca notas por título, tags, resumo e conteúdo ordenando por relevância."""
        terms = [t.strip().lower() for t in query.split() if t.strip()]
        scored: list[tuple[int, Note]] = []

        for note in self.list_all_notes():
            if scope is not None and note.metadata.scope != scope:
                continue
            if note_type is not None and note.metadata.type != note_type:
                continue

            if not terms:
                scored.append((1, note))
                continue

            title_l = note.metadata.title.lower()
            tags_l = " ".join(note.metadata.tags).lower()
            summary_l = note.metadata.summary.lower()
            content_l = note.content.lower()

            score = 0
            for term in terms:
                if term in title_l:
                    score += 5
                if term in tags_l:
                    score += 3
                if term in summary_l:
                    score += 2
                if term in content_l:
                    score += 1

            if score > 0:
                scored.append((score, note))

        scored.sort(key=lambda item: (-item[0], item[1].metadata.title.lower()))
        return [note for _, note in scored[:limit]]
