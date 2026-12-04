# SCHEMA — Segundo Cérebro (v2: PARA + Zettelkasten + LLM Wiki)

Este documento define as regras estruturais, convenções de nomenclatura, metadados YAML e políticas de privacidade do cofre Obsidian. Tanto humanos quanto agentes de IA (`sb-router`, `sb-lint`, `sb-query`, CLI e MCP) devem seguir este contrato.

---

## 1. Estrutura de Pastas do Cofre

```text
<VAULT_PATH>/
├── 00-inbox/                          # Zona de captura rápida (notas brutas e arquivos novos)
├── 01-diarios/                        # Registros diários: YYYY/MM-Mes/YYYY-MM-DD.md (sempre personal)
├── 02-projetos/                       # Entregáveis com prazo ou critério de conclusão
│   ├── work/                          # Projetos corporativos (scope: work)
│   └── side-projects/                 # Projetos autorais/pessoais (scope: personal | work)
├── 03-areas/                          # Responsabilidades contínuas sem data para terminar
│   ├── lideranca-e-gestao/            # Gestão de time, 1:1s, carreira, processos (scope: work)
│   ├── engenharia-e-automacao/        # Sistemas contínuos, pipelines, arquitetura (scope: work)
│   └── pessoal/                       # Saúde, finanças pessoais, rotina, casa (sempre personal)
├── 04-estudos-e-wiki/                 # Conhecimento reutilizável e atômico (Zettelkasten / Wiki)
│   ├── conceitos/                     # Padrões, metodologias, frameworks, arquitetura
│   ├── ferramentas-e-stacks/          # Python, SQL, n8n, LLMs, Cloud, Obsidian, APIs
│   ├── entidades/                     # Empresas, produtos, livros, sistemas específicos
│   └── sinteses/                      # Comparativos, ADRs, decisões técnicas, guias consolidados
├── 98-anexos/                         # Arquivos binários organizados (PDFs, imagens, docs, planilhas)
└── 99-sistema/                        # Camada operacional mantida pelo sistema e agentes
    ├── index.md                       # Catálogo mestre do cofre com [[wikilinks]]
    └── log.md                         # Registro cronológico append-only das operações
```

---

## 2. Convenção de Nomes de Arquivo

- Todos os arquivos de notas e anexos devem usar **`kebab-case`** em minúsculas, sem acentos, espaços ou caracteres especiais (ex.: `guia-de-tipagem-python.md`, `contrato-servico-2026.pdf`).
- Remover hashes hexadecimais de 32 caracteres exportados do Notion ao renomear.
- Diários seguem o padrão `01-diarios/YYYY/MM-Mes/YYYY-MM-DD.md` (ex.: `01-diarios/2026/12-Dez/2026-12-04.md`).

---

## 3. Frontmatter YAML Obrigatório

Toda nota Markdown fora de `99-sistema/` deve conter o seguinte cabeçalho YAML:

```yaml
---
title: "Título Claro da Nota"
date: YYYY-MM-DD
updated: YYYY-MM-DD
type: projeto | area | estudo | diario | anexo | inbox
scope: work | personal
status: ativo | em-andamento | concluido | arquivado | evergreen
tags:
  - tag-1
  - tag-2
related:
  - "[[nota-relacionada-1]]"
summary: "Resumo breve em 1-2 frases."
ai_processed: true
---
```

> **Compatibilidade:** Campos extras existentes (como `notion_page_id`, `notion_url`, `attachment_path` ou propriedades legadas) devem ser preservados intactos.

---

## 4. Regra de Ouro de Privacidade (`work` vs `personal`)

- **`scope: work`**: Notas técnicas, projetos corporativos, liderança, ferramentas e wiki de estudos que podem sincronizar com o computador da empresa (via sincronização seletiva do Google Drive).
- **`scope: personal`**: Diários, saúde, finanças pessoais, reflexões íntimas e projetos estritamente pessoais.
- **Bloqueio Estrito:** Notas com `scope: personal` **nunca** podem ser movidas para `02-projetos/work/`, `03-areas/lideranca-e-gestao/`, `03-areas/engenharia-e-automacao/` ou `04-estudos-e-wiki/`.

---

## 5. Organização de Arquivos Não-Markdown (Anexos)

Quando um arquivo binário ou documento (`.pdf`, `.png`, `.jpg`, `.docx`, `.xlsx`, `.pptx`, `.csv`) chega em `00-inbox/`:
1. O arquivo original é movido para `98-anexos/YYYY/` (ou `98-anexos/<pasta>/`) em `kebab-case`.
2. É gerada ou vinculada uma nota companheira `.md` no destino semântico adequado (`02-projetos/`, `03-areas/` ou `04-estudos-e-wiki/`), referenciando o arquivo com `![[nome-do-arquivo.ext]]` e metadados pesquisáveis.

---

## 6. Protocolo de Manutenção (`index.md` e `log.md`)

1. **Consultar antes de criar:** Sempre ler `99-sistema/index.md` para evitar duplicatas; se já existir uma nota equivalente (*living note*), atualizar e consolidar em vez de duplicar.
2. **Atualizar `99-sistema/index.md`:** Manter o catálogo sincronizado com os caminhos reais do cofre.
3. **Registrar em `99-sistema/log.md`:** Toda triagem, ingestão de arquivo, consulta sintetizada ou auditoria registra uma linha cronológica:
   `- [YYYY-MM-DD HH:MM] [ROUTER|LINT|QUERY|SYNC] Descrição da operação`
