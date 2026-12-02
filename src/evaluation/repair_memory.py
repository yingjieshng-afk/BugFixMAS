"""Stage 2 v2：失败驱动（Failure-Gated）的 Repair 方向能力发育模块（默认关闭，零侵入 schema.py）。

核心设计（基于 Stage 2 v1 324 题次与 120 条真实修复失败病历）：
1. 严格失败门控：att0（首轮修复）绝对零注入，彻底根除简单题锚定干扰；仅当 att0 触发真实失败
   （empty_patch / patch_apply_failed / repro_tester 失败 / 回归测试失败）回流 att >= 1 时介入；
2. 四组严格增量受控对照：
   - R0: 无跨题记忆基线（仅标准 repro_tester 报错栈回流）
   - R1: 静态手工通用纠偏检查清单（零跨题演化、零 LLM 提炼，排除固定 Prompt 工程伪收益）
   - R2: 失败驱动跨题自由反思笔记（等长硬帽 <= 220 words，同廉价模型同反转门槛提炼，排除多调 LLM 伪收益）
   - R3: 失败驱动脱路径/脱代码结构化 Repair 规则库（按失败条件精准匹配 <= 2 条 + Top-K=8 强度衰退淘汰）
3. 三道严苛准入门禁：
   - 反转轨迹高信息量准入（主通道仅从 att0 失败 -> att1 成功救回的真实反转轨迹提炼）；
   - 脱路径 + 脱文件 stem + 脱具体函数/变量名硬拦截；
   - Top-K=8 容量上限 + 成功救回 +1.0 / 二次仍败 -0.5 自动淘汰防负迁移。
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Mapping, Optional, Sequence, Tuple

RepairMemoryMode = Literal["R0", "R1", "R2", "R3"]

ALLOWED_FAILURE_STAGES = {
    "format_or_empty",
    "repro_assertion",
    "runtime_exception",
    "regression_test",
    "any",
}

ALLOWED_BUG_PATTERNS = {
    "boundary_or_edge",
    "type_or_api",
    "logic_or_math",
    "any",
}

# 8 个结构化 Repair 纠偏原语 DSL（直击真实病历：72.5% 语义边界遗漏 + 25.8% empty_patch）
ALLOWED_REPAIR_PRIMITIVES: dict[str, str] = {
    "strip_line_numbers_in_old": "Copy verbatim code lines into <<<OLD with ZERO line-number prefixes.",
    "minimal_exact_old_block": "Shrink <<<OLD to 3-8 contiguous verbatim lines so exact patch matching succeeds.",
    "verify_diff_changes_logic": "Ensure >>>NEW strictly alters the defective branch (never emit identical OLD/NEW).",
    "check_boundary_inputs": "Explicitly guard empty, zero, None, leading-delimiter, or domain-boundary inputs.",
    "trace_repro_assertion": "Trace the failing repro assertion expression branch-by-branch before editing.",
    "preserve_existing_contract": "Preserve existing return types, exceptions, and backward-compatible regression paths.",
    "guard_type_and_none": "Handle subclass, container, or None type-dispatch branches cleanly.",
    "fix_regex_or_parsing_edge": "Fix exact token/delimiter/domain boundary parsing instead of greedy suffix/prefix stripping.",
}

# R1 静态手工对照检查清单（零跨题学习、零 LLM 调用）
R1_STATIC_CHECKLIST: str = (
    "Static retry repair checklist:\n"
    "- Copy ONLY 3-10 verbatim code lines into <<<OLD without line numbers or markdown fences.\n"
    "- Ensure >>>NEW meaningfully changes the buggy logic and handles edge/boundary inputs.\n"
    "- Re-read the failing assertion or traceback carefully and preserve existing regression behavior."
)

# 脱路径 / 脱文件名 / 脱行号 / 脱代码块硬正则
_REPAIR_LEAK_RE = re.compile(
    r"(?:[A-Za-z0-9_.-]+\.py\b|[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+|:[0-9]{1,5}\b|\bline\s+[0-9]{1,5}\b|<<<OLD|>>>NEW|```)",
    re.IGNORECASE,
)
_BACKTICK_IDENT_RE = re.compile(r"`([A-Za-z_][A-Za-z0-9_]{3,})`")
_DISTILL_PRICING_USD_PER_1M: Tuple[float, float] = (0.14, 0.28)


def extract_repair_failure_condition(
    feedback_ctx: str,
    problem_statement: str,
) -> Dict[str, str]:
    """从 att0 失败反馈与公开 Issue 确定性提取 Repair 失败条件。"""
    fb = (feedback_ctx or "").lower()
    prob = (problem_statement or "").lower()

    if any(k in fb for k in ("empty_patch", "patch_apply", "block_failed", "empty_delta", "no valid edit")):
        stage = "format_or_empty"
    elif any(k in fb for k in ("syntaxerror", "indentationerror", "typeerror", "attributeerror", "valueerror", "keyerror", "indexerror", "nameerror", "compile")):
        stage = "runtime_exception"
    elif any(k in fb for k in ("repro", "assertionerror", "assert ")):
        stage = "repro_assertion"
    elif any(k in fb for k in ("regression", "unit_test", "failed")):
        stage = "regression_test"
    else:
        stage = "repro_assertion"

    if any(k in prob for k in ("empty", "none", "zero", "boundary", "edge", "slash", "leading", "dot", "port", "non-coprime", "180", "range", "whitespace")):
        pattern = "boundary_or_edge"
    elif any(k in prob for k in ("type", "subclass", "attr", "config", "keyword", "serializ", "signature", "header", "proxy")):
        pattern = "type_or_api"
    else:
        pattern = "logic_or_math"

    return {
        "failure_stage": stage,
        "bug_pattern": pattern,
    }


def extract_forbidden_issue_symbols(problem_statement: str) -> List[str]:
    """提取当前题面中的特定反引号标识符（长度 >= 5，排除通用词）用于脱题面/脱符号门禁。"""
    generic = {
        "python", "pytest", "assert", "return", "value", "error", "string", "float",
        "tuple", "index", "false", "class", "input", "output", "empty", "range",
    }
    out: set[str] = set()
    for sym in _BACKTICK_IDENT_RE.findall(problem_statement or ""):
        low = sym.lower()
        if len(low) >= 5 and low not in generic:
            out.add(low)
    return sorted(out)


def check_depathized_repair_rule(
    rule: Mapping[str, Any],
    forbidden_paths: Sequence[str] = (),
    forbidden_symbols: Sequence[str] = (),
) -> Tuple[bool, str]:
    """门禁 1 + 门禁 2：Schema + 8 原语白名单 + 严禁路径/文件 stem/行号/具体题面符号泄漏。"""
    if not isinstance(rule, Mapping):
        return False, "not_a_dict"
    cond = rule.get("condition")
    actions = rule.get("action")
    if not isinstance(cond, Mapping) or not isinstance(actions, list) or not (1 <= len(actions) <= 3):
        return False, "invalid_schema_structure"

    stage = str(cond.get("failure_stage", "any"))
    pat = str(cond.get("bug_pattern", "any"))
    if stage not in ALLOWED_FAILURE_STAGES or pat not in ALLOWED_BUG_PATTERNS:
        return False, f"invalid_condition_enum:{stage}/{pat}"

    for act in actions:
        if not isinstance(act, Mapping):
            return False, "action_not_dict"
        prim = str(act.get("primitive", ""))
        if prim not in ALLOWED_REPAIR_PRIMITIVES:
            return False, f"disallowed_primitive:{prim}"

    serialized = json.dumps(
        {"condition": cond, "action": actions, "rationale": rule.get("rationale", "")},
        ensure_ascii=False,
    )
    if _REPAIR_LEAK_RE.search(serialized):
        return False, "regex_path_code_or_line_leak"

    low_ser = serialized.lower()
    for fp in forbidden_paths:
        norm = str(fp or "").replace("\\", "/").strip("/")
        if not norm:
            continue
        if norm.lower() in low_ser:
            return False, f"literal_path_leak:{norm}"
        stem = Path(norm).stem.lower()
        if len(stem) >= 4 and re.search(rf"\b{re.escape(stem)}\b", low_ser):
            return False, f"filename_stem_leak:{stem}"

    for sym in forbidden_symbols:
        s = str(sym or "").strip().lower()
        if len(s) >= 5 and re.search(rf"\b{re.escape(s)}\b", low_ser):
            return False, f"issue_symbol_leak:{s}"

    return True, "ok"


def _truncate_words(text: str, max_words: int = 220) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text.strip()
    return " ".join(words[-max_words:]).strip()


@dataclass
class RepairRuleFragment:
    rule_id: str
    condition: Dict[str, str]
    action: List[Dict[str, str]]
    rationale: str = ""
    strength: float = 1.0
    rescues: int = 0
    failures: int = 0
    source_task_id: str = ""
    from_rescue_trajectory: bool = True

    def matches(self, cur: Mapping[str, str]) -> Tuple[bool, int]:
        score = 0
        for key in ("failure_stage", "bug_pattern"):
            rval = self.condition.get(key, "any")
            cval = cur.get(key, "any")
            if rval == "any":
                continue
            if rval != cval:
                return False, 0
            score += 2 if key == "failure_stage" else 1
        return True, score

    def format_prompt_line(self) -> str:
        steps = " -> ".join(
            f"{a['primitive']}: {a.get('hint', '') or ALLOWED_REPAIR_PRIMITIVES[a['primitive']]}"
            for a in self.action
        )
        return f"- [{self.rule_id} | strength={self.strength:.1f}] When {self.condition}: {steps}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.rule_id,
            "direction": "repair",
            "condition": dict(self.condition),
            "action": [dict(a) for a in self.action],
            "rationale": self.rationale,
            "stats": {
                "strength": round(self.strength, 3),
                "rescues": self.rescues,
                "failures": self.failures,
                "source_task_id": self.source_task_id,
                "from_rescue_trajectory": self.from_rescue_trajectory,
            },
        }


DistillCallable = Callable[[str], Tuple[str, int, int]]


@dataclass
class RepairMemoryManager:
    """失败驱动的跨题 Repair 能力发育管理器，统一实现 R0 / R1 / R2 / R3。"""

    mode: RepairMemoryMode = "R0"
    max_rules: int = 8
    max_inject_rules: int = 2
    max_note_words: int = 220
    distill_fn: Optional[DistillCallable] = None

    free_notes: List[str] = field(default_factory=list)
    rules: List[RepairRuleFragment] = field(default_factory=list)
    seen_paths: set[str] = field(default_factory=set)
    seen_symbols: set[str] = field(default_factory=set)
    _rule_seq: int = 0
    _cold_start_used: int = 0

    # 审计统计
    distill_attempts: int = 0
    distill_accepted: int = 0
    distill_from_rescue: int = 0
    distill_rejected_reasons: Counter[str] = field(default_factory=Counter)
    distill_in_tokens: int = 0
    distill_out_tokens: int = 0
    total_retry_injections: int = 0

    @property
    def distill_cost_usd(self) -> float:
        p_in, p_out = _DISTILL_PRICING_USD_PER_1M
        return (self.distill_in_tokens * p_in + self.distill_out_tokens * p_out) / 1_000_000.0

    def build_retry_hint(
        self,
        *,
        repo: str,
        attempt: int,
        feedback_ctx: str,
        problem_statement: str,
    ) -> Tuple[str, List[str]]:
        """严格失败门控：attempt == 0 绝对返回空串；仅 attempt >= 1 按模式注入。"""
        if attempt <= 0 or self.mode == "R0":
            return "", []

        if self.mode == "R1":
            self.total_retry_injections += 1
            return R1_STATIC_CHECKLIST, ["R1_STATIC"]

        if self.mode == "R2":
            if not self.free_notes:
                return "", []
            self.total_retry_injections += 1
            merged = "\n".join(f"- {n}" for n in self.free_notes[-6:])
            return (
                "Cross-task free-form retry repair notes:\n"
                + _truncate_words(merged, self.max_note_words),
                ["R2_NOTES"],
            )

        if self.mode == "R3":
            if not self.rules:
                return "", []
            cond = extract_repair_failure_condition(feedback_ctx, problem_statement)
            matched: List[Tuple[int, float, RepairRuleFragment]] = []
            for r in self.rules:
                ok, spec_score = r.matches(cond)
                if ok:
                    matched.append((spec_score, r.strength, r))
            matched.sort(key=lambda x: (x[0], x[1]), reverse=True)
            chosen = [m[2] for m in matched[: self.max_inject_rules]]
            if not chosen:
                return "", []
            self.total_retry_injections += 1
            rule_lines = "\n".join(r.format_prompt_line() for r in chosen)
            return (
                f"Matched transferable retry-repair rules (failure_state={cond}):\n" + rule_lines,
                [r.rule_id for r in chosen],
            )

        return "", []

    def _evict_overflow(self) -> None:
        self.rules = [r for r in self.rules if r.strength > 0.0]
        if len(self.rules) > self.max_rules:
            self.rules.sort(key=lambda r: (r.strength, r.rescues - r.failures), reverse=True)
            self.rules = self.rules[: self.max_rules]

    def _distill_r2_note(
        self,
        repo: str,
        att0_failure_reason: str,
        problem_statement: str,
        rescued_on_retry: bool,
    ) -> Tuple[int, int]:
        if self.distill_fn is None:
            return 0, 0
        prompt = (
            f"A retry repair succeeded in `{repo}` (rescued_after_att0_fail={rescued_on_retry}).\n"
            f"Initial failure signal: {(att0_failure_reason or 'initial repair check')[:300]}\n"
            f"Issue summary: {(problem_statement or '')[:260]}\n\n"
            "Write 1-2 concise sentences (<= 40 words) of general retry-repair advice for future bugs in this repo. "
            "Do NOT include specific file names, code blocks, or markdown headings."
        )
        self.distill_attempts += 1
        text, in_t, out_t = self.distill_fn(prompt)
        self.distill_in_tokens += in_t
        self.distill_out_tokens += out_t
        clean = " ".join((text or "").split())
        if clean:
            self.free_notes.append(clean[:280])
            self.free_notes = self.free_notes[-8:]
            self.distill_accepted += 1
            if rescued_on_retry:
                self.distill_from_rescue += 1
        else:
            self.distill_rejected_reasons["empty_note"] += 1
        return in_t, out_t

    def _distill_r3_rule(
        self,
        repo: str,
        task_id: str,
        att0_failure_reason: str,
        problem_statement: str,
        rescued_on_retry: bool,
        forbidden_paths: Sequence[str],
        forbidden_symbols: Sequence[str],
    ) -> Tuple[int, int]:
        if self.distill_fn is None:
            return 0, 0
        cond_guess = extract_repair_failure_condition(att0_failure_reason, problem_statement)
        prompt = (
            f"Distill ONE abstract, path-agnostic, symbol-agnostic retry-repair rule from a verified fix in `{repo}`.\n"
            f"Observed initial failure condition: {json.dumps(cond_guess)}\n"
            f"Initial failure snippet: {(att0_failure_reason or 'repro check')[:280]}\n"
            f"Issue summary: {(problem_statement or '')[:260]}\n\n"
            "STRICT RULES:\n"
            "1. Output ONLY valid JSON (no markdown fences, no prose).\n"
            "2. NEVER mention any `.py` filename, slash `/`, line number, <<<OLD/>>>NEW markers, or specific function/variable names from the issue!\n"
            "3. Use ONLY these enums:\n"
            '   - condition.failure_stage: "format_or_empty" | "repro_assertion" | "runtime_exception" | "regression_test" | "any"\n'
            '   - condition.bug_pattern: "boundary_or_edge" | "type_or_api" | "logic_or_math" | "any"\n'
            '   - action[].primitive: "strip_line_numbers_in_old" | "minimal_exact_old_block" | "verify_diff_changes_logic" | '
            '"check_boundary_inputs" | "trace_repro_assertion" | "preserve_existing_contract" | "guard_type_and_none" | "fix_regex_or_parsing_edge"\n'
            'JSON schema example:\n'
            '{"condition":{"failure_stage":"repro_assertion","bug_pattern":"boundary_or_edge"},'
            '"action":[{"primitive":"trace_repro_assertion","hint":"verify edge branch behavior against failing assertion"},'
            '{"primitive":"check_boundary_inputs","hint":"guard empty or delimiter-prefix cases explicitly"}],'
            '"rationale":"Abstract retry discipline without any filenames or code symbols."}'
        )
        self.distill_attempts += 1
        raw, in_t, out_t = self.distill_fn(prompt)
        self.distill_in_tokens += in_t
        self.distill_out_tokens += out_t

        m = re.search(r"\{.*\}", (raw or "").strip(), flags=re.S)
        if not m:
            self.distill_rejected_reasons["json_not_found"] += 1
            return in_t, out_t
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError:
            self.distill_rejected_reasons["json_parse_error"] += 1
            return in_t, out_t

        ok, reason = check_depathized_repair_rule(
            obj, forbidden_paths=forbidden_paths, forbidden_symbols=forbidden_symbols
        )
        if not ok:
            self.distill_rejected_reasons[reason] += 1
            return in_t, out_t

        cond = {
            "failure_stage": str(obj["condition"].get("failure_stage", "any")),
            "bug_pattern": str(obj["condition"].get("bug_pattern", "any")),
        }
        acts = [
            {"primitive": str(a["primitive"]), "hint": str(a.get("hint", ""))[:95]}
            for a in obj["action"][:2]
        ]
        rationale = str(obj.get("rationale", ""))[:120]

        sig = (cond["failure_stage"], cond["bug_pattern"], tuple(a["primitive"] for a in acts))
        for existing in self.rules:
            esig = (
                existing.condition["failure_stage"],
                existing.condition["bug_pattern"],
                tuple(a["primitive"] for a in existing.action),
            )
            if esig == sig:
                existing.strength = min(5.0, existing.strength + 0.5)
                self.distill_accepted += 1
                if rescued_on_retry:
                    self.distill_from_rescue += 1
                return in_t, out_t

        self._rule_seq += 1
        self.rules.append(
            RepairRuleFragment(
                rule_id=f"rep_{self._rule_seq:02d}",
                condition=cond,
                action=acts,
                rationale=rationale,
                strength=1.5 if rescued_on_retry else 1.0,
                source_task_id=task_id,
                from_rescue_trajectory=rescued_on_retry,
            )
        )
        self.distill_accepted += 1
        if rescued_on_retry:
            self.distill_from_rescue += 1
        self._evict_overflow()
        return in_t, out_t

    def on_task_complete(
        self,
        *,
        repo: str,
        task_id: str,
        target_relpath: str,
        problem_statement: str,
        att0_failed: bool,
        att0_failure_reason: str,
        triggered_rule_ids: Sequence[str],
        final_resolved: bool,
        repro_verified: bool,
    ) -> Dict[str, Any]:
        """题末更新：主通道仅在「att0 失败 -> att>=1 成功救回」的反转轨迹上提炼；冷启动最多允许 1 条验证通过题。"""
        if self.mode in ("R0", "R1"):
            return {"distill_in_tokens": 0, "distill_out_tokens": 0, "distill_usd": 0.0}

        if target_relpath:
            self.seen_paths.add(target_relpath)
        cur_syms = extract_forbidden_issue_symbols(problem_statement)
        self.seen_symbols.update(cur_syms)

        rescued_on_retry = bool(att0_failed and final_resolved)

        # 1. 更新 R3 已触发规则的 strength
        if self.mode == "R3" and triggered_rule_ids:
            tset = set(triggered_rule_ids)
            for r in self.rules:
                if r.rule_id in tset:
                    if rescued_on_retry:
                        r.strength = min(5.0, r.strength + 1.0)
                        r.rescues += 1
                    else:
                        r.strength -= 0.5
                        r.failures += 1
            self._evict_overflow()

        # 2. R2 与 R3 严格共享同一提炼触发门槛（保证调用次数与成本 100% 公平对等）
        should_distill = False
        if rescued_on_retry:
            should_distill = True
        elif final_resolved and repro_verified and self._cold_start_used < 1 and len(self.rules) == 0 and len(self.free_notes) == 0:
            should_distill = True
            self._cold_start_used += 1

        d_in, d_out = 0, 0
        if should_distill:
            if self.mode == "R2":
                d_in, d_out = self._distill_r2_note(
                    repo, att0_failure_reason, problem_statement, rescued_on_retry
                )
            elif self.mode == "R3":
                d_in, d_out = self._distill_r3_rule(
                    repo,
                    task_id,
                    att0_failure_reason,
                    problem_statement,
                    rescued_on_retry,
                    sorted(self.seen_paths),
                    sorted(self.seen_symbols),
                )

        p_in, p_out = _DISTILL_PRICING_USD_PER_1M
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
            "distill_from_rescue": self.distill_from_rescue,
            "depath_pass_rate": round(self.distill_accepted / self.distill_attempts, 4)
            if self.distill_attempts > 0
            else 0.0,
            "distill_rejected_reasons": dict(self.distill_rejected_reasons),
            "total_retry_injections": self.total_retry_injections,
            "distill_in_tokens": self.distill_in_tokens,
            "distill_out_tokens": self.distill_out_tokens,
            "distill_cost_usd": round(self.distill_cost_usd, 6),
            "active_rules": [r.to_dict() for r in self.rules],
        }
