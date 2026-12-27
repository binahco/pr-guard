"""El texto del comentario. Nunca incluye el valor encontrado."""

from __future__ import annotations

from secure_base import redact

from .scan import LABELS, Hit

MARKER = "<!-- pr-guard -->"
MAX_ROWS = 50
_LIMITS = "No detecta secretos sin un nombre o formato reconocible."


def _code(path: str) -> str:
    """Una ruta la escribe quien abre el PR: ni rompe la tabla ni arrastra un secreto."""
    clean = redact(path).text.replace("`", "'").replace("|", "/")
    return f"`{' '.join(clean.split())}`"


def _footer(commits: int, unreadable: list[str]) -> str:
    text = f"Se revisaron las líneas añadidas en el resultado y en {commits} commit(s). {_LIMITS}"
    if unreadable:
        names = ", ".join(_code(p) for p in unreadable[:10])
        text += f" Sin revisar, por ser binarios: {len(unreadable)} ({names})."
    return f"<sub>{text}</sub>"


def render(hits: list[Hit], *, commits: int, unreadable: list[str], note: str | None = None) -> str:
    rows = []
    for hit in hits[:MAX_ROWS]:
        state = "en el PR" if hit.commit is None else f"borrado después; sigue en el historial (commit {hit.commit})"
        rows.append(f"| {LABELS[hit.type]} | {_code(hit.path)} línea {hit.line} | {state} |")
    if len(hits) > MAX_ROWS:
        rows.append(f"| … | y {len(hits) - MAX_ROWS} más | |")
    parts = [
        MARKER,
        "### pr-guard: posibles secretos en este PR",
        f"Hallazgos: {len(hits)}. **Si alguno es real, revócalo:** ya está en GitHub y borrar la línea no basta.",
        "\n".join(["| Qué | Dónde | Estado |", "|---|---|---|", *rows]),
    ]
    if note:
        parts.append(f"> Sugerencia del modelo: {note}")
    parts.append(_footer(commits, unreadable))
    return "\n\n".join(parts)


def render_clean(*, commits: int, unreadable: list[str]) -> str:
    return "\n\n".join(
        [MARKER, "### pr-guard: ya no se detectan secretos en este PR", _footer(commits, unreadable)]
    )
