"""真实逐调用账单核算、Prompt 缓存折扣计量与「离线搜索 vs 在线部署」盈亏平衡分析模块（大创核心主线 Pillar 3）。

设计目标（严格零改动 src/interfaces/schema.py）：
1. 完整解析供应商真实返回 usage（含 OpenAI/DashScope `prompt_tokens_details.cached_tokens`、
   DeepSeek `prompt_cache_hit_tokens`、Anthropic/网关 `cache_read_input_tokens` /
   `cache_creation_input_tokens` 以及 `completion_tokens_details.reasoning_tokens`）；
2. 按模型官方阶梯单价与缓存命中折扣率计算逐调用双口径账单：
   - `raw_usd`（无缓存折扣估算口径）
   - `billed_usd`（含真实缓存命中折扣的实际计费口径）
   - `cache_savings_usd`（缓存实际省费）；
3. 严格按生命周期阶段分账：`offline_search`（离线演化搜索/冒烟/前沿发现一次性成本）与
   `online_deploy`（在线推理部署单题边际成本）；
4. 计算精确盈亏平衡部署题数 `N* = ceil(C_search / (c_base - c_evo))`、单修复成本盈亏平衡点、
   摊销总成本曲线与配对 Bootstrap 95% 置信区间，并导出 SVG 图表。
"""
from __future__ import annotations

import json
import math
import random
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Literal, Mapping, Optional, Sequence, Tuple

BillingPhase = Literal["offline_search", "online_deploy", "smoke_eval", "validation"]


@dataclass(frozen=True)
class ProviderPricingRate:
    """单个模型的每百万 Token 计费单价（USD / 1M tokens）。"""

    model_id: str
    input_usd_per_1m: float
    cached_input_usd_per_1m: float
    output_usd_per_1m: float
    cache_creation_usd_per_1m: Optional[float] = None
    provider: str = "dashscope"
    pricing_note: str = ""

    @property
    def cache_discount_ratio(self) -> float:
        """缓存命中单价 / 未命中输入单价（越小折扣越强，例如 0.2 表示 2 折 / 省 80%）。"""
        if self.input_usd_per_1m <= 0:
            return 1.0
        return self.cached_input_usd_per_1m / self.input_usd_per_1m

    @property
    def effective_cache_creation_per_1m(self) -> float:
        if self.cache_creation_usd_per_1m is not None:
            return float(self.cache_creation_usd_per_1m)
        return float(self.input_usd_per_1m)


# 官方单价表（USD / 1M tokens）：
# - 与 src/evolution/engine.py DEFAULT_MODEL_PRICING_USD_PER_1M 保持主输入/输出口径一致；
# - DashScope 隐式/显式 Prompt Cache 命中默认按输入单价 0.2x（2 折，省 80%）计费；
# - DeepSeek 缓存命中按 0.2x（历史统一口径；也可按官方 0.1x 覆盖）。
DEFAULT_PROVIDER_PRICING: Dict[str, ProviderPricingRate] = {
    "deepseek-v4.1-flash": ProviderPricingRate(
        model_id="deepseek-v4.1-flash",
        input_usd_per_1m=0.14,
        cached_input_usd_per_1m=0.028,
        output_usd_per_1m=0.28,
        provider="dashscope",
        pricing_note="DashScope compatible-mode lightweight tier; implicit cache hit 0.2x",
    ),
    "deepseek-v4-pro": ProviderPricingRate(
        model_id="deepseek-v4-pro",
        input_usd_per_1m=0.80,
        cached_input_usd_per_1m=0.16,
        output_usd_per_1m=2.40,
        provider="dashscope",
        pricing_note="DashScope compatible-mode strong reasoning/coding tier; implicit cache hit 0.2x",
    ),
    "qwen3.8-max": ProviderPricingRate(
        model_id="qwen3.8-max",
        input_usd_per_1m=1.60,
        cached_input_usd_per_1m=0.32,
        output_usd_per_1m=6.40,
        provider="dashscope",
        pricing_note="DashScope flagship max tier; implicit cache hit 0.2x",
    ),
    "qwen-plus": ProviderPricingRate(
        model_id="qwen-plus",
        input_usd_per_1m=0.40,
        cached_input_usd_per_1m=0.08,
        output_usd_per_1m=1.20,
        provider="dashscope",
        pricing_note="DashScope qwen-plus; implicit cache hit 0.2x",
    ),
    "qwen-max": ProviderPricingRate(
        model_id="qwen-max",
        input_usd_per_1m=1.60,
        cached_input_usd_per_1m=0.32,
        output_usd_per_1m=6.40,
        provider="dashscope",
        pricing_note="DashScope qwen-max; implicit cache hit 0.2x",
    ),
    "qwen3-coder-plus": ProviderPricingRate(
        model_id="qwen3-coder-plus",
        input_usd_per_1m=0.50,
        cached_input_usd_per_1m=0.10,
        output_usd_per_1m=2.00,
        provider="dashscope",
        pricing_note="DashScope qwen3-coder-plus; implicit cache hit 0.2x",
    ),
    "qwen3-coder-flash": ProviderPricingRate(
        model_id="qwen3-coder-flash",
        input_usd_per_1m=0.30,
        cached_input_usd_per_1m=0.06,
        output_usd_per_1m=1.50,
        provider="dashscope",
        pricing_note="DashScope qwen3-coder-flash standard list tariff; implicit cache hit 0.2x",
    ),
    "qwen-turbo": ProviderPricingRate(
        model_id="qwen-turbo",
        input_usd_per_1m=0.05,
        cached_input_usd_per_1m=0.01,
        output_usd_per_1m=0.20,
        provider="dashscope",
        pricing_note="DashScope qwen-turbo; implicit cache hit 0.2x",
    ),
    "Qwen3-8B": ProviderPricingRate(
        model_id="Qwen3-8B",
        input_usd_per_1m=0.14,
        cached_input_usd_per_1m=0.028,
        output_usd_per_1m=0.28,
        provider="dashscope",
        pricing_note="Logical alias mapped to lightweight tier",
    ),
    "DeepSeek-V4-Flash": ProviderPricingRate(
        model_id="DeepSeek-V4-Flash",
        input_usd_per_1m=0.40,
        cached_input_usd_per_1m=0.08,
        output_usd_per_1m=1.20,
        provider="dashscope",
        pricing_note="Logical alias mapped to mid tier (qwen-plus)",
    ),
    "Qwen-Max": ProviderPricingRate(
        model_id="Qwen-Max",
        input_usd_per_1m=1.60,
        cached_input_usd_per_1m=0.32,
        output_usd_per_1m=6.40,
        provider="dashscope",
        pricing_note="Logical alias mapped to flagship tier (qwen-max)",
    ),
}


@dataclass(frozen=True)
class ParsedProviderUsage:
    """从原始 LLM HTTP 响应解析出的标准化 Token 明细。"""

    input_tokens: int
    output_tokens: int
    cached_input_tokens: int
    cache_creation_input_tokens: int
    uncached_input_tokens: int
    reasoning_tokens: int
    provider_model: str = ""
    request_id: str = ""
    has_provider_cache_field: bool = False

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @property
    def cache_hit_rate(self) -> float:
        if self.input_tokens <= 0:
            return 0.0
        return self.cached_input_tokens / self.input_tokens


def parse_provider_usage(response_data: Mapping[str, Any]) -> ParsedProviderUsage:
    """兼容 OpenAI / DashScope / DeepSeek / Anthropic 网关的真实 usage 解析器。"""
    usage = response_data.get("usage")
    if not isinstance(usage, Mapping):
        usage = {}

    prompt_tokens = int(
        usage.get("prompt_tokens")
        or usage.get("input_tokens")
        or 0
    )
    completion_tokens = int(
        usage.get("completion_tokens")
        or usage.get("output_tokens")
        or 0
    )

    prompt_details = usage.get("prompt_tokens_details")
    if not isinstance(prompt_details, Mapping):
        prompt_details = {}
    completion_details = usage.get("completion_tokens_details")
    if not isinstance(completion_details, Mapping):
        completion_details = {}

    has_cache_field = False
    cached_tokens = 0
    if "cached_tokens" in prompt_details and prompt_details.get("cached_tokens") is not None:
        cached_tokens = int(prompt_details.get("cached_tokens") or 0)
        has_cache_field = True
    elif "prompt_cache_hit_tokens" in usage and usage.get("prompt_cache_hit_tokens") is not None:
        cached_tokens = int(usage.get("prompt_cache_hit_tokens") or 0)
        has_cache_field = True
    elif "cache_read_input_tokens" in usage and usage.get("cache_read_input_tokens") is not None:
        cached_tokens = int(usage.get("cache_read_input_tokens") or 0)
        has_cache_field = True

    cache_creation_tokens = 0
    if "cache_creation_input_tokens" in prompt_details and prompt_details.get("cache_creation_input_tokens") is not None:
        cache_creation_tokens = int(prompt_details.get("cache_creation_input_tokens") or 0)
        has_cache_field = True
    elif "cache_creation_input_tokens" in usage and usage.get("cache_creation_input_tokens") is not None:
        cache_creation_tokens = int(usage.get("cache_creation_input_tokens") or 0)
        has_cache_field = True

    cached_tokens = max(0, min(cached_tokens, prompt_tokens))
    cache_creation_tokens = max(0, min(cache_creation_tokens, max(0, prompt_tokens - cached_tokens)))
    uncached_tokens = max(0, prompt_tokens - cached_tokens - cache_creation_tokens)

    reasoning_tokens = int(
        completion_details.get("reasoning_tokens")
        or usage.get("reasoning_tokens")
        or 0
    )
    reasoning_tokens = max(0, reasoning_tokens)

    return ParsedProviderUsage(
        input_tokens=max(0, prompt_tokens),
        output_tokens=max(0, completion_tokens),
        cached_input_tokens=cached_tokens,
        cache_creation_input_tokens=cache_creation_tokens,
        uncached_input_tokens=uncached_tokens,
        reasoning_tokens=reasoning_tokens,
        provider_model=str(response_data.get("model") or ""),
        request_id=str(response_data.get("id") or ""),
        has_provider_cache_field=has_cache_field,
    )


def resolve_pricing_rate(
    model_id: str,
    pricing_table: Optional[Mapping[str, ProviderPricingRate]] = None,
) -> ProviderPricingRate:
    """按精确键、大小写不敏感键或前缀匹配模型单价；未知模型回退至中档单价。"""
    table = dict(DEFAULT_PROVIDER_PRICING)
    if pricing_table:
        table.update(pricing_table)

    req = (model_id or "").strip()
    if req in table:
        return table[req]
    low = req.lower()
    for k, v in table.items():
        if k.lower() == low:
            return v
    # 带日期版本号的官方返回名（例如 qwen-plus-2025-07-28）按最长前缀匹配
    prefix_matches = [
        (len(k), v) for k, v in table.items() if low.startswith(k.lower())
    ]
    if prefix_matches:
        prefix_matches.sort(key=lambda x: -x[0])
        return prefix_matches[0][1]
    return ProviderPricingRate(
        model_id=req or "unknown",
        input_usd_per_1m=0.40,
        cached_input_usd_per_1m=0.08,
        output_usd_per_1m=1.20,
        provider="unknown_fallback",
        pricing_note="Fallback mid-tier pricing",
    )


def compute_call_bill(
    usage: ParsedProviderUsage,
    model_id: str,
    pricing_table: Optional[Mapping[str, ProviderPricingRate]] = None,
) -> Tuple[float, float, float, ProviderPricingRate]:
    """计算单次调用的 (raw_usd, billed_usd, cache_savings_usd, rate)。"""
    effective_model = usage.provider_model or model_id
    rate = resolve_pricing_rate(effective_model, pricing_table)
    raw_usd = (
        usage.input_tokens * rate.input_usd_per_1m
        + usage.output_tokens * rate.output_usd_per_1m
    ) / 1_000_000.0
    billed_usd = (
        usage.uncached_input_tokens * rate.input_usd_per_1m
        + usage.cached_input_tokens * rate.cached_input_usd_per_1m
        + usage.cache_creation_input_tokens * rate.effective_cache_creation_per_1m
        + usage.output_tokens * rate.output_usd_per_1m
    ) / 1_000_000.0
    savings_usd = max(0.0, raw_usd - billed_usd)
    return raw_usd, billed_usd, savings_usd, rate


@dataclass
class BillingCallRecord:
    """单次 LLM 调用的真实账单记录。"""

    timestamp_utc: str
    phase: str
    workflow_id: str
    task_id: str
    node_id: str
    requested_model: str
    provider_model: str
    request_id: str
    latency_ms: float
    input_tokens: int
    uncached_input_tokens: int
    cached_input_tokens: int
    cache_creation_input_tokens: int
    output_tokens: int
    reasoning_tokens: int
    raw_usd: float
    billed_usd: float
    cache_savings_usd: float
    has_provider_cache_field: bool
    metadata: Dict[str, Any] = field(default_factory=dict)


class BillingLedger:
    """线程安全的逐调用真实账单账本（支持离线搜索与在线部署严格分账及 JSONL 落盘）。"""

    def __init__(
        self,
        ledger_path: Optional[Path] = None,
        pricing_table: Optional[Mapping[str, ProviderPricingRate]] = None,
    ) -> None:
        self.ledger_path = Path(ledger_path) if ledger_path is not None else None
        self.pricing_table = dict(DEFAULT_PROVIDER_PRICING)
        if pricing_table:
            self.pricing_table.update(pricing_table)
        self._lock = threading.Lock()
        self._records: List[BillingCallRecord] = []
        if self.ledger_path is not None:
            self.ledger_path.parent.mkdir(parents=True, exist_ok=True)

    @property
    def records(self) -> List[BillingCallRecord]:
        with self._lock:
            return list(self._records)

    def record_response(
        self,
        *,
        phase: str,
        workflow_id: str,
        task_id: str,
        node_id: str,
        requested_model: str,
        resp: Mapping[str, Any],
        latency_ms: Optional[float] = None,
        metadata: Optional[Mapping[str, Any]] = None,
    ) -> BillingCallRecord:
        """从 LLMClient.chat 返回值提取真实用量并记账。"""
        if "raw_usage" in resp and isinstance(resp.get("raw_usage"), Mapping):
            usage = parse_provider_usage(
                {
                    "usage": resp["raw_usage"],
                    "model": resp.get("provider_model") or requested_model,
                    "id": resp.get("request_id") or "",
                }
            )
        else:
            in_tok = int(resp.get("input_tokens", 0) or 0)
            out_tok = int(resp.get("output_tokens", 0) or 0)
            cached = int(resp.get("cached_input_tokens", 0) or 0)
            created = int(resp.get("cache_creation_input_tokens", 0) or 0)
            cached = max(0, min(cached, in_tok))
            created = max(0, min(created, max(0, in_tok - cached)))
            usage = ParsedProviderUsage(
                input_tokens=in_tok,
                output_tokens=out_tok,
                cached_input_tokens=cached,
                cache_creation_input_tokens=created,
                uncached_input_tokens=max(0, in_tok - cached - created),
                reasoning_tokens=int(resp.get("reasoning_tokens", 0) or 0),
                provider_model=str(resp.get("provider_model") or requested_model or ""),
                request_id=str(resp.get("request_id") or ""),
                has_provider_cache_field=bool(
                    "cached_input_tokens" in resp or "raw_usage" in resp
                ),
            )

        raw_usd, billed_usd, savings_usd, rate = compute_call_bill(
            usage, requested_model, self.pricing_table
        )
        lat = (
            float(latency_ms)
            if latency_ms is not None
            else float(resp.get("latency_ms", 0.0) or 0.0)
        )
        rec = BillingCallRecord(
            timestamp_utc=datetime.now(timezone.utc).isoformat(),
            phase=str(phase or "online_deploy"),
            workflow_id=str(workflow_id or ""),
            task_id=str(task_id or ""),
            node_id=str(node_id or ""),
            requested_model=str(requested_model or ""),
            provider_model=usage.provider_model or rate.model_id,
            request_id=usage.request_id,
            latency_ms=round(lat, 2),
            input_tokens=usage.input_tokens,
            uncached_input_tokens=usage.uncached_input_tokens,
            cached_input_tokens=usage.cached_input_tokens,
            cache_creation_input_tokens=usage.cache_creation_input_tokens,
            output_tokens=usage.output_tokens,
            reasoning_tokens=usage.reasoning_tokens,
            raw_usd=raw_usd,
            billed_usd=billed_usd,
            cache_savings_usd=savings_usd,
            has_provider_cache_field=usage.has_provider_cache_field,
            metadata=dict(metadata or {}),
        )
        with self._lock:
            self._records.append(rec)
            if self.ledger_path is not None:
                with self.ledger_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(asdict(rec), ensure_ascii=False) + "\n")
        return rec

    @classmethod
    def load_jsonl(cls, ledger_path: Path) -> "BillingLedger":
        ledger = cls(ledger_path=None)
        if not ledger_path.exists():
            return ledger
        for line in ledger_path.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s:
                continue
            obj = json.loads(s)
            ledger._records.append(BillingCallRecord(**obj))
        return ledger

    def summarize_phase(self, phase: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            subset = [
                r for r in self._records if phase is None or r.phase == phase
            ]
        n_calls = len(subset)
        in_tok = sum(r.input_tokens for r in subset)
        uncached_tok = sum(r.uncached_input_tokens for r in subset)
        cached_tok = sum(r.cached_input_tokens for r in subset)
        create_tok = sum(r.cache_creation_input_tokens for r in subset)
        out_tok = sum(r.output_tokens for r in subset)
        reason_tok = sum(r.reasoning_tokens for r in subset)
        raw_usd = sum(r.raw_usd for r in subset)
        billed_usd = sum(r.billed_usd for r in subset)
        savings_usd = sum(r.cache_savings_usd for r in subset)
        unique_tasks = sorted({r.task_id for r in subset if r.task_id})
        by_model: Dict[str, Dict[str, Any]] = {}
        for r in subset:
            m = by_model.setdefault(
                r.provider_model or r.requested_model,
                {
                    "calls": 0,
                    "input_tokens": 0,
                    "cached_input_tokens": 0,
                    "output_tokens": 0,
                    "raw_usd": 0.0,
                    "billed_usd": 0.0,
                    "cache_savings_usd": 0.0,
                },
            )
            m["calls"] += 1
            m["input_tokens"] += r.input_tokens
            m["cached_input_tokens"] += r.cached_input_tokens
            m["output_tokens"] += r.output_tokens
            m["raw_usd"] += r.raw_usd
            m["billed_usd"] += r.billed_usd
            m["cache_savings_usd"] += r.cache_savings_usd
        for m in by_model.values():
            m["cache_hit_rate"] = round(
                m["cached_input_tokens"] / m["input_tokens"], 4
            ) if m["input_tokens"] > 0 else 0.0
            m["raw_usd"] = round(m["raw_usd"], 8)
            m["billed_usd"] = round(m["billed_usd"], 8)
            m["cache_savings_usd"] = round(m["cache_savings_usd"], 8)

        return {
            "phase": phase or "all",
            "calls": n_calls,
            "unique_tasks": len(unique_tasks),
            "input_tokens": in_tok,
            "uncached_input_tokens": uncached_tok,
            "cached_input_tokens": cached_tok,
            "cache_creation_input_tokens": create_tok,
            "output_tokens": out_tok,
            "reasoning_tokens": reason_tok,
            "cache_hit_rate": round(cached_tok / in_tok, 4) if in_tok > 0 else 0.0,
            "raw_usd": round(raw_usd, 8),
            "billed_usd": round(billed_usd, 8),
            "cache_savings_usd": round(savings_usd, 8),
            "cache_savings_pct": round((savings_usd / raw_usd) * 100.0, 2) if raw_usd > 0 else 0.0,
            "avg_billed_usd_per_task": round(billed_usd / len(unique_tasks), 8) if unique_tasks else 0.0,
            "by_model": by_model,
        }

    def split_search_vs_deploy_summary(self) -> Dict[str, Any]:
        """严格分账汇报：离线搜索（offline_search + smoke_eval）vs 在线部署（online_deploy）。"""
        phases = sorted({r.phase for r in self.records})
        by_phase = {ph: self.summarize_phase(ph) for ph in phases}
        offline_recs = [
            r for r in self.records if r.phase in ("offline_search", "smoke_eval")
        ]
        online_recs = [r for r in self.records if r.phase == "online_deploy"]
        off_raw = sum(r.raw_usd for r in offline_recs)
        off_billed = sum(r.billed_usd for r in offline_recs)
        on_raw = sum(r.raw_usd for r in online_recs)
        on_billed = sum(r.billed_usd for r in online_recs)
        return {
            "overall": self.summarize_phase(None),
            "offline_search_total": {
                "calls": len(offline_recs),
                "raw_usd": round(off_raw, 8),
                "billed_usd": round(off_billed, 8),
                "cache_savings_usd": round(max(0.0, off_raw - off_billed), 8),
            },
            "online_deploy_total": {
                "calls": len(online_recs),
                "unique_tasks": len({r.task_id for r in online_recs if r.task_id}),
                "raw_usd": round(on_raw, 8),
                "billed_usd": round(on_billed, 8),
                "cache_savings_usd": round(max(0.0, on_raw - on_billed), 8),
            },
            "by_phase": by_phase,
        }


def apply_cache_discount_to_task_cost(
    input_tokens: int,
    output_tokens: int,
    rate: ProviderPricingRate,
    *,
    cache_hit_rate: float = 0.0,
) -> Tuple[float, float]:
    """在历史缓存仅记录 (input_tokens, output_tokens) 时，按实测缓存命中率推演 (raw_usd, discounted_usd)。"""
    hit_ratio = min(1.0, max(0.0, float(cache_hit_rate)))
    cached_in = input_tokens * hit_ratio
    uncached_in = input_tokens - cached_in
    raw_usd = (
        input_tokens * rate.input_usd_per_1m + output_tokens * rate.output_usd_per_1m
    ) / 1_000_000.0
    disc_usd = (
        uncached_in * rate.input_usd_per_1m
        + cached_in * rate.cached_input_usd_per_1m
        + output_tokens * rate.output_usd_per_1m
    ) / 1_000_000.0
    return raw_usd, disc_usd


@dataclass
class BreakEvenResult:
    """离线搜索费用 vs 在线部署省费的盈亏平衡核算结果。"""

    evolved_name: str
    baseline_name: str
    offline_search_usd: float
    evolved_deploy_usd_per_task: float
    baseline_deploy_usd_per_task: float
    per_task_savings_usd: float
    per_task_savings_pct: float
    breakeven_tasks_exact: Optional[float]
    breakeven_tasks_ceil: Optional[int]
    evolved_resolved_rate: Optional[float] = None
    baseline_resolved_rate: Optional[float] = None
    evolved_usd_per_fix: Optional[float] = None
    baseline_usd_per_fix: Optional[float] = None
    breakeven_fixes_ceil: Optional[int] = None
    per_task_savings_ci95: Optional[Tuple[float, float]] = None
    breakeven_tasks_ci95: Optional[Tuple[Optional[int], Optional[int]]] = None
    amortized_curve: Dict[str, Dict[str, float]] = field(default_factory=dict)


def compute_breakeven_analysis(
    *,
    evolved_name: str,
    baseline_name: str,
    offline_search_usd: float,
    evolved_deploy_usd_per_task: float,
    baseline_deploy_usd_per_task: float,
    evolved_resolved_rate: Optional[float] = None,
    baseline_resolved_rate: Optional[float] = None,
    paired_evolved_task_costs: Optional[Sequence[float]] = None,
    paired_baseline_task_costs: Optional[Sequence[float]] = None,
    horizons: Sequence[int] = (10, 25, 50, 100, 250, 500, 1000, 2500),
    n_bootstrap: int = 2000,
    seed: int = 42,
) -> BreakEvenResult:
    """精确核算离线搜索费 C_search 在线部署多少道题 N* 后完全回本。

    公式：
      总成本(N) = C_search + N * c_evo
      基线成本(N) = N * c_base
      回本题数 N* = C_search / (c_base - c_evo)   （当 c_base > c_evo）
    """
    c_search = max(0.0, float(offline_search_usd))
    c_evo = max(0.0, float(evolved_deploy_usd_per_task))
    c_base = max(0.0, float(baseline_deploy_usd_per_task))
    delta = c_base - c_evo
    savings_pct = (delta / c_base * 100.0) if c_base > 0 else 0.0

    if delta > 1e-12:
        n_exact: Optional[float] = c_search / delta
        n_ceil: Optional[int] = int(math.ceil(n_exact))
    else:
        n_exact = None
        n_ceil = None

    evo_fix = (
        c_evo / evolved_resolved_rate
        if (evolved_resolved_rate is not None and evolved_resolved_rate > 0)
        else None
    )
    base_fix = (
        c_base / baseline_resolved_rate
        if (baseline_resolved_rate is not None and baseline_resolved_rate > 0)
        else None
    )
    breakeven_fixes_ceil: Optional[int] = None
    if evo_fix is not None and base_fix is not None and (base_fix - evo_fix) > 1e-12:
        breakeven_fixes_ceil = int(math.ceil(c_search / (base_fix - evo_fix)))

    # 配对 Bootstrap 95% 区间（按题重采样每题成本差 delta_i = base_i - evo_i）
    savings_ci95: Optional[Tuple[float, float]] = None
    be_ci95: Optional[Tuple[Optional[int], Optional[int]]] = None
    if (
        paired_evolved_task_costs is not None
        and paired_baseline_task_costs is not None
        and len(paired_evolved_task_costs) == len(paired_baseline_task_costs)
        and len(paired_evolved_task_costs) >= 2
    ):
        diffs = [
            float(b) - float(e)
            for b, e in zip(paired_baseline_task_costs, paired_evolved_task_costs)
        ]
        m = len(diffs)
        rng = random.Random(seed)
        boot_deltas: List[float] = []
        for _ in range(max(200, int(n_bootstrap))):
            s = sum(diffs[rng.randrange(m)] for _ in range(m)) / m
            boot_deltas.append(s)
        boot_deltas.sort()
        lo_idx = max(0, int(0.025 * len(boot_deltas)))
        hi_idx = min(len(boot_deltas) - 1, int(0.975 * len(boot_deltas)))
        lo_d, hi_d = boot_deltas[lo_idx], boot_deltas[hi_idx]
        savings_ci95 = (round(lo_d, 8), round(hi_d, 8))
        # 单题省费越大，回本题数越小：高省费界对应低回本界，低省费界对应高回本界
        be_lo = int(math.ceil(c_search / hi_d)) if hi_d > 1e-12 else None
        be_hi = int(math.ceil(c_search / lo_d)) if lo_d > 1e-12 else None
        be_ci95 = (be_lo, be_hi)

    curve: Dict[str, Dict[str, float]] = {}
    for n in horizons:
        ni = int(n)
        evo_tot = c_search + ni * c_evo
        base_tot = ni * c_base
        net_save = base_tot - evo_tot
        curve[str(ni)] = {
            "evolved_total_usd": round(evo_tot, 6),
            "baseline_total_usd": round(base_tot, 6),
            "evolved_amortized_usd_per_task": round(evo_tot / ni, 6),
            "baseline_usd_per_task": round(c_base, 6),
            "net_savings_usd": round(net_save, 6),
            "roi_pct": round((net_save / c_search) * 100.0, 2) if c_search > 0 else 0.0,
        }

    return BreakEvenResult(
        evolved_name=evolved_name,
        baseline_name=baseline_name,
        offline_search_usd=round(c_search, 6),
        evolved_deploy_usd_per_task=round(c_evo, 8),
        baseline_deploy_usd_per_task=round(c_base, 8),
        per_task_savings_usd=round(delta, 8),
        per_task_savings_pct=round(savings_pct, 2),
        breakeven_tasks_exact=round(n_exact, 2) if n_exact is not None else None,
        breakeven_tasks_ceil=n_ceil,
        evolved_resolved_rate=round(evolved_resolved_rate, 4) if evolved_resolved_rate is not None else None,
        baseline_resolved_rate=round(baseline_resolved_rate, 4) if baseline_resolved_rate is not None else None,
        evolved_usd_per_fix=round(evo_fix, 6) if evo_fix is not None else None,
        baseline_usd_per_fix=round(base_fix, 6) if base_fix is not None else None,
        breakeven_fixes_ceil=breakeven_fixes_ceil,
        per_task_savings_ci95=savings_ci95,
        breakeven_tasks_ci95=be_ci95,
        amortized_curve=curve,
    )


def render_breakeven_curve_svg(
    results: Sequence[BreakEvenResult],
    output_path: Path,
    *,
    title: str = "BugFixMAS Offline Search + Online Deploy Amortized Cost & Break-Even Curve",
    max_n: int = 500,
) -> Path:
    """绘制「离线搜索摊销 + 在线部署」累计总成本曲线与盈亏平衡交点 SVG 图。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 920, 480
    pad_l, pad_r, pad_t, pad_b = 85, 250, 56, 65
    pw = w - pad_l - pad_r
    ph = h - pad_t - pad_b

    xs = [0, 25, 50, 100, 150, 200, 300, 400, max_n]
    xs = sorted({x for x in xs if x <= max_n} | {max_n})

    # 计算纵轴上限（美元）
    max_y = 0.01
    for res in results:
        max_y = max(
            max_y,
            res.offline_search_usd + max_n * res.evolved_deploy_usd_per_task,
            max_n * res.baseline_deploy_usd_per_task,
        )
    max_y *= 1.12

    def sx(n_val: float) -> float:
        return pad_l + (n_val / max(1.0, float(max_n))) * pw

    def sy(usd_val: float) -> float:
        return pad_t + ph - (usd_val / max_y) * ph

    palette = ["#2563eb", "#dc2626", "#16a34a", "#9333ea", "#ea580c", "#0891b2"]
    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2:.1f}" y="30" text-anchor="middle" font-family="sans-serif" font-size="16" font-weight="700" fill="#111827">{title}</text>',
    ]

    # 网格与坐标轴
    for tick in range(6):
        yv = max_y * tick / 5.0
        yy = sy(yv)
        lines.append(f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{pad_l+pw}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-width="1"/>')
        lines.append(f'<text x="{pad_l-10}" y="{yy+4:.1f}" text-anchor="end" font-family="sans-serif" font-size="11" fill="#4b5563">${yv:.2f}</text>')
    for tick in range(6):
        xv = max_n * tick / 5.0
        xx = sx(xv)
        lines.append(f'<line x1="{xx:.1f}" y1="{pad_t}" x2="{xx:.1f}" y2="{pad_t+ph}" stroke="#f3f4f6" stroke-width="1"/>')
        lines.append(f'<text x="{xx:.1f}" y="{pad_t+ph+20}" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#4b5563">{int(xv)}</text>')

    lines.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t+ph}" stroke="#374151" stroke-width="1.5"/>')
    lines.append(f'<line x1="{pad_l}" y1="{pad_t+ph}" x2="{pad_l+pw}" y2="{pad_t+ph}" stroke="#374151" stroke-width="1.5"/>')
    lines.append(f'<text x="{pad_l + pw/2:.1f}" y="{h-18}" text-anchor="middle" font-family="sans-serif" font-size="12" font-weight="600" fill="#1f2937">Online Deployed Tasks (N)</text>')
    lines.append(f'<text x="22" y="{pad_t + ph/2:.1f}" text-anchor="middle" font-family="sans-serif" font-size="12" font-weight="600" fill="#1f2937" transform="rotate(-90 22 {pad_t + ph/2:.1f})">Cumulative Cost C_total(N) (USD)</text>')

    # 绘制演化总成本线（第一条结果代表的进化方法）与各基线对比线
    legend_y = pad_t + 16
    if results:
        primary = results[0]
        evo_pts = " ".join(
            f"{sx(x):.1f},{sy(primary.offline_search_usd + x * primary.evolved_deploy_usd_per_task):.1f}"
            for x in xs
        )
        lines.append(f'<polyline fill="none" stroke="#111827" stroke-width="3" points="{evo_pts}"/>')
        lines.append(f'<line x1="{pad_l+pw+16}" y1="{legend_y}" x2="{pad_l+pw+38}" y2="{legend_y}" stroke="#111827" stroke-width="3"/>')
        lines.append(f'<text x="{pad_l+pw+44}" y="{legend_y+4}" font-family="sans-serif" font-size="11" font-weight="700" fill="#111827">{primary.evolved_name}</text>')
        legend_y += 16
        lines.append(f'<text x="{pad_l+pw+44}" y="{legend_y+4}" font-family="sans-serif" font-size="10" fill="#4b5563">Search=${primary.offline_search_usd:.3f}, Deploy=${primary.evolved_deploy_usd_per_task:.5f}/t</text>')
        legend_y += 24

    for idx, res in enumerate(results):
        col = palette[idx % len(palette)]
        base_pts = " ".join(
            f"{sx(x):.1f},{sy(x * res.baseline_deploy_usd_per_task):.1f}"
            for x in xs
        )
        lines.append(f'<polyline fill="none" stroke="{col}" stroke-width="2" stroke-dasharray="6,4" points="{base_pts}"/>')
        if res.breakeven_tasks_exact is not None and res.breakeven_tasks_exact <= max_n:
            bx = sx(res.breakeven_tasks_exact)
            by = sy(res.breakeven_tasks_exact * res.baseline_deploy_usd_per_task)
            lines.append(f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="5" fill="{col}" stroke="#ffffff" stroke-width="1.5"/>')
            lines.append(f'<text x="{bx+7:.1f}" y="{by-6:.1f}" font-family="sans-serif" font-size="10" font-weight="700" fill="{col}">N*={res.breakeven_tasks_ceil}</text>')

        lines.append(f'<line x1="{pad_l+pw+16}" y1="{legend_y}" x2="{pad_l+pw+38}" y2="{legend_y}" stroke="{col}" stroke-width="2" stroke-dasharray="6,4"/>')
        be_txt = f"N*={res.breakeven_tasks_ceil}" if res.breakeven_tasks_ceil is not None else "No BE"
        lines.append(f'<text x="{pad_l+pw+44}" y="{legend_y+4}" font-family="sans-serif" font-size="11" fill="#111827">{res.baseline_name} ({be_txt})</text>')
        legend_y += 16
        lines.append(f'<text x="{pad_l+pw+44}" y="{legend_y+4}" font-family="sans-serif" font-size="10" fill="#6b7280">Deploy=${res.baseline_deploy_usd_per_task:.5f}/t</text>')
        legend_y += 22

    lines.append("</svg>")
    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path
