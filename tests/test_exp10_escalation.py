"""Exp 10 离线单元测试：验证失败门控自适应模型升阶与精确分模型账本计费（0 API）。"""

from __future__ import annotations

from types import SimpleNamespace

from src.evaluation.dag_llm_evaluator import MultiAgentDAGEvaluator
from src.evolution.engine import DEFAULT_MODEL_PRICING_USD_PER_1M


def compute_exact_ledger_usd(token_by_model: dict[str, list[int]]) -> float:
    total = 0.0
    for mid, pair in (token_by_model or {}).items():
        in_t, out_t = int(pair[0]), int(pair[1])
        p_in, p_out = DEFAULT_MODEL_PRICING_USD_PER_1M.get(mid, (0.40, 1.20))
        total += (in_t * p_in + out_t * p_out) / 1_000_000.0
    return total


def test_call_client_model_override_and_ledger() -> None:
    calls: list[dict] = []

    class DummyClient:
        def chat(self, messages, model=None, max_tokens=None, **kwargs):
            calls.append({"model": model, "max_tokens": max_tokens})
            return {"content": "ok", "input_tokens": 1000, "output_tokens": 500}

    ev = MultiAgentDAGEvaluator(
        f2p_evaluator=SimpleNamespace(tasks={}),
        retry_escalation_model_id="Qwen-Max",
    )
    node = SimpleNamespace(agent_id="fix_single", model_id="Qwen3-8B", max_tokens=1024)
    ledger: dict[str, list[int]] = {}
    ev._cur_token_ledger = ledger
    try:
        ev._call_client(DummyClient(), "p0", "t1", "wf1", node, 2000, model_override=None)
        ev._call_client(DummyClient(), "p1", "t1", "wf1", node, 2000, model_override="Qwen-Max")
    finally:
        ev._cur_token_ledger = None

    assert [c["model"] for c in calls] == ["Qwen3-8B", "Qwen-Max"]
    assert ledger == {"Qwen3-8B": [1000, 500], "Qwen-Max": [1000, 500]}

    # 精确校验混合梯队 USD：Qwen3-8B (0.14/0.28) + Qwen-Max (1.60/6.40)
    expected = (1000 * 0.14 + 500 * 0.28 + 1000 * 1.60 + 500 * 6.40) / 1_000_000.0
    assert abs(compute_exact_ledger_usd(ledger) - expected) < 1e-12


def test_progressive_escalation_schedule_indexing() -> None:
    ev = MultiAgentDAGEvaluator(
        f2p_evaluator=SimpleNamespace(tasks={}),
        retry_escalation_schedule=("DeepSeek-V4-Flash", "Qwen-Max"),
    )
    sched = ev.retry_escalation_schedule
    assert sched is not None
    picked = [sched[min(att - 1, len(sched) - 1)] for att in (1, 2, 3)]
    assert picked == ["DeepSeek-V4-Flash", "Qwen-Max", "Qwen-Max"]

