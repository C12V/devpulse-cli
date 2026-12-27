"""Geradores de relatório em Terminal ANSI, Markdown e HTML standalone."""

from __future__ import annotations

import html
import math
from dataclasses import dataclass

from .code_metrics import CodeMetricsReport
from .git_analyzer import WEEKDAY_LABELS, GitReport
from .hygiene import HygieneReport

_RESET = "\033[0m"
_BOLD = "\033[1m"
_DIM = "\033[2m"
_RED = "\033[31m"
_GREEN = "\033[32m"
_YELLOW = "\033[33m"
_BLUE = "\033[34m"
_MAGENTA = "\033[35m"
_CYAN = "\033[36m"

_HEAT_CHARS = ("·", "░", "▒", "▓", "█")


@dataclass(frozen=True)
class ProjectReport:
    """Visão completa de todos os relatórios consolidados de um projeto."""

    project_name: str
    target_path: str
    generated_at: str
    max_file_kb: int
    window_days: int
    git: GitReport
    code: CodeMetricsReport
    hygiene: HygieneReport


def _score_color_ansi(score: int) -> str:
    if score >= 80:
        return _GREEN
    if score >= 60:
        return _YELLOW
    return _RED


def _score_color_hex(score: int) -> str:
    if score >= 80:
        return "#22c55e"
    if score >= 60:
        return "#f59e0b"
    return "#ef4444"


def _badge_color_hex(score: int) -> str:
    if score >= 90:
        return "22c55e"
    if score >= 75:
        return "16a34a"
    if score >= 60:
        return "f59e0b"
    if score >= 40:
        return "f97316"
    return "ef4444"


def _paint(text: str, code: str, enabled: bool) -> str:
    if not enabled or not code:
        return text
    return f"{code}{text}{_RESET}"


def _progress_bar(value: int, max_value: int, width: int = 24) -> str:
    ratio = 0.0 if max_value <= 0 else max(0.0, min(1.0, value / max_value))
    filled = int(round(ratio * width))
    return "█" * filled + "░" * (width - filled)


def _format_weekday_bars(dist: dict[str, int], width: int = 18) -> list[str]:
    max_val = max(dist.values(), default=0)
    lines: list[str] = []
    for label in WEEKDAY_LABELS:
        val = dist.get(label, 0)
        bar_len = int(round((val / max_val) * width)) if max_val > 0 else 0
        bar = "█" * bar_len if bar_len > 0 else "·"
        lines.append(f"  {label} │ {bar:<{width}} {val}")
    return lines


def _format_weekly_sparkline(weekly_activity: list[tuple[str, int]]) -> str:
    if not weekly_activity:
        return "Sem dados"
    counts = [c for _label, c in weekly_activity]
    peak = max(counts, default=0)
    chars: list[str] = []
    for val in counts:
        if val == 0 or peak == 0:
            chars.append(_HEAT_CHARS[0])
        else:
            level = min(len(_HEAT_CHARS) - 1, max(1, int(math.ceil((val / peak) * 4))))
            chars.append(_HEAT_CHARS[level])
    return "".join(chars)


def _heat_level(count: int, peak: int) -> int:
    if count <= 0 or peak <= 0:
        return 0
    return min(4, max(1, int(math.ceil((count / peak) * 4))))


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def format_terminal(report: ProjectReport, no_color: bool = False) -> str:
    """Renderiza o relatório formatado para terminal com suporte opcional a ANSI."""
    use_color = not no_color
    h = report.hygiene
    g = report.git
    c = report.code
    lines: list[str] = []

    border = "═" * 66
    lines.append(_paint(f"╔{border}╗", _CYAN, use_color))
    title = f"  DEVPULSE CLI  •  {report.project_name}"
    lines.append(_paint(f"║{title:<66}║", f"{_BOLD}{_CYAN}", use_color))
    meta = f"  Gerado em: {report.generated_at}  |  Janela: {report.window_days}d"
    lines.append(_paint(f"║{meta:<66}║", _CYAN, use_color))
    lines.append(_paint(f"╚{border}╝", _CYAN, use_color))
    lines.append("")

    # Score de saúde
    s_color = _score_color_ansi(h.total_score)
    bar = _progress_bar(h.total_score, 100, width=28)
    lines.append(_paint("▸ PONTUAÇÃO DE SAÚDE", f"{_BOLD}{_BLUE}", use_color))
    lines.append(
        f"  [{_paint(bar, s_color, use_color)}] "
        + _paint(f"{h.total_score}/100", f"{_BOLD}{s_color}", use_color)
        + f"  ({h.grade} — {h.status_label})"
    )
    lines.append("")
    lines.append(f"  {'Categoria':<24} {'Score':>8}  Detalhes")
    lines.append(_paint(f"  {'─' * 64}", _DIM, use_color))
    for cat in h.categories:
        cat_ratio = cat.score / cat.max_score if cat.max_score else 0
        cat_col = _GREEN if cat_ratio >= 0.8 else (_YELLOW if cat_ratio >= 0.55 else _RED)
        score_str = f"{cat.score:>2}/{cat.max_score:<2}".rjust(8)
        lines.append(f"  {cat.name:<24} {_paint(score_str, cat_col, use_color)}  {cat.details}")
    lines.append("")

    # Git
    lines.append(_paint("▸ ATIVIDADE GIT", f"{_BOLD}{_BLUE}", use_color))
    if not g.is_git_repo:
        lines.append(f"  {_paint('Aviso:', _YELLOW, use_color)} {g.error or 'Não é um repositório Git.'}")
    else:
        tree_state = (
            _paint("Limpa", _GREEN, use_color)
            if not g.is_dirty
            else _paint(
                f"Modificada ({g.staged_files} staged, {g.unstaged_files} unstaged, {g.untracked_files} untracked)",
                _YELLOW,
                use_color,
            )
        )
        lines.append(f"  Branch atual:      {_paint(g.branch, _MAGENTA, use_color)} ({g.branches_count} branch(es))")
        lines.append(f"  Working tree:      {tree_state}")
        lines.append(
            f"  Commits totais:    {g.total_commits}  "
            f"(7d: {g.commits_7d} | 30d: {g.commits_30d} | 90d: {g.commits_90d})"
        )
        lines.append(
            f"  Velocidade média:  {g.weekly_velocity:.2f} commits/semana "
            f"({g.active_days} dia(s) ativo(s))"
        )
        if g.last_commit:
            lc = g.last_commit
            lines.append(f"  Último commit:     {lc.sha} · {lc.author} · {lc.date}")
            lines.append(f"                     \"{lc.subject}\"")
        if g.contributors:
            lines.append("")
            lines.append(f"  {'Contribuidor':<28} {'Commits':>8} {'Share':>8}")
            lines.append(_paint(f"  {'─' * 46}", _DIM, use_color))
            for person in g.contributors[:8]:
                lines.append(f"  {person.name[:28]:<28} {person.commits:>8} {person.percentage:>7.1f}%")
        lines.append("")
        lines.append("  Distribuição por dia da semana:")
        lines.extend(_format_weekday_bars(g.weekday_distribution))
        if g.weekly_activity:
            spark = _format_weekly_sparkline(g.weekly_activity)
            first_w = g.weekly_activity[0][0]
            last_w = g.weekly_activity[-1][0]
            lines.append("")
            lines.append(
                f"  Mapa semanal ({first_w} → {last_w}): "
                f"{_paint(spark, _GREEN, use_color)}  (baixa ·░▒▓█ alta)"
            )
    lines.append("")

    # Métricas de código
    lines.append(_paint("▸ MÉTRICAS DE CÓDIGO", f"{_BOLD}{_BLUE}", use_color))
    lines.append(
        f"  Arquivos analisados: {c.files_analyzed}  "
        f"(binários ignorados: {c.skipped_binary})"
    )
    lines.append(
        f"  Linhas totais:       {c.total_lines}  "
        f"(código: {c.total_code} | comentários: {c.total_comments} [{c.comment_ratio:.1f}%] | branco: {c.total_blanks})"
    )
    if c.languages:
        lines.append("")
        lines.append(f"  {'Linguagem':<16} {'Arq':>5} {'Código':>8} {'Coment.':>8} {'Branco':>8} {'Total':>8} {'%':>6}")
        lines.append(_paint(f"  {'─' * 64}", _DIM, use_color))
        for lang in c.languages:
            pct = (lang.code / c.total_code * 100.0) if c.total_code > 0 else 0.0
            lines.append(
                f"  {lang.language:<16} {lang.files:>5} {lang.code:>8} "
                f"{lang.comments:>8} {lang.blanks:>8} {lang.total:>8} {pct:>5.1f}%"
            )
    lines.append("")

    # Débito técnico
    lines.append(_paint("▸ DÉBITO TÉCNICO (TODO / FIXME / HACK)", f"{_BOLD}{_BLUE}", use_color))
    lines.append(
        f"  Total: {c.total_debt}  "
        f"(TODO: {c.debt_counts.get('TODO', 0)} | "
        f"FIXME: {c.debt_counts.get('FIXME', 0)} | "
        f"HACK: {c.debt_counts.get('HACK', 0)})"
    )
    for item in c.debt_items[:12]:
        tag_color = _YELLOW if item.marker == "TODO" else _RED
        tag = _paint(f"[{item.marker}]", tag_color, use_color)
        lines.append(f"  • {item.file}:{item.line} {tag} {item.text}")
    if len(c.debt_items) > 12:
        lines.append(f"  ... e mais {len(c.debt_items) - 12} ocorrência(s).")
    lines.append("")

    # Higiene & Segurança
    lines.append(_paint("▸ HIGIENE & SEGURANÇA", f"{_BOLD}{_BLUE}", use_color))
    env_label = (
        _paint("0 (OK)", _GREEN, use_color)
        if not h.tracked_env_files
        else _paint(f"{len(h.tracked_env_files)} ({', '.join(h.tracked_env_files[:3])})", _RED, use_color)
    )
    sec_label = (
        _paint("0 (OK)", _GREEN, use_color)
        if not h.secret_findings
        else _paint(f"{len(h.secret_findings)} detectado(s)", _RED, use_color)
    )
    big_label = (
        _paint("0 (OK)", _GREEN, use_color)
        if not h.large_files
        else _paint(f"{len(h.large_files)} arquivo(s) > {h.max_file_kb} KB", _YELLOW, use_color)
    )
    lines.append(f"  Arquivos .env rastreados: {env_label}")
    lines.append(f"  Possíveis segredos:       {sec_label}")
    lines.append(f"  Arquivos grandes:         {big_label}")
    for sf in h.secret_findings[:8]:
        lines.append(f"    ! {sf.file}:{sf.line} [{sf.rule}] → {sf.snippet}")
    for lf in h.large_files[:8]:
        status = "rastreado" if lf.tracked else "local"
        lines.append(f"    ! {lf.path} ({lf.size_kb:.1f} KB, {status})")

    e = h.essentials
    def _chk(flag: bool) -> str:
        return _paint("✓", _GREEN, use_color) if flag else _paint("✗", _RED, use_color)

    lines.append("")
    lines.append(
        f"  Essenciais:  {_chk(e.has_readme)} README   "
        f"{_chk(e.has_license)} LICENSE   "
        f"{_chk(e.has_gitignore)} .gitignore   "
        f"{_chk(e.has_tests)} Testes   "
        f"{_chk(e.has_ci)} CI"
    )
    lines.append("")

    # Recomendações
    lines.append(_paint("▸ RECOMENDAÇÕES ACIONÁVEIS", f"{_BOLD}{_BLUE}", use_color))
    if not h.recommendations:
        lines.append(_paint("  Excelente! Nenhuma ação corretiva prioritária encontrada.", _GREEN, use_color))
    else:
        for idx, rec in enumerate(h.recommendations, start=1):
            lines.append(f"  {idx}. {rec}")

    return "\n".join(lines) + "\n"


def format_markdown(report: ProjectReport) -> str:
    """Renderiza relatório completo em Markdown com badges e tabelas."""
    h = report.hygiene
    g = report.git
    c = report.code
    top_lang = c.languages[0].language if c.languages else "N/A"
    badge_color = _badge_color_hex(h.total_score)

    lines: list[str] = [
        f"# DevPulse Report — `{report.project_name}`",
        "",
        f"![Health Score](https://img.shields.io/badge/health%20score-{h.total_score}%2F100%20({h.grade})-{badge_color})",
        f"![Commits](https://img.shields.io/badge/commits-{g.total_commits}-2563eb)",
        f"![LOC](https://img.shields.io/badge/LOC-{c.total_code}-0d9488)",
        f"![Linguagem](https://img.shields.io/badge/linguagem-{top_lang.replace(' ', '%20')}-6366f1)",
        f"![Débito Técnico](https://img.shields.io/badge/d%C3%A9bito%20t%C3%A9cnico-{c.total_debt}-f59e0b)",
        "",
        f"> **Gerado em:** {report.generated_at} · **Janela de análise:** {report.window_days} dias · **Limite de arquivo:** {report.max_file_kb} KB",
        "",
        "## Pontuação de Saúde",
        "",
        f"**Score Geral:** `{h.total_score}/100` — Conceito **{h.grade}** ({h.status_label})",
        "",
        "| Categoria | Pontuação | Percentual | Detalhes |",
        "| :--- | :---: | :---: | :--- |",
    ]
    for cat in h.categories:
        pct = round((cat.score / cat.max_score) * 100) if cat.max_score else 0
        lines.append(
            f"| {_md_escape(cat.name)} | {cat.score}/{cat.max_score} | {pct}% | {_md_escape(cat.details)} |"
        )

    lines.extend(["", "## Atividade Git", ""])
    if not g.is_git_repo:
        lines.append(f"⚠️ {g.error or 'Diretório não pertence a um repositório Git.'}")
    else:
        tree_txt = (
            "Limpa"
            if not g.is_dirty
            else f"Modificada ({g.staged_files} staged, {g.unstaged_files} unstaged, {g.untracked_files} untracked)"
        )
        lines.extend(
            [
                "| Métrica | Valor |",
                "| :--- | :--- |",
                f"| Branch atual | `{_md_escape(g.branch)}` ({g.branches_count} branch(es)) |",
                f"| Working tree | {tree_txt} |",
                f"| Total de commits | {g.total_commits} |",
                f"| Commits (7d / 30d / 90d) | {g.commits_7d} / {g.commits_30d} / {g.commits_90d} |",
                f"| Velocidade média | {g.weekly_velocity:.2f} commits/semana |",
                f"| Dias ativos | {g.active_days} |",
            ]
        )
        if g.last_commit:
            lc = g.last_commit
            lines.append(
                f"| Último commit | `{lc.sha}` — {_md_escape(lc.author)} ({lc.date}): {_md_escape(lc.subject)} |"
            )

        if g.contributors:
            lines.extend(
                [
                    "",
                    "### Contribuidores",
                    "",
                    "| Autor | Email | Commits | Participação |",
                    "| :--- | :--- | ---: | ---: |",
                ]
            )
            for person in g.contributors[:15]:
                lines.append(
                    f"| {_md_escape(person.name)} | `{_md_escape(person.email)}` | {person.commits} | {person.percentage:.1f}% |"
                )

        lines.extend(["", "### Distribuição de Atividade", "", "```text"])
        lines.extend(_format_weekday_bars(g.weekday_distribution))
        if g.weekly_activity:
            spark = _format_weekly_sparkline(g.weekly_activity)
            lines.append("")
            lines.append(
                f"Mapa semanal ({g.weekly_activity[0][0]} -> {g.weekly_activity[-1][0]}): {spark}"
            )
        lines.append("```")

    lines.extend(
        [
            "",
            "## Métricas de Código",
            "",
            f"- **Arquivos analisados:** {c.files_analyzed} (binários ignorados: {c.skipped_binary})",
            f"- **Linhas totais:** {c.total_lines} — Código: **{c.total_code}** · Comentários: **{c.total_comments}** ({c.comment_ratio:.1f}%) · Branco: **{c.total_blanks}**",
            "",
        ]
    )
    if c.languages:
        lines.extend(
            [
                "| Linguagem | Arquivos | Código | Comentários | Branco | Total | % Código |",
                "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for lang in c.languages:
            pct = (lang.code / c.total_code * 100.0) if c.total_code > 0 else 0.0
            lines.append(
                f"| {lang.language} | {lang.files} | {lang.code} | {lang.comments} | {lang.blanks} | {lang.total} | {pct:.1f}% |"
            )

    lines.extend(
        [
            "",
            "## Débito Técnico",
            "",
            f"- **Total:** {c.total_debt} (`TODO`: {c.debt_counts.get('TODO', 0)} · `FIXME`: {c.debt_counts.get('FIXME', 0)} · `HACK`: {c.debt_counts.get('HACK', 0)})",
            "",
        ]
    )
    if c.debt_items:
        lines.extend(
            [
                "| Tipo | Localização | Trecho |",
                "| :---: | :--- | :--- |",
            ]
        )
        for item in c.debt_items[:30]:
            lines.append(
                f"| `{item.marker}` | `{_md_escape(item.file)}:{item.line}` | {_md_escape(item.text)} |"
            )
        if len(c.debt_items) > 30:
            lines.append(f"\n_... e mais {len(c.debt_items) - 30} ocorrência(s)._")

    lines.extend(["", "## Higiene e Segurança", ""])
    e = h.essentials
    lines.extend(
        [
            "| Verificação | Status |",
            "| :--- | :--- |",
            f"| Arquivos `.env` rastreados | {'✅ Nenhum' if not h.tracked_env_files else f'❌ {len(h.tracked_env_files)} encontrado(s)'} |",
            f"| Possíveis segredos hardcoded | {'✅ Nenhum' if not h.secret_findings else f'❌ {len(h.secret_findings)} encontrado(s)'} |",
            f"| Arquivos > {h.max_file_kb} KB | {'✅ Nenhum' if not h.large_files else f'⚠️ {len(h.large_files)} encontrado(s)'} |",
            f"| README | {'✅ Presente' if e.has_readme else '❌ Ausente'} |",
            f"| LICENSE | {'✅ Presente' if e.has_license else '❌ Ausente'} |",
            f"| .gitignore | {'✅ Presente' if e.has_gitignore else '❌ Ausente'} |",
            f"| Testes | {'✅ Presente' if e.has_tests else '❌ Ausente'} |",
            f"| CI/CD | {'✅ Configurado' if e.has_ci else 'ℹ️ Não detectado'} |",
        ]
    )

    if h.tracked_env_files:
        lines.extend(["", "### Arquivos `.env` Rastreados", ""])
        for env_path in h.tracked_env_files:
            lines.append(f"- `{env_path}`")

    if h.secret_findings:
        lines.extend(
            [
                "",
                "### Possíveis Segredos (mascarados)",
                "",
                "| Regra | Severidade | Localização | Valor Mascarado |",
                "| :--- | :---: | :--- | :--- |",
            ]
        )
        for sf in h.secret_findings:
            lines.append(
                f"| {_md_escape(sf.rule)} | `{sf.severity}` | `{_md_escape(sf.file)}:{sf.line}` | `{_md_escape(sf.snippet)}` |"
            )

    if h.large_files:
        lines.extend(
            [
                "",
                f"### Arquivos Acima de {h.max_file_kb} KB",
                "",
                "| Arquivo | Tamanho | Rastreado pelo Git |",
                "| :--- | ---: | :---: |",
            ]
        )
        for lf in h.large_files:
            lines.append(
                f"| `{_md_escape(lf.path)}` | {lf.size_kb:.1f} KB | {'Sim' if lf.tracked else 'Não'} |"
            )

    lines.extend(["", "## Recomendações Acionáveis", ""])
    if not h.recommendations:
        lines.append("✅ Nenhuma recomendação crítica no momento. Continue mantendo as boas práticas!")
    else:
        for idx, rec in enumerate(h.recommendations, start=1):
            lines.append(f"{idx}. {rec}")

    return "\n".join(lines) + "\n"


def format_html(report: ProjectReport) -> str:
    """Renderiza relatório HTML5 standalone com CSS inline e visualizações SVG/CSS."""
    h = report.hygiene
    g = report.git
    c = report.code
    e = h.essentials
    score_hex = _score_color_hex(h.total_score)

    radius = 58
    circumference = round(2 * math.pi * radius, 2)
    dash_offset = round(circumference * (1.0 - max(0, min(100, h.total_score)) / 100.0), 2)

    cat_rows = []
    for cat in h.categories:
        pct = round((cat.score / cat.max_score) * 100) if cat.max_score else 0
        bar_col = _score_color_hex(pct)
        cat_rows.append(
            f"""
            <div class="cat-card">
              <div class="cat-head">
                <span class="cat-name">{html.escape(cat.name)}</span>
                <span class="cat-val" style="color:{bar_col}">{cat.score}/{cat.max_score}</span>
              </div>
              <div class="progress-track">
                <div class="progress-fill" style="width:{pct}%;background:{bar_col}"></div>
              </div>
              <div class="cat-detail">{html.escape(cat.details)}</div>
            </div>"""
        )

    lang_rows = []
    for lang in c.languages:
        pct = (lang.code / c.total_code * 100.0) if c.total_code > 0 else 0.0
        lang_rows.append(
            f"<tr>"
            f"<td><strong>{html.escape(lang.language)}</strong></td>"
            f"<td class='num'>{lang.files}</td>"
            f"<td class='num'>{lang.code}</td>"
            f"<td class='num'>{lang.comments}</td>"
            f"<td class='num'>{lang.blanks}</td>"
            f"<td class='num'>{lang.total}</td>"
            f"<td class='num'>{pct:.1f}%</td>"
            f"</tr>"
        )
    if not lang_rows:
        lang_rows.append("<tr><td colspan='7' class='muted'>Nenhum arquivo de código detectado.</td></tr>")

    contrib_rows = []
    for person in g.contributors[:12]:
        contrib_rows.append(
            f"<tr>"
            f"<td>{html.escape(person.name)}</td>"
            f"<td class='muted'>{html.escape(person.email)}</td>"
            f"<td class='num'>{person.commits}</td>"
            f"<td class='num'>{person.percentage:.1f}%</td>"
            f"</tr>"
        )
    if not contrib_rows:
        contrib_rows.append("<tr><td colspan='4' class='muted'>Sem commits registrados.</td></tr>")

    weekday_max = max(g.weekday_distribution.values(), default=0)
    weekday_bars = []
    for label in WEEKDAY_LABELS:
        val = g.weekday_distribution.get(label, 0)
        pct = round((val / weekday_max) * 100) if weekday_max > 0 else 0
        weekday_bars.append(
            f"""
            <div class="bar-row">
              <span class="bar-label">{label}</span>
              <div class="bar-bg"><div class="bar-fill" style="width:{pct}%"></div></div>
              <span class="bar-num">{val}</span>
            </div>"""
        )

    daily_peak = max((cnt for _d, cnt in g.daily_heatmap), default=0)
    heat_cells = []
    for day_iso, cnt in g.daily_heatmap:
        lvl = _heat_level(cnt, daily_peak)
        heat_cells.append(
            f'<div class="heat-cell lvl-{lvl}" title="{html.escape(day_iso)}: {cnt} commit(s)"></div>'
        )
    heatmap_html = "".join(heat_cells) if heat_cells else '<span class="muted">Sem dados de atividade.</span>'

    debt_rows = []
    for item in c.debt_items[:40]:
        badge_cls = "badge-warn" if item.marker == "TODO" else "badge-danger"
        debt_rows.append(
            f"<tr>"
            f"<td><span class='badge {badge_cls}'>{html.escape(item.marker)}</span></td>"
            f"<td class='mono'>{html.escape(item.file)}:{item.line}</td>"
            f"<td>{html.escape(item.text)}</td>"
            f"</tr>"
        )
    if not debt_rows:
        debt_rows.append("<tr><td colspan='3' class='ok'>Nenhum marcador TODO/FIXME/HACK encontrado.</td></tr>")

    sec_items = []
    for env_path in h.tracked_env_files:
        sec_items.append(
            f"<li><span class='badge badge-danger'>.ENV</span> "
            f"<span class='mono'>{html.escape(env_path)}</span> rastreado pelo Git</li>"
        )
    for sf in h.secret_findings:
        sec_items.append(
            f"<li><span class='badge badge-danger'>{html.escape(sf.rule)}</span> "
            f"<span class='mono'>{html.escape(sf.file)}:{sf.line}</span> → "
            f"<code>{html.escape(sf.snippet)}</code></li>"
        )
    for lf in h.large_files:
        flag = "rastreado" if lf.tracked else "local"
        sec_items.append(
            f"<li><span class='badge badge-warn'>GRANDE</span> "
            f"<span class='mono'>{html.escape(lf.path)}</span> — {lf.size_kb:.1f} KB ({flag})</li>"
        )
    if not sec_items:
        sec_items.append("<li class='ok'>Nenhum problema de segurança ou arquivo acima do limite encontrado.</li>")

    def _pill(label: str, present: bool) -> str:
        cls = "pill-ok" if present else "pill-miss"
        icon = "✓" if present else "✗"
        return f'<span class="pill {cls}">{icon} {html.escape(label)}</span>'

    rec_items = (
        "".join(f"<li>{html.escape(rec)}</li>" for rec in h.recommendations)
        if h.recommendations
        else "<li class='ok'>Nenhuma ação corretiva prioritária encontrada.</li>"
    )

    last_commit_html = (
        f"<div class='muted mono'>Último commit: {html.escape(g.last_commit.sha)} · "
        f"{html.escape(g.last_commit.author)} · {html.escape(g.last_commit.date)} — "
        f"{html.escape(g.last_commit.subject)}</div>"
        if g.last_commit
        else "<div class='muted'>Nenhum commit disponível.</div>"
    )

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>DevPulse Report — {html.escape(report.project_name)}</title>
  <style>
    :root {{
      --bg: #0f172a;
      --surface: #1e293b;
      --surface-alt: #162032;
      --border: #334155;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --green: #22c55e;
      --amber: #f59e0b;
      --red: #ef4444;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
      padding: 2rem 1rem 3rem;
    }}
    .container {{ max-width: 1120px; margin: 0 auto; }}
    header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 1rem;
      margin-bottom: 1.75rem;
      padding-bottom: 1rem;
      border-bottom: 1px solid var(--border);
    }}
    h1 {{ font-size: 1.75rem; letter-spacing: -0.02em; }}
    h1 span {{ color: var(--accent); }}
    h2 {{ font-size: 1.15rem; margin-bottom: 1rem; color: #e2e8f0; }}
    .subtitle {{ color: var(--muted); font-size: 0.9rem; }}
    .hero {{
      display: grid;
      grid-template-columns: 240px 1fr;
      gap: 1.25rem;
      margin-bottom: 1.5rem;
    }}
    @media (max-width: 780px) {{
      .hero {{ grid-template-columns: 1fr; }}
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 1.25rem;
      margin-bottom: 1.25rem;
    }}
    .gauge-card {{
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      text-align: center;
      margin-bottom: 0;
    }}
    .gauge-wrap {{ position: relative; width: 144px; height: 144px; }}
    .gauge-center {{
      position: absolute;
      inset: 0;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
    }}
    .gauge-score {{ font-size: 2.2rem; font-weight: 800; line-height: 1; }}
    .gauge-grade {{ font-size: 0.85rem; color: var(--muted); margin-top: 0.25rem; }}
    .cat-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 0.9rem;
    }}
    @media (max-width: 640px) {{
      .cat-grid {{ grid-template-columns: 1fr; }}
    }}
    .cat-card {{
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 0.9rem;
    }}
    .cat-head {{ display: flex; justify-content: space-between; font-weight: 600; margin-bottom: 0.45rem; }}
    .progress-track {{
      height: 8px;
      background: #0b1220;
      border-radius: 999px;
      overflow: hidden;
      margin-bottom: 0.45rem;
    }}
    .progress-fill {{ height: 100%; border-radius: 999px; }}
    .cat-detail {{ font-size: 0.82rem; color: var(--muted); }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      gap: 0.9rem;
      margin-bottom: 1.25rem;
    }}
    .kpi {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 0.95rem 1rem;
    }}
    .kpi-label {{ font-size: 0.78rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }}
    .kpi-value {{ font-size: 1.45rem; font-weight: 700; margin-top: 0.2rem; }}
    .two-col {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 1.25rem;
    }}
    @media (max-width: 820px) {{
      .two-col {{ grid-template-columns: 1fr; }}
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
    th, td {{
      padding: 0.55rem 0.65rem;
      border-bottom: 1px solid var(--border);
      text-align: left;
      vertical-align: top;
    }}
    th {{ color: var(--muted); font-weight: 600; font-size: 0.78rem; text-transform: uppercase; }}
    td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 0.84rem; }}
    .muted {{ color: var(--muted); }}
    .ok {{ color: var(--green); }}
    .bar-row {{ display: flex; align-items: center; gap: 0.6rem; margin: 0.35rem 0; font-size: 0.85rem; }}
    .bar-label {{ width: 32px; color: var(--muted); }}
    .bar-bg {{ flex: 1; height: 10px; background: #0b1220; border-radius: 999px; overflow: hidden; }}
    .bar-fill {{ height: 100%; background: linear-gradient(90deg, #0284c7, #38bdf8); border-radius: 999px; }}
    .bar-num {{ width: 30px; text-align: right; color: var(--muted); font-variant-numeric: tabular-nums; }}
    .heat-grid {{
      display: grid;
      grid-template-columns: repeat(12, minmax(14px, 1fr));
      gap: 4px;
      margin-top: 0.6rem;
    }}
    .heat-cell {{ aspect-ratio: 1; border-radius: 3px; background: #0b1220; border: 1px solid #1e293b; }}
    .lvl-0 {{ background: #132033; }}
    .lvl-1 {{ background: #064e3b; }}
    .lvl-2 {{ background: #047857; }}
    .lvl-3 {{ background: #10b981; }}
    .lvl-4 {{ background: #34d399; }}
    .badge {{
      display: inline-block;
      padding: 0.12rem 0.45rem;
      border-radius: 6px;
      font-size: 0.72rem;
      font-weight: 700;
      letter-spacing: 0.03em;
    }}
    .badge-warn {{ background: rgba(245, 158, 11, 0.2); color: #fcd34d; }}
    .badge-danger {{ background: rgba(239, 68, 68, 0.2); color: #fca5a5; }}
    .pills {{ display: flex; flex-wrap: wrap; gap: 0.5rem; margin-bottom: 1rem; }}
    .pill {{
      padding: 0.28rem 0.7rem;
      border-radius: 999px;
      font-size: 0.82rem;
      font-weight: 600;
    }}
    .pill-ok {{ background: rgba(34, 197, 94, 0.16); color: #86efac; border: 1px solid rgba(34, 197, 94, 0.35); }}
    .pill-miss {{ background: rgba(239, 68, 68, 0.16); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.35); }}
    ul.clean-list {{ padding-left: 1.25rem; display: grid; gap: 0.45rem; font-size: 0.92rem; }}
    footer {{ text-align: center; color: var(--muted); font-size: 0.8rem; margin-top: 2rem; }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>DevPulse <span>{html.escape(report.project_name)}</span></h1>
        <div class="subtitle">Caminho: <span class="mono">{html.escape(report.target_path)}</span> · Janela: {report.window_days} dias · Limite: {report.max_file_kb} KB</div>
      </div>
      <div class="subtitle">Gerado em {html.escape(report.generated_at)}</div>
    </header>

    <section class="hero">
      <div class="card gauge-card">
        <div class="gauge-wrap">
          <svg width="144" height="144" viewBox="0 0 144 144">
            <circle cx="72" cy="72" r="{radius}" fill="none" stroke="#0b1220" stroke-width="12" />
            <circle cx="72" cy="72" r="{radius}" fill="none" stroke="{score_hex}" stroke-width="12"
              stroke-linecap="round"
              stroke-dasharray="{circumference}"
              stroke-dashoffset="{dash_offset}"
              transform="rotate(-90 72 72)" />
          </svg>
          <div class="gauge-center">
            <div class="gauge-score" style="color:{score_hex}">{h.total_score}</div>
            <div class="gauge-grade">Conceito {html.escape(h.grade)}</div>
          </div>
        </div>
        <div style="margin-top:0.75rem;font-weight:600">{html.escape(h.status_label)}</div>
      </div>
      <div class="card" style="margin-bottom:0">
        <h2>Detalhamento da Pontuação</h2>
        <div class="cat-grid">
          {"".join(cat_rows)}
        </div>
      </div>
    </section>

    <section class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Commits Totais</div><div class="kpi-value">{g.total_commits}</div></div>
      <div class="kpi"><div class="kpi-label">Commits (30d)</div><div class="kpi-value">{g.commits_30d}</div></div>
      <div class="kpi"><div class="kpi-label">Velocidade / Sem.</div><div class="kpi-value">{g.weekly_velocity:.2f}</div></div>
      <div class="kpi"><div class="kpi-label">Linhas de Código</div><div class="kpi-value">{c.total_code}</div></div>
      <div class="kpi"><div class="kpi-label">Comentários</div><div class="kpi-value">{c.comment_ratio:.1f}%</div></div>
      <div class="kpi"><div class="kpi-label">Débito Técnico</div><div class="kpi-value">{c.total_debt}</div></div>
    </section>

    <section class="two-col">
      <div class="card">
        <h2>Atividade por Dia da Semana</h2>
        {"".join(weekday_bars)}
        <div style="margin-top:1rem">{last_commit_html}</div>
      </div>
      <div class="card">
        <h2>Mapa de Atividade Diária</h2>
        <div class="subtitle">Cada bloco representa 1 dia na janela recente ({len(g.daily_heatmap)} dias).</div>
        <div class="heat-grid">{heatmap_html}</div>
      </div>
    </section>

    <section class="two-col">
      <div class="card">
        <h2>Contribuidores</h2>
        <table>
          <thead><tr><th>Autor</th><th>Email</th><th class="num">Commits</th><th class="num">%</th></tr></thead>
          <tbody>{"".join(contrib_rows)}</tbody>
        </table>
      </div>
      <div class="card">
        <h2>Linguagens</h2>
        <table>
          <thead><tr><th>Linguagem</th><th class="num">Arq.</th><th class="num">Código</th><th class="num">Coment.</th><th class="num">Branco</th><th class="num">Total</th><th class="num">%</th></tr></thead>
          <tbody>{"".join(lang_rows)}</tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <h2>Higiene & Segurança</h2>
      <div class="pills">
        {_pill("README", e.has_readme)}
        {_pill("LICENSE", e.has_license)}
        {_pill(".gitignore", e.has_gitignore)}
        {_pill("Testes", e.has_tests)}
        {_pill("CI/CD", e.has_ci)}
      </div>
      <ul class="clean-list">{"".join(sec_items)}</ul>
    </section>

    <section class="card">
      <h2>Débito Técnico (TODO: {c.debt_counts.get('TODO', 0)} · FIXME: {c.debt_counts.get('FIXME', 0)} · HACK: {c.debt_counts.get('HACK', 0)})</h2>
      <table>
        <thead><tr><th>Tipo</th><th>Localização</th><th>Trecho</th></tr></thead>
        <tbody>{"".join(debt_rows)}</tbody>
      </table>
    </section>

    <section class="card">
      <h2>Recomendações Acionáveis</h2>
      <ul class="clean-list">{rec_items}</ul>
    </section>

    <footer>Relatório standalone gerado por <strong>devpulse-cli</strong> · Zero dependências externas.</footer>
  </div>
</body>
</html>
"""


def render_report(
    report: ProjectReport,
    fmt: str = "terminal",
    no_color: bool = False,
) -> str:
    """Despacha a renderização para o formato solicitado."""
    normalized = fmt.lower().strip()
    if normalized == "terminal":
        return format_terminal(report, no_color=no_color)
    if normalized in ("md", "markdown"):
        return format_markdown(report)
    if normalized == "html":
        return format_html(report)
    raise ValueError(f"Formato inválido: {fmt!r}. Use 'terminal', 'md' ou 'html'.")
