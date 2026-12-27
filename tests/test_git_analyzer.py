"""Testes para o analisador Git (git_analyzer)."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from devpulse.git_analyzer import WEEKDAY_LABELS, analyze_git

from helpers import init_temp_repo, run_git, write_and_commit


class TestGitAnalyzer(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)

    def test_commits_authors_velocity_and_heatmap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_temp_repo(Path(tmp) / "sample")
            write_and_commit(
                repo,
                "a.py",
                "x = 1\n",
                "commit antigo 100d",
                self.now - timedelta(days=100),
                "Alice",
                "alice@example.com",
            )
            write_and_commit(
                repo,
                "b.py",
                "x = 2\n",
                "commit 40d",
                self.now - timedelta(days=40),
                "Bob",
                "bob@example.com",
            )
            write_and_commit(
                repo,
                "c.py",
                "x = 3\n",
                "commit 15d",
                self.now - timedelta(days=15),
                "Alice",
                "alice@example.com",
            )
            write_and_commit(
                repo,
                "d.py",
                "x = 4\n",
                "commit recente 2d",
                self.now - timedelta(days=2),
                "Alice",
                "alice@example.com",
            )

            report = analyze_git(repo, window_days=90, now=self.now)

            self.assertTrue(report.is_git_repo)
            self.assertEqual(report.branch, "main")
            self.assertEqual(report.total_commits, 4)
            self.assertEqual(report.commits_7d, 1)
            self.assertEqual(report.commits_30d, 2)
            self.assertEqual(report.commits_90d, 3)
            self.assertEqual(report.commits_in_window, 3)
            self.assertGreater(report.weekly_velocity, 0.0)
            self.assertEqual(report.active_days, 4)
            self.assertFalse(report.is_dirty)
            self.assertEqual(len(report.contributors), 2)
            self.assertEqual(report.contributors[0].name, "Alice")
            self.assertEqual(report.contributors[0].commits, 3)
            self.assertEqual(report.contributors[0].percentage, 75.0)
            self.assertEqual(report.last_commit.subject, "commit recente 2d")
            self.assertEqual(sum(report.weekday_distribution.values()), 4)
            self.assertEqual(tuple(report.weekday_distribution.keys()), WEEKDAY_LABELS)
            self.assertEqual(len(report.weekly_activity), 12)
            self.assertEqual(sum(cnt for _, cnt in report.daily_heatmap), 3)

    def test_working_tree_dirty_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_temp_repo(Path(tmp) / "dirty")
            write_and_commit(repo, "app.py", "a = 1\nb = 2\n", "init", self.now)

            (repo / "staged.py").write_text("s = 1\n", encoding="utf-8")
            run_git(repo, "add", "staged.py")
            (repo / "app.py").write_text("a = 10\nb = 2\n", encoding="utf-8")
            (repo / "untracked.txt").write_text("temp\n", encoding="utf-8")

            report = analyze_git(repo, now=self.now)
            self.assertTrue(report.is_dirty)
            self.assertEqual(report.staged_files, 1)
            self.assertEqual(report.unstaged_files, 1)
            self.assertEqual(report.untracked_files, 1)
            self.assertIn("app.py", report.tracked_files)
            self.assertIn("staged.py", report.tracked_files)

    def test_empty_git_repo_without_commits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_temp_repo(Path(tmp) / "empty")
            report = analyze_git(repo, now=self.now)

            self.assertTrue(report.is_git_repo)
            self.assertEqual(report.branch, "main")
            self.assertEqual(report.total_commits, 0)
            self.assertIsNone(report.last_commit)
            self.assertEqual(report.contributors, [])
            self.assertEqual(report.weekly_velocity, 0.0)

    def test_non_git_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plain_dir = Path(tmp) / "plain"
            plain_dir.mkdir()
            report = analyze_git(plain_dir, now=self.now)

            self.assertFalse(report.is_git_repo)
            self.assertIsNotNone(report.error)
            self.assertEqual(report.total_commits, 0)

    def test_custom_window_days_and_velocity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_temp_repo(Path(tmp) / "window")
            for days_ago in (1, 3, 6, 20):
                write_and_commit(
                    repo,
                    f"f{days_ago}.py",
                    f"v = {days_ago}\n",
                    f"commit {days_ago}d",
                    self.now - timedelta(days=days_ago),
                )

            report = analyze_git(repo, window_days=14, now=self.now)
            self.assertEqual(report.window_days, 14)
            self.assertEqual(report.commits_in_window, 3)
            self.assertEqual(report.weekly_velocity, 1.5)
            self.assertEqual(len(report.daily_heatmap), 14)


if __name__ == "__main__":
    unittest.main()
