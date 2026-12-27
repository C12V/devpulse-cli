"""devpulse-cli: auditoria de repositórios Git, métricas de código e saúde."""

from __future__ import annotations

__version__ = "1.0.0"

from .code_metrics import CodeMetricsReport, DebtItem, LanguageStat, analyze_code
from .git_analyzer import CommitInfo, ContributorStat, GitReport, analyze_git
from .hygiene import (
    CategoryScore,
    EssentialChecks,
    HygieneReport,
    LargeFile,
    SecretFinding,
    analyze_hygiene,
)
from .reporter import (
    ProjectReport,
    format_html,
    format_markdown,
    format_terminal,
    render_report,
)

__all__ = [
    "__version__",
    "CodeMetricsReport",
    "CommitInfo",
    "ContributorStat",
    "CategoryScore",
    "DebtItem",
    "EssentialChecks",
    "GitReport",
    "HygieneReport",
    "LanguageStat",
    "LargeFile",
    "ProjectReport",
    "SecretFinding",
    "analyze_code",
    "analyze_git",
    "analyze_hygiene",
    "format_html",
    "format_markdown",
    "format_terminal",
    "render_report",
]
