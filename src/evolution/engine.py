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
from typing import Dict, List, Optional, Protocol, Sequence, Tuple

from src.evolution.archive import ParetoArchive
from src.evolution.nsga2 import (
    Individual,
    ObjectiveVector,
    assign_crowding_distance,
    crowded_tournament_select,
    environmental_selection,
    fast_non_dominated_sort,
)
from src.evolution.operators import FeedbackMutator, MutationType, subgraph_crossover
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

_STAGE_RULES: Dict[str, Tuple[Tuple[AgentRole, ...], Tuple[str, ...]]] = {
    "patch_apply": ((AgentRole.REPAIR,), ("modify_prompt", "change_model")),
    "compile": ((AgentRole.REPAIR,), ("modify_prompt", "add_reviewer", "add_test_feedback_edge")),
    "unit_test": ((AgentRole.REPAIR, AgentRole.LOCALIZER), ("modify_prompt", "add_tester", "add_test_feedback_edge")),
    "regression_test": ((AgentRole.REPAIR, AgentRole.REVIEWER), ("add_reviewer", "modify_prompt", "add_test_feedback_edge")),
    "timeout": ((AgentRole.REPAIR, AgentRole.LOCALIZER), ("adjust_budget", "change_model")),
    "other": ((AgentRole.REPAIR,), ("change_model", "modify_prompt")),
}


class HeuristicFeedbackProvider:
    """按失败阶段 → (目标角色, 变异类型) 规则表生成 MutationFeedback。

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
                roles, mtypes = _STAGE_RULES.get(ev.stage, _STAGE_RULES["other"])
                targets = [nid for r in roles for nid in by_role.get(r, [])]
                if not targets:
                    continue
                items.append((
                    MutationFeedback(
                        workflow_id=workflow.workflow_id,
                        trigger_evidence_id=ev.evidence_id,
                        target_candidates=targets,
                        mutation_type_candidates=list(mtypes),
                        rationale=f"[{ev.stage}/{ev.category}] {ev.message[:200]}",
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

@dataclass
class EngineConfig:
    population_size: int = 8
    generations: int = 5
    crossover_prob: float = 0.6
    archive_size: int = 30
    max_offspring_attempts: int = 5   # 每个子代槽位生成新颖个体的最大尝试次数
    seed: Optional[int] = None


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
        self.archive = archive or ParetoArchive(max_size=self.cfg.archive_size)

        self._counter = 0
        self._fp_to_ind: Dict[str, Individual] = {}
        self._results: Dict[str, List[EvaluationResult]] = {}
        self.lineage: Dict[str, str] = {}

    # ---------------- 工具 ----------------
    def _new_id(self, base: str) -> str:
        self._counter += 1
        root = base.split("__g")[0]
        return f"{root}__g{self._counter:04d}"

    def _evaluate(self, wf: WorkflowConfig, origin: str) -> Individual:
        fp = workflow_fingerprint(wf)
        if fp in self._fp_to_ind:          # 结构等价个体复用评测结果
            return self._fp_to_ind[fp]
        results = self.evaluator.evaluate(wf, self.task_ids)
        if not results:
            raise ValueError(f"评测器未返回结果: {wf.workflow_id}")
        resolved_rate = sum(r.resolved for r in results) / len(results)
        avg_tokens = sum(r.token_usage.total_tokens for r in results) / len(results)
        ind = Individual(wf.workflow_id, ObjectiveVector(resolved_rate, avg_tokens), payload=wf)
        self._fp_to_ind[fp] = ind
        self._results[wf.workflow_id] = list(results)
        self.lineage[wf.workflow_id] = origin
        logger.info("eval %s rate=%.3f tokens=%.0f (%s)", wf.workflow_id, resolved_rate, avg_tokens, origin)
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
        """优先用来源个体的评测反馈做定向变异，失败则随机探索"""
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

    # ---------------- 主流程 ----------------
    def initialize(self, seeds: Sequence[WorkflowConfig]) -> List[Individual]:
        if not seeds:
            raise ValueError("至少需要一个种子工作流")
        population: List[Individual] = []
        for s in seeds:
            wf = s.model_copy(update={"workflow_id": self._new_id(s.workflow_id)})
            population.append(self._evaluate(wf, f"seed:{s.workflow_id}"))
        attempts = 0
        while len(population) < self.cfg.population_size and attempts < self.cfg.population_size * 5:
            attempts += 1
            parent = self.rng.choice(population)
            child, origin = self._mutate(parent.payload, parent.workflow_id)
            child = child.model_copy(update={"workflow_id": self._new_id(parent.workflow_id)})
            if workflow_fingerprint(child) in self._fp_to_ind:
                continue
            population.append(self._evaluate(child, f"{origin} <- {parent.workflow_id}"))
        self.archive.update(population)
        return population

    def _make_offspring(self, population: List[Individual]) -> List[Individual]:
        fronts = fast_non_dominated_sort(population)
        for f in fronts:
            assign_crowding_distance(f)
        offspring: List[Individual] = []
        target = self.cfg.population_size
        slots = 0
        while len(offspring) < target and slots < target * self.cfg.max_offspring_attempts:
            slots += 1
            p1, p2 = crowded_tournament_select(population, 2, rng=self.rng)
            candidates: List[Tuple[WorkflowConfig, str, str]] = []
            if p1.workflow_id != p2.workflow_id and self.rng.random() < self.cfg.crossover_prob:
                res = subgraph_crossover(p1.payload, p2.payload, rng=self.rng)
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
            population = environmental_selection(population + offspring, self.cfg.population_size)
            new_in_archive = self.archive.update(offspring)
            history.append(self._stats(gen, len(offspring), new_in_archive))
            if not offspring:
                logger.warning("第 %d 代未能产生新颖子代，提前停止", gen)
                break
        return EvolutionResult(
            archive=self.archive, population=population, history=history,
            lineage=dict(self.lineage), eval_cache=dict(self._results),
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
