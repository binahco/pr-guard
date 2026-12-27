"""Las reglas de la flota para un cambio de prompt. Lo decide el código, nunca el modelo.

Salen de `docs/runbooks/re-baseline.md` del core.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import PurePosixPath

import yaml
from pydantic import BaseModel

PROMPT_SUFFIXES = (".md", ".txt", ".jinja", ".j2")
FRONTMATTER_KEYS = ("id", "version", "schema", "eval")


class Issue(BaseModel):
    path: str
    message: str


class Prompt(BaseModel):
    version: str
    eval: str
    body: str


def is_prompt(path: str) -> bool:
    p = PurePosixPath(path)
    return "prompts" in p.parts[:-1] and p.suffix in PROMPT_SUFFIXES


def is_dataset(path: str) -> bool:
    p = PurePosixPath(path)
    return "evals" in p.parts[:-1] and p.suffix == ".jsonl"


def dataset_path(prompt_path: str, eval_ref: str) -> str:
    """`eval:` es relativo a la raíz del proyecto, la carpeta que contiene `prompts/`."""
    parts = PurePosixPath(prompt_path).parts
    return str(PurePosixPath(*parts[: parts.index("prompts")], eval_ref))


def parse_prompt(text: str) -> Prompt | None:
    pieces = text.split("---", 2)
    if len(pieces) != 3 or pieces[0].strip():
        return None
    try:
        data = yaml.safe_load(pieces[1])
    except yaml.YAMLError:
        return None
    if not isinstance(data, dict) or any(key not in data for key in FRONTMATTER_KEYS):
        return None
    body = "\n".join(line.rstrip() for line in pieces[2].strip().splitlines())
    return Prompt(version=str(data["version"]), eval=str(data["eval"]), body=body)


def _cases(text: str) -> list[dict] | None:
    try:
        cases = [json.loads(line) for line in text.split("\n") if line.strip()]
    except json.JSONDecodeError:
        return None
    return cases if all(isinstance(c, dict) for c in cases) else None


def _demands(cases: list[dict]) -> Counter:
    """Lo que cada caso exige; la nota es un comentario y no cuenta."""
    demands: Counter = Counter()
    for case in cases:
        criteria = case.get("criteria")
        rest = {k: v for k, v in criteria.items() if k != "note"} if isinstance(criteria, dict) else criteria
        demands[json.dumps([rest, case.get("expected")], sort_keys=True)] += 1
    return demands


def check_prompt(
    path: str, before: str | None, after: str, dataset: str | None, *, cassettes_touched: bool
) -> list[Issue]:
    """`before` es `None` si el prompt es nuevo; `dataset`, si no existe en el PR."""
    new = parse_prompt(after)
    if new is None:
        return [Issue(path=path, message=f"frontmatter ilegible o sin {', '.join(FRONTMATTER_KEYS)}")]
    old = parse_prompt(before) if before is not None else None
    text_changed = old is None or old.body != new.body
    found: list[str] = []
    if old is not None and text_changed and old.version == new.version:
        found.append(f"el texto cambió y la versión sigue en {new.version}")
    cases = _cases(dataset) if dataset is not None else None
    if not cases:
        found.append(f"no hay casos de prueba legibles en {dataset_path(path, new.eval)}")
    else:
        stale = sorted({str(c.get("prompt_version")) for c in cases} - {new.version})
        if stale:
            found.append(f"los casos de prueba son de la versión {', '.join(stale)} y el prompt es {new.version}")
    if text_changed and not cassettes_touched:
        found.append("no se regrabaron respuestas: nada nuevo en cassettes/")
    return [Issue(path=path, message=message) for message in found]


def check_dataset(path: str, before: str | None, after: str | None) -> list[Issue]:
    """Un dataset que exige menos que antes es la forma fácil de pasar un cambio malo."""
    old = _cases(before) if before is not None else None
    if not old:
        return []
    if after is None:
        return [Issue(path=path, message=f"se borró el dataset ({len(old)} caso(s))")]
    new = _cases(after)
    if new is None:
        return [Issue(path=path, message="el dataset ya no es JSON válido por líneas")]
    found: list[str] = []
    if len(new) < len(old):
        found.append(f"pasó de {len(old)} a {len(new)} casos")
    if dropped := sum((_demands(old) - _demands(new)).values()):
        found.append(f"{dropped} exigencia(s) de antes ya no están")
    return [Issue(path=path, message=message) for message in found]
