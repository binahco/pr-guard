"""De un PR a sus hallazgos: qué leer y qué regla aplicar."""

from __future__ import annotations

from gh_app import ChangedFile, GitHubClient, PullFiles, PullRequestRef
from pydantic import BaseModel

from .rules import Issue, check_dataset, check_prompt, dataset_path, is_dataset, is_prompt, parse_prompt


class Rewrite(BaseModel):
    """Un prompt cuyo texto cambió, para que el modelo lo resuma."""

    path: str
    before: str
    after: str


class Review(BaseModel):
    issues: list[Issue]
    rewrites: list[Rewrite]
    prompts: int
    datasets: int


def _cassettes_touched(files: list[ChangedFile]) -> bool:
    return any("cassettes" in f.path.split("/")[:-1] and f.status != "removed" for f in files)


def inspect(ref: PullRequestRef, pull: PullFiles, github: GitHubClient) -> Review:
    def before(f: ChangedFile) -> str | None:
        return None if f.status == "added" else github.file_text(ref, f.previous_path or f.path, pull.base_sha)

    issues: list[Issue] = []
    rewrites: list[Rewrite] = []
    touched = _cassettes_touched(pull.files)
    prompts = datasets = 0
    for f in pull.files:
        if is_prompt(f.path) and f.status != "removed":
            prompts += 1
            old, new = before(f), github.file_text(ref, f.path, pull.head_sha)
            if new is None:
                issues.append(Issue(path=f.path, message="no se pudo leer"))
                continue
            parsed = parse_prompt(new)
            data = github.file_text(ref, dataset_path(f.path, parsed.eval), pull.head_sha) if parsed else None
            issues += check_prompt(f.path, old, new, data, cassettes_touched=touched)
            previous = parse_prompt(old) if old is not None else None
            if parsed and previous and parsed.body != previous.body:
                rewrites.append(Rewrite(path=f.path, before=previous.body, after=parsed.body))
        elif is_dataset(f.path) or (f.previous_path and is_dataset(f.previous_path)):
            datasets += 1
            new = None if f.status == "removed" else github.file_text(ref, f.path, pull.head_sha)
            old = github.file_text(ref, f.previous_path or f.path, pull.base_sha) if f.status != "added" else None
            issues += check_dataset(f.path, old, new)
    return Review(issues=issues, rewrites=rewrites, prompts=prompts, datasets=datasets)
