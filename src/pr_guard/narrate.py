"""El único LLM de pr-guard: una sugerencia sobre hallazgos ya decididos.

Al modelo no le llegan valores, rutas ni nombre del repo: tipo, clase de archivo y estado.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from pathlib import Path, PurePosixPath

import yaml
from cache_ratelimit import CachedProvider, RateLimiter, RealClock, ThrottledProvider
from llm_client import CompletionRequest, CompletionResult, LlmClient, Span
from pydantic import BaseModel, Field
from schema_validate import SchemaRegistry
from test_kit import EvalCase

from .scan import LABELS, Hit

DEFAULT_MODEL = "opencode/big-pickle"
SCHEMA_ID = "triage-note-v1"
PROMPT_ID = "secret-triage-generator"
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROMPT = ROOT / "prompts" / f"{PROMPT_ID}.md"
DEFAULT_DATASET = ROOT / "evals" / f"{PROMPT_ID}.jsonl"
SPANS = ROOT / "spans" / "pr-guard.jsonl"
TAGS = ["pr-guard", "week-27"]


class TriageNote(BaseModel):
    summary: str = Field(min_length=1, max_length=400)


def load_prompt(path: Path = DEFAULT_PROMPT) -> tuple[str, str, str]:
    _, frontmatter, body = path.read_text().split("---", 2)
    data = yaml.safe_load(frontmatter)
    return data["id"], data["version"], body.strip()


def render_prompt(prompt_id: str, prompt_version: str, variables: dict) -> list[dict]:
    _, _, body = load_prompt()
    system = body.split("## Sistema\n", 1)[1].split("## Usuario\n", 1)[0].strip()
    user = body.split("## Usuario\n", 1)[1].strip().format(facts=variables["facts"])
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _file_class(path: str) -> str:
    p = PurePosixPath(path.lower())
    if {"tests", "test", "fixtures"} & set(p.parts) or p.name.startswith("test_"):
        return "prueba"
    if p.suffix in (".md", ".rst", ".txt"):
        return "documentación"
    if p.name.startswith(".env") or p.suffix in (".yml", ".yaml", ".toml", ".json", ".ini", ".cfg"):
        return "configuración"
    return "código"


def facts_for(hits: list[Hit]) -> str:
    lines = [
        f"- tipo: {LABELS[h.type]}; archivo de {_file_class(h.path)}; "
        + ("en el resultado del PR" if h.commit is None else "solo en el historial")
        for h in hits[:30]
    ]
    return "\n".join([f"Hallazgos: {len(hits)}.", *lines])


def build_client(inner_provider, *, clock=None, span_file: Path = SPANS) -> LlmClient:
    clock = RealClock() if clock is None else clock
    provider = ThrottledProvider(
        CachedProvider(inner_provider, ttl_seconds=600.0, clock=clock),
        RateLimiter(rpm=60, burst=5, clock=clock),
    )
    registry = SchemaRegistry()
    registry.register(SCHEMA_ID, TriageNote)

    def emit(span: Span, _result) -> None:
        span_file.parent.mkdir(parents=True, exist_ok=True)
        with span_file.open("a") as handle:
            handle.write(span.as_jsonl() + "\n")

    return LlmClient(
        provider,
        consumer_repo="pr-guard",
        model_aliases={"fast": DEFAULT_MODEL},
        renderer=render_prompt,
        validator=registry.make_validator(SCHEMA_ID),
        emitter=emit,
    )


def _request(prompt_version: str, variables: dict) -> CompletionRequest:
    return CompletionRequest(
        prompt_id=PROMPT_ID,
        prompt_version=prompt_version,
        variables=variables,
        model_alias="fast",
        response_schema=SCHEMA_ID,
        tags=TAGS,
    )


def judge_for(client: LlmClient) -> Callable[[EvalCase], CompletionResult]:
    return lambda case: client.complete(_request(case.prompt_version, case.input))


def _plain(text: str) -> str:
    """La salida del modelo va a un comentario público: sin menciones, enlaces ni HTML."""
    text = re.sub(r"\S*(?:://|www\.)\S*", "", text)
    return " ".join(re.sub(r"[@<>\[\]`|]", "", text).split())


def suggest(client: LlmClient, hits: list[Hit]) -> str | None:
    """Si el modelo falla, el aviso sale igual, sin sugerencia."""
    try:
        result = client.complete(_request(load_prompt()[1], {"facts": facts_for(hits)}))
        if not result.validation.ok:
            raise ValueError("; ".join(result.validation.errors))
        return _plain(result.parsed.summary) or None
    except Exception as exc:  # noqa: BLE001 — un fallo del modelo no puede callar un secreto
        print(f"pr-guard: sin sugerencia del modelo ({type(exc).__name__})", file=sys.stderr)
        return None
