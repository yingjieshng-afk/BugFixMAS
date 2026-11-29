"""进化主循环（阶段 4 闭环）

EvolutionEngine 把 NSGA-II（nsga2.py）、Pareto 外部档案（archive.py）、
功能子图交叉与结构化反馈变异（operators.py）串成完整进化引擎。

与成员 B 的对接点只有两个协议：
- Evaluator：给定工作流与任务集，返回 List[EvaluationResult]（对应 LocalSweEvaluator）
- FeedbackProvider：给定工作流与评测结果，返回 MutationFeedback（对应 B6/B7）
B 的真实实现就绪前，可用 HeuristicFeedbackProvider 作为占位。
"""
from __future__ import annotations

import hashlib
import json
import logging
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Literal, Mapping, Optional, Protocol, Sequence, Set, Tuple

from src.evolution.archive import ParetoArchive
from src.evolution.nsga2 import (
    Individual,
    ObjectiveVector,
    assign_crowding_distance,
    crowded_tournament_select,
    environmental_selection,
    fast_non_dominated_sort,
)
from src.evolution.operators import (
    FeedbackMutator,
    MutationType,
    attribute_crossover,
    subgraph_crossover,
)
from src.interfaces.schema import (
    AgentRole,
    EvaluationResult,
    FailureEvidence,
    MutationFeedback,
    WorkflowConfig,
)

logger = logging.getLogger(__name__)

FeedbackItem = Tuple[MutationFeedback, Optional[FailureEvidence]]


# =====================================================================
# 对接协议
# =====================================================================

class Evaluator(Protocol):
    def evaluate(self, workflow: WorkflowConfig, task_ids: Sequence[str]) -> List[EvaluationResult]:
        ...


class FeedbackProvider(Protocol):
    def generate(self, workflow: WorkflowConfig, results: Sequence[EvaluationResult]) -> List[FeedbackItem]:
        ...


# =====================================================================
# 占位反馈生成器（模拟 B6 归因 + B7 变异建议）
# =====================================================================

_STAGE_RULES: Dict[str, Tuple[Tuple[AgentRole, ...], Tuple[str, ...], str]] = {
    "patch_apply": (
        (AgentRole.REPAIR,),
        ("modify_prompt", "change_model"),
        "补丁格式或上下文行不匹配，需强化精确 diff 生成约束",
    ),
    "compile": (
        (AgentRole.REPAIR,),
        ("modify_prompt", "add_reviewer", "add_test_feedback_edge"),
        "语法或符号导入编译失败，建议加强静态签名检查与编译反馈回流",
    ),
    "unit_test": (
        (AgentRole.REPAIR, AgentRole.LOCALIZER),
        ("modify_prompt", "add_tester", "add_test_feedback_edge"),
        "单元测试未通过，建议强化边界条件检查与针对性测试验证",
    ),
    "regression_test": (
        (AgentRole.REPAIR, AgentRole.REVIEWER),
        ("add_reviewer", "modify_prompt", "add_test_feedback_edge"),
        "引发回归测试失败，建议加强下游调用影响审查",
    ),
    "timeout": (
        (AgentRole.REPAIR, AgentRole.LOCALIZER),
        ("adjust_budget", "change_model"),
        "执行超时或上下文截断，建议调整节点 Token 预算或收敛检索范围",
    ),
    "other": (
        (AgentRole.REPAIR,),
        ("change_model", "modify_prompt"),
        "通用执行异常，建议尝试切换基座模型或收敛修改粒度",
    ),
}


def compute_progress_score(results: Sequence[EvaluationResult]) -> float:
    """计算小样本细粒度进展分 [0.0, 1.0]，用于 resolved_rate 平局决胜与冒烟早停。

    计分阶梯（单题）：
    - 已完全修复 (resolved=True): 1.0
    - 未完全修复：补丁成功应用 +0.15；编译通过 +0.25；单元测试通过比例 ×0.45；回归通过 +0.10（上限 0.95）
    """
    if not results:
        return 0.0
    total = 0.0
    for r in results:
        if r.resolved:
            total += 1.0
            continue
        patch_ok = not any(ev.stage == "patch_apply" for ev in r.failure_evidence)
        score = 0.15 if patch_ok else 0.0
        if patch_ok and r.test_summary.compile_passed:
            score += 0.25
            ut_total = r.test_summary.unit_tests_passed + r.test_summary.unit_tests_failed
            if ut_total > 0:
                score += 0.45 * (r.test_summary.unit_tests_passed / ut_total)
            if r.test_summary.regression_passed is True:
                score += 0.10
        total += min(score, 0.95)
    return round(total / len(results), 6)


class HeuristicFeedbackProvider:
    """按失败阶段 → (目标角色, 变异类型, 通用原因) 规则表生成 MutationFeedback。

    成功率高但 Token 偏多时建议删减审查/验证节点，以推动效率目标。
    """

    def __init__(self, token_heavy_threshold: float = 20000.0) -> None:
        self.token_heavy_threshold = token_heavy_threshold

    def generate(self, workflow: WorkflowConfig, results: Sequence[EvaluationResult]) -> List[FeedbackItem]:
        items: List[FeedbackItem] = []
        by_role: Dict[AgentRole, List[str]] = {}
        for n in workflow.nodes:
            by_role.setdefault(n.role, []).append(n.agent_id)

        seen_stages = set()
        for res in results:
            for ev in res.failure_evidence:
                if ev.stage in seen_stages:
                    continue
                seen_stages.add(ev.stage)
                roles, mtypes, summary = _STAGE_RULES.get(ev.stage, _STAGE_RULES["other"])
                targets = [nid for r in roles for nid in by_role.get(r, [])]
                if not targets:
                    continue
                items.append((
                    MutationFeedback(
                        workflow_id=workflow.workflow_id,
                        trigger_evidence_id=ev.evidence_id,
                        target_candidates=targets,
                        mutation_type_candidates=list(mtypes),
                        rationale=f"[{ev.stage}/{ev.category}] {summary}",
                        confidence=0.5,
                    ),
                    ev,
                ))

        if results and not items:
            avg_tokens = sum(r.token_usage.total_tokens for r in results) / len(results)
            removable = by_role.get(AgentRole.REVIEWER, []) + by_role.get(AgentRole.TESTER, [])
            if avg_tokens > self.token_heavy_threshold and removable:
                items.append((
                    MutationFeedback(
                        workflow_id=workflow.workflow_id,
                        trigger_evidence_id="efficiency",
                        target_candidates=removable,
                        mutation_type_candidates=["remove_node", "adjust_budget"],
                        rationale=f"全部通过但平均 Token {avg_tokens:.0f} 偏高，尝试精简",
                        confidence=0.4,
                    ),
                    None,
                ))
        return items


# =====================================================================
# 引擎
# =====================================================================

DEFAULT_MODEL_PRICING_USD_PER_1M: Dict[str, Tuple[float, float]] = {
    "deepseek-v4.1-flash": (0.14, 0.28),
    "qwen-plus": (0.40, 1.20),
    "qwen-max": (1.60, 6.40),
    "Qwen3-8B": (0.14, 0.28),
    "DeepSeek-V4-Flash": (0.40, 1.20),
    "Qwen-Max": (1.60, 6.40),
}


def compute_workflow_usd_cost(
    wf: WorkflowConfig,
    results: Sequence[EvaluationResult],
    model_pricing: Optional[Mapping[str, Tuple[float, float]]] = None,
) -> Tuple[float, float]:
    """按工作流各节点模型梯队（repair 权重 2.0、其他节点 1.0）计算单题平均 USD 与 micro-USD (USD * 1e6)。"""
    if not results:
        return 0.0, 0.0
    pricing = dict(DEFAULT_MODEL_PRICING_USD_PER_1M)
    if model_pricing:
        pricing.update({str(k): (float(v[0]), float(v[1])) for k, v in model_pricing.items()})

    w_in = 0.0
    w_out = 0.0
    w_tot = 0.0
    for n in wf.nodes:
        p_in, p_out = pricing.get(n.model_id, (0.40, 1.20))
        weight = 2.0 if n.role == AgentRole.REPAIR else 1.0
        w_in += weight * p_in
        w_out += weight * p_out
        w_tot += weight
    eff_in, eff_out = ((w_in / w_tot), (w_out / w_tot)) if w_tot > 0 else (0.40, 1.20)

    total_usd = 0.0
    for r in results:
        total_usd += (r.token_usage.input_tokens * eff_in + r.token_usage.output_tokens * eff_out) / 1_000_000.0
    avg_usd = total_usd / len(results)
    return avg_usd, round(avg_usd * 1_000_000.0, 4)


@dataclass
class EngineConfig:
    population_size: int = 8
    generations: int = 5
    crossover_prob: float = 0.6
    archive_size: int = 30
    max_offspring_attempts: int = 5   # 每个子代槽位生成新颖个体的最大尝试次数
    smoke_test_size: Optional[int] = None  # 开启两阶段冒烟筛选的子集题数（None 表示每次全量评测）
    smoke_min_progress: float = 0.15       # 冒烟阶段进展分低于该阈值且 0 修复时提前淘汰，不跑剩余题
    selection_mode: Literal["nsga2", "scalar"] = "nsga2"              # 消融：NSGA-II 双目标 vs EvoMAS 标量奖励
    scalar_beta: float = 1e-5                                         # 标量奖励 R = resolved_rate - beta * avg_tokens
    crossover_mode: Literal["subgraph", "attribute", "none"] = "subgraph"  # 消融：功能子图交叉 vs 节点属性交叉
    mutation_mode: Literal["guided", "random", "none"] = "guided"     # 消融：测试证据定向变异 vs 随机探索变异
    seed: Optional[int] = None
    cost_metric: Literal["tokens", "usd"] = "tokens"                  # Phase 9 I-3：原生 USD (micro-USD) 或 Token 成本轴
    model_pricing: Optional[Mapping[str, Tuple[float, float]]] = None # 可选自定义各模型 (in_usd_1m, out_usd_1m)
    niche_slots: int = 0                                              # Phase 9 I-3：高难子集 MAP-Elites 专才保底槽位数
    hard_task_ids: Optional[Tuple[str, ...]] = None                   # 可选显式指定高难子集任务 ID 列表

    @classmethod
    def for_experiment_group(
        cls,
        group: Literal["C", "D", "E", "F", "G_rand", "H"],
        **overrides,
    ) -> "EngineConfig":
        """一键构造计划书第 8 节对应的进化对照/消融实验组配置"""
        presets = {
            # C: 原始 EvoMAS 思想复现（标量加权奖励 + 节点属性级交叉 + 执行反馈变异）
            "C": dict(selection_mode="scalar", crossover_mode="attribute", mutation_mode="guided"),
            # D: EvoMAS + NSGA-II（验证独立双目标搜索相对标量奖励的贡献）
            "D": dict(selection_mode="nsga2", crossover_mode="attribute", mutation_mode="guided"),
            # E: 同 D 进化档案，推理期搭配 WorkflowSelector 自适应选流
            "E": dict(selection_mode="nsga2", crossover_mode="attribute", mutation_mode="guided"),
            # F: 叠加契约化功能子图交叉（对比 D/E 的单父代拓扑属性交叉）
            "F": dict(selection_mode="nsga2", crossover_mode="subgraph", mutation_mode="guided"),
            # G_rand: 功能子图交叉 + 纯随机变异对照基线（用于反证组 G/H 结构化测试证据定向变异收益）
            "G_rand": dict(selection_mode="nsga2", crossover_mode="subgraph", mutation_mode="random"),
            # H: 完整 BugFixMAS 方法
            "H": dict(selection_mode="nsga2", crossover_mode="subgraph", mutation_mode="guided"),
        }
        if group not in presets:
            raise ValueError(f"未知实验组标识: {group}")
        params = dict(presets[group])
        params.update(overrides)
        return cls(**params)


def scalar_reward(ind: Individual, beta: float = 1e-5) -> float:
    """EvoMAS 标量奖励基线 R(C) = Metrics(C) - beta * Cost(C)"""
    return ind.objectives.resolved_rate - beta * ind.objectives.effective_cost()


def load_seed_workflows(config_dir: str | Path = "configs") -> List[WorkflowConfig]:
    """按文件名稳定顺序加载配置目录下的全部合法种子工作流 YAML"""
    cdir = Path(config_dir)
    if not cdir.exists():
        raise FileNotFoundError(f"配置目录不存在: {cdir}")
    paths = sorted(list(cdir.glob("*.yaml")) + list(cdir.glob("*.yml")))
    return [WorkflowConfig.load_yaml(p) for p in paths]


@dataclass
class GenerationStats:
    generation: int
    evaluated: int
    archive_size: int
    archive_new: int
    best_resolved_rate: float
    min_avg_tokens: float


@dataclass
class EvolutionResult:
    archive: ParetoArchive
    population: List[Individual]
    history: List[GenerationStats] = field(default_factory=list)
    lineage: Dict[str, str] = field(default_factory=dict)          # workflow_id -> 来源说明
    eval_cache: Dict[str, List[EvaluationResult]] = field(default_factory=dict)
    meta_search_tokens: int = 0                                    # 可选 Meta-LLM 改写算子累计消耗 Token


def workflow_fingerprint(wf: WorkflowConfig) -> str:
    """结构指纹：忽略 id/版本/描述，用于去重与缓存评测结果"""
    data = wf.model_dump(mode="json", exclude={"workflow_id", "version", "description"})
    return hashlib.sha1(json.dumps(data, sort_keys=True).encode()).hexdigest()[:12]


class EvolutionEngine:
    def __init__(
        self,
        evaluator: Evaluator,
        task_ids: Sequence[str],
        config: Optional[EngineConfig] = None,
        feedback_provider: Optional[FeedbackProvider] = None,
        mutator: Optional[FeedbackMutator] = None,
        archive: Optional[ParetoArchive] = None,
    ) -> None:
        self.evaluator = evaluator
        self.task_ids = list(task_ids)
        self.cfg = config or EngineConfig()
        self.rng = random.Random(self.cfg.seed)
        self.feedback_provider = feedback_provider or HeuristicFeedbackProvider()
        self.mutator = mutator or FeedbackMutator(rng=self.rng)
        self.archive = archive or ParetoArchive(
            max_size=self.cfg.archive_size,
            niche_slots=self.cfg.niche_slots,
        )
        self._hard_task_ids: Set[str] = self._resolve_hard_task_ids()

        self._counter = 0
        self._fp_to_ind: Dict[str, Individual] = {}
        self._results: Dict[str, List[EvaluationResult]] = {}
        self._aborted_ids: Set[str] = set()  # 冒烟阶段提前淘汰的个体 ID（不进入外部档案）
        self.lineage: Dict[str, str] = {}

    def _resolve_hard_task_ids(self) -> Set[str]:
        """自动解析高难任务子集（供 Niche 精英保底计算），优先使用显式 hard_task_ids。"""
        if self.cfg.hard_task_ids is not None:
            return set(self.cfg.hard_task_ids) & set(self.task_ids)

        cur: object = self.evaluator
        tasks_map = None
        for _ in range(4):
            f2p = getattr(cur, "f2p_evaluator", None)
            if f2p is not None and hasattr(f2p, "tasks"):
                tasks_map = f2p.tasks
                break
            if hasattr(cur, "tasks") and isinstance(getattr(cur, "tasks"), Mapping):
                tasks_map = getattr(cur, "tasks")
                break
            cur = getattr(cur, "inner", None)
            if cur is None:
                break

        if isinstance(tasks_map, Mapping):
            specs = [(tid, tasks_map.get(tid)) for tid in self.task_ids if tasks_map.get(tid) is not None]
            if specs:
                hist_count = sum(
                    1 for _, sp in specs if (getattr(sp, "base_commit", "HEAD") or "HEAD") != "HEAD"
                )
                mixed_hist = 0 < hist_count < int(0.75 * len(specs))
                hard: Set[str] = set()
                for tid, sp in specs:
                    if getattr(sp, "extra_relpaths", ()):
                        hard.add(tid)
                    elif any(tag in tid.lower() for tag in ("coupled", "chain", "multi")):
                        hard.add(tid)
                    elif mixed_hist and (getattr(sp, "base_commit", "HEAD") or "HEAD") != "HEAD":
                        hard.add(tid)
                if not hard and len(specs) >= 4:
                    # 纯历史真题集时，取问题描述复杂度 Top-35% 作为高难专才子集
                    ranked = sorted(
                        specs,
                        key=lambda item: len(getattr(item[1], "problem_statement", "") or ""),
                        reverse=True,
                    )
                    k = max(2, int(round(len(ranked) * 0.35)))
                    hard = {tid for tid, _ in ranked[:k]}
                return hard

        return {
            tid
            for tid in self.task_ids
            if any(tag in tid.lower() for tag in ("hard", "coupled", "chain", "multi"))
        }

    # ---------------- 工具 ----------------
    def _new_id(self, base: str) -> str:
        self._counter += 1
        root = base.split("__g")[0]
        return f"{root}__g{self._counter:04d}"

    def _evaluate(self, wf: WorkflowConfig, origin: str, allow_smoke: bool = True) -> Individual:
        fp = workflow_fingerprint(wf)
        if fp in self._fp_to_ind:          # 结构等价个体复用评测结果
            return self._fp_to_ind[fp]

        smoke_k = self.cfg.smoke_test_size
        use_smoke = (
            allow_smoke
            and smoke_k is not None
            and 0 < smoke_k < len(self.task_ids)
        )
        if use_smoke:
            smoke_res = self.evaluator.evaluate(wf, self.task_ids[:smoke_k])
            if not smoke_res:
                raise ValueError(f"评测器未返回结果: {wf.workflow_id}")
            smoke_prog = compute_progress_score(smoke_res)
            if not any(r.resolved for r in smoke_res) and smoke_prog < self.cfg.smoke_min_progress:
                results = list(smoke_res)
                self._aborted_ids.add(wf.workflow_id)
                origin = f"{origin} [smoke-aborted]"
            else:
                rest_res = self.evaluator.evaluate(wf, self.task_ids[smoke_k:])
                results = list(smoke_res) + list(rest_res)
        else:
            results = list(self.evaluator.evaluate(wf, self.task_ids))
            if not results:
                raise ValueError(f"评测器未返回结果: {wf.workflow_id}")

        resolved_rate = sum(r.resolved for r in results) / len(results)
        raw_avg_tokens = sum(r.token_usage.total_tokens for r in results) / len(results)
        progress_score = compute_progress_score(results)

        if self.cfg.cost_metric == "usd":
            avg_usd, micro_usd = compute_workflow_usd_cost(wf, results, self.cfg.model_pricing)
            objectives = ObjectiveVector(
                resolved_rate=resolved_rate,
                avg_tokens=micro_usd,
                progress_score=progress_score,
                cost_value=micro_usd,
                raw_avg_tokens=raw_avg_tokens,
                avg_cost_usd=avg_usd,
            )
        else:
            objectives = ObjectiveVector(
                resolved_rate=resolved_rate,
                avg_tokens=raw_avg_tokens,
                progress_score=progress_score,
            )

        niche_obj: Optional[Tuple[float, float]] = None
        if self._hard_task_ids and wf.workflow_id not in self._aborted_ids:
            hard_res = [r for r in results if r.task_id in self._hard_task_ids]
            if hard_res:
                h_rate = sum(r.resolved for r in hard_res) / len(hard_res)
                if self.cfg.cost_metric == "usd":
                    _, h_cost = compute_workflow_usd_cost(wf, hard_res, self.cfg.model_pricing)
                else:
                    h_cost = sum(r.token_usage.total_tokens for r in hard_res) / len(hard_res)
                niche_obj = (h_rate, h_cost)

        ind = Individual(
            wf.workflow_id,
            objectives,
            payload=wf,
            niche_objectives=niche_obj,
        )
        self._fp_to_ind[fp] = ind
        self._results[wf.workflow_id] = results
        self.lineage[wf.workflow_id] = origin
        logger.info(
            "eval %s rate=%.3f prog=%.3f cost=%.1f (%s)",
            wf.workflow_id, resolved_rate, progress_score, objectives.effective_cost(), origin,
        )
        return ind

    def _random_feedback(self, wf: WorkflowConfig) -> MutationFeedback:
        """无失败证据时的探索性变异"""
        return MutationFeedback(
            workflow_id=wf.workflow_id,
            trigger_evidence_id="exploration",
            target_candidates=[self.rng.choice(wf.nodes).agent_id],
            mutation_type_candidates=[m.value for m in MutationType],
            rationale="exploration mutation",
            confidence=0.0,  # 低于阈值 → mutator 会打乱候选顺序
        )

    def _mutate(self, wf: WorkflowConfig, source_id: str) -> Tuple[WorkflowConfig, str]:
        """按 mutation_mode 执行测试证据定向变异或纯随机变异"""
        if self.cfg.mutation_mode == "none":
            return wf, "noop"
        if self.cfg.mutation_mode == "guided":
            feedback_items = self.feedback_provider.generate(wf, self._results.get(source_id, []))
            self.rng.shuffle(feedback_items)
            for fb, ev in feedback_items:
                fb = fb.model_copy(update={"workflow_id": wf.workflow_id})
                out = self.mutator.mutate(wf, fb, ev)
                if out.applied:
                    return out.workflow, f"mutate[{out.applied.mutation_type.value}@{out.applied.target}]"
        out = self.mutator.mutate(wf, self._random_feedback(wf))
        if out.applied:
            return out.workflow, f"explore[{out.applied.mutation_type.value}@{out.applied.target}]"
        return wf, "noop"

    def _select_parents(self, population: List[Individual], count: int = 2) -> List[Individual]:
        if self.cfg.selection_mode == "scalar":
            beta = self.cfg.scalar_beta
            key_fn = lambda ind: (scalar_reward(ind, beta), ind.objectives.progress_score)
            chosen: List[Individual] = []
            for _ in range(count):
                a, b = self.rng.sample(population, 2) if len(population) >= 2 else (population[0], population[0])
                chosen.append(a if key_fn(a) >= key_fn(b) else b)
            return chosen
        return crowded_tournament_select(population, count, rng=self.rng)

    def _select_survivors(self, combined: List[Individual]) -> List[Individual]:
        if self.cfg.selection_mode == "scalar":
            beta = self.cfg.scalar_beta
            ordered = sorted(
                combined,
                key=lambda ind: (scalar_reward(ind, beta), ind.objectives.progress_score),
                reverse=True,
            )
            return ordered[: self.cfg.population_size]
        return environmental_selection(combined, self.cfg.population_size)

    # ---------------- 主流程 ----------------
    def initialize(self, seeds: Sequence[WorkflowConfig]) -> List[Individual]:
        if not seeds:
            raise ValueError("至少需要一个种子工作流")
        population: List[Individual] = []
        for s in seeds:
            wf = s.model_copy(update={"workflow_id": self._new_id(s.workflow_id)})
            population.append(self._evaluate(wf, f"seed:{s.workflow_id}", allow_smoke=False))
        attempts = 0
        while len(population) < self.cfg.population_size and attempts < self.cfg.population_size * 5:
            attempts += 1
            parent = self.rng.choice(population)
            child, origin = self._mutate(parent.payload, parent.workflow_id)
            child = child.model_copy(update={"workflow_id": self._new_id(parent.workflow_id)})
            if workflow_fingerprint(child) in self._fp_to_ind:
                continue
            population.append(self._evaluate(child, f"{origin} <- {parent.workflow_id}"))
        self.archive.update([ind for ind in population if ind.workflow_id not in self._aborted_ids])
        return population

    def _make_offspring(self, population: List[Individual]) -> List[Individual]:
        if self.cfg.selection_mode == "nsga2":
            fronts = fast_non_dominated_sort(population)
            for f in fronts:
                assign_crowding_distance(f)
        offspring: List[Individual] = []
        target = self.cfg.population_size
        slots = 0
        while len(offspring) < target and slots < target * self.cfg.max_offspring_attempts:
            slots += 1
            p1, p2 = self._select_parents(population, 2)
            candidates: List[Tuple[WorkflowConfig, str, str]] = []
            if (
                self.cfg.crossover_mode != "none"
                and p1.workflow_id != p2.workflow_id
                and self.rng.random() < self.cfg.crossover_prob
            ):
                cx_fn = (
                    subgraph_crossover
                    if self.cfg.crossover_mode == "subgraph"
                    else attribute_crossover
                )
                res = cx_fn(p1.payload, p2.payload, rng=self.rng)
                if res.swapped:
                    tag = f"crossover{res.swapped} <- {p1.workflow_id} x {p2.workflow_id}"
                    candidates += [(res.child1, tag, p1.workflow_id), (res.child2, tag, p2.workflow_id)]
            if not candidates:
                child, origin = self._mutate(p1.payload, p1.workflow_id)
                candidates.append((child, f"{origin} <- {p1.workflow_id}", p1.workflow_id))
            for wf, origin, src in candidates:
                if len(offspring) >= target:
                    break
                if workflow_fingerprint(wf) in self._fp_to_ind:
                    # 交叉产物与已有个体等价时再变异一次，保持新颖性
                    wf, m_origin = self._mutate(wf, src)
                    origin = f"{m_origin} + {origin}"
                    if workflow_fingerprint(wf) in self._fp_to_ind:
                        continue
                wf = wf.model_copy(update={"workflow_id": self._new_id(src)})
                offspring.append(self._evaluate(wf, origin))
        return offspring

    def run(self, seeds: Sequence[WorkflowConfig]) -> EvolutionResult:
        population = self.initialize(seeds)
        history = [self._stats(0, len(population), len(population))]
        for gen in range(1, self.cfg.generations + 1):
            offspring = self._make_offspring(population)
            population = self._select_survivors(population + offspring)
            full_offspring = [ind for ind in offspring if ind.workflow_id not in self._aborted_ids]
            new_in_archive = self.archive.update(full_offspring)
            history.append(self._stats(gen, len(offspring), new_in_archive))
            if not offspring:
                logger.warning("第 %d 代未能产生新颖子代，提前停止", gen)
                break
        return EvolutionResult(
            archive=self.archive,
            population=population,
            history=history,
            lineage=dict(self.lineage),
            eval_cache=dict(self._results),
            meta_search_tokens=int(getattr(self.mutator, "meta_tokens_used", 0)),
        )

    def _stats(self, gen: int, evaluated: int, new_in_archive: int) -> GenerationStats:
        members = self.archive.members
        return GenerationStats(
            generation=gen,
            evaluated=evaluated,
            archive_size=len(members),
            archive_new=new_in_archive,
            best_resolved_rate=max((m.objectives.resolved_rate for m in members), default=0.0),
            min_avg_tokens=min((m.objectives.avg_tokens for m in members), default=0.0),
        )
