"""Auxiliares compartilhados para criação de repositórios Git temporários."""

from __future__ import annotations

import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def run_git(repo: Path, *args: str, env_extra: dict[str, str] | None = None) -> None:
    """Executa um comando git no repositório temporário exigindo sucesso."""
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    result = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} falhou ({result.returncode}): {result.stderr}"
        )


def init_temp_repo(repo: Path, default_branch: str = "main") -> Path:
    """Inicializa um repositório Git temporário com identidade local configurada."""
    repo.mkdir(parents=True, exist_ok=True)
    run_git(repo, "init", "-b", default_branch)
    run_git(repo, "config", "user.name", "Dev Teste")
    run_git(repo, "config", "user.email", "dev@example.com")
    return repo


def write_and_commit(
    repo: Path,
    rel_path: str,
    content: str | bytes,
    message: str,
    when: datetime,
    author_name: str = "Dev Teste",
    author_email: str = "dev@example.com",
) -> None:
    """Escreve um arquivo, adiciona ao índice e cria um commit com data controlada."""
    file_path = repo / rel_path
    file_path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        file_path.write_bytes(content)
    else:
        file_path.write_text(content, encoding="utf-8")

    iso = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_git(repo, "add", rel_path)
    run_git(
        repo,
        "commit",
        "-m",
        message,
        env_extra={
            "GIT_AUTHOR_NAME": author_name,
            "GIT_AUTHOR_EMAIL": author_email,
            "GIT_AUTHOR_DATE": iso,
            "GIT_COMMITTER_NAME": author_name,
            "GIT_COMMITTER_EMAIL": author_email,
            "GIT_COMMITTER_DATE": iso,
        },
    )
