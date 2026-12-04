"""Serviço de IA para triagem automática (v2) e consulta ao Segundo Cérebro."""

import json
import os
import re
from datetime import UTC, datetime
from typing import Any

import litellm

from second_brain.config import settings
from second_brain.core.models import (
    PERSONAL_ONLY_PREFIXES,
    WORK_ONLY_PREFIXES,
    Note,
    NoteScope,
    NoteStatus,
    NoteType,
    ParaCategory,
    TriageResult,
    parse_para_category,
)

TRIAGE_SYSTEM_PROMPT = """Você é o Guardião de Arquitetura e Triagem do Segundo Cérebro (v2: PARA + Zettelkasten + LLM Wiki).

Sua tarefa é analisar uma nota da Inbox (`00-inbox/`) e classificá-la com precisão:
1. Título claro, descritivo e limpo (`suggested_title`):
   - NUNCA utilize barras ('/' ou '\\'), dois-pontos (':') ou caracteres inválidos para arquivo.
   - Para datas, utilize SEMPRE 'YYYY-MM-DD' (ex: 'Log Diario 2026-11-10').
2. Tipo (`suggested_type`):
   - "projeto": entregável com prazo, sprint, lançamento ou fim definido.
   - "area": responsabilidade contínua sem data para acabar (1:1s, gestão, pipelines contínuos, saúde, finanças).
   - "estudo": conhecimento reutilizável, documentação técnica, conceito, ferramenta, entidade ou síntese.
   - "diario": registro cronológico do dia.
3. Escopo de privacidade (`suggested_scope`) — REGRA DE OURO:
   - "work": conhecimento técnico, estudos, ferramentas, projetos de trabalho, liderança.
   - "personal": relatos íntimos, saúde, terapia, finanças pessoais, diários ou side-projects pessoais.
   - Notas "personal" NUNCA podem ir para pastas corporativas/wiki (`02-projetos/work`, `03-areas/lideranca-e-gestao`, `03-areas/engenharia-e-automacao`, `04-estudos-e-wiki`).
4. Subpasta de destino exata (`suggested_subpath`):
   - Projetos: "02-projetos/work" ou "02-projetos/side-projects"
   - Áreas: "03-areas/lideranca-e-gestao", "03-areas/engenharia-e-automacao" ou "03-areas/pessoal"
   - Estudos/Wiki: "04-estudos-e-wiki/conceitos", "04-estudos-e-wiki/ferramentas-e-stacks", "04-estudos-e-wiki/entidades" ou "04-estudos-e-wiki/sinteses"
   - Diários: "01-diarios/YYYY/MM-Mes" (ex: "01-diarios/2026/12-Dez")
5. Status (`suggested_status`): "ativo", "em-andamento", "concluido", "arquivado" ou "evergreen".
6. Tags (`suggested_tags`): 2 a 5 tags em kebab-case sem '#'.
7. Conexões (`suggested_related`): até 3 wikilinks no formato `"[[nome-da-nota]]"` baseados no Índice Mestre fornecido (se houver correspondência).
8. Resumo (`summary`), justificativa (`reasoning`) e ações imediatas (`action_items`).

Responda ESTRITAMENTE em JSON válido:
{
  "suggested_title": "string",
  "suggested_type": "projeto" | "area" | "estudo" | "diario",
  "suggested_scope": "work" | "personal",
  "suggested_status": "ativo" | "em-andamento" | "concluido" | "arquivado" | "evergreen",
  "suggested_subpath": "string",
  "suggested_tags": ["tag-1", "tag-2"],
  "suggested_related": ["[[nota-1]]"],
  "summary": "string",
  "reasoning": "string",
  "action_items": ["item 1"]
}
"""

QUERY_SYSTEM_PROMPT = """Você é o Consultor do Segundo Cérebro (`sb-query`).
Responda à pergunta do usuário baseando-se prioritariamente nas notas fornecidas do cofre.
- Sempre cite as fontes usando `[[nome-do-arquivo]]` ou `[[Título]]`.
- Se a resposta não estiver completamente coberta nas notas, deixe explícito o que veio do cofre e o que é lacuna/sugestão.
- Seja direto, estruturado e prático em Markdown.
"""


def _type_to_category(note_type: NoteType, subpath: str) -> ParaCategory:
    """Deriva a categoria macro a partir do tipo e subcaminho."""
    lower_sub = subpath.lower()
    if lower_sub:
        prefix = lower_sub.split("/")[0]
        mapped = parse_para_category(prefix, default=ParaCategory.INBOX)
        if mapped != ParaCategory.INBOX:
            return mapped

    type_map: dict[NoteType, ParaCategory] = {
        NoteType.PROJETO: ParaCategory.PROJECTS,
        NoteType.AREA: ParaCategory.AREAS,
        NoteType.ESTUDO: ParaCategory.RESOURCES,
        NoteType.DIARIO: ParaCategory.DIARIOS,
        NoteType.ANEXO: ParaCategory.ATTACHMENTS,
        NoteType.INBOX: ParaCategory.INBOX,
    }
    return type_map.get(note_type, ParaCategory.RESOURCES)


def _enforce_safe_routing(
    note_type: NoteType,
    scope: NoteScope,
    subpath: str,
) -> tuple[NoteType, NoteScope, str, ParaCategory]:
    """Garante roteamento consistente e bloqueia vazamento de notas pessoais."""
    clean_sub = subpath.strip().strip("/").replace("\\", "/")

    if not clean_sub:
        if note_type == NoteType.DIARIO:
            now = datetime.now(UTC)
            clean_sub = f"01-diarios/{now.strftime('%Y/%m')}"
        elif note_type == NoteType.PROJETO:
            clean_sub = (
                "02-projetos/side-projects" if scope == NoteScope.PERSONAL else "02-projetos/work"
            )
        elif note_type == NoteType.AREA:
            clean_sub = (
                "03-areas/pessoal"
                if scope == NoteScope.PERSONAL
                else "03-areas/engenharia-e-automacao"
            )
        else:
            clean_sub = "04-estudos-e-wiki/conceitos"

    lower_sub = clean_sub.lower()
    if scope == NoteScope.PERSONAL and any(lower_sub.startswith(p) for p in WORK_ONLY_PREFIXES):
        if note_type == NoteType.PROJETO:
            clean_sub = "02-projetos/side-projects"
        elif note_type == NoteType.DIARIO:
            now = datetime.now(UTC)
            clean_sub = f"01-diarios/{now.strftime('%Y/%m')}"
        else:
            clean_sub = "03-areas/pessoal"
            note_type = NoteType.AREA

    if scope == NoteScope.WORK and any(lower_sub.startswith(p) for p in PERSONAL_ONLY_PREFIXES):
        scope = NoteScope.PERSONAL

    category = _type_to_category(note_type, clean_sub)
    return note_type, scope, clean_sub, category


def parse_json_safely(raw_text: str) -> dict[str, Any]:
    """Extrai e valida JSON da resposta do modelo de forma tolerante a falhas comuns."""
    text = raw_text.strip()

    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()

    try:
        return dict(json.loads(text))
    except json.JSONDecodeError:
        pass

    match = re.search(r"(\{.*\})", text, re.DOTALL)
    if match:
        extracted = match.group(1)
        try:
            return dict(json.loads(extracted))
        except json.JSONDecodeError:
            sanitized = re.sub(r"(?<!\\)\n", " ", extracted)
            try:
                return dict(json.loads(sanitized))
            except json.JSONDecodeError:
                pass

    raise ValueError(
        f"Não foi possível converter a resposta da IA em JSON válido. Texto retornado:\n{raw_text}"
    )


class AITriageService:
    """Gerencia a comunicação com modelos de IA (Gemini, Claude, GPT) via LiteLLM."""

    def __init__(self, model_name: str | None = None):
        self.model_name = model_name or settings.default_ai_model
        self._configure_credentials()

    def _configure_credentials(self) -> None:
        """Injeta as credenciais de API no ambiente para o LiteLLM."""
        if settings.gemini_api_key:
            os.environ["GEMINI_API_KEY"] = settings.gemini_api_key
        if settings.openai_api_key:
            os.environ["OPENAI_API_KEY"] = settings.openai_api_key
        if settings.anthropic_api_key:
            os.environ["ANTHROPIC_API_KEY"] = settings.anthropic_api_key

    def _completion_kwargs(self, messages: list[dict[str, str]], json_mode: bool) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self.model_name,
            "messages": messages,
            "timeout": 60.0,
            "max_tokens": 4096,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if "gemini-3" not in self.model_name.lower():
            kwargs["temperature"] = 0.2
        return kwargs

    def _get_fallbacks(self) -> list[str] | None:
        if "gemini-3.8-flash" in self.model_name:
            return ["gemini/gemini-2.5-pro", "gemini/gemini-3.8-pro"]
        return None

    def triage_note(
        self,
        note: Note,
        status_callback: Any = None,
        index_context: str = "",
    ) -> TriageResult:
        """Analisa o conteúdo de uma nota e retorna o resultado estruturado v2."""
        if status_callback:
            status_callback(f"Preparando prompt e lendo nota '{note.metadata.title}'...")

        index_block = (
            f"\n\nCatálogo existente (99-sistema/index.md):\n{index_context[:4000]}"
            if index_context
            else ""
        )
        user_prompt = (
            f"Título atual: {note.metadata.title}\n\nConteúdo da nota:\n{note.content}{index_block}"
        )

        kwargs = self._completion_kwargs(
            messages=[
                {"role": "system", "content": TRIAGE_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            json_mode=True,
        )

        if status_callback:
            status_callback(f"Enviando para {self.model_name} (aguardando resposta da API)...")

        response = litellm.completion(
            fallbacks=self._get_fallbacks(),
            num_retries=2,
            **kwargs,
        )

        if status_callback:
            status_callback("Resposta recebida da IA! Processando classificação v2...")

        raw_content = response.choices[0].message.content or "{}"
        data = parse_json_safely(raw_content)

        try:
            note_type = NoteType(str(data.get("suggested_type", "estudo")).strip().lower())
        except ValueError:
            note_type = NoteType.ESTUDO

        try:
            scope = NoteScope(str(data.get("suggested_scope", "work")).strip().lower())
        except ValueError:
            scope = NoteScope.WORK

        try:
            status = NoteStatus(str(data.get("suggested_status", "ativo")).strip().lower())
        except ValueError:
            status = NoteStatus.ATIVO

        raw_subpath = str(data.get("suggested_subpath", ""))
        note_type, scope, safe_subpath, category = _enforce_safe_routing(
            note_type, scope, raw_subpath
        )

        # Se o modelo devolveu suggested_category explícito sem subpath, respeita fallback seguro
        if not raw_subpath and "suggested_category" in data:
            category = parse_para_category(str(data["suggested_category"]), default=category)

        return TriageResult(
            suggested_title=str(data.get("suggested_title") or note.metadata.title),
            suggested_category=category,
            suggested_type=note_type,
            suggested_scope=scope,
            suggested_status=status,
            suggested_subpath=safe_subpath,
            suggested_tags=[str(t) for t in data.get("suggested_tags", [])],
            suggested_related=[str(r) for r in data.get("suggested_related", [])],
            summary=str(data.get("summary", "")),
            reasoning=str(data.get("reasoning", "")),
            action_items=[str(a) for a in data.get("action_items", [])],
        )

    def answer_question(
        self,
        question: str,
        context_notes: list[Note],
        index_content: str = "",
    ) -> str:
        """Responde a uma pergunta sintetizando as notas encontradas no cofre."""
        if not context_notes and not index_content:
            return "Nenhuma nota relevante encontrada no cofre para responder à pergunta."

        notes_context_parts: list[str] = []
        for note in context_notes:
            notes_context_parts.append(
                f"### [[{note.file_path.stem}]] — {note.metadata.title} "
                f"(type: {note.metadata.type.value}, scope: {note.metadata.scope.value})\n"
                f"Tags: {', '.join(note.metadata.tags)}\n"
                f"{note.content[:2500]}\n"
            )

        user_prompt = (
            f"Pergunta do usuário: {question}\n\n"
            f"Índice do cofre:\n{index_content[:2500]}\n\n"
            f"Notas relevantes:\n" + "\n---\n".join(notes_context_parts)
        )

        kwargs = self._completion_kwargs(
            messages=[
                {"role": "system", "content": QUERY_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            json_mode=False,
        )
        response = litellm.completion(
            fallbacks=self._get_fallbacks(),
            num_retries=2,
            **kwargs,
        )
        return str(response.choices[0].message.content or "").strip()
