"""Analisador de histórico e estado de repositórios Git locais."""

from __future__ import annotations

import subprocess
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

WEEKDAY_LABELS = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")
_FIELD_SEP = "\x1f"
_RECORD_SEP = "\x1e"


@dataclass(frozen=True)
class ContributorStat:
    """Estatísticas agregadas de um contribuidor."""

    name: str
    email: str
    commits: int
    percentage: float


@dataclass(frozen=True)
class CommitInfo:
    """Metadados essenciais de um commit."""

    sha: str
    author: str
    email: str
    date: str
    subject: str


@dataclass
class GitReport:
    """Resultado consolidado da análise Git de um diretório."""

    is_git_repo: bool
    repo_root: str
    branch: str = ""
    branches_count: int = 0
    total_commits: int = 0
    commits_7d: int = 0
    commits_30d: int = 0
    commits_90d: int = 0
    commits_in_window: int = 0
    window_days: int = 90
    weekly_velocity: float = 0.0
    active_days: int = 0
    is_dirty: bool = False
    staged_files: int = 0
    unstaged_files: int = 0
    untracked_files: int = 0
    tracked_files: list[str] = field(default_factory=list)
    contributors: list[ContributorStat] = field(default_factory=list)
    last_commit: CommitInfo | None = None
    weekday_distribution: dict[str, int] = field(
        default_factory=lambda: {label: 0 for label in WEEKDAY_LABELS}
    )
    weekly_activity: list[tuple[str, int]] = field(default_factory=list)
    daily_heatmap: list[tuple[str, int]] = field(default_factory=list)
    error: str | None = None


def _run_git(cwd: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    """Executa um comando Git de forma segura sem shell."""
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _parse_iso_date(raw: str) -> datetime | None:
    """Converte uma data ISO 8601 do Git em datetime UTC."""
    text = raw.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _build_weekly_activity(
    commit_dates: list[datetime], now: datetime, weeks: int = 12
) -> list[tuple[str, int]]:
    """Agrupa commits nas últimas N semanas (mais antiga para mais recente)."""
    today = now.date()
    current_monday = today - timedelta(days=today.weekday())
    buckets: dict[datetime.date, int] = {}
    ordered_mondays = [
        current_monday - timedelta(weeks=offset) for offset in range(weeks - 1, -1, -1)
    ]
    for monday in ordered_mondays:
        buckets[monday] = 0

    for dt in commit_dates:
        commit_day = dt.date()
        monday = commit_day - timedelta(days=commit_day.weekday())
        if monday in buckets:
            buckets[monday] += 1

    return [(monday.strftime("%d/%m"), buckets[monday]) for monday in ordered_mondays]


def _build_daily_heatmap(
    commit_dates: list[datetime], now: datetime, days: int
) -> list[tuple[str, int]]:
    """Constrói série diária de commits para os últimos `days` dias (limite visual: 84)."""
    span = max(7, min(days, 84))
    today = now.date()
    counts: Counter[str] = Counter(dt.date().isoformat() for dt in commit_dates)
    series: list[tuple[str, int]] = []
    for offset in range(span - 1, -1, -1):
        day = today - timedelta(days=offset)
        key = day.isoformat()
        series.append((key, counts.get(key, 0)))
    return series


def _parse_status(repo_root: Path) -> tuple[int, int, int]:
    """Retorna contagem de arquivos staged, unstaged e untracked."""
    proc = _run_git(repo_root, ["status", "--porcelain=v1", "-uall"])
    if proc.returncode != 0:
        return 0, 0, 0
    staged = 0
    unstaged = 0
    untracked = 0
    for line in proc.stdout.splitlines():
        if len(line) < 2:
            continue
        index_state, worktree_state = line[0], line[1]
        if index_state == "?" and worktree_state == "?":
            untracked += 1
            continue
        if index_state != " " and index_state != "!":
            staged += 1
        if worktree_state != " " and worktree_state != "!":
            unstaged += 1
    return staged, unstaged, untracked


def _get_current_branch(repo_root: Path) -> str:
    """Obtém o nome da branch atual, suportando HEAD destacado ou repo sem commits."""
    proc = _run_git(repo_root, ["rev-parse", "--abbrev-ref", "HEAD"])
    branch = proc.stdout.strip()
    if proc.returncode == 0 and branch and branch != "HEAD":
        return branch

    if proc.returncode == 0 and branch == "HEAD":
        sha_proc = _run_git(repo_root, ["rev-parse", "--short", "HEAD"])
        if sha_proc.returncode == 0 and sha_proc.stdout.strip():
            return f"detached@{sha_proc.stdout.strip()}"

    sym_proc = _run_git(repo_root, ["symbolic-ref", "--short", "HEAD"])
    if sym_proc.returncode == 0 and sym_proc.stdout.strip():
        return sym_proc.stdout.strip()

    return "HEAD"


def _get_branches_count(repo_root: Path) -> int:
    """Conta o número de branches locais existentes."""
    proc = _run_git(repo_root, ["branch", "--format=%(refname:short)"])
    if proc.returncode != 0:
        return 0
    return len([line for line in proc.stdout.splitlines() if line.strip()])


def _get_tracked_files(repo_root: Path) -> list[str]:
    """Lista arquivos atualmente rastreados pelo Git."""
    proc = _run_git(repo_root, ["ls-files", "-z"])
    if proc.returncode != 0 or not proc.stdout:
        return []
    return [entry for entry in proc.stdout.split("\x00") if entry]


def analyze_git(
    path: str | Path,
    window_days: int = 90,
    now: datetime | None = None,
) -> GitReport:
    """Analisa histórico Git, contribuidores, velocidade e status da árvore."""
    target = Path(path).resolve()
    ref_now = now.astimezone(timezone.utc) if now else datetime.now(timezone.utc)
    effective_window = max(1, int(window_days))

    try:
        top_proc = _run_git(target, ["rev-parse", "--show-toplevel"])
    except FileNotFoundError:
        return GitReport(
            is_git_repo=False,
            repo_root=str(target),
            window_days=effective_window,
            error="Executável 'git' não encontrado no PATH.",
        )

    if top_proc.returncode != 0:
        return GitReport(
            is_git_repo=False,
            repo_root=str(target),
            window_days=effective_window,
            error="Diretório não pertence a um repositório Git.",
        )

    repo_root = Path(top_proc.stdout.strip()).resolve()
    branch = _get_current_branch(repo_root)
    branches_count = _get_branches_count(repo_root)
    staged, unstaged, untracked = _parse_status(repo_root)
    tracked_files = _get_tracked_files(repo_root)

    log_format = _FIELD_SEP.join(("%H", "%h", "%an", "%ae", "%aI", "%s")) + _RECORD_SEP
    log_proc = _run_git(repo_root, ["log", f"--format={log_format}"])

    weekday_counts = {label: 0 for label in WEEKDAY_LABELS}
    if log_proc.returncode != 0 or not log_proc.stdout.strip():
        return GitReport(
            is_git_repo=True,
            repo_root=str(repo_root),
            branch=branch,
            branches_count=branches_count,
            window_days=effective_window,
            is_dirty=(staged + unstaged + untracked) > 0,
            staged_files=staged,
            unstaged_files=unstaged,
            untracked_files=untracked,
            tracked_files=tracked_files,
            weekday_distribution=weekday_counts,
            weekly_activity=_build_weekly_activity([], ref_now),
            daily_heatmap=_build_daily_heatmap([], ref_now, effective_window),
        )

    cutoff_7 = ref_now - timedelta(days=7)
    cutoff_30 = ref_now - timedelta(days=30)
    cutoff_90 = ref_now - timedelta(days=90)
    cutoff_window = ref_now - timedelta(days=effective_window)

    total_commits = 0
    commits_7d = 0
    commits_30d = 0
    commits_90d = 0
    commits_in_window = 0
    active_day_set: set[str] = set()
    commit_dates: list[datetime] = []
    author_counts: Counter[tuple[str, str]] = Counter()
    last_commit: CommitInfo | None = None

    for record in log_proc.stdout.split(_RECORD_SEP):
        cleaned = record.lstrip("\r\n")
        if not cleaned:
            continue
        parts = cleaned.split(_FIELD_SEP)
        if len(parts) < 6:
            continue
        _full_sha, short_sha, author, email, raw_date, subject = parts[:6]
        total_commits += 1
        author_key = (author.strip() or "Desconhecido", email.strip())
        author_counts[author_key] += 1

        parsed_dt = _parse_iso_date(raw_date)
        if parsed_dt is not None:
            commit_dates.append(parsed_dt)
            weekday_counts[WEEKDAY_LABELS[parsed_dt.weekday()]] += 1
            active_day_set.add(parsed_dt.date().isoformat())
            if parsed_dt >= cutoff_7:
                commits_7d += 1
            if parsed_dt >= cutoff_30:
                commits_30d += 1
            if parsed_dt >= cutoff_90:
                commits_90d += 1
            if parsed_dt >= cutoff_window:
                commits_in_window += 1

        if last_commit is None:
            last_commit = CommitInfo(
                sha=short_sha.strip(),
                author=author.strip() or "Desconhecido",
                email=email.strip(),
                date=parsed_dt.strftime("%Y-%m-%d %H:%M UTC") if parsed_dt else raw_date.strip(),
                subject=subject.strip(),
            )

    contributors = [
        ContributorStat(
            name=name,
            email=email,
            commits=count,
            percentage=round((count / total_commits) * 100.0, 1) if total_commits else 0.0,
        )
        for (name, email), count in author_counts.most_common()
    ]

    weeks_span = max(1.0, effective_window / 7.0)
    weekly_velocity = round(commits_in_window / weeks_span, 2)

    return GitReport(
        is_git_repo=True,
        repo_root=str(repo_root),
        branch=branch,
        branches_count=branches_count,
        total_commits=total_commits,
        commits_7d=commits_7d,
        commits_30d=commits_30d,
        commits_90d=commits_90d,
        commits_in_window=commits_in_window,
        window_days=effective_window,
        weekly_velocity=weekly_velocity,
        active_days=len(active_day_set),
        is_dirty=(staged + unstaged + untracked) > 0,
        staged_files=staged,
        unstaged_files=unstaged,
        untracked_files=untracked,
        tracked_files=tracked_files,
        contributors=contributors,
        last_commit=last_commit,
        weekday_distribution=weekday_counts,
        weekly_activity=_build_weekly_activity(commit_dates, ref_now),
        daily_heatmap=_build_daily_heatmap(commit_dates, ref_now, effective_window),
    )
