"""Interface de linha de comando (CLI) do devpulse-cli."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .code_metrics import analyze_code
from .git_analyzer import analyze_git
from .hygiene import analyze_hygiene
from .reporter import ProjectReport, render_report


def run_analysis(
    path: str | Path,
    max_file_kb: int = 500,
    days: int = 90,
    now: datetime | None = None,
) -> ProjectReport:
    """Executa todas as etapas de análise e retorna o relatório consolidado."""
    target = Path(path).resolve()
    ref_now = now.astimezone(timezone.utc) if now else datetime.now(timezone.utc)

    git_report = analyze_git(target, window_days=days, now=ref_now)
    code_report = analyze_code(target)
    hygiene_report = analyze_hygiene(
        target,
        git_report=git_report,
        code_report=code_report,
        max_file_kb=max_file_kb,
    )

    return ProjectReport(
        project_name=target.name or str(target),
        target_path=str(target),
        generated_at=ref_now.strftime("%Y-%m-%d %H:%M UTC"),
        max_file_kb=max(1, int(max_file_kb)),
        window_days=max(1, int(days)),
        git=git_report,
        code=code_report,
        hygiene=hygiene_report,
    )


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Valor inteiro inválido: {value!r}") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("O valor deve ser maior que zero.")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    """Constrói o parser de argumentos da CLI."""
    parser = argparse.ArgumentParser(
        prog="devpulse",
        description=(
            "Auditoria completa de repositórios Git: métricas de código, "
            "débito técnico, higiene de segurança e pontuação de saúde (0-100)."
        ),
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Caminho do repositório/diretório a ser analisado (padrão: '.').",
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=("terminal", "md", "html"),
        default="terminal",
        dest="output_format",
        help="Formato de saída do relatório (padrão: terminal).",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=str,
        default=None,
        help="Salva o relatório em um arquivo em vez de imprimir no stdout.",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Desabilita códigos de cor ANSI no relatório de terminal.",
    )
    parser.add_argument(
        "--max-file-kb",
        type=_positive_int,
        default=500,
        help="Limite em KB para sinalizar arquivos grandes (padrão: 500).",
    )
    parser.add_argument(
        "--days",
        type=_positive_int,
        default=90,
        help="Janela em dias para cálculo de velocidade e heatmap (padrão: 90).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"devpulse-cli {__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada principal da CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    target = Path(args.path)
    if not target.exists():
        print(f"Erro: caminho não encontrado: {target}", file=sys.stderr)
        return 2
    if not target.is_dir():
        print(f"Erro: o caminho informado não é um diretório: {target}", file=sys.stderr)
        return 2

    report = run_analysis(
        target,
        max_file_kb=args.max_file_kb,
        days=args.days,
    )
    rendered = render_report(
        report,
        fmt=args.output_format,
        no_color=args.no_color or (args.output is not None and args.output_format == "terminal"),
    )

    if args.output:
        output_path = Path(args.output)
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(rendered, encoding="utf-8")
        except OSError as exc:
            print(f"Erro ao salvar relatório em '{output_path}': {exc}", file=sys.stderr)
            return 1
        print(f"Relatório ({args.output_format}) salvo em: {output_path}")
        return 0

    sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    sys.exit(main())
