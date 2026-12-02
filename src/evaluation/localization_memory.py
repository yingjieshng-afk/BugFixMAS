"""第二段「同仓库跨题能力发育」增量定位记忆模块（默认关闭，零侵入 schema.py）。

实现四组严格增量受控对照（对照 docs/two_stage_execution_plan_v2.md）：
- G0: 无记忆基线（零注入、零提炼）
- G1: 跨题热点路径/目录频率缓存（零 LLM 提炼，排除“死记高频模块”伪收益）
- G2: G1 + 等长自由反思笔记（滑动窗口硬帽 <= 400 tokens，与 G3 同廉价模型、同触发条件，排除“多调一次 LLM”伪收益）
- G3: G1 + 脱路径结构化规则库（三道门禁：Schema+原语白名单、严禁字面路径/文件名/行号、Top-K=8 强度衰退淘汰）
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Mapping, Optional, Sequence, Tuple

MemoryMode = Literal["G0", "G1", "G2", "G3"]

ALLOWED_SYMPTOMS = {"exception", "wrong_value", "edge_case", "behavior", "any"}
ALLOWED_SYMBOL_CLUES = {"has_backtick_symbol", "natural_language_only", "any"}
ALLOWED_PREV_MISS = {"first_step", "grep_empty", "too_many_hits", "narrow_down", "any"}

# 6 个固定检索原语 DSL，精确映射到 repo_search_tools.py
ALLOWED_ACTION_PRIMITIVES: dict[str, str] = {
    "grep_symbol": 'TOOL: search_code("<SYM_NAME>")',
    "grep_class_def": 'TOOL: search_code("class <SYM_CLASS>")',
    "grep_def_func": 'TOOL: search_code("def <SYM_FUNC>")',
    "list_subdir": 'TOOL: list_repo_files("<DOMAIN_SUBDIR>")',
    "outline_top_hit": 'TOOL: outline_python_file("<TOP_HIT_FILE>")',
    "read_hit_span": 'TOOL: read_file_span("<TOP_HIT_FILE>", <LINE>-25, <LINE>+45)',
}

_PATH_LEAK_RE = re.compile(
    r"(?:[A-Za-z0-9_.-]+\.py\b|[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+|:[0-9]{1,5}\b|\bline\s+[0-9]{1,5}\b)",
    re.IGNORECASE,
)
_BACKTICK_SYM_RE = re.compile(r"`([A-Za-z_][A-Za-z0-9_.]*)`")

# 廉价模型提炼单价（deepseek-v4.1-flash: $0.14 / 1M in, $0.28 / 1M out）
DISTILL_MODEL_PRICING_USD_PER_1M: Tuple[float, float] = (0.14, 0.28)


def extract_localization_condition(
    problem_statement: str,
    react_step: int,
    search_observations: Sequence[str],
    tool_call_log: Sequence[str],
) -> Dict[str, str]:
    """从公开 Issue 文本与当前检索状态确定性提取粗粒度高泛化 condition。"""
    low = (problem_statement or "").lower()
    if any(k in low for k in ("error", "exception", "traceback", "crash", "raises", "fail")):
        symptom = "exception"
    elif any(k in low for k in ("wrong", "incorrect", "instead", "expected", "return", "sorting", "spacing")):
        symptom = "wrong_value"
    elif any(k in low for k in ("empty", "none", "zero", "boundary", "edge", "special", "non-coprime", "180")):
        symptom = "edge_case"
    else:
        symptom = "behavior"

    has_sym = bool(_BACKTICK_SYM_RE.search(problem_statement or "")) or bool(
        re.search(r"\b[A-Z][a-z]+[A-Z][A-Za-z0-9_]*\b|\b[a-z]+_[a-z0-9_]+\(\)", problem_statement or "")
    )
    symbol_clue = "has_backtick_symbol" if has_sym else "natural_language_only"

    if react_step == 0 or not search_observations:
        prev_miss = "first_step"
    else:
        last_obs = search_observations[-1]
        lines = [ln for ln in last_obs.splitlines() if ln.strip()]
        if "no matches" in last_obs.lower() or "ERROR:" in last_obs or len(lines) <= 1:
            prev_miss = "grep_empty"
        elif len(lines) >= 15 or "truncated" in last_obs.lower():
            prev_miss = "too_many_hits"
        else:
            prev_miss = "narrow_down"

    return {
        "symptom": symptom,
        "symbol_clue": symbol_clue,
        "prev_miss": prev_miss,
    }


def check_depathized_rule(
    rule: Mapping[str, Any],
    forbidden_paths: Sequence[str] = (),
) -> Tuple[bool, str]:
    """门禁 1 + 门禁 2：Schema + 固定原语白名单 + 严格脱路径/脱文件名/脱行号检测。"""
    if not isinstance(rule, Mapping):
        return False, "not_a_dict"
    cond = rule.get("condition")
    actions = rule.get("action")
    if not isinstance(cond, Mapping) or not isinstance(actions, list) or not (1 <= len(actions) <= 3):
        return False, "invalid_schema_structure"

    sym = str(cond.get("symptom", "any"))
    clue = str(cond.get("symbol_clue", "any"))
    pm = str(cond.get("prev_miss", "any"))
    if sym not in ALLOWED_SYMPTOMS or clue not in ALLOWED_SYMBOL_CLUES or pm not in ALLOWED_PREV_MISS:
        return False, f"invalid_condition_enum:{sym}/{clue}/{pm}"

    for act in actions:
        if not isinstance(act, Mapping):
            return False, "action_not_dict"
        prim = str(act.get("primitive", ""))
        if prim not in ALLOWED_ACTION_PRIMITIVES:
            return False, f"disallowed_primitive:{prim}"

    # 序列化整个规则体检查路径/文件名/行号泄漏
    serialized = json.dumps({"condition": cond, "action": actions, "rationale": rule.get("rationale", "")}, ensure_ascii=False)
    if _PATH_LEAK_RE.search(serialized):
        return False, "regex_path_or_line_leak"

    low_ser = serialized.lower()
    for fp in forbidden_paths:
        norm = str(fp or "").replace("\\", "/").strip("/")
        if not norm:
            continue
        if norm.lower() in low_ser:
            return False, f"literal_path_leak:{norm}"
        stem = Path(norm).stem.lower()
        # 禁止出现特定模块文件名（排除长度 <= 3 的极短词）
        if len(stem) >= 4 and re.search(rf"\b{re.escape(stem)}\b", low_ser):
            return False, f"filename_stem_leak:{stem}"

    return True, "ok"


def _truncate_words(text: str, max_words: int = 280) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text.strip()
    return " ".join(words[-max_words:]).strip()


@dataclass
class RuleFragment:
    rule_id: str
    condition: Dict[str, str]
    action: List[Dict[str, str]]
    rationale: str = ""
    strength: float = 1.0
    hits: int = 0
    misses: int = 0
    source_task_id: str = ""

    def matches(self, cur: Mapping[str, str]) -> Tuple[bool, int]:
        """返回 (是否匹配, 精确匹配维度数)。要求 prev_miss 匹配或通配，且其余维度匹配或通配。"""
        score = 0
        for key in ("prev_miss", "symptom", "symbol_clue"):
            rval = self.condition.get(key, "any")
            cval = cur.get(key, "any")
            if rval == "any":
                continue
            if rval != cval:
                return False, 0
            score += 2 if key == "prev_miss" else 1
        return True, score

    def format_prompt_line(self) -> str:
        steps = " -> ".join(
            f"{a['primitive']}({a.get('hint', '') or ALLOWED_ACTION_PRIMITIVES[a['primitive']]})"
            for a in self.action
        )
        return f"- [{self.rule_id} | strength={self.strength:.1f}] If {self.condition}: {steps}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.rule_id,
            "direction": "localization",
            "condition": dict(self.condition),
            "action": [dict(a) for a in self.action],
            "rationale": self.rationale,
            "stats": {
                "strength": round(self.strength, 3),
                "hits": self.hits,
                "misses": self.misses,
                "source_task_id": self.source_task_id,
            },
        }


DistillCallable = Callable[[str], Tuple[str, int, int]]


@dataclass
class LocalizationMemoryManager:
    """跨题顺序流定位记忆管理器，统一实现 G0 / G1 / G2 / G3。"""

    mode: MemoryMode = "G0"
    max_rules: int = 8
    max_inject_rules: int = 2
    max_note_words: int = 260  # 约 <= 380-400 tokens，严格对等 G2 与 G3 注入预算
    distill_fn: Optional[DistillCallable] = None

    # 运行态记忆（按仓库隔离）
    file_freq: Counter[str] = field(default_factory=Counter)
    dir_freq: Counter[str] = field(default_factory=Counter)
    seen_history_paths: set[str] = field(default_factory=set)
    free_notes: List[str] = field(default_factory=list)
    rules: List[RuleFragment] = field(default_factory=list)
    _rule_seq: int = 0

    # 审计统计
    distill_attempts: int = 0
    distill_accepted: int = 0
    distill_rejected_reasons: Counter[str] = field(default_factory=Counter)
    distill_in_tokens: int = 0
    distill_out_tokens: int = 0
    total_rule_triggers: int = 0

    def reset(self) -> None:
        self.file_freq.clear()
        self.dir_freq.clear()
        self.seen_history_paths.clear()
        self.free_notes.clear()
        self.rules.clear()
        self._rule_seq = 0
        self.distill_attempts = 0
        self.distill_accepted = 0
        self.distill_rejected_reasons.clear()
        self.distill_in_tokens = 0
        self.distill_out_tokens = 0
        self.total_rule_triggers = 0

    @property
    def distill_cost_usd(self) -> float:
        p_in, p_out = DISTILL_MODEL_PRICING_USD_PER_1M
        return (self.distill_in_tokens * p_in + self.distill_out_tokens * p_out) / 1_000_000.0

    def _build_g1_block(self) -> str:
        if not self.file_freq and not self.dir_freq:
            return ""
        top_files = ", ".join(f"{fp} ({cnt}x)" for fp, cnt in self.file_freq.most_common(5))
        top_dirs = ", ".join(f"{d}/ ({cnt}x)" for d, cnt in self.dir_freq.most_common(3))
        return (
            "Previously bug-prone paths in this repo (frequency cache; target may be a new file):\n"
            f"  Hot files: {top_files}\n"
            f"  Hot dirs: {top_dirs}"
        )

    def build_prompt_hint(
        self,
        *,
        repo: str,
        problem_statement: str,
        react_step: int,
        search_observations: Sequence[str],
        tool_call_log: Sequence[str],
    ) -> Tuple[str, List[str]]:
        """返回 (注入 Prompt 的记忆提示文本, 本步触发的规则 ID 列表)。"""
        if self.mode == "G0":
            return "", []

        blocks: List[str] = []
        triggered_ids: List[str] = []

        # G1/G2/G3 在首步均提供跨题热点路径频率缓存（增量严格叠加）
        if react_step == 0:
            g1 = self._build_g1_block()
            if g1:
                blocks.append(g1)

        if self.mode == "G2" and self.free_notes:
            merged = "\n".join(f"- {n}" for n in self.free_notes[-6:])
            blocks.append("Cross-task free-form localization notes:\n" + _truncate_words(merged, self.max_note_words))

        if self.mode == "G3" and self.rules:
            cond = extract_localization_condition(
                problem_statement, react_step, search_observations, tool_call_log
            )
            matched: List[Tuple[int, float, RuleFragment]] = []
            for r in self.rules:
                ok, spec_score = r.matches(cond)
                if ok:
                    matched.append((spec_score, r.strength, r))
            matched.sort(key=lambda x: (x[0], x[1]), reverse=True)
            chosen = [m[2] for m in matched[: self.max_inject_rules]]
            if chosen:
                self.total_rule_triggers += 1
                triggered_ids = [r.rule_id for r in chosen]
                rule_lines = "\n".join(r.format_prompt_line() for r in chosen)
                blocks.append(
                    f"Matched transferable localization rules (state={cond}, apply to current issue symbols):\n"
                    + rule_lines
                )

        return "\n\n".join(blocks).strip(), triggered_ids

    def _distill_g2_note(
        self,
        repo: str,
        problem_statement: str,
        tool_call_log: Sequence[str],
        final_resolved: bool,
    ) -> Tuple[int, int]:
        if self.distill_fn is None:
            return 0, 0
        trace = "\n".join(tool_call_log[:6]) or "(no tool calls)"
        prompt = (
            f"You just localized a bug in repo `{repo}` (resolved={final_resolved}).\n"
            f"Issue summary: {(problem_statement or '')[:350]}\n"
            f"Tool trace:\n{trace[:600]}\n\n"
            "Write 1-2 concise sentences (<= 45 words) of general localization advice for future issues in this repo. "
            "Do NOT output markdown headings or code blocks."
        )
        self.distill_attempts += 1
        text, in_t, out_t = self.distill_fn(prompt)
        self.distill_in_tokens += in_t
        self.distill_out_tokens += out_t
        clean = " ".join((text or "").split())
        if clean:
            self.free_notes.append(clean[:320])
            self.free_notes = self.free_notes[-8:]
            self.distill_accepted += 1
        else:
            self.distill_rejected_reasons["empty_note"] += 1
        return in_t, out_t

    def _distill_g3_rule(
        self,
        repo: str,
        task_id: str,
        problem_statement: str,
        tool_call_log: Sequence[str],
        final_resolved: bool,
        forbidden_paths: Sequence[str],
    ) -> Tuple[int, int]:
        if self.distill_fn is None:
            return 0, 0
        # 门禁：优先在成功解题轨迹上提炼（或包含有效检索转换的轨迹），避免噪音毒化规则库
        if not final_resolved and len(tool_call_log) < 2:
            return 0, 0

        trace = "\n".join(tool_call_log[:6]) or "(no tool calls)"
        prompt = (
            f"Distill ONE path-agnostic transferable localization rule from this `{repo}` search trace.\n"
            f"Issue: {(problem_statement or '')[:350]}\n"
            f"Tool trace:\n{trace[:650]}\n\n"
            "STRICT RULES:\n"
            "1. Output ONLY valid JSON (no markdown fences, no prose).\n"
            "2. NEVER include any literal file path, `.py` filename, slash `/`, or line number!\n"
            "3. Use ONLY these enums:\n"
            '   - condition.symptom: "exception" | "wrong_value" | "edge_case" | "behavior" | "any"\n'
            '   - condition.symbol_clue: "has_backtick_symbol" | "natural_language_only" | "any"\n'
            '   - condition.prev_miss: "first_step" | "grep_empty" | "too_many_hits" | "narrow_down" | "any"\n'
            '   - action[].primitive: "grep_symbol" | "grep_class_def" | "grep_def_func" | "list_subdir" | "outline_top_hit" | "read_hit_span"\n'
            'JSON schema example:\n'
            '{"condition":{"symptom":"wrong_value","symbol_clue":"has_backtick_symbol","prev_miss":"first_step"},'
            '"action":[{"primitive":"grep_def_func","hint":"search def of backtick function name"},'
            '{"primitive":"outline_top_hit","hint":"outline matched module before reading span"}],'
            '"rationale":"Short abstract strategy without any file names."}'
        )
        self.distill_attempts += 1
        raw, in_t, out_t = self.distill_fn(prompt)
        self.distill_in_tokens += in_t
        self.distill_out_tokens += out_t

        # 提取 JSON 对象
        txt = (raw or "").strip()
        m = re.search(r"\{.*\}", txt, flags=re.S)
        if not m:
            self.distill_rejected_reasons["json_not_found"] += 1
            return in_t, out_t
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError:
            self.distill_rejected_reasons["json_parse_error"] += 1
            return in_t, out_t

        ok, reason = check_depathized_rule(obj, forbidden_paths=forbidden_paths)
        if not ok:
            self.distill_rejected_reasons[reason] += 1
            return in_t, out_t

        cond = {
            "symptom": str(obj["condition"].get("symptom", "any")),
            "symbol_clue": str(obj["condition"].get("symbol_clue", "any")),
            "prev_miss": str(obj["condition"].get("prev_miss", "any")),
        }
        acts = [
            {"primitive": str(a["primitive"]), "hint": str(a.get("hint", ""))[:90]}
            for a in obj["action"][:2]
        ]
        rationale = str(obj.get("rationale", ""))[:120]

        # 去重合并：若已有相同 (condition, primitives)，直接强化 strength
        sig = (cond["symptom"], cond["symbol_clue"], cond["prev_miss"], tuple(a["primitive"] for a in acts))
        for existing in self.rules:
            esig = (
                existing.condition["symptom"],
                existing.condition["symbol_clue"],
                existing.condition["prev_miss"],
                tuple(a["primitive"] for a in existing.action),
            )
            if esig == sig:
                existing.strength = min(5.0, existing.strength + 0.5)
                self.distill_accepted += 1
                return in_t, out_t

        self._rule_seq += 1
        frag = RuleFragment(
            rule_id=f"frag_{self._rule_seq:02d}",
            condition=cond,
            action=acts,
            rationale=rationale,
            strength=1.0,
            source_task_id=task_id,
        )
        self.rules.append(frag)
        self.distill_accepted += 1
        self._evict_overflow()
        return in_t, out_t

    def _evict_overflow(self) -> None:
        # 淘汰 strength <= 0 的负迁移规则，并维持容量上限 Top-K
        self.rules = [r for r in self.rules if r.strength > 0.0]
        if len(self.rules) > self.max_rules:
            self.rules.sort(key=lambda r: (r.strength, r.hits - r.misses), reverse=True)
            self.rules = self.rules[: self.max_rules]

    def on_task_complete(
        self,
        *,
        repo: str,
        task_id: str,
        problem_statement: str,
        predicted_files: Sequence[str],
        tool_call_log: Sequence[str],
        triggered_rule_ids: Sequence[str],
        final_resolved: bool,
        loc_success_signal: bool,
    ) -> Dict[str, Any]:
        """题末更新跨题记忆（严禁使用隐藏 oracle_files，仅基于 Agent 自身观测与最终测试成败）。"""
        if self.mode == "G0":
            return {"distill_in_tokens": 0, "distill_out_tokens": 0, "distill_usd": 0.0}

        # 1. 更新 G1 跨题热点路径缓存（仅记录成功修复或首预测文件）
        recorded_paths = [p for p in predicted_files[:2] if p and p != "<unlocalized>"]
        if final_resolved and recorded_paths:
            top_f = recorded_paths[0]
            self.file_freq[top_f] += 1
            self.dir_freq[str(Path(top_f).parent)] += 1
            self.seen_history_paths.add(top_f)
        elif recorded_paths:
            # 未完全修通时，也把已访问路径加入脱路径黑名单防泄漏，但热点频率不盲目累加
            self.seen_history_paths.update(recorded_paths)

        # 2. 更新 G3 被触发规则的 strength（有效命中 +1.0，失败 -0.5，<=0 自动淘汰）
        if self.mode == "G3" and triggered_rule_ids:
            trig_set = set(triggered_rule_ids)
            for r in self.rules:
                if r.rule_id in trig_set:
                    if loc_success_signal or final_resolved:
                        r.strength = min(5.0, r.strength + 1.0)
                        r.hits += 1
                    else:
                        r.strength -= 0.5
                        r.misses += 1
            self._evict_overflow()

        # 3. 题末提炼（G2 与 G3 严格使用相同触发门槛，确保调用次数与成本完全公平对等！）
        d_in, d_out = 0, 0
        should_distill = bool(final_resolved) or (len(tool_call_log) >= 2 and bool(loc_success_signal))
        if should_distill:
            if self.mode == "G2":
                d_in, d_out = self._distill_g2_note(repo, problem_statement, tool_call_log, final_resolved)
            elif self.mode == "G3":
                forbidden = sorted(self.seen_history_paths | set(recorded_paths))
                d_in, d_out = self._distill_g3_rule(
                    repo, task_id, problem_statement, tool_call_log, final_resolved, forbidden
                )

        p_in, p_out = DISTILL_MODEL_PRICING_USD_PER_1M
        d_usd = (d_in * p_in + d_out * p_out) / 1_000_000.0
        return {
            "distill_in_tokens": d_in,
            "distill_out_tokens": d_out,
            "distill_usd": round(d_usd, 8),
            "active_rules_count": len(self.rules),
            "free_notes_count": len(self.free_notes),
        }

    def snapshot_stats(self) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "distill_attempts": self.distill_attempts,
            "distill_accepted": self.distill_accepted,
            "depath_pass_rate": round(self.distill_accepted / self.distill_attempts, 4)
            if self.distill_attempts > 0
            else 0.0,
            "distill_rejected_reasons": dict(self.distill_rejected_reasons),
            "total_rule_triggers": self.total_rule_triggers,
            "distill_in_tokens": self.distill_in_tokens,
            "distill_out_tokens": self.distill_out_tokens,
            "distill_cost_usd": round(self.distill_cost_usd, 6),
            "active_rules": [r.to_dict() for r in self.rules],
            "hot_files_top5": self.file_freq.most_common(5),
        }
