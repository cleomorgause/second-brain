"""Modelos de dados centrais para o Second Brain (Arquitetura v2)."""

from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class PrivacyLevel(StrEnum):
    """Nível de privacidade para controle de versionamento e sincronização."""

    PUBLIC = "public"
    PRIVATE = "private"


class NoteScope(StrEnum):
    """Escopo de isolamento para sincronização seletiva (corporativo vs pessoal)."""

    WORK = "work"
    PERSONAL = "personal"


class NoteType(StrEnum):
    """Tipo semântico da nota na arquitetura PARA + Zettelkasten."""

    PROJETO = "projeto"
    AREA = "area"
    ESTUDO = "estudo"
    DIARIO = "diario"
    ANEXO = "anexo"
    INBOX = "inbox"


class NoteStatus(StrEnum):
    """Ciclo de vida da nota."""

    ATIVO = "ativo"
    EM_ANDAMENTO = "em-andamento"
    CONCLUIDO = "concluido"
    ARQUIVADO = "arquivado"
    EVERGREEN = "evergreen"


class ParaCategory(StrEnum):
    """Categorias macro do cofre (compatível com v1/Notion e diretórios raiz v2)."""

    INBOX = "00-inbox"
    DIARIOS = "01-diarios"
    PROJECTS = "02-projetos"
    AREAS = "03-areas"
    RESOURCES = "04-estudos-e-wiki"
    ATTACHMENTS = "98-anexos"
    SYSTEM = "99-sistema"


# Mapeamento de compatibilidade para nomes legados da v1 e do Notion
LEGACY_CATEGORY_MAP: dict[str, ParaCategory] = {
    "00-inbox": ParaCategory.INBOX,
    "01-projects": ParaCategory.PROJECTS,
    "02-areas": ParaCategory.AREAS,
    "03-resources": ParaCategory.RESOURCES,
    "04-archive": ParaCategory.RESOURCES,
    "01-diarios": ParaCategory.DIARIOS,
    "02-projetos": ParaCategory.PROJECTS,
    "03-areas": ParaCategory.AREAS,
    "04-estudos-e-wiki": ParaCategory.RESOURCES,
    "98-anexos": ParaCategory.ATTACHMENTS,
    "99-sistema": ParaCategory.SYSTEM,
}

# Pastas padrão v2 dentro do cofre
V2_SUBDIRECTORIES: tuple[str, ...] = (
    "00-inbox",
    "01-diarios",
    "02-projetos/work",
    "02-projetos/side-projects",
    "03-areas/lideranca-e-gestao",
    "03-areas/engenharia-e-automacao",
    "03-areas/pessoal",
    "04-estudos-e-wiki/conceitos",
    "04-estudos-e-wiki/ferramentas-e-stacks",
    "04-estudos-e-wiki/entidades",
    "04-estudos-e-wiki/sinteses",
    "98-anexos",
    "99-sistema",
)

# Diretórios exclusivos para contexto corporativo/wiki (proibidos para scope=personal)
WORK_ONLY_PREFIXES: tuple[str, ...] = (
    "02-projetos/work",
    "03-areas/lideranca-e-gestao",
    "03-areas/engenharia-e-automacao",
    "04-estudos-e-wiki",
)

# Diretórios que exigem obrigatoriamente scope=personal
PERSONAL_ONLY_PREFIXES: tuple[str, ...] = (
    "01-diarios",
    "03-areas/pessoal",
)


def parse_para_category(
    raw_value: str | None, default: ParaCategory = ParaCategory.INBOX
) -> ParaCategory:
    """Converte strings v1 ou v2 em ParaCategory com segurança."""
    if not raw_value:
        return default
    normalized = raw_value.strip().lower()
    if normalized in LEGACY_CATEGORY_MAP:
        return LEGACY_CATEGORY_MAP[normalized]
    for cat in ParaCategory:
        if normalized == cat.value.lower() or normalized == cat.name.lower():
            return cat
    return default


class NoteMetadata(BaseModel):
    """Metadados salvos no frontmatter YAML da nota (v2 com suporte a v1)."""

    title: str
    date: str = Field(default_factory=lambda: datetime.now(UTC).strftime("%Y-%m-%d"))
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    type: NoteType = NoteType.INBOX
    scope: NoteScope = NoteScope.PERSONAL
    status: NoteStatus = NoteStatus.ATIVO
    tags: list[str] = Field(default_factory=list)
    related: list[str] = Field(default_factory=list)
    privacy: PrivacyLevel = PrivacyLevel.PRIVATE
    category: ParaCategory = ParaCategory.INBOX
    summary: str = ""
    ai_processed: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)


class Note(BaseModel):
    """Representação unificada de uma nota no Segundo Cérebro."""

    file_path: Path
    metadata: NoteMetadata
    content: str

    @property
    def filename(self) -> str:
        """Nome do arquivo da nota."""
        return self.file_path.name


class TriageResult(BaseModel):
    """Resultado estruturado gerado pelo assistente de IA ao analisar uma nota."""

    suggested_title: str
    suggested_category: ParaCategory
    suggested_type: NoteType = NoteType.ESTUDO
    suggested_scope: NoteScope = NoteScope.WORK
    suggested_status: NoteStatus = NoteStatus.ATIVO
    suggested_subpath: str = ""
    suggested_tags: list[str] = Field(default_factory=list)
    suggested_related: list[str] = Field(default_factory=list)
    summary: str
    reasoning: str
    action_items: list[str] = Field(default_factory=list)
