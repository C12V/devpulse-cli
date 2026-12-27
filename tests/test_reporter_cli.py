"""Testes para os geradores de relatório e interface CLI."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from devpulse.cli import main, run_analysis
from devpulse.reporter import format_html, format_markdown, format_terminal

from helpers import init_temp_repo, write_and_commit

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


class TestReporterAndCLI(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)

    def _create_sample_repo(self, base: Path) -> Path:
        repo = init_temp_repo(base / "demo")
        write_and_commit(repo, "README.md", "# Demo\n", "docs", self.now - timedelta(days=5))
        write_and_commit(repo, "LICENSE", "MIT\n", "license", self.now - timedelta(days=4))
        write_and_commit(repo, ".gitignore", "__pycache__/\n", "ignore", self.now - timedelta(days=3))
        write_and_commit(
            repo,
            "src/app.py",
            "# Serviço principal\n# TODO: melhorar logs\ndef run():\n    return 42\n",
            "feat: <script>alert(1)</script>",
            self.now - timedelta(days=1),
        )
        return repo

    def test_terminal_format_color_and_no_color(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = self._create_sample_repo(Path(tmp))
            report = run_analysis(repo, now=self.now)

            colored = format_terminal(report, no_color=False)
            plain = format_terminal(report, no_color=True)

            self.assertIsNotNone(_ANSI_RE.search(colored))
            self.assertIsNone(_ANSI_RE.search(plain))
            self.assertIn("PONTUAÇÃO DE SAÚDE", plain)
            self.assertIn("ATIVIDADE GIT", plain)
            self.assertIn("MÉTRICAS DE CÓDIGO", plain)
            self.assertIn("DÉBITO TÉCNICO", plain)
            self.assertIn("HIGIENE & SEGURANÇA", plain)

    def test_markdown_format_structure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = self._create_sample_repo(Path(tmp))
            report = run_analysis(repo, now=self.now)
            md = format_markdown(report)

            self.assertIn("# DevPulse Report", md)
            self.assertIn("shields.io/badge/health%20score", md)
            self.assertIn("## Pontuação de Saúde", md)
            self.assertIn("## Atividade Git", md)
            self.assertIn("## Métricas de Código", md)
            self.assertIn("## Débito Técnico", md)
            self.assertIn("## Higiene e Segurança", md)
            self.assertIn("src/app.py:2", md)

    def test_html_format_standalone_and_escaped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = self._create_sample_repo(Path(tmp))
            report = run_analysis(repo, now=self.now)
            doc = format_html(report)

            self.assertIn("<!DOCTYPE html>", doc)
            self.assertIn("<style>", doc)
            self.assertIn("<svg", doc)
            self.assertIn("heat-grid", doc)
            # Garante escape HTML contra XSS na mensagem de commit.
            self.assertNotIn("<script>alert(1)</script>", doc)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", doc)

    def test_cli_output_file_and_invalid_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = self._create_sample_repo(base)
            out_md = base / "out" / "report.md"
            out_html = base / "out" / "report.html"

            code_md = main([str(repo), "--format", "md", "--output", str(out_md)])
            code_html = main([str(repo), "--format", "html", "--output", str(out_html)])
            code_missing = main([str(base / "does-not-exist")])

            self.assertEqual(code_md, 0)
            self.assertEqual(code_html, 0)
            self.assertEqual(code_missing, 2)
            self.assertTrue(out_md.is_file())
            self.assertTrue(out_html.is_file())
            self.assertIn("# DevPulse Report", out_md.read_text(encoding="utf-8"))
            self.assertIn("<!DOCTYPE html>", out_html.read_text(encoding="utf-8"))

    def test_module_execution_version_and_no_color(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        env = os.environ.copy()
        env["PYTHONPATH"] = str(project_root / "src")

        ver_proc = subprocess.run(
            [sys.executable, "-m", "devpulse", "--version"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ver_proc.returncode, 0)
        self.assertIn("devpulse-cli", ver_proc.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            repo = self._create_sample_repo(Path(tmp))
            run_proc = subprocess.run(
                [sys.executable, "-m", "devpulse", str(repo), "--no-color"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(run_proc.returncode, 0)
            self.assertIsNone(_ANSI_RE.search(run_proc.stdout))
            self.assertIn("DEVPULSE CLI", run_proc.stdout)


if __name__ == "__main__":
    unittest.main()
