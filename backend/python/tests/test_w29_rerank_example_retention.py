"""Wave-29 Track 29A unit tests: rerank strong-example retention & PRODUCTION_LINE_OUTPUT_RANK scope."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from ai.config import default_config
from ai.matcher.decision import intent_text
from ai.orchestrator import Orchestrator


def _orch(rerank_scores, top_k=10):
    cfg = replace(default_config, rerank_pool_k=50, rerank_top_k=top_k)
    orch = Orchestrator(
        semantic_matcher=MagicMock(),
        classifier_matcher=MagicMock(),
        llm_matcher=MagicMock(),
        config=cfg,
    )
    orch.rerank_client = MagicMock()
    orch.rerank_client.scores = AsyncMock(return_value=rerank_scores)
    return orch


def _pool(size=12, target_idx=11, target_conf=0.92):
    items = []
    for i in range(size):
        code = f"INTENT_{i}"
        conf = target_conf if i == target_idx else 0.50 - i * 0.01
        items.append(SimpleNamespace(intentCode=code, confidence=conf))
    return items


@pytest.mark.asyncio
async def test_strong_example_hit_is_retained_without_displacing_top3():
    pool = _pool(size=12, target_idx=11, target_conf=0.92)
    by_code = {c.intentCode: {"intent_code": c.intentCode, "intent_name": c.intentCode, "description": ""} for c in pool}
    # Reranker puts INTENT_0..INTENT_9 first, INTENT_11 last
    scores = [10.0 - i for i in range(12)]
    orch = _orch(scores, top_k=10)
    retriever = MagicMock()
    retriever.match = AsyncMock(return_value=pool)
    timing = {}

    got = await orch._rerank_candidates("上周哪条线出得最多", "F006", "FACTORY", retriever, by_code, timing)

    assert len(got) == 10
    assert got[:3] == ["INTENT_0", "INTENT_1", "INTENT_2"]
    assert "INTENT_11" in got
    assert timing.get("rerankStrongRetained") == 1


@pytest.mark.asyncio
async def test_moderate_similarity_hit_is_not_forced_into_top_k():
    pool = _pool(size=12, target_idx=11, target_conf=0.72)
    by_code = {c.intentCode: {"intent_code": c.intentCode, "intent_name": c.intentCode, "description": ""} for c in pool}
    scores = [10.0 - i for i in range(12)]
    orch = _orch(scores, top_k=10)
    retriever = MagicMock()
    retriever.match = AsyncMock(return_value=pool)
    timing = {}

    got = await orch._rerank_candidates("某个模糊查询", "F006", "FACTORY", retriever, by_code, timing)

    assert len(got) == 10
    assert "INTENT_11" not in got
    assert "rerankStrongRetained" not in timing


def test_production_line_output_rank_scope_mentions_colloquial_phrase_and_negative_guard():
    row = {
        "intent_code": "PRODUCTION_LINE_OUTPUT_RANK",
        "intent_name": "实际产线产出排行",
        "description": "按实际开工排程所属产线排行",
        "factory_id": None,
    }
    text = intent_text(row)
    assert "哪条线出得最多" in text
    assert "不查排班或排产计划" in text
