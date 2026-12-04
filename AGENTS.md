# AGENTS.md — Instruções para Agentes de Código e Conhecimento

Este repositório implementa o **`second-brain`** (v2): um Segundo Cérebro modular para **Obsidian** (armazenamento local / Google Drive) + **Notion** (captura opcional na nuvem) + **IA (LiteLLM)** + **MCP Server**.

## Princípios do Projeto
- **Arquitetura Hexagonal (`src/second_brain/`):** `core/models.py` concentra os contratos universais; `adapters/` encapsula Obsidian e Notion; `services/` concentra triagem, sincronização, busca e auditoria; `cli.py` e `mcp/server.py` expõem as interfaces.
- **Qualidade de Código:** Python >= 3.11, tipagem estrita (`mypy --strict`), linting/formatação com `ruff`, testes com `pytest` usando `tmp_path` e mocks (nunca usar chaves reais ou notas reais em testes).
- **Privacidade:** O cofre real (`VAULT_PATH`, ex.: pasta do Google Drive) e `.env` nunca devem ser commitados no Git. Notas `scope: personal` nunca vazam para diretórios corporativos (`work`).

## Skills do Segundo Cérebro (`.agent/skills/`)
- `sb-router`: Triagem de `00-inbox/` (notas e anexos), padronização de Frontmatter e roteamento PARA + Zettelkasten conforme `SCHEMA.md`.
- `sb-lint`: Auditoria de saúde do grafo (frontmatter, nomes `kebab-case`, isolamento `work` vs `personal`, wikilinks quebrados, órfãs e sincronia de `99-sistema/index.md`).
- `sb-query`: Consulta e síntese de conhecimento a partir de `99-sistema/index.md` e das notas do cofre.
