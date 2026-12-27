# devpulse-cli

![Python](https://img.shields.io/badge/Python-3.11%2B%20%7C%203.13-3776ab?logo=python&logoColor=white)
![Zero Dependencies](https://img.shields.io/badge/depend%C3%AAncias-zero%20(stdlib)-22c55e)
![CLI](https://img.shields.io/badge/interface-CLI%20(Terminal%20%7C%20MD%20%7C%20HTML)-0ea5e9)
![Tests](https://img.shields.io/badge/testes-21%20passing-16a34a)
![License](https://img.shields.io/badge/licen%C3%A7a-MIT-f59e0b)

**devpulse-cli** é uma ferramenta de linha de comando escrita exclusivamente com a biblioteca padrão do Python para auditar repositórios Git locais. Em segundos, ela consolida histórico e velocidade de commits, métricas de código por linguagem, marcadores de débito técnico (`TODO`/`FIXME`/`HACK`), verificações de higiene e segurança (arquivos grandes, `.env` rastreado e segredos hardcoded) e gera uma **pontuação de saúde transparente de 0 a 100** com recomendações acionáveis.

---

## Visão Geral da Arquitetura

```mermaid
flowchart TD
    A["CLI (devpulse.cli)"] --> B["Git Analyzer (git_analyzer.py)"]
    A --> C["Code Metrics (code_metrics.py)"]
    B -->|"GitReport (commits, autores, rastreados)"| D["Hygiene Auditor (hygiene.py)"]
    C -->|"CodeMetricsReport (LOC, débito técnico)"| D
    D -->|"HygieneReport (score 0-100, achados)"| E["Reporter (reporter.py)"]
    B --> E
    C --> E
    E --> F["Terminal ANSI (--no-color)"]
    E --> G["Markdown (--format md)"]
    E --> H["HTML5 Standalone (--format html)"]
```

---

## Funcionalidades

- **Análise Git local (`git_analyzer.py`)** via `subprocess`:
  - Total de commits, branch atual, contagem de branches e estado do working tree (`staged`, `unstaged`, `untracked`).
  - Commits nos últimos **7 / 30 / 90 dias**, janela customizável (`--days`) e velocidade média semanal.
  - Ranking de contribuidores com participação percentual e metadados do último commit.
  - Distribuição por dia da semana (`Seg`–`Dom`), sparkline das últimas 12 semanas e mapa de atividade diário (heatmap).
- **Métricas de código-fonte (`code_metrics.py`)**:
  - Suporte a Python, JavaScript, TypeScript, C, C++, Java, Kotlin, C#, Go, Rust, Swift, Dart, PHP, Ruby, R, Shell, HTML, XML, SVG, CSS/SCSS/SASS/LESS, SQL, Lua, Markdown, JSON, YAML, TOML, INI, Makefile e Dockerfile.
  - Contagem exata de linhas de **código**, **comentários** (linha única, bloco e docstrings Python) e **linhas em branco** sem dupla contagem.
  - Ignora automaticamente `.git`, `node_modules`, `__pycache__`, `build`, `dist`, `.venv`, `.egg-info`, diretórios de cache e arquivos binários (extensão e byte nulo).
  - Rastreamento de débito técnico (`TODO`, `FIXME`, `HACK`) com `arquivo:linha`, tipo e trecho (evitando falsos positivos em prose minúscula como `"todo"`).
- **Auditoria de higiene e segurança (`hygiene.py`)**:
  - Detecção de arquivos grandes acima de `--max-file-kb` (padrão: `500 KB`), indicando se estão rastreados pelo Git.
  - Detecção de arquivos `.env` rastreados pelo Git (ignorando templates seguros como `.env.example`, `.env.sample` e `.env.template`).
  - Varredura de possíveis segredos hardcoded com **mascaramento automático** no relatório: chaves AWS (`AKIA...`), tokens GitHub (`ghp_...`, `gho_...`, etc.), chaves privadas (`BEGIN ... PRIVATE KEY`) e credenciais literais (`API_KEY`, `SECRET`, `PASSWORD`, `ACCESS_TOKEN`), filtrando placeholders comuns.
  - Verificação de itens essenciais: `README.md`, `LICENSE`, `.gitignore`, suíte de testes e CI/CD.
- **Relatórios em 3 formatos (`reporter.py`)**:
  - **Terminal ANSI** (padrão, com `--no-color`, barra de score, tabelas alinhadas e mapa ASCII/ANSI).
  - **Markdown** (`--format md`) com badges `shields.io`, tabelas estruturadas e gráfico textual.
  - **HTML5 standalone** (`--format html`) com CSS inline moderno, gauge SVG circular, barras por categoria e heatmap visual sem dependências externas.

---

## Critérios da Pontuação de Saúde (0–100)

| Categoria | Máximo | Critérios Avaliados |
| :--- | :---: | :--- |
| **Atividade Git** | 25 pts | Repositório Git válido (5), histórico de commits (5), frequência recente 30d/90d (até 10), working tree limpa (3) e continuidade/contribuidores (2). |
| **Qualidade / Débito Técnico** | 25 pts | Densidade de `TODO`/`FIXME`/`HACK` por 1.000 linhas de código com penalidade adicional para `FIXME`/`HACK` (até 15) e taxa saudável de comentários entre 10%–40% (até 10). |
| **Higiene & Segurança** | 25 pts | Inicia em 25 pts e desconta: `.env` rastreado (`-10`/arq, máx. `-15`), segredos potenciais (`-8`/item, máx. `-20`) e arquivos grandes (`-4`/arq, máx. `-12`). |
| **Documentação / Testes** | 25 pts | `README` (8), `LICENSE` (5), `.gitignore` (5) e diretório/arquivos de testes (7). |

**Escala de conceitos:** `A` (90–100, Excelente) · `B` (75–89, Saudável) · `C` (60–74, Regular) · `D` (40–59, Atenção) · `F` (0–39, Crítico).

---

## Instalação e Execução

### Requisitos
- Python **3.11+** (testado em Python **3.13**)
- Git instalado no `PATH`
- **Zero** dependências externas

### Execução direta (sem instalação)

```bash
cd devpulse-cli
PYTHONPATH=src python3 -m devpulse /caminho/do/repositorio
```

### Instalação local (opcional)

```bash
pip install --no-build-isolation -e .
devpulse /caminho/do/repositorio
```

### Flags da CLI

```text
uso: devpulse [path] [--format terminal|md|html] [--output FILE]
              [--no-color] [--max-file-kb N] [--days N] [--version]
```

| Flag | Padrão | Descrição |
| :--- | :--- | :--- |
| `path` | `.` | Caminho do repositório ou diretório a analisar. |
| `-f, --format` | `terminal` | Formato do relatório: `terminal`, `md` ou `html`. |
| `-o, --output` | `stdout` | Salva o relatório em um arquivo (cria pastas pai se necessário). |
| `--no-color` | `False` | Remove códigos de cor ANSI na saída de terminal. |
| `--max-file-kb` | `500` | Limiar em KB para sinalizar arquivos grandes. |
| `--days` | `90` | Janela em dias para velocidade média e heatmap. |
| `--version` | — | Exibe a versão (`devpulse-cli 1.0.0`). |

### Exemplos

```bash
# Relatório no terminal sem cores ANSI
PYTHONPATH=src python3 -m devpulse . --no-color

# Gerar relatório Markdown em arquivo
PYTHONPATH=src python3 -m devpulse . --format md --output report.md

# Gerar dashboard HTML standalone com limite de 250 KB e janela de 30 dias
PYTHONPATH=src python3 -m devpulse . --format html --output report.html --max-file-kb 250 --days 30
```

### Exemplo de Saída (Terminal)

```text
╔══════════════════════════════════════════════════════════════════╗
║  DEVPULSE CLI  •  meu-projeto                                    ║
║  Gerado em: 2026-06-15 12:00 UTC  |  Janela: 90d                 ║
╚══════════════════════════════════════════════════════════════════╝

▸ PONTUAÇÃO DE SAÚDE
  [██████████████████████████░░] 93/100  (A — Excelente)

  Categoria                   Score  Detalhes
  ────────────────────────────────────────────────────────────────
  Atividade Git               23/25  Boa cadência (30d)
  Qualidade / Débito          20/25  2.1 débitos/1k LOC · 18.4% de comentários.
  Higiene & Segurança         25/25  Nenhum problema crítico de segurança ou tamanho.
  Documentação / Testes       25/25  Itens essenciais presentes.
```

---

## Testes

A suíte utiliza `unittest` e cria repositórios Git temporários reais em `tempfile.TemporaryDirectory()`:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

---

## Estrutura de Pastas

```text
devpulse-cli/
├── pyproject.toml
├── README.md
├── LICENSE
├── .gitignore
├── src/
│   └── devpulse/
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py
│       ├── code_metrics.py
│       ├── git_analyzer.py
│       ├── hygiene.py
│       └── reporter.py
└── tests/
    ├── __init__.py
    ├── helpers.py
    ├── test_code_metrics.py
    ├── test_git_analyzer.py
    ├── test_hygiene.py
    └── test_reporter_cli.py
```

---

## Licença

Distribuído sob a licença MIT. Consulte [LICENSE](LICENSE) para mais detalhes.

Copyright (c) 2026 Carlos (C12V)
