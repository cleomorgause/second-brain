"""Interface de Linha de Comando (CLI) para o Second Brain (v2)."""

import contextlib

import typer
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm
from rich.table import Table

from second_brain.adapters.obsidian import ObsidianVaultAdapter, slugify_to_kebab_case
from second_brain.config import settings
from second_brain.core.models import (
    Note,
    NoteMetadata,
    NoteScope,
    NoteStatus,
    NoteType,
    ParaCategory,
    PrivacyLevel,
    parse_para_category,
)
from second_brain.services.lint import VaultLintService

app = typer.Typer(
    name="brain",
    help="Assistente inteligente de Segundo Cérebro para Obsidian (Google Drive) e Notion.",
    add_completion=False,
)
console = Console()


def get_adapter() -> ObsidianVaultAdapter:
    """Retorna o adaptador do cofre configurado."""
    return ObsidianVaultAdapter(settings.resolved_vault_path)


@app.command()
def init() -> None:
    """Inicializa a estrutura v2 (PARA + Zettelkasten + 98-anexos + 99-sistema) no cofre."""
    adapter = get_adapter()
    console.print(f"[bold cyan]Inicializando cofre v2 em:[/bold cyan] {adapter.vault_path}")
    created = adapter.initialize_vault_structure()

    if created:
        console.print("[green]Pastas da arquitetura v2 criadas com sucesso:[/green]")
        for d in created:
            rel = d.relative_to(adapter.vault_path).as_posix()
            console.print(f"  • [yellow]{rel}[/yellow]")
    else:
        console.print("[green]A estrutura v2 já está configurada e pronta![/green]")
    console.print(
        "[dim]Arquivos operacionais garantidos: SCHEMA.md, 99-sistema/index.md e log.md[/dim]"
    )


@app.command()
def capture(
    title: str = typer.Argument(..., help="Título ou assunto rápido da nota"),
    content: str = typer.Option("", "--content", "-c", help="Conteúdo detalhado da nota"),
    tags: str | None = typer.Option(None, "--tags", "-t", help="Tags separadas por vírgula"),
    scope: str = typer.Option(
        "personal", "--scope", "-s", help="Escopo de privacidade: 'personal' ou 'work'"
    ),
) -> None:
    """Captura uma nota rápida para a caixa de entrada (00-inbox)."""
    adapter = get_adapter()
    adapter.initialize_vault_structure()

    try:
        parsed_scope = NoteScope(scope.strip().lower())
    except ValueError:
        console.print(f"[red]Escopo inválido: '{scope}'. Use 'personal' ou 'work'.[/red]")
        raise typer.Exit(code=1) from None

    privacy = PrivacyLevel.PRIVATE if parsed_scope == NoteScope.PERSONAL else PrivacyLevel.PUBLIC
    tag_list = [t.strip().lstrip("#") for t in tags.split(",") if t.strip()] if tags else []
    note = adapter.create_inbox_note(
        title=title,
        content=content,
        tags=tag_list,
        privacy=privacy,
        scope=parsed_scope,
    )

    console.print(
        Panel(
            f"[bold green]Nota capturada com sucesso na Inbox![/bold green]\n"
            f"[cyan]Arquivo:[/cyan] {note.file_path.name}\n"
            f"[cyan]Escopo:[/cyan] {note.metadata.scope.value}\n"
            f"[cyan]Caminho:[/cyan] {note.file_path}",
            title="📥 Second Brain Inbox",
        )
    )


@app.command(name="list")
def list_notes(
    category: str | None = typer.Option(
        None,
        "--category",
        "-c",
        help="Filtrar por pasta/categoria (ex: inbox, diarios, projetos, areas, estudos)",
    ),
    scope: str | None = typer.Option(
        None,
        "--scope",
        "-s",
        help="Filtrar por escopo ('work' ou 'personal')",
    ),
) -> None:
    """Lista as notas organizadas na estrutura v2 do Segundo Cérebro."""
    adapter = get_adapter()

    scope_filter: NoteScope | None = None
    if scope:
        try:
            scope_filter = NoteScope(scope.strip().lower())
        except ValueError:
            console.print(f"[red]Escopo '{scope}' inválido. Use 'work' ou 'personal'.[/red]")
            raise typer.Exit(1) from None

    if category:
        normalized = category.strip().lower()
        matching = [
            c
            for c in ParaCategory
            if normalized in c.value.lower()
            or normalized in c.name.lower()
            or c == parse_para_category(normalized, default=ParaCategory.SYSTEM)
        ]
        if not matching:
            console.print(f"[red]Categoria '{category}' não encontrada.[/red]")
            raise typer.Exit(1)
        categories_to_show = matching
    else:
        categories_to_show = [
            ParaCategory.INBOX,
            ParaCategory.DIARIOS,
            ParaCategory.PROJECTS,
            ParaCategory.AREAS,
            ParaCategory.RESOURCES,
        ]

    table = Table(
        title="🧠 Notas no Segundo Cérebro (v2)", show_header=True, header_style="bold magenta"
    )
    table.add_column("Caminho", style="cyan")
    table.add_column("Tipo", style="blue", width=10)
    table.add_column("Escopo", style="magenta", width=10)
    table.add_column("Título", style="white")
    table.add_column("Tags", style="yellow")
    table.add_column("IA", style="green", width=10)

    total_notes = 0
    for cat in categories_to_show:
        for note in adapter.list_notes_in_category(cat):
            if scope_filter and note.metadata.scope != scope_filter:
                continue
            total_notes += 1
            rel_folder = cat.value
            with contextlib.suppress(ValueError):
                rel_folder = (
                    note.file_path.parent.resolve().relative_to(adapter.vault_path).as_posix()
                )
            tags_str = ", ".join(note.metadata.tags) if note.metadata.tags else "-"
            ai_status = "OK" if note.metadata.ai_processed else "Pendente"
            table.add_row(
                rel_folder,
                note.metadata.type.value,
                note.metadata.scope.value,
                note.metadata.title,
                tags_str,
                ai_status,
            )

    if total_notes == 0:
        console.print("[yellow]Nenhuma nota encontrada para os filtros informados.[/yellow]")
    else:
        console.print(table)


@app.command()
def triage(
    note_name: str | None = typer.Option(
        None,
        "--note",
        "-n",
        help="Nome ou título da nota específica para triar",
    ),
    model: str | None = typer.Option(
        None, "--model", "-m", help="Substituir modelo padrão de IA para esta execução"
    ),
) -> None:
    """Usa IA para processar notas na Inbox (00-inbox) e roteá-las na árvore v2."""
    adapter = get_adapter()
    adapter.initialize_vault_structure()

    if note_name:
        specific_note = adapter.find_note_by_title(note_name)
        if not specific_note:
            console.print(f"[red]Nota '{note_name}' não foi encontrada no cofre.[/red]")
            raise typer.Exit(code=1)
        inbox_notes = [specific_note]
    else:
        inbox_notes = adapter.list_notes_in_category(ParaCategory.INBOX)

    attachments = adapter.list_inbox_attachments()
    if attachments:
        console.print(
            f"[cyan]📎 Encontrados {len(attachments)} arquivo(s) não-Markdown na Inbox. "
            "Use 'brain organize-files' para movê-los para 98-anexos/ com nota índice.[/cyan]"
        )

    if not inbox_notes:
        console.print("[green]🎉 Nenhuma nota Markdown pendente na Inbox.[/green]")
        return

    console.print(f"[bold cyan]Encontradas {len(inbox_notes)} nota(s) na Inbox.[/bold cyan]")
    from second_brain.services.ai_triage import AITriageService

    triage_service = AITriageService(model_name=model)
    index_context = adapter.read_index()

    for note in inbox_notes:
        console.print(f"\n[bold]Processando nota:[/bold] [yellow]{note.metadata.title}[/yellow]")

        try:
            with console.status(
                "[bold cyan]Conectando ao modelo de IA...[/bold cyan]", spinner="dots"
            ) as status:

                def update_status(msg: str) -> None:
                    status.update(f"[cyan]{msg}[/cyan]")

                result = triage_service.triage_note(
                    note, status_callback=update_status, index_context=index_context
                )
        except Exception as e:
            notion_url = note.metadata.extra.get("notion_url")
            error_details = (
                f"[bold red]❌ Erro ao processar com a IA:[/bold red] {e}\n"
                f"[cyan]Arquivo local:[/cyan] {note.file_path.name}"
            )
            if notion_url:
                error_details += (
                    f"\n[cyan]Link no Notion:[/cyan] [link={notion_url}]{notion_url}[/link]"
                )

            console.print(
                Panel(
                    error_details,
                    title=f"⚠️ Falha na Nota: {note.metadata.title}",
                    border_style="red",
                )
            )
            continue

        panel_content = (
            f"[bold]Título Sugerido:[/bold] {result.suggested_title}\n"
            f"[bold]Destino:[/bold] [cyan]{result.suggested_subpath or result.suggested_category.value}[/cyan]\n"
            f"[bold]Tipo / Escopo / Status:[/bold] {result.suggested_type.value} | {result.suggested_scope.value} | {result.suggested_status.value}\n"
            f"[bold]Tags:[/bold] {', '.join(result.suggested_tags)}\n"
            f"[bold]Relacionadas:[/bold] {', '.join(result.suggested_related) or '-'}\n"
            f"[bold]Resumo:[/bold] {result.summary}\n"
            f"[bold]Justificativa:[/bold] {result.reasoning}"
        )
        if result.action_items:
            panel_content += "\n[bold]Ações Identificadas:[/bold]\n" + "\n".join(
                f"  • [green]{item}[/green]" for item in result.action_items
            )

        console.print(Panel(panel_content, title=f"🤖 Sugestão da IA para: {note.filename}"))

        if Confirm.ask("Deseja aplicar a organização sugerida e mover a nota?"):
            note.metadata.title = result.suggested_title
            note.metadata.type = result.suggested_type
            note.metadata.scope = result.suggested_scope
            note.metadata.status = result.suggested_status
            note.metadata.privacy = (
                PrivacyLevel.PRIVATE
                if result.suggested_scope == NoteScope.PERSONAL
                else PrivacyLevel.PUBLIC
            )
            note.metadata.tags = sorted(set(note.metadata.tags + result.suggested_tags))
            note.metadata.related = sorted(set(note.metadata.related + result.suggested_related))
            note.metadata.summary = result.summary
            note.metadata.ai_processed = True

            moved = adapter.move_note(
                note=note,
                target_category=result.suggested_category,
                new_filename=result.suggested_title,
                target_subpath=result.suggested_subpath or None,
            )
            console.print(
                f"[green]✔ Nota movida para {moved.file_path.relative_to(adapter.vault_path).as_posix()}![/green]"
            )
        else:
            console.print("[yellow]Nota mantida na Inbox sem alterações.[/yellow]")


@app.command(name="organize-files")
def organize_files(
    dest: str = typer.Option(
        "04-estudos-e-wiki/entidades",
        "--dest",
        "-d",
        help="Subpasta destino para as notas índice dos anexos",
    ),
    scope: str = typer.Option("work", "--scope", "-s", help="Escopo: 'work' ou 'personal'"),
) -> None:
    """Organiza arquivos não-Markdown da 00-inbox/ para 98-anexos/ com notas índice."""
    adapter = get_adapter()
    adapter.initialize_vault_structure()

    try:
        parsed_scope = NoteScope(scope.strip().lower())
    except ValueError:
        console.print(f"[red]Escopo inválido: '{scope}'. Use 'work' ou 'personal'.[/red]")
        raise typer.Exit(code=1) from None

    attachments = adapter.list_inbox_attachments()
    if not attachments:
        console.print("[green]Nenhum arquivo anexo pendente em 00-inbox/.[/green]")
        return

    note_type = (
        NoteType.PROJETO
        if dest.startswith("02-projetos")
        else NoteType.AREA
        if dest.startswith("03-areas")
        else NoteType.ESTUDO
    )

    for attach_path in attachments:
        try:
            moved_att, companion = adapter.ingest_attachment(
                file_path=attach_path,
                target_note_subpath=dest,
                note_type=note_type,
                scope=parsed_scope,
            )
            console.print(
                f"[green]✔[/green] {attach_path.name} -> "
                f"[cyan]{moved_att.relative_to(adapter.vault_path).as_posix()}[/cyan] "
                f"(nota: [yellow]{companion.file_path.relative_to(adapter.vault_path).as_posix()}[/yellow])"
            )
        except Exception as exc:
            console.print(f"[red]Erro ao organizar {attach_path.name}: {exc}[/red]")


@app.command()
def search(
    query: str = typer.Argument(..., help="Termos para buscar no título, tags, resumo e conteúdo"),
    scope: str | None = typer.Option(None, "--scope", "-s", help="Filtrar: 'work' ou 'personal'"),
    note_type: str | None = typer.Option(
        None, "--type", "-t", help="Filtrar: projeto, area, estudo, diario"
    ),
    limit: int = typer.Option(10, "--limit", "-l", help="Número máximo de resultados"),
) -> None:
    """Busca rápida local no cofre sem custo de API."""
    adapter = get_adapter()
    parsed_scope = NoteScope(scope.strip().lower()) if scope else None
    parsed_type = NoteType(note_type.strip().lower()) if note_type else None

    matches = adapter.search_notes(
        query=query,
        scope=parsed_scope,
        note_type=parsed_type,
        limit=limit,
    )
    if not matches:
        console.print(f"[yellow]Nenhuma nota encontrada para '{query}'.[/yellow]")
        return

    table = Table(title=f"🔎 Resultados para: {query}", show_header=True)
    table.add_column("Caminho", style="cyan")
    table.add_column("Escopo", style="magenta", width=10)
    table.add_column("Título", style="white")
    table.add_column("Resumo", style="dim")

    for note in matches:
        rel = note.file_path.name
        with contextlib.suppress(ValueError):
            rel = note.file_path.resolve().relative_to(adapter.vault_path).as_posix()
        table.add_row(
            rel, note.metadata.scope.value, note.metadata.title, note.metadata.summary or "-"
        )
    console.print(table)


@app.command()
def query(
    question: str = typer.Argument(..., help="Pergunta para consultar o Segundo Cérebro"),
    scope: str | None = typer.Option(None, "--scope", "-s", help="Filtrar: 'work' ou 'personal'"),
    save: bool = typer.Option(
        False, "--save", help="Salvar síntese resultante em 04-estudos-e-wiki/sinteses/"
    ),
    model: str | None = typer.Option(None, "--model", "-m", help="Modelo de IA opcional"),
) -> None:
    """Consulta o cofre com IA (sb-query) citando suas notas em [[wikilinks]]."""
    adapter = get_adapter()
    adapter.initialize_vault_structure()

    parsed_scope = NoteScope(scope.strip().lower()) if scope else None
    matches = adapter.search_notes(query=question, scope=parsed_scope, limit=6)
    if not matches:
        matches = adapter.search_notes(query="", scope=parsed_scope, limit=6)

    from second_brain.services.ai_triage import AITriageService

    ai_service = AITriageService(model_name=model)
    with console.status("[cyan]Consultando notas do cofre...[/cyan]", spinner="dots"):
        answer = ai_service.answer_question(
            question=question,
            context_notes=matches,
            index_content=adapter.read_index(),
        )

    console.print(Panel(answer, title="🧠 Resposta do Segundo Cérebro"))

    if save:
        slug = slugify_to_kebab_case(question[:60])
        dest_dir = adapter.vault_path / "04-estudos-e-wiki" / "sinteses"
        dest_dir.mkdir(parents=True, exist_ok=True)
        synth_note = Note(
            file_path=dest_dir / f"{slug}.md",
            metadata=NoteMetadata(
                title=question.strip(),
                type=NoteType.ESTUDO,
                scope=NoteScope.WORK,
                status=NoteStatus.ATIVO,
                tags=["sintese", "query"],
                related=[f"[[{n.file_path.stem}]]" for n in matches[:3]],
                privacy=PrivacyLevel.PUBLIC,
                category=ParaCategory.RESOURCES,
                summary=f"Síntese gerada por consulta: {question[:120]}",
                ai_processed=True,
            ),
            content=answer,
        )
        adapter.save_note(synth_note)
        adapter.rebuild_index()
        adapter.append_log(
            "QUERY",
            f'Consulta "{question}" -> síntese salva em "04-estudos-e-wiki/sinteses/{slug}.md"',
        )
        console.print(f"[green]✔ Síntese salva em 04-estudos-e-wiki/sinteses/{slug}.md[/green]")


@app.command()
def lint(
    fix: bool = typer.Option(
        False, "--fix", help="Sincroniza 99-sistema/index.md e registra auditoria em log.md"
    ),
) -> None:
    """Audita integridade, frontmatter, links quebrados, órfãs e vazamento de escopo."""
    adapter = get_adapter()
    adapter.initialize_vault_structure()

    linter = VaultLintService(adapter)
    report = linter.run_audit(auto_fix=fix)

    table = Table(title="🩺 Auditoria do Segundo Cérebro (sb-lint)", show_header=True)
    table.add_column("Métrica", style="cyan")
    table.add_column("Resultado", style="white")
    table.add_row("Notas auditadas", str(report.total_notes))
    table.add_row("Nomes fora do padrão kebab-case", str(len(report.dirty_filenames)))
    table.add_row("Frontmatter incompleto", str(len(report.incomplete_frontmatter)))
    table.add_row("Vazamentos de escopo (work/personal)", str(len(report.scope_leaks)))
    table.add_row("Wikilinks quebrados", str(len(report.broken_wikilinks)))
    table.add_row("Notas órfãs", str(len(report.orphan_notes)))
    table.add_row("99-sistema/index.md sincronizado", "Sim" if report.index_synced else "Não")
    console.print(table)

    for label, items in (
        ("Nomes sujos", report.dirty_filenames),
        ("Frontmatter incompleto", report.incomplete_frontmatter),
        ("Vazamentos de escopo", report.scope_leaks),
        ("Wikilinks quebrados", report.broken_wikilinks),
        ("Notas órfãs", report.orphan_notes),
    ):
        if items:
            console.print(f"\n[bold yellow]{label}:[/bold yellow]")
            for item in items[:15]:
                console.print(f"  • {item}")

    if report.fixes_applied:
        console.print("\n[bold green]Correções aplicadas:[/bold green]")
        for f in report.fixes_applied:
            console.print(f"  • {f}")


@app.command()
def status() -> None:
    """Exibe o diagnóstico do ambiente, chaves detectadas e caminhos configurados."""
    table = Table(title="⚙ Diagnóstico do Second Brain", show_header=True)
    table.add_column("Configuração", style="cyan")
    table.add_column("Valor / Estado", style="white")

    table.add_row("Cofre Obsidian", str(settings.resolved_vault_path))
    table.add_row("Modelo de IA Padrão", settings.default_ai_model)
    table.add_row(
        "Chave Gemini",
        "[green]Configurada[/green]" if settings.gemini_api_key else "[red]Ausente[/red]",
    )
    table.add_row(
        "Chave OpenAI",
        "[green]Configurada[/green]" if settings.openai_api_key else "[yellow]Opcional[/yellow]",
    )
    table.add_row(
        "Chave Claude",
        "[green]Configurada[/green]" if settings.anthropic_api_key else "[yellow]Opcional[/yellow]",
    )
    table.add_row(
        "Notion (Opcional)",
        "[green]Configurado[/green]"
        if settings.notion_enabled
        else "[dim]Desativado (Opcional — apenas Obsidian local/Drive)[/dim]",
    )

    console.print(table)


@app.command(name="mcp-serve")
def mcp_serve(
    transport: str = typer.Option(
        "stdio",
        "--transport",
        "-t",
        help="Tipo de transporte do MCP: 'stdio' ou 'sse'",
    ),
    host: str = typer.Option(
        "127.0.0.1",
        "--host",
        "-h",
        help="Host para binding no transporte SSE",
    ),
    port: int = typer.Option(
        8000,
        "--port",
        "-p",
        help="Porta para binding no transporte SSE",
    ),
) -> None:
    """Inicia o servidor MCP local para integração com Claude Desktop, Cursor e Antigravity."""
    from second_brain.mcp.server import get_default_mcp_server

    normalized_transport = transport.strip().lower()
    stderr_console = Console(stderr=True)
    mcp_server = get_default_mcp_server()

    if normalized_transport == "stdio":
        stderr_console.print("[cyan]Iniciando servidor MCP do Second Brain via stdio...[/cyan]")
        mcp_server.run(transport="stdio")
    elif normalized_transport == "sse":
        stderr_console.print(
            f"[cyan]Iniciando servidor MCP do Second Brain via SSE em http://{host}:{port}...[/cyan]"
        )
        mcp_server.run(transport="sse", host=host, port=port)
    else:
        stderr_console.print(
            f"[red]Transporte desconhecido: '{transport}'. Escolha 'stdio' ou 'sse'.[/red]"
        )
        raise typer.Exit(code=1)


@app.command(name="sync")
def sync(
    direction: str = typer.Option(
        "bidirectional",
        "--direction",
        "-d",
        help="Direção da sincronização: 'bidirectional', 'notion-to-obsidian', 'obsidian-to-notion'",
    ),
) -> None:
    """Sincroniza as notas entre o cofre Obsidian local e o Notion (integração opcional)."""
    from second_brain.services.sync import SyncDirection, SyncService

    normalized_dir = direction.strip().lower().replace("-", "_")
    valid_directions = {d.value: d for d in SyncDirection}

    if normalized_dir not in valid_directions:
        console.print(
            f"[red]Direção inválida: '{direction}'. "
            f"Opções válidas: {', '.join(valid_directions.keys())}[/red]"
        )
        raise typer.Exit(code=1)

    if not settings.notion_enabled:
        console.print(
            "[yellow]ℹ Integração com o Notion está desativada (opcional).[/yellow]\n"
            "[dim]Se você usa apenas Obsidian + Google Drive, não precisa deste comando.\n"
            "Para ativar o Notion, defina NOTION_API_KEY e NOTION_INBOX_DATABASE_ID no .env.[/dim]"
        )
        return

    target_dir = valid_directions[normalized_dir]
    console.print(f"[bold cyan]Iniciando sincronização ({target_dir.value})...[/bold cyan]")

    sync_service = SyncService()
    report = sync_service.sync_inbox(direction=target_dir)

    console.print(
        f"[green]✔ Sincronização concluída! Total processado: {report.total_synced}[/green]"
    )
    console.print(
        f"  • Notion ➔ Obsidian criadas: [yellow]{report.notion_to_obsidian_created}[/yellow]"
    )
    console.print(
        f"  • Notion ➔ Obsidian atualizadas: [yellow]{report.notion_to_obsidian_updated}[/yellow]"
    )
    console.print(
        f"  • Obsidian ➔ Notion criadas: [yellow]{report.obsidian_to_notion_created}[/yellow]"
    )
    console.print(
        f"  • Obsidian ➔ Notion atualizadas: [yellow]{report.obsidian_to_notion_updated}[/yellow]"
    )

    if report.errors:
        console.print("\n[bold red]Avisos/Erros na sincronização:[/bold red]")
        for err in report.errors:
            console.print(f"  • [red]{err}[/red]")


if __name__ == "__main__":
    app()
