"""CLI de pr-guard. Sin `--post` no escribe nada en GitHub."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys

from gh_app import GitHubClient, GitHubError, PullRequestRef
from llm_client import LlmClient, ReplayProvider
from llm_client.providers.opencode_cli import OpenCodeCLI
from test_kit import EvalDataset, run

from .narrate import DEFAULT_DATASET, DEFAULT_MODEL, MAX_NOTES, ROOT, build_client, judge_for, summarize
from .report import MARKER, render, render_clean
from .review import inspect


def review(ref: PullRequestRef, github: GitHubClient, llm: LlmClient, *, post: bool) -> tuple[int, str]:
    """(código de salida, texto para la terminal). 0 sin hallazgos, 1 con hallazgos."""
    found = inspect(ref, github.pull_files(ref), github)
    if found.issues:
        notes = [(r.path, note) for r in found.rewrites[:MAX_NOTES] if (note := summarize(llm, r))]
        body = render(found, notes)
        if not post:
            return 1, f"{body}\n\n(ensayo: no se publicó nada; añade --post)"
        url = github.upsert_comment(ref, body, marker=MARKER)
        return 1, f"{len(found.issues)} hallazgo(s); comentario en {url}"
    text = f"{ref}: sin hallazgos en {found.prompts} prompt(s) y {found.datasets} dataset(s)"
    # Solo se comenta un PR limpio para corregir un aviso anterior.
    if post and github.find_comment(ref, MARKER) is not None:
        url = github.upsert_comment(ref, render_clean(found), marker=MARKER)
        text += f"; comentario anterior actualizado en {url}"
    return 0, text


def _token() -> str:
    if token := os.environ.get("GITHUB_TOKEN"):
        return token
    try:
        return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit("pr-guard: define GITHUB_TOKEN o inicia sesión con `gh auth login`") from None


def _evaluate(provider) -> tuple[int, int, bool]:
    report = run(EvalDataset.from_jsonl(DEFAULT_DATASET), judge_for(build_client(provider)), mode="full", threshold=1.0)
    return report.passed, report.total, report.threshold_ok


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="pr-guard: revisa los cambios de prompts de un pull request.")
    sub = parser.add_subparsers(dest="command", required=True)
    review_cmd = sub.add_parser("review", help="revisa un PR")
    review_cmd.add_argument("pr", help="owner/repo#N o la URL del PR")
    review_cmd.add_argument("--post", action="store_true", help="publica o actualiza el comentario en el PR")
    sub.add_parser("record", help="graba los cassettes con el modelo real")
    sub.add_parser("replay-check", help="evalúa sin modelo")
    args = parser.parse_args(argv)

    if args.command != "review":
        recording = args.command == "record"
        inner = OpenCodeCLI(DEFAULT_MODEL) if recording else None
        passed, total, ok = _evaluate(ReplayProvider(ROOT / "cassettes", record=recording, inner=inner))
        print(f"{args.command}: pass={passed}/{total}")
        raise SystemExit(0 if ok else 1)

    try:
        ref = PullRequestRef.parse(args.pr)
    except ValueError as exc:
        parser.error(str(exc))
    try:
        code, text = review(ref, GitHubClient(_token()), build_client(OpenCodeCLI(DEFAULT_MODEL)), post=args.post)
    except GitHubError as exc:
        print(f"pr-guard: no se pudo revisar, no lo des por limpio: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    print(text)
    raise SystemExit(code)
