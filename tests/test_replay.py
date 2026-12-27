from __future__ import annotations

from llm_client import ReplayProvider
from test_kit import EvalDataset, run

from pr_guard.narrate import DEFAULT_DATASET, ROOT, build_client, judge_for, load_prompt


def test_replay_dataset_en_verde(tmp_path) -> None:
    dataset = EvalDataset.from_jsonl(DEFAULT_DATASET)
    prompt_id, version, _ = load_prompt()
    assert (dataset.prompt_id, dataset.prompt_version) == (prompt_id, version)

    client = build_client(ReplayProvider(ROOT / "cassettes"), span_file=tmp_path / "s.jsonl")
    report = run(dataset, judge_for(client), mode="full", threshold=1.0)
    assert report.threshold_ok, report.model_dump()
    assert report.total == 3
