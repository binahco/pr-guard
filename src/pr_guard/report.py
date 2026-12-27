"""El texto del comentario."""

from __future__ import annotations

from secure_base import redact

from .review import Review

MARKER = "<!-- pr-guard -->"
MAX_ROWS = 50


def code(text: str) -> str:
    """Rutas y versiones las escribe quien abre el PR: ni rompen la tabla ni arrastran un secreto."""
    clean = redact(text).text.replace("`", "'").replace("|", "/")
    return f"`{' '.join(clean.split())}`"


def _cell(text: str) -> str:
    clean = redact(text).text.replace("`", "'").replace("|", "/").replace("<", "‹").replace("@", "(a)")
    return " ".join(clean.split())


def _footer(review: Review) -> str:
    return (
        f"<sub>Revisados {review.prompts} prompt(s) y {review.datasets} dataset(s). "
        "No comprueba que las respuestas grabadas sean correctas: hay que leerlas.</sub>"
    )


def render(review: Review, notes: list[tuple[str, str]]) -> str:
    rows = [f"| {code(i.path)} | {_cell(i.message)} |" for i in review.issues[:MAX_ROWS]]
    if len(review.issues) > MAX_ROWS:
        rows.append(f"| … | y {len(review.issues) - MAX_ROWS} más |")
    parts = [
        MARKER,
        "### pr-guard: revisa estos cambios de prompts",
        "\n".join(["| Archivo | Qué pasa |", "|---|---|", *rows]),
        *[f"> Qué cambia en {code(path)}, según el modelo: {note}" for path, note in notes],
        _footer(review),
    ]
    return "\n\n".join(parts)


def render_clean(review: Review) -> str:
    return "\n\n".join([MARKER, "### pr-guard: los cambios de prompts ya cumplen las reglas", _footer(review)])
