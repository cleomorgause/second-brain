# 🧠 Second Brain v2 (Obsidian + Google Drive + IA + MCP)

> Um Segundo Cérebro modular e local-first projetado para organizar **notas, projetos, estudos e arquivos** no **Obsidian** (sincronizado via **Google Drive** ou pasta local), com triagem, busca e auditoria assistidas por **IA (LiteLLM)**, servidor **MCP (Model Context Protocol)** e suporte **opcional** ao **Notion**.

---

## 🚀 Destaques da Arquitetura v2

- **Local-First com Google Drive:** O cofre fica desacoplado do repositório Git via `VAULT_PATH` (ex.: `G:\My Drive\Second_Brain`), mantendo notas e segredos (`.env`) fora do controle de versão (`.gitignore`).
- **PARA + Zettelkasten + LLM Wiki (`SCHEMA.md`):**
  - `00-inbox/`: Captura rápida de notas brutas, ideias e arquivos novos (PDFs, imagens, documentos).
  - `01-diarios/`: Registros cronológicos (`YYYY/MM-Mes/YYYY-MM-DD.md`), sempre `scope: personal`.
  - `02-projetos/`: Entregáveis com prazo (`work/` e `side-projects/`).
  - `03-areas/`: Responsabilidades contínuas (`lideranca-e-gestao/`, `engenharia-e-automacao/`, `pessoal/`).
  - `04-estudos-e-wiki/`: Conhecimento reutilizável (`conceitos/`, `ferramentas-e-stacks/`, `entidades/`, `sinteses/`).
  - `98-anexos/`: Arquivos não-Markdown organizados em `kebab-case` com notas-índice em Markdown (`![[arquivo]]`).
  - `99-sistema/`: `index.md` (catálogo mestre) e `log.md` (registro cronológico append-only).
- **Isolamento de Privacidade (`work` vs `personal`):** Validação automática impede que notas `scope: personal` sejam movidas para pastas corporativas/wiki, compatível com sincronização seletiva no Google Drive.
- **Triagem, Consulta e Auditoria com IA e Skills:**
  - CLI completa (`brain init`, `capture`, `list`, `triage`, `organize-files`, `search`, `query`, `lint`, `status`, `mcp-serve`, `sync`).
  - Skills em `.agent/skills/`: [`sb-router`](.agent/skills/sb-router/SKILL.md), [`sb-lint`](.agent/skills/sb-lint/SKILL.md) e [`sb-query`](.agent/skills/sb-query/SKILL.md).
- **Notion 100% Opcional:** A dependência `notion-client` é um extra opcional (`[notion]`), e o sistema opera normalmente sem credenciais do Notion.
- **Servidor MCP Embutido:** Expõe ferramentas para Claude Desktop, Antigravity e Cursor manipularem, buscarem, consultarem e auditarem o cofre.
- **Qualidade de Código:** Python >= 3.11, **Mypy (`--strict`)**, **Ruff**, **Pydantic v2** e **Pytest** com `tmp_path` e mocks.

---

## 📁 Estrutura do Repositório

```text
second-brain/
├── .agent/skills/             # Skills para agentes (sb-router, sb-lint, sb-query)
├── src/second_brain/
│   ├── core/
│   │   └── models.py          # Note, NoteMetadata, NoteType, NoteScope, NoteStatus, ParaCategory
│   ├── adapters/
│   │   ├── obsidian.py        # Cofre v2, subpastas, anexos, catálogo index.md/log.md e busca
│   │   └── notion.py          # Adaptador opcional para Notion API e blocos Markdown
│   ├── services/
│   │   ├── ai_triage.py       # Triagem v2 e consulta (answer_question) via LiteLLM
│   │   ├── lint.py            # VaultLintService (auditoria de frontmatter, links, órfãs e escopo)
│   │   └── sync.py            # SyncService opcional (Obsidian <-> Notion)
│   ├── mcp/
│   │   └── server.py          # Servidor MCP v2 (8 ferramentas)
│   ├── cli.py                 # Interface CLI (Typer + Rich)
│   └── config.py              # Configurações via Pydantic Settings (.env)
├── tests/                     # Suíte de testes unitários automatizados
├── AGENTS.md                  # Instruções do projeto para agentes
├── SCHEMA.md                  # Contrato estrutural e de privacidade do cofre
├── .env.example               # Template de variáveis de ambiente
└── pyproject.toml             # Configuração do projeto, extras opcionais, ruff e mypy
```

---

## 🛠️ Instalação e Configuração

Este projeto utiliza Python >= 3.11 e [`uv`](https://github.com/astral-sh/uv) (ou `pip` / `.venv`):

```bash
git clone https://github.com/cleomorgause/second-brain.git
cd second-brain

# Instalação padrão (Obsidian + Google Drive + IA + MCP)
uv sync

# Opcional: incluir suporte à integração com Notion
uv sync --extra notion
```

### Configuração do `.env`

Copie `.env.example` para `.env` e ajuste:

```env
# Caminho para o cofre do Obsidian (no Google Drive for Desktop, use "Disponível offline" / Espelhar)
VAULT_PATH=G:\My Drive\Second_Brain

# Chave de IA (preencha ao menos uma)
GEMINI_API_KEY=sua_chave_aqui
DEFAULT_AI_MODEL=gemini/gemini-2.5-flash

# Opcional: Notion (deixe em branco se usar apenas Obsidian + Google Drive)
NOTION_API_KEY=
NOTION_INBOX_DATABASE_ID=
```

---

## 📖 Comandos Principais (CLI)

Execute com `uv run brain ...` ou `.\.venv\Scripts\python.exe -m second_brain.cli ...`:

### 1. Inicializar estrutura v2 e diagnosticar ambiente
```bash
brain status
brain init
```
O `brain init` cria toda a árvore v2 (`00-inbox/`, `01-diarios/`, `02-projetos/`, `03-areas/`, `04-estudos-e-wiki/`, `98-anexos/`, `99-sistema/`), além de `SCHEMA.md`, `99-sistema/index.md` e `99-sistema/log.md`.

### 2. Capturar notas e organizar arquivos
```bash
# Capturar nota rápida na 00-inbox/ (escopo 'personal' ou 'work')
brain capture "Guia de FastAPI" --content "Anotações iniciais" --tags "python,api" --scope work

# Organizar arquivos não-Markdown (PDFs, imagens, docs) da 00-inbox/ para 98-anexos/ com nota índice
brain organize-files --dest 04-estudos-e-wiki/entidades --scope work
```

### 3. Triagem com IA, listagem, busca, consulta e auditoria
```bash
# Triagem interativa das notas da 00-inbox/
brain triage

# Listar notas (com filtros opcionais)
brain list --category projetos --scope work

# Busca local rápida (sem custo de API)
brain search "FastAPI" --scope work

# Consulta ao Segundo Cérebro com IA (opcionalmente salvando síntese em 04-estudos-e-wiki/sinteses/)
brain query "Quais são os padrões de arquitetura adotados?" --save

# Auditoria de saúde (frontmatter, kebab-case, wikilinks quebrados, órfãs, vazamento de escopo)
brain lint --fix
```

### 4. Sincronização opcional com Notion
```bash
brain sync --direction bidirectional
```
*(Se `NOTION_API_KEY` e `NOTION_INBOX_DATABASE_ID` não estiverem definidos, o comando informa que o Notion está desativado e encerra sem erro.)*

---

## 🔌 Servidor MCP

```bash
# Via stdio (Claude Desktop, Cursor, Antigravity)
brain mcp-serve --transport stdio

# Via SSE (HTTP local)
brain mcp-serve --transport sse --port 8000
```

Ferramentas MCP disponíveis:
- `capture_note`: Captura nota para `00-inbox/` com suporte a `scope`.
- `list_notes`: Lista notas com filtro por categoria e `scope`.
- `read_note`: Lê conteúdo e metadados completos de uma nota.
- `triage_inbox`: Classifica e move notas da Inbox usando o catálogo `99-sistema/index.md`.
- `search_notes`: Busca local por palavras-chave, escopo e tipo.
- `query_vault`: Consulta sintetizada com IA citando notas do cofre.
- `lint_vault`: Executa auditoria de integridade e isolamento (com `auto_fix` opcional).
- `organize_inbox_attachments`: Move anexos não-Markdown da Inbox para `98-anexos/` criando notas índice.

---

## 🧪 Qualidade de Código e Testes

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pytest -v
```

---

## 📄 Licença

Distribuído sob a licença MIT.
