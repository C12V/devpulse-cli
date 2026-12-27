"""Analisador de métricas de código-fonte e débito técnico por linguagem."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        "__pycache__",
        "build",
        "dist",
        ".venv",
        "venv",
        "env",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
        "coverage",
        "htmlcov",
        "target",
        ".next",
        ".nuxt",
        "vendor",
    }
)

BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".bmp",
        ".ico",
        ".webp",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".o",
        ".a",
        ".class",
        ".pyc",
        ".pyo",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".mp3",
        ".mp4",
        ".avi",
        ".mov",
        ".wav",
        ".sqlite",
        ".sqlite3",
        ".db",
        ".bin",
        ".wasm",
    }
)


@dataclass(frozen=True)
class _CommentSyntax:
    line_prefixes: tuple[str, ...] = ()
    block_start: str | None = None
    block_end: str | None = None
    python_docstrings: bool = False


_HASH_SYNTAX = _CommentSyntax(line_prefixes=("#",))
_C_SYNTAX = _CommentSyntax(line_prefixes=("//",), block_start="/*", block_end="*/")
_HTML_SYNTAX = _CommentSyntax(block_start="<!--", block_end="-->")
_CSS_SYNTAX = _CommentSyntax(block_start="/*", block_end="*/")
_SQL_SYNTAX = _CommentSyntax(line_prefixes=("--",), block_start="/*", block_end="*/")
_PLAIN_SYNTAX = _CommentSyntax()
_PYTHON_SYNTAX = _CommentSyntax(line_prefixes=("#",), python_docstrings=True)

_LANGUAGE_BY_EXT: dict[str, tuple[str, _CommentSyntax]] = {
    ".py": ("Python", _PYTHON_SYNTAX),
    ".pyw": ("Python", _PYTHON_SYNTAX),
    ".pyi": ("Python", _PYTHON_SYNTAX),
    ".js": ("JavaScript", _C_SYNTAX),
    ".mjs": ("JavaScript", _C_SYNTAX),
    ".cjs": ("JavaScript", _C_SYNTAX),
    ".jsx": ("JavaScript", _C_SYNTAX),
    ".ts": ("TypeScript", _C_SYNTAX),
    ".mts": ("TypeScript", _C_SYNTAX),
    ".cts": ("TypeScript", _C_SYNTAX),
    ".tsx": ("TypeScript", _C_SYNTAX),
    ".c": ("C", _C_SYNTAX),
    ".h": ("C", _C_SYNTAX),
    ".cpp": ("C++", _C_SYNTAX),
    ".cc": ("C++", _C_SYNTAX),
    ".cxx": ("C++", _C_SYNTAX),
    ".hpp": ("C++", _C_SYNTAX),
    ".hh": ("C++", _C_SYNTAX),
    ".hxx": ("C++", _C_SYNTAX),
    ".java": ("Java", _C_SYNTAX),
    ".kt": ("Kotlin", _C_SYNTAX),
    ".kts": ("Kotlin", _C_SYNTAX),
    ".cs": ("C#", _C_SYNTAX),
    ".go": ("Go", _C_SYNTAX),
    ".rs": ("Rust", _C_SYNTAX),
    ".swift": ("Swift", _C_SYNTAX),
    ".dart": ("Dart", _C_SYNTAX),
    ".php": ("PHP", _CommentSyntax(line_prefixes=("//", "#"), block_start="/*", block_end="*/")),
    ".rb": ("Ruby", _HASH_SYNTAX),
    ".r": ("R", _HASH_SYNTAX),
    ".sh": ("Shell", _HASH_SYNTAX),
    ".bash": ("Shell", _HASH_SYNTAX),
    ".zsh": ("Shell", _HASH_SYNTAX),
    ".ps1": ("PowerShell", _HASH_SYNTAX),
    ".html": ("HTML", _HTML_SYNTAX),
    ".htm": ("HTML", _HTML_SYNTAX),
    ".xml": ("XML", _HTML_SYNTAX),
    ".svg": ("SVG", _HTML_SYNTAX),
    ".css": ("CSS", _CSS_SYNTAX),
    ".scss": ("SCSS", _C_SYNTAX),
    ".sass": ("SASS", _C_SYNTAX),
    ".less": ("LESS", _C_SYNTAX),
    ".sql": ("SQL", _SQL_SYNTAX),
    ".md": ("Markdown", _PLAIN_SYNTAX),
    ".markdown": ("Markdown", _PLAIN_SYNTAX),
    ".rst": ("reStructuredText", _PLAIN_SYNTAX),
    ".json": ("JSON", _PLAIN_SYNTAX),
    ".yaml": ("YAML", _HASH_SYNTAX),
    ".yml": ("YAML", _HASH_SYNTAX),
    ".toml": ("TOML", _HASH_SYNTAX),
    ".ini": ("INI", _CommentSyntax(line_prefixes=(";", "#"))),
    ".cfg": ("Config", _CommentSyntax(line_prefixes=(";", "#"))),
    ".txt": ("Text", _PLAIN_SYNTAX),
    ".lua": ("Lua", _CommentSyntax(line_prefixes=("--",), block_start="--[[", block_end="]]")),
}

_LANGUAGE_BY_FILENAME: dict[str, tuple[str, _CommentSyntax]] = {
    "makefile": ("Makefile", _HASH_SYNTAX),
    "gnumakefile": ("Makefile", _HASH_SYNTAX),
    "dockerfile": ("Dockerfile", _HASH_SYNTAX),
    "cmakelists.txt": ("CMake", _HASH_SYNTAX),
}

_DEBT_PATTERN = re.compile(r"\b(TODO|FIXME|HACK)\b[:\-\s]*(.*)")


@dataclass
class LanguageStat:
    """Totais de arquivos e linhas de uma linguagem."""

    language: str
    files: int = 0
    code: int = 0
    comments: int = 0
    blanks: int = 0
    total: int = 0


@dataclass(frozen=True)
class DebtItem:
    """Ocorrência de marcador de débito técnico em arquivo-fonte."""

    marker: str
    file: str
    line: int
    text: str


@dataclass
class CodeMetricsReport:
    """Resultado consolidado das métricas de código e débito técnico."""

    files_analyzed: int = 0
    skipped_binary: int = 0
    total_code: int = 0
    total_comments: int = 0
    total_blanks: int = 0
    total_lines: int = 0
    comment_ratio: float = 0.0
    languages: list[LanguageStat] = field(default_factory=list)
    debt_items: list[DebtItem] = field(default_factory=list)
    debt_counts: dict[str, int] = field(
        default_factory=lambda: {"TODO": 0, "FIXME": 0, "HACK": 0}
    )
    total_debt: int = 0


def should_ignore_dir(name: str) -> bool:
    """Indica se um diretório deve ser ignorado na varredura."""
    return name in IGNORED_DIRS or name.endswith(".egg-info")


def is_binary_file(path: Path) -> bool:
    """Detecta arquivos binários pela extensão ou presença de byte nulo."""
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        with path.open("rb") as fh:
            chunk = fh.read(8192)
    except OSError:
        return True
    return b"\x00" in chunk


def detect_language(path: Path) -> tuple[str, _CommentSyntax] | None:
    """Identifica a linguagem e sintaxe de comentário de um arquivo."""
    lower_name = path.name.lower()
    if lower_name in _LANGUAGE_BY_FILENAME:
        return _LANGUAGE_BY_FILENAME[lower_name]
    ext = path.suffix.lower()
    if ext in _LANGUAGE_BY_EXT:
        return _LANGUAGE_BY_EXT[ext]
    if lower_name.startswith("dockerfile."):
        return ("Dockerfile", _HASH_SYNTAX)
    return None


def _count_python_lines(lines: list[str]) -> tuple[int, int, int]:
    """Conta código, comentários/docstrings e linhas em branco em Python."""
    code = 0
    comments = 0
    blanks = 0
    in_docstring: str | None = None

    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            blanks += 1
            continue

        if in_docstring is not None:
            comments += 1
            if in_docstring in stripped:
                count = stripped.count(in_docstring)
                if count % 2 == 1:
                    in_docstring = None
            continue

        if stripped.startswith("#"):
            comments += 1
            continue

        matched_delim = None
        if stripped.startswith('"""'):
            matched_delim = '"""'
        elif stripped.startswith("'''"):
            matched_delim = "'''"

        if matched_delim is not None:
            comments += 1
            remainder = stripped[3:]
            if remainder.count(matched_delim) % 2 == 0:
                in_docstring = matched_delim
            continue

        code += 1

    return code, comments, blanks


def _count_generic_lines(lines: list[str], syntax: _CommentSyntax) -> tuple[int, int, int]:
    """Conta código, comentários (linha/bloco) e linhas em branco."""
    code = 0
    comments = 0
    blanks = 0
    in_block = False
    b_start = syntax.block_start
    b_end = syntax.block_end

    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            blanks += 1
            continue

        if in_block and b_end:
            end_idx = stripped.find(b_end)
            if end_idx != -1:
                after = stripped[end_idx + len(b_end) :].strip()
                in_block = False
                if after and not any(after.startswith(p) for p in syntax.line_prefixes):
                    code += 1
                    if b_start and after.startswith(b_start):
                        if after.find(b_end, len(b_start)) == -1:
                            in_block = True
                else:
                    comments += 1
            else:
                comments += 1
            continue

        if any(stripped.startswith(prefix) for prefix in syntax.line_prefixes):
            comments += 1
            continue

        if b_start and b_end and stripped.startswith(b_start):
            end_idx = stripped.find(b_end, len(b_start))
            if end_idx == -1:
                in_block = True
                comments += 1
            else:
                after = stripped[end_idx + len(b_end) :].strip()
                if after and not any(after.startswith(p) for p in syntax.line_prefixes):
                    code += 1
                else:
                    comments += 1
            continue

        code += 1
        if b_start and b_end:
            start_idx = stripped.find(b_start)
            if start_idx != -1:
                # Evita falsos positivos simples quando o delimitador está entre aspas.
                prefix_segment = stripped[:start_idx]
                if prefix_segment.count('"') % 2 == 0 and prefix_segment.count("'") % 2 == 0:
                    end_idx = stripped.find(b_end, start_idx + len(b_start))
                    if end_idx == -1:
                        in_block = True

    return code, comments, blanks


def count_file_lines(content: str, syntax: _CommentSyntax) -> tuple[int, int, int]:
    """Classifica todas as linhas de um conteúdo textual."""
    lines = content.splitlines()
    if syntax.python_docstrings:
        return _count_python_lines(lines)
    return _count_generic_lines(lines, syntax)


def iter_project_files(root: Path) -> tuple[list[Path], int]:
    """Percorre o projeto ignorando diretórios de build/vendor e arquivos binários."""
    files: list[Path] = []
    skipped_binary = 0

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not should_ignore_dir(d))
        for filename in sorted(filenames):
            full_path = Path(dirpath) / filename
            if full_path.is_symlink() or not full_path.is_file():
                continue
            if is_binary_file(full_path):
                skipped_binary += 1
                continue
            files.append(full_path)

    return files, skipped_binary


def analyze_code(path: str | Path) -> CodeMetricsReport:
    """Analisa linhas por linguagem e coleta marcadores TODO/FIXME/HACK."""
    root = Path(path).resolve()
    files, skipped_binary = iter_project_files(root)

    lang_map: dict[str, LanguageStat] = {}
    debt_items: list[DebtItem] = []
    debt_counts: dict[str, int] = {"TODO": 0, "FIXME": 0, "HACK": 0}
    files_analyzed = 0
    total_code = 0
    total_comments = 0
    total_blanks = 0

    for file_path in files:
        detected = detect_language(file_path)
        if detected is None:
            continue

        language, syntax = detected
        try:
            content = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        code, comments, blanks = count_file_lines(content, syntax)
        total = code + comments + blanks

        files_analyzed += 1
        total_code += code
        total_comments += comments
        total_blanks += blanks

        stat = lang_map.setdefault(language, LanguageStat(language=language))
        stat.files += 1
        stat.code += code
        stat.comments += comments
        stat.blanks += blanks
        stat.total += total

        rel_path = file_path.relative_to(root).as_posix()
        if language not in {"Markdown", "reStructuredText", "Text"}:
            for line_no, raw_line in enumerate(content.splitlines(), start=1):
                match = _DEBT_PATTERN.search(raw_line)
                if not match:
                    continue
                marker = match.group(1)
                detail = match.group(2).strip()
                snippet = (detail if detail else raw_line.strip())[:120]
                debt_counts[marker] = debt_counts.get(marker, 0) + 1
                debt_items.append(
                    DebtItem(marker=marker, file=rel_path, line=line_no, text=snippet)
                )

    sorted_languages = sorted(
        lang_map.values(),
        key=lambda item: (-item.code, -item.total, item.language.lower()),
    )
    total_lines = total_code + total_comments + total_blanks
    non_blank = total_code + total_comments
    comment_ratio = round((total_comments / non_blank) * 100.0, 1) if non_blank > 0 else 0.0

    return CodeMetricsReport(
        files_analyzed=files_analyzed,
        skipped_binary=skipped_binary,
        total_code=total_code,
        total_comments=total_comments,
        total_blanks=total_blanks,
        total_lines=total_lines,
        comment_ratio=comment_ratio,
        languages=sorted_languages,
        debt_items=debt_items,
        debt_counts=debt_counts,
        total_debt=sum(debt_counts.values()),
    )
