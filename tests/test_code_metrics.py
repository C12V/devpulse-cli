"""Testes para o analisador de métricas de código e débito técnico."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from devpulse.code_metrics import analyze_code


class TestCodeMetrics(unittest.TestCase):
    def test_multiline_counts_across_languages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.py").write_text(
                '"""Docstring de módulo\n'
                'segunda linha.\n'
                '"""\n'
                "\n"
                "# Comentário simples\n"
                "def soma(a, b):\n"
                "    return a + b\n",
                encoding="utf-8",
            )
            (root / "app.js").write_text(
                "// cabeçalho\n"
                "/* bloco\n"
                "   continuação */\n"
                "\n"
                "const x = 1;\n",
                encoding="utf-8",
            )
            (root / "index.html").write_text(
                "<!-- topo -->\n"
                "<div>ok</div>\n"
                "\n",
                encoding="utf-8",
            )
            (root / "run.sh").write_text(
                "#!/bin/bash\n"
                "# script de build\n"
                "echo ok\n",
                encoding="utf-8",
            )

            report = analyze_code(root)
            by_lang = {item.language: item for item in report.languages}

            self.assertEqual(report.files_analyzed, 4)
            self.assertEqual((by_lang["Python"].code, by_lang["Python"].comments, by_lang["Python"].blanks), (2, 4, 1))
            self.assertEqual((by_lang["JavaScript"].code, by_lang["JavaScript"].comments, by_lang["JavaScript"].blanks), (1, 3, 1))
            self.assertEqual((by_lang["HTML"].code, by_lang["HTML"].comments, by_lang["HTML"].blanks), (1, 1, 1))
            self.assertEqual((by_lang["Shell"].code, by_lang["Shell"].comments, by_lang["Shell"].blanks), (1, 2, 0))
            self.assertEqual(
                report.total_code + report.total_comments + report.total_blanks,
                report.total_lines,
            )

    def test_ignores_build_dirs_and_binary_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "lib.py").write_text("x = 1\n", encoding="utf-8")

            for ignored in ("node_modules", "__pycache__", "build", "dist", ".venv", ".git"):
                d = root / ignored
                d.mkdir()
                (d / "skip.py").write_text("should_ignore = True\n" * 5, encoding="utf-8")

            (root / "data.bin").write_bytes(b"\x89PNG\x00\x00\x00binary")
            (root / "fake.py").write_bytes(b"a = 1\x00\x02\x03")

            report = analyze_code(root)
            self.assertEqual(report.files_analyzed, 1)
            self.assertEqual(report.total_code, 1)
            self.assertGreaterEqual(report.skipped_binary, 2)

    def test_mixed_block_comment_line_not_double_counted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "unit.c").write_text(
                "/* inicio\n"
                "*/ int x = 1;\n"
                "/* unico */ int y = 2;\n"
                "int z = 3;\n",
                encoding="utf-8",
            )
            report = analyze_code(root)
            stat = report.languages[0]
            self.assertEqual(stat.total, 4)
            self.assertEqual(stat.code, 3)
            self.assertEqual(stat.comments, 1)
            self.assertEqual(stat.blanks, 0)

    def test_detects_todo_fixme_hack_and_ignores_lowercase_prose(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "service.py").write_text(
                "# Este módulo faz todo o processamento.\n"
                "# TODO: adicionar cache Redis\n"
                "def work():\n"
                "    # FIXME corrigir timeout\n"
                "    pass  # HACK contorno temporário\n",
                encoding="utf-8",
            )
            report = analyze_code(root)
            self.assertEqual(report.total_debt, 3)
            self.assertEqual(report.debt_counts, {"TODO": 1, "FIXME": 1, "HACK": 1})
            self.assertEqual(report.debt_items[0].file, "service.py")
            self.assertEqual(report.debt_items[0].line, 2)
            self.assertEqual(report.debt_items[0].marker, "TODO")
            self.assertIn("cache Redis", report.debt_items[0].text)
            self.assertEqual(report.debt_items[1].line, 4)
            self.assertEqual(report.debt_items[1].marker, "FIXME")
            self.assertEqual(report.debt_items[2].line, 5)
            self.assertEqual(report.debt_items[2].marker, "HACK")

    def test_empty_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = analyze_code(tmp)
            self.assertEqual(report.files_analyzed, 0)
            self.assertEqual(report.total_lines, 0)
            self.assertEqual(report.comment_ratio, 0.0)
            self.assertEqual(report.total_debt, 0)


if __name__ == "__main__":
    unittest.main()
