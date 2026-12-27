"""Auditoria de higiene, segurança e cálculo da pontuação de saúde (0-100)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .code_metrics import CodeMetricsReport, is_binary_file, should_ignore_dir
from .git_analyzer import GitReport

_SAFE_ENV_NAMES: frozenset[str] = frozenset(
    {
        ".env.example",
        ".env.sample",
        ".env.template",
        ".env.dist",
        ".env.schema",
    }
)

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "AWS Access Key",
        re.compile(r"\b(AKIA[0-9A-Z]{16})\b"),
        "critical",
    ),
    (
        "GitHub Token",
        re.compile(r"\b(gh[pousr]_[A-Za-z0-9_]{20,})\b"),
        "critical",
    ),
    (
        "Chave Privada",
        re.compile(r"(-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----)"),
        "critical",
    ),
    (
        "Credencial Literal",
        re.compile(
            r"(?i)\b(?:[A-Z0-9_]*)(?:API_KEY|SECRET_KEY|SECRET|PASSWORD|PASSWD|AUTH_TOKEN|ACCESS_TOKEN)\b"
            r"\s*[:=]\s*[\"']([^\"'\s]{8,})[\"']"
        ),
        "high",
    ),
)

_PLACEHOLDER_MARKERS: tuple[str, ...] = (
    "example",
    "changeme",
    "change_me",
    "placeholder",
    "your_",
    "your-",
    "dummy",
    "sample",
    "xxxx",
    "****",
    "replace_me",
    "insert_",
    "todo",
    "none",
    "<",
    "${",
    "{{",
)

_README_NAMES: frozenset[str] = frozenset(
    {"readme.md", "readme.rst", "readme.txt", "readme"}
)
_LICENSE_NAMES: frozenset[str] = frozenset(
    {"license", "license.md", "license.txt", "copying", "copying.md"}
)
_TEST_DIR_NAMES: frozenset[str] = frozenset({"tests", "test", "__tests__", "spec", "specs"})
_TEST_FILE_PATTERN = re.compile(
    r"(^test_.*\.py$|.*_test\.py$|.*\.(test|spec)\.(js|jsx|ts|tsx|mjs)$|.*_test\.go$)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class LargeFile:
    """Arquivo acima do limite de tamanho configurado."""

    path: str
    size_bytes: int
    size_kb: float
    tracked: bool


@dataclass(frozen=True)
class SecretFinding:
    """Possível segredo encontrado em arquivo do projeto (valor mascarado)."""

    rule: str
    severity: str
    file: str
    line: int
    snippet: str


@dataclass(frozen=True)
class EssentialChecks:
    """Presença de arquivos e diretórios essenciais de engenharia."""

    has_readme: bool = False
    has_license: bool = False
    has_gitignore: bool = False
    has_tests: bool = False
    has_ci: bool = False


@dataclass(frozen=True)
class CategoryScore:
    """Pontuação detalhada de uma categoria do score de saúde."""

    name: str
    score: int
    max_score: int
    details: str


@dataclass
class HygieneReport:
    """Resultado consolidado de higiene, segurança e pontuação de saúde."""

    max_file_kb: int
    large_files: list[LargeFile] = field(default_factory=list)
    tracked_env_files: list[str] = field(default_factory=list)
    secret_findings: list[SecretFinding] = field(default_factory=list)
    essentials: EssentialChecks = field(default_factory=EssentialChecks)
    total_score: int = 0
    grade: str = "F"
    status_label: str = "Crítico"
    categories: list[CategoryScore] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)


def _redact_secret(rule: str, value: str) -> str:
    """Mascara o segredo para exibição segura em relatórios."""
    if rule == "Chave Privada":
        return "-----BEGIN *** PRIVATE KEY-----"
    if len(value) <= 6:
        return "***"
    return f"{value[:4]}***{value[-2:]}"


def _is_placeholder(value: str) -> bool:
    """Filtra valores claramente fictícios, interpolações ou templates."""
    stripped = value.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        return True
    lower = stripped.lower()
    if any(marker in lower for marker in _PLACEHOLDER_MARKERS):
        return True
    if len(set(lower)) <= 2:
        return True
    return False


def _is_env_file(rel_path: str) -> bool:
    """Verifica se um arquivo rastreado corresponde a `.env` sensível."""
    name = Path(rel_path).name.lower()
    if name in _SAFE_ENV_NAMES:
        return False
    return name == ".env" or name.startswith(".env.")


def _check_essentials(root: Path) -> EssentialChecks:
    """Verifica README, LICENSE, .gitignore, testes e configuração de CI."""
    try:
        entries = list(root.iterdir())
    except OSError:
        return EssentialChecks()

    lower_files = {e.name.lower() for e in entries if e.is_file()}
    has_readme = bool(lower_files & _README_NAMES)
    has_license = bool(lower_files & _LICENSE_NAMES)
    has_gitignore = ".gitignore" in lower_files

    has_tests = False
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not should_ignore_dir(d)]
        if any(d.lower() in _TEST_DIR_NAMES for d in dirnames):
            has_tests = True
            break
        if any(_TEST_FILE_PATTERN.match(f) for f in filenames):
            has_tests = True
            break

    has_ci = False
    workflows_dir = root / ".github" / "workflows"
    if workflows_dir.is_dir():
        has_ci = any(workflows_dir.glob("*.yml")) or any(workflows_dir.glob("*.yaml"))
    if not has_ci and any(
        (root / candidate).exists()
        for candidate in (".gitlab-ci.yml", "Jenkinsfile", ".circleci/config.yml")
    ):
        has_ci = True

    return EssentialChecks(
        has_readme=has_readme,
        has_license=has_license,
        has_gitignore=has_gitignore,
        has_tests=has_tests,
        has_ci=has_ci,
    )


def _scan_files_for_hygiene(
    root: Path,
    max_file_kb: int,
    tracked_set: set[str],
) -> tuple[list[LargeFile], list[SecretFinding]]:
    """Localiza arquivos grandes e possíveis segredos hardcoded."""
    threshold_bytes = max(1, max_file_kb) * 1024
    max_secret_scan_bytes = 2 * 1024 * 1024  # Evita varrer arquivos gigantes como texto.
    large_files: list[LargeFile] = []
    secret_findings: list[SecretFinding] = []
    seen_findings: set[tuple[str, int, str]] = set()

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not should_ignore_dir(d))
        for filename in sorted(filenames):
            full_path = Path(dirpath) / filename
            if full_path.is_symlink() or not full_path.is_file():
                continue
            try:
                size_bytes = full_path.stat().st_size
            except OSError:
                continue

            rel_path = full_path.relative_to(root).as_posix()
            if size_bytes > threshold_bytes:
                large_files.append(
                    LargeFile(
                        path=rel_path,
                        size_bytes=size_bytes,
                        size_kb=round(size_bytes / 1024.0, 1),
                        tracked=rel_path in tracked_set,
                    )
                )

            if size_bytes == 0 or size_bytes > max_secret_scan_bytes:
                continue
            if is_binary_file(full_path):
                continue

            try:
                content = full_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            for line_no, line in enumerate(content.splitlines(), start=1):
                for rule, pattern, severity in _SECRET_PATTERNS:
                    match = pattern.search(line)
                    if not match:
                        continue
                    captured = match.group(1)
                    if rule == "Credencial Literal" and _is_placeholder(captured):
                        continue
                    key = (rel_path, line_no, rule)
                    if key in seen_findings:
                        continue
                    seen_findings.add(key)
                    secret_findings.append(
                        SecretFinding(
                            rule=rule,
                            severity=severity,
                            file=rel_path,
                            line=line_no,
                            snippet=_redact_secret(rule, captured),
                        )
                    )

    large_files.sort(key=lambda item: (-item.size_bytes, item.path))
    return large_files, secret_findings


def _grade_for_score(score: int) -> tuple[str, str]:
    """Converte pontuação 0-100 em conceito (A-F) e rótulo."""
    if score >= 90:
        return "A", "Excelente"
    if score >= 75:
        return "B", "Saudável"
    if score >= 60:
        return "C", "Regular"
    if score >= 40:
        return "D", "Atenção"
    return "F", "Crítico"


def _score_git(git_report: GitReport, recommendations: list[str]) -> CategoryScore:
    """Calcula a categoria Atividade Git (máx. 25 pontos)."""
    score = 0
    notes: list[str] = []

    if git_report.is_git_repo:
        score += 5
    else:
        recommendations.append(
            "Inicialize o controle de versão com `git init` para rastrear histórico e higiene."
        )
        return CategoryScore("Atividade Git", 0, 25, "Não é um repositório Git.")

    if git_report.total_commits > 0:
        score += 5
    else:
        recommendations.append("Faça o commit inicial do projeto para iniciar o histórico Git.")

    if git_report.commits_30d >= 10:
        score += 10
        notes.append("alta frequência recente")
    elif git_report.commits_30d >= 5:
        score += 8
        notes.append("boa cadência (30d)")
    elif git_report.commits_30d >= 1:
        score += 5
        notes.append("atividade moderada (30d)")
    elif git_report.commits_90d >= 1:
        score += 3
        notes.append("atividade apenas nos últimos 90d")
        recommendations.append(
            "Mantenha commits frequentes para reduzir o tamanho das mudanças e o risco de regressão."
        )
    else:
        notes.append("sem commits recentes")
        recommendations.append(
            "Não há commits nos últimos 90 dias; avalie atualizar ou arquivar o repositório."
        )

    if not git_report.is_dirty:
        score += 3
    else:
        recommendations.append(
            "Há alterações pendentes no working tree; revise e faça commit ou adicione ao `.gitignore`."
        )

    if len(git_report.contributors) >= 2 or git_report.total_commits >= 5:
        score += 2
    else:
        notes.append("histórico curto")

    detail = ", ".join(notes).capitalize() if notes else "Histórico saudável e árvore limpa."
    return CategoryScore("Atividade Git", min(25, score), 25, detail)


def _score_quality(code_report: CodeMetricsReport, recommendations: list[str]) -> CategoryScore:
    """Calcula a categoria Qualidade / Débito Técnico (máx. 25 pontos)."""
    loc = max(0, code_report.total_code)
    total_debt = code_report.total_debt
    fixme_hack = code_report.debt_counts.get("FIXME", 0) + code_report.debt_counts.get("HACK", 0)

    if loc == 0:
        debt_pts = 10
        comment_pts = 5
        return CategoryScore(
            "Qualidade / Débito",
            debt_pts + comment_pts,
            25,
            "Pouco ou nenhum código-fonte analisável encontrado.",
        )

    density = (total_debt / loc) * 1000.0
    if total_debt == 0:
        debt_pts = 15
    elif density <= 2.0:
        debt_pts = 13
    elif density <= 5.0:
        debt_pts = 10
    elif density <= 10.0:
        debt_pts = 7
    elif density <= 20.0:
        debt_pts = 4
    else:
        debt_pts = 1

    if fixme_hack > 0:
        debt_pts = max(0, debt_pts - min(3, fixme_hack))

    ratio = code_report.comment_ratio
    if 10.0 <= ratio <= 40.0:
        comment_pts = 10
    elif 5.0 <= ratio < 10.0 or 40.0 < ratio <= 55.0:
        comment_pts = 7
    elif 1.0 <= ratio < 5.0 or ratio > 55.0:
        comment_pts = 4
    else:
        comment_pts = 2

    if total_debt > 0:
        recommendations.append(
            f"Resolva ou priorize os {total_debt} marcadores de débito técnico "
            f"(TODO: {code_report.debt_counts.get('TODO', 0)}, "
            f"FIXME: {code_report.debt_counts.get('FIXME', 0)}, "
            f"HACK: {code_report.debt_counts.get('HACK', 0)})."
        )
    if ratio < 5.0:
        recommendations.append(
            f"Taxa de comentários baixa ({ratio:.1f}%); documente funções e regras de negócio críticas."
        )

    score = min(25, debt_pts + comment_pts)
    detail = f"{density:.1f} débitos/1k LOC · {ratio:.1f}% de comentários."
    return CategoryScore("Qualidade / Débito", score, 25, detail)


def _score_hygiene(
    tracked_env_files: list[str],
    secret_findings: list[SecretFinding],
    large_files: list[LargeFile],
    max_file_kb: int,
    recommendations: list[str],
) -> CategoryScore:
    """Calcula a categoria Higiene & Segurança (máx. 25 pontos)."""
    score = 25
    issues: list[str] = []

    if tracked_env_files:
        penalty = min(15, 10 * len(tracked_env_files))
        score -= penalty
        issues.append(f"{len(tracked_env_files)} .env rastreado(s)")
        joined = ", ".join(tracked_env_files[:3])
        recommendations.append(
            f"Remova arquivos `.env` do Git ({joined}) com `git rm --cached` e rotacione as credenciais expostas."
        )

    if secret_findings:
        penalty = min(20, 8 * len(secret_findings))
        score -= penalty
        issues.append(f"{len(secret_findings)} segredo(s) potencial(is)")
        recommendations.append(
            "Substitua segredos hardcoded por variáveis de ambiente ou cofre de credenciais e revogue as chaves afetadas."
        )

    if large_files:
        penalty = min(12, 4 * len(large_files))
        score -= penalty
        issues.append(f"{len(large_files)} arquivo(s) > {max_file_kb} KB")
        recommendations.append(
            f"Revise os arquivos acima de {max_file_kb} KB; considere movê-los para Git LFS ou armazenamento externo."
        )

    score = max(0, score)
    detail = ", ".join(issues) if issues else "Nenhum problema crítico de segurança ou tamanho."
    return CategoryScore("Higiene & Segurança", score, 25, detail)


def _score_docs_tests(essentials: EssentialChecks, recommendations: list[str]) -> CategoryScore:
    """Calcula a categoria Documentação / Testes (máx. 25 pontos)."""
    score = 0
    missing: list[str] = []

    if essentials.has_readme:
        score += 8
    else:
        missing.append("README.md")
        recommendations.append("Adicione um `README.md` claro com visão geral, instalação e uso.")

    if essentials.has_license:
        score += 5
    else:
        missing.append("LICENSE")
        recommendations.append("Inclua um arquivo `LICENSE` para definir os termos de uso do projeto.")

    if essentials.has_gitignore:
        score += 5
    else:
        missing.append(".gitignore")
        recommendations.append("Crie um `.gitignore` adequado à stack para evitar arquivos temporários no Git.")

    if essentials.has_tests:
        score += 7
    else:
        missing.append("testes")
        recommendations.append("Adicione uma suíte de testes automatizados (ex.: pasta `tests/`).")

    detail = "Itens essenciais presentes." if not missing else f"Ausente: {', '.join(missing)}."
    return CategoryScore("Documentação / Testes", score, 25, detail)


def analyze_hygiene(
    path: str | Path,
    git_report: GitReport,
    code_report: CodeMetricsReport,
    max_file_kb: int = 500,
) -> HygieneReport:
    """Executa auditoria completa de higiene, segurança e saúde do repositório."""
    root = Path(path).resolve()
    effective_max_kb = max(1, int(max_file_kb))
    tracked_set = set(git_report.tracked_files)

    tracked_env_files = sorted(f for f in git_report.tracked_files if _is_env_file(f))
    large_files, secret_findings = _scan_files_for_hygiene(root, effective_max_kb, tracked_set)
    essentials = _check_essentials(root)

    recommendations: list[str] = []
    categories = [
        _score_git(git_report, recommendations),
        _score_quality(code_report, recommendations),
        _score_hygiene(
            tracked_env_files,
            secret_findings,
            large_files,
            effective_max_kb,
            recommendations,
        ),
        _score_docs_tests(essentials, recommendations),
    ]

    total_score = sum(cat.score for cat in categories)
    grade, label = _grade_for_score(total_score)

    return HygieneReport(
        max_file_kb=effective_max_kb,
        large_files=large_files,
        tracked_env_files=tracked_env_files,
        secret_findings=secret_findings,
        essentials=essentials,
        total_score=total_score,
        grade=grade,
        status_label=label,
        categories=categories,
        recommendations=recommendations,
    )
