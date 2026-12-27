"""Testes para auditoria de higiene, segurança e cálculo de pontuação."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from devpulse.code_metrics import analyze_code
from devpulse.git_analyzer import analyze_git
from devpulse.hygiene import analyze_hygiene

from helpers import init_temp_repo, write_and_commit


class TestHygiene(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)

    def test_large_file_detection_with_custom_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_temp_repo(Path(tmp) / "big")
            payload = b"A" * (12 * 1024)  # 12 KB
            write_and_commit(repo, "assets/blob.bin", payload, "add blob", self.now)
            (repo / "local_big.txt").write_text("Z" * (15 * 1024), encoding="utf-8")

            git_rep = analyze_git(repo, now=self.now)
            code_rep = analyze_code(repo)

            strict = analyze_hygiene(repo, git_rep, code_rep, max_file_kb=10)
            self.assertEqual(len(strict.large_files), 2)
            by_path = {lf.path: lf for lf in strict.large_files}
            self.assertTrue(by_path["assets/blob.bin"].tracked)
            self.assertFalse(by_path["local_big.txt"].tracked)

            relaxed = analyze_hygiene(repo, git_rep, code_rep, max_file_kb=50)
            self.assertEqual(len(relaxed.large_files), 0)

    def test_tracked_env_detection_ignores_example(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_temp_repo(Path(tmp) / "envrepo")
            write_and_commit(repo, ".env", "DB_HOST=prod.internal\n", "commit env", self.now)
            write_and_commit(repo, ".env.example", "DB_HOST=localhost\n", "commit example", self.now)

            git_rep = analyze_git(repo, now=self.now)
            code_rep = analyze_code(repo)
            hyg = analyze_hygiene(repo, git_rep, code_rep)

            self.assertEqual(hyg.tracked_env_files, [".env"])

    def test_secret_detection_and_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_temp_repo(Path(tmp) / "secrets")
            fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
            fake_ghp = "ghp_" + "AbCdEf1234567890GhIjKlMnOpQrStUvWxYz"
            fake_pem = "-----BEGIN " + "RSA PRIVATE KEY-----"
            fake_pw = "sup3r_s3cr3t_v4lu3!"
            content = (
                f"aws_id = '{fake_aws}'\n"
                f"token = '{fake_ghp}'\n"
                f"key = '''{fake_pem}\n'''\n"
                f'PASSWORD = "{fake_pw}"\n'
                'API_KEY = "your_api_key_placeholder"\n'
            )
            write_and_commit(repo, "config.py", content, "add config", self.now)

            git_rep = analyze_git(repo, now=self.now)
            code_rep = analyze_code(repo)
            hyg = analyze_hygiene(repo, git_rep, code_rep)

            rules = {f.rule for f in hyg.secret_findings}
            self.assertIn("AWS Access Key", rules)
            self.assertIn("GitHub Token", rules)
            self.assertIn("Chave Privada", rules)
            self.assertIn("Credencial Literal", rules)
            # Placeholder não deve gerar falso positivo.
            self.assertEqual(len([f for f in hyg.secret_findings if f.line == 6]), 0)
            # Valores reais completos não podem aparecer nos snippets mascarados.
            for finding in hyg.secret_findings:
                self.assertNotIn(fake_aws, finding.snippet)
                self.assertNotIn(fake_ghp, finding.snippet)
                self.assertNotIn(fake_pw, finding.snippet)

    def test_essential_files_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_temp_repo(Path(tmp) / "ess")
            write_and_commit(repo, "README.md", "# Demo\n", "readme", self.now)
            write_and_commit(repo, "LICENSE", "MIT\n", "license", self.now)
            write_and_commit(repo, ".gitignore", "__pycache__/\n", "gitignore", self.now)
            write_and_commit(repo, "tests/test_ok.py", "assert True\n", "tests", self.now)
            write_and_commit(
                repo,
                ".github/workflows/ci.yml",
                "name: CI\n",
                "ci",
                self.now,
            )

            git_rep = analyze_git(repo, now=self.now)
            code_rep = analyze_code(repo)
            hyg = analyze_hygiene(repo, git_rep, code_rep)

            self.assertTrue(hyg.essentials.has_readme)
            self.assertTrue(hyg.essentials.has_license)
            self.assertTrue(hyg.essentials.has_gitignore)
            self.assertTrue(hyg.essentials.has_tests)
            self.assertTrue(hyg.essentials.has_ci)

    def test_health_score_healthy_vs_problematic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            healthy = init_temp_repo(Path(tmp) / "healthy")
            write_and_commit(healthy, "README.md", "# Healthy\n", "readme", self.now - timedelta(days=20))
            write_and_commit(healthy, "LICENSE", "MIT\n", "license", self.now - timedelta(days=18))
            write_and_commit(healthy, ".gitignore", "__pycache__/\n", "gitignore", self.now - timedelta(days=15))
            write_and_commit(healthy, "tests/test_app.py", "def test_x():\n    assert 1 == 1\n", "tests", self.now - timedelta(days=10))
            for i in range(6):
                write_and_commit(
                    healthy,
                    f"src/mod_{i}.py",
                    f"# Módulo {i}\ndef fn_{i}(x):\n    return x + {i}\n",
                    f"feat {i}",
                    self.now - timedelta(days=i),
                )

            bad = init_temp_repo(Path(tmp) / "bad")
            fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
            write_and_commit(bad, ".env", f"AWS={fake_aws}\n", "leak env", self.now - timedelta(days=120))
            write_and_commit(
                bad,
                "dirty.py",
                "# TODO fix\n# FIXME broken\n# HACK awful\n" * 4 + "x=1\n",
                "hacky",
                self.now - timedelta(days=110),
            )
            (bad / "huge.bin").write_bytes(b"X" * (600 * 1024))

            h_rep = analyze_hygiene(
                healthy,
                analyze_git(healthy, now=self.now),
                analyze_code(healthy),
            )
            b_rep = analyze_hygiene(
                bad,
                analyze_git(bad, now=self.now),
                analyze_code(bad),
            )

            self.assertGreaterEqual(h_rep.total_score, 85)
            self.assertLessEqual(b_rep.total_score, 45)
            self.assertGreater(h_rep.total_score, b_rep.total_score + 40)
            self.assertEqual(h_rep.total_score, sum(c.score for c in h_rep.categories))
            self.assertEqual(b_rep.total_score, sum(c.score for c in b_rep.categories))
            self.assertTrue(b_rep.recommendations)

    def test_non_git_directory_penalty_and_recommendation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "plain"
            plain.mkdir()
            (plain / "app.py").write_text("# app\nprint('hi')\n", encoding="utf-8")

            hyg = analyze_hygiene(plain, analyze_git(plain, now=self.now), analyze_code(plain))
            self.assertEqual(hyg.categories[0].score, 0)
            self.assertTrue(any("git init" in rec for rec in hyg.recommendations))


if __name__ == "__main__":
    unittest.main()
