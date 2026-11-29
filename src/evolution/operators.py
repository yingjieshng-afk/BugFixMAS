"""工作流遗传算子（任务 A5 收尾 + A6 + 阶段 3）

包含三部分：
1. 子图接口兼容性检查：端口字段契约 + 替换后全图 DAG / 连通 / 写权限校验
2. 功能子图交叉：同类型、接口兼容的子图在两个父代之间互换
3. 结构化反馈定向变异：消费成员 B 的 MutationFeedback，执行局部、可解释的变异

所有算子都是纯函数式的：不修改输入工作流，返回新的 WorkflowConfig；
任何非法子代都会被 WorkflowConfig 自身的校验器拦截并转换为可读的拒绝原因。
"""
from __future__ import annotations

import random
import re
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Protocol, Sequence, Set, Tuple

from pydantic import ValidationError

from src.interfaces.schema import (
    AgentNodeSpec,
    AgentRole,
    FailureEvidence,
    FunctionalSubgraphSpec,
    MutationFeedback,
    SubgraphPortSpec,
    ToolPermission,
    WorkflowConfig,
    WorkflowEdge,
)


# =====================================================================
# 通用结果结构
# =====================================================================

@dataclass
class CompatibilityReport:
    """兼容性检查结果：ok=False 时 reasons 给出全部拒绝原因"""
    ok: bool
    reasons: List[str] = field(default_factory=list)

    def __bool__(self) -> bool:  # 允许 `if report:` 写法
        return self.ok


class OperatorError(ValueError):
    """算子无法产生合法子代时抛出"""


# =====================================================================
# 1. 图工具函数
# =====================================================================

def _copy(wf: WorkflowConfig) -> WorkflowConfig:
    return wf.model_copy(deep=True)


def _get_subgraph(wf: WorkflowConfig, subgraph_id: str) -> FunctionalSubgraphSpec:
    for sg in wf.subgraphs:
        if sg.subgraph_id == subgraph_id:
            return sg
    raise OperatorError(f"工作流 {wf.workflow_id} 中不存在子图 {subgraph_id}")


def _is_weakly_connected(nodes: Sequence[str], edges: Sequence[WorkflowEdge]) -> bool:
    if not nodes:
        return False
    adj: Dict[str, Set[str]] = {n: set() for n in nodes}
    for e in edges:
        adj[e.source].add(e.target)
        adj[e.target].add(e.source)
    seen = {nodes[0]}
    stack = [nodes[0]]
    while stack:
        cur = stack.pop()
        for nxt in adj[cur] - seen:
            seen.add(nxt)
            stack.append(nxt)
    return len(seen) == len(nodes)


def _resync_internal_edges(subgraphs: List[FunctionalSubgraphSpec], edges: List[WorkflowEdge]) -> None:
    """依据全局边集重算每个子图的 internal_edges，保证 E_S 与全图一致"""
    for sg in subgraphs:
        members = set(sg.node_ids)
        sg.internal_edges = [
            e.model_copy() for e in edges if e.source in members and e.target in members
        ]


def _build(
    template: WorkflowConfig,
    nodes: List[AgentNodeSpec],
    edges: List[WorkflowEdge],
    subgraphs: List[FunctionalSubgraphSpec],
    **overrides,
) -> WorkflowConfig:
    """重新走一遍 WorkflowConfig 校验器构造新工作流（DAG / 写权限 / 子图边界）"""
    subgraphs = [sg for sg in subgraphs if sg.node_ids]
    _resync_internal_edges(subgraphs, edges)
    data = dict(
        schema_version=template.schema_version,
        workflow_id=template.workflow_id,
        version=template.version,
        description=template.description,
        nodes=nodes,
        edges=edges,
        subgraphs=subgraphs,
        feedback_policy=template.feedback_policy.model_copy(),
    )
    data.update(overrides)
    return WorkflowConfig(**data)


def _validation_reasons(exc: ValidationError) -> List[str]:
    return [str(err.get("msg", err)) for err in exc.errors()]


def _unique_id(base: str, taken: Set[str]) -> str:
    if base not in taken:
        return base
    i = 1
    while f"{base}_{i}" in taken:
        i += 1
    return f"{base}_{i}"


# =====================================================================
# 2. 子图接口兼容性检查（A5）
# =====================================================================

def check_port_compatibility(
    host_in: SubgraphPortSpec,
    host_out: SubgraphPortSpec,
    donor_in: SubgraphPortSpec,
    donor_out: SubgraphPortSpec,
) -> CompatibilityReport:
    """用 donor 替换 host 时的端口契约（里氏替换原则）：

    - 输入逆变：donor 所需字段 ⊆ host 上游已提供字段（host_in.required_fields）
    - 输出协变：donor 输出字段 ⊇ host 下游依赖字段（host_out.required_fields）
    - 数据格式必须一致
    """
    reasons: List[str] = []
    missing_in = set(donor_in.required_fields) - set(host_in.required_fields)
    if missing_in:
        reasons.append(f"输入接口不兼容：上游无法提供字段 {sorted(missing_in)}")
    missing_out = set(host_out.required_fields) - set(donor_out.required_fields)
    if missing_out:
        reasons.append(f"输出接口不兼容：下游所需字段 {sorted(missing_out)} 缺失")
    if host_in.data_format != donor_in.data_format:
        reasons.append(f"输入数据格式不一致：{host_in.data_format} vs {donor_in.data_format}")
    if host_out.data_format != donor_out.data_format:
        reasons.append(f"输出数据格式不一致：{host_out.data_format} vs {donor_out.data_format}")
    return CompatibilityReport(ok=not reasons, reasons=reasons)


def check_subgraph_interface(
    host_sg: FunctionalSubgraphSpec, donor_sg: FunctionalSubgraphSpec
) -> CompatibilityReport:
    """子图级静态检查：类型一致 + 端口契约"""
    reasons: List[str] = []
    if host_sg.subgraph_type != donor_sg.subgraph_type:
        reasons.append(
            f"子图类型不同：{host_sg.subgraph_type.value} vs {donor_sg.subgraph_type.value}"
        )
    port = check_port_compatibility(
        host_sg.input_interface, host_sg.output_interface,
        donor_sg.input_interface, donor_sg.output_interface,
    )
    reasons.extend(port.reasons)
    return CompatibilityReport(ok=not reasons, reasons=reasons)


def _entry_exit_nodes(sg: FunctionalSubgraphSpec) -> Tuple[List[str], List[str]]:
    """入口 = 子图内无内部入边的节点；出口 = 子图内无内部出边的节点"""
    has_in = {e.target for e in sg.internal_edges}
    has_out = {e.source for e in sg.internal_edges}
    entries = [n for n in sg.node_ids if n not in has_in]
    exits = [n for n in sg.node_ids if n not in has_out]
    return entries, exits


def replace_subgraph(
    host: WorkflowConfig,
    host_sg_id: str,
    donor: WorkflowConfig,
    donor_sg_id: str,
    check_interface: bool = True,
) -> WorkflowConfig:
    """把 donor 的子图移植到 host 中替换 host_sg_id，返回新工作流。

    边界重连规则：
    - 外部 → host 子图 的入边，改接到 donor 子图的全部入口节点
    - host 子图 → 外部 的出边，改为从 donor 子图的全部出口节点发出
    节点 id 冲突时自动重命名。失败抛出 OperatorError（附带全部原因）。
    """
    host_sg = _get_subgraph(host, host_sg_id)
    donor_sg = _get_subgraph(donor, donor_sg_id)

    if check_interface:
        rep = check_subgraph_interface(host_sg, donor_sg)
        if not rep:
            raise OperatorError("; ".join(rep.reasons))

    removed = set(host_sg.node_ids)
    kept_nodes = [n.model_copy(deep=True) for n in host.nodes if n.agent_id not in removed]

    # 写权限冲突预检（给出比通用校验更明确的原因）
    donor_node_map = {n.agent_id: n for n in donor.nodes}
    donor_nodes = [donor_node_map[nid].model_copy(deep=True) for nid in donor_sg.node_ids]
    kept_writers = [n.agent_id for n in kept_nodes if ToolPermission.WRITE_REPO in n.tool_permissions]
    donor_writers = [n.agent_id for n in donor_nodes if ToolPermission.WRITE_REPO in n.tool_permissions]
    if kept_writers and donor_writers:
        raise OperatorError(
            f"WRITE_REPO 写权限冲突：宿主保留节点 {kept_writers} 与移入节点 {donor_writers}"
        )

    # 重命名冲突节点
    taken = {n.agent_id for n in kept_nodes}
    rename: Dict[str, str] = {}
    for n in donor_nodes:
        new_id = _unique_id(n.agent_id, taken)
        rename[n.agent_id] = new_id
        taken.add(new_id)
        n.agent_id = new_id

    entries, exits = _entry_exit_nodes(donor_sg)
    entries = [rename[n] for n in entries]
    exits = [rename[n] for n in exits]

    edges: List[WorkflowEdge] = []
    seen_pairs: Set[Tuple[str, str]] = set()

    def add_edge(e: WorkflowEdge, src: str, dst: str) -> None:
        if (src, dst) in seen_pairs or src == dst:
            return
        seen_pairs.add((src, dst))
        edges.append(e.model_copy(update={"source": src, "target": dst}))

    for e in host.edges:
        s_in, t_in = e.source in removed, e.target in removed
        if not s_in and not t_in:
            add_edge(e, e.source, e.target)
        elif not s_in and t_in:          # 入边
            for d in entries:
                add_edge(e, e.source, d)
        elif s_in and not t_in:          # 出边
            for s in exits:
                add_edge(e, s, e.target)
        # 两端都在被删子图内的旧内部边直接丢弃
    for e in donor_sg.internal_edges:
        add_edge(e, rename[e.source], rename[e.target])

    new_sg = donor_sg.model_copy(deep=True)
    new_sg.subgraph_id = host_sg.subgraph_id  # 保持槽位 id 稳定，便于追踪
    new_sg.node_ids = [rename[n] for n in donor_sg.node_ids]

    subgraphs = [
        new_sg if sg.subgraph_id == host_sg_id else sg.model_copy(deep=True)
        for sg in host.subgraphs
    ]

    all_ids = [n.agent_id for n in kept_nodes] + [n.agent_id for n in donor_nodes]
    if not _is_weakly_connected(all_ids, edges):
        raise OperatorError("替换后工作流不再连通")

    try:
        return _build(host, kept_nodes + donor_nodes, edges, subgraphs)
    except ValidationError as exc:
        raise OperatorError("; ".join(_validation_reasons(exc))) from exc


def check_subgraph_replacement(
    host: WorkflowConfig, host_sg_id: str, donor: WorkflowConfig, donor_sg_id: str
) -> CompatibilityReport:
    """完整兼容性检查器：接口契约 + 试替换后的 DAG / 连通 / 写权限校验"""
    try:
        replace_subgraph(host, host_sg_id, donor, donor_sg_id)
    except OperatorError as exc:
        return CompatibilityReport(ok=False, reasons=str(exc).split("; "))
    return CompatibilityReport(ok=True)


# =====================================================================
# 3. 功能子图交叉（A6）
# =====================================================================

@dataclass
class CrossoverResult:
    child1: WorkflowConfig
    child2: WorkflowConfig
    swapped: Optional[Tuple[str, str]]  # (parent1 子图 id, parent2 子图 id)；None 表示未交换
    rejected: List[str] = field(default_factory=list)


def find_swappable_pairs(p1: WorkflowConfig, p2: WorkflowConfig) -> List[Tuple[str, str]]:
    """枚举双向替换都合法的同类型子图对"""
    pairs: List[Tuple[str, str]] = []
    by_type: Dict[str, List[FunctionalSubgraphSpec]] = defaultdict(list)
    for sg in p2.subgraphs:
        by_type[sg.subgraph_type.value].append(sg)
    for sg1 in p1.subgraphs:
        for sg2 in by_type.get(sg1.subgraph_type.value, []):
            if check_subgraph_replacement(p1, sg1.subgraph_id, p2, sg2.subgraph_id) and \
               check_subgraph_replacement(p2, sg2.subgraph_id, p1, sg1.subgraph_id):
                pairs.append((sg1.subgraph_id, sg2.subgraph_id))
    return pairs


def subgraph_crossover(
    p1: WorkflowConfig,
    p2: WorkflowConfig,
    rng: Optional[random.Random] = None,
) -> CrossoverResult:
    """功能子图交叉：随机选一对可互换的同类型子图并交换，生成两个合法子代。

    若不存在可互换子图对，则返回父代的深拷贝（swapped=None），由上层决定是否改用变异。
    """
    rng = rng or random.Random()
    pairs = find_swappable_pairs(p1, p2)
    if not pairs:
        return CrossoverResult(_copy(p1), _copy(p2), swapped=None,
                               rejected=["不存在接口兼容且写权限不冲突的同类型子图对"])
    sg1_id, sg2_id = rng.choice(pairs)
    c1 = replace_subgraph(p1, sg1_id, p2, sg2_id)
    c2 = replace_subgraph(p2, sg2_id, p1, sg1_id)
    c1 = c1.model_copy(update={
        "version": max(p1.version, p2.version) + 1,
        "description": f"crossover({p1.workflow_id}:{sg1_id} <- {p2.workflow_id}:{sg2_id})",
    })
    c2 = c2.model_copy(update={
        "version": max(p1.version, p2.version) + 1,
        "description": f"crossover({p2.workflow_id}:{sg2_id} <- {p1.workflow_id}:{sg1_id})",
    })
    return CrossoverResult(c1, c2, swapped=(sg1_id, sg2_id))


def attribute_crossover(
    p1: WorkflowConfig,
    p2: WorkflowConfig,
    rng: Optional[random.Random] = None,
) -> CrossoverResult:
    """EvoMAS 基线交叉算子（用于对照/消融实验组 C、D、F）：

    子代完整继承单一父代的通信拓扑（节点集合、边与子图结构不变），
    仅在两个父代的相同 AgentRole 节点之间重组节点级属性（Prompt、模型、预算与兼容工具）。
    """
    rng = rng or random.Random()
    p1_by_role: Dict[AgentRole, List[AgentNodeSpec]] = defaultdict(list)
    p2_by_role: Dict[AgentRole, List[AgentNodeSpec]] = defaultdict(list)
    for n in p1.nodes:
        p1_by_role[n.role].append(n)
    for n in p2.nodes:
        p2_by_role[n.role].append(n)

    shared_roles = [r for r in p1_by_role if r in p2_by_role]
    if not shared_roles:
        return CrossoverResult(
            _copy(p1),
            _copy(p2),
            swapped=None,
            rejected=["两个父代不存在相同角色的节点，无法执行属性级交叉"],
        )

    c1 = _copy(p1)
    c2 = _copy(p2)
    chosen_role = rng.choice(shared_roles)
    swapped_roles: Set[str] = set()

    def _recombine(child: WorkflowConfig, donor_map: Dict[AgentRole, List[AgentNodeSpec]]) -> None:
        for node in child.nodes:
            donors = donor_map.get(node.role)
            if not donors:
                continue
            if node.role != chosen_role and rng.random() >= 0.5:
                continue
            donor = rng.choice(donors)
            node.prompt_template = donor.prompt_template
            node.model_id = donor.model_id
            node.max_tokens = donor.max_tokens
            node.backend = donor.backend
            # 仅当工具权限完全一致时同步 tools，避免破坏 WRITE_REPO 唯一写隔离
            if set(node.tool_permissions) == set(donor.tool_permissions):
                node.tools = list(donor.tools)
            swapped_roles.add(node.role.value)

    _recombine(c1, p2_by_role)
    _recombine(c2, p1_by_role)

    next_ver = max(p1.version, p2.version) + 1
    role_tag = ",".join(sorted(swapped_roles))
    c1 = _build(
        c1, c1.nodes, c1.edges, c1.subgraphs,
        version=next_ver,
        description=f"attr_crossover({p1.workflow_id} <- {p2.workflow_id}:{role_tag})",
    )
    c2 = _build(
        c2, c2.nodes, c2.edges, c2.subgraphs,
        version=next_ver,
        description=f"attr_crossover({p2.workflow_id} <- {p1.workflow_id}:{role_tag})",
    )
    return CrossoverResult(c1, c2, swapped=("attr", role_tag))


# =====================================================================
# 4. 结构化反馈定向变异
# =====================================================================

class MutationType(str, Enum):
    MODIFY_PROMPT = "modify_prompt"
    CHANGE_MODEL = "change_model"
    ADJUST_BUDGET = "adjust_budget"
    ADD_REVIEWER = "add_reviewer"
    ADD_TESTER = "add_tester"              # 增加验证节点
    REMOVE_NODE = "remove_node"
    ADD_TEST_FEEDBACK_EDGE = "add_test_feedback_edge"  # 映射到外层 FeedbackPolicy，保持 DAG


FEEDBACK_MARKER = "\n\n[Structured feedback]"

_FILE_PATH_RE = re.compile(r"[\w./\\-]+\.(?:py|js|ts|java|cpp|c|go|rs)(?::\d+)?")
_TEST_IDENT_RE = re.compile(r"\b(?:Test\w+::)?test_[A-Za-z0-9_]+\b")
_ISSUE_ID_RE = re.compile(r"\b\w+__(?:\w+-\d+|f2p_\w+)\b")
_PYTEST_BANNER_RE = re.compile(r"={3,}[^=]*={3,}")
_LINE_NUM_RE = re.compile(r"\bline\s+\d+\b", re.I)
_SYM_ERR_RE = re.compile(r"['\"][^'\"]{1,40}['\"]\s+is not defined", re.I)


def sanitize_feedback_rationale(text: str) -> str:
    """脱敏单题特异标识符（文件路径、具体测试函数名、实例 ID、pytest 原始报错片段），防止工作流级 Prompt 过拟合"""
    cleaned = _ISSUE_ID_RE.sub("<issue_id>", text)
    cleaned = _FILE_PATH_RE.sub("<target_file>", cleaned)
    cleaned = _TEST_IDENT_RE.sub("<test_case>", cleaned)
    cleaned = _PYTEST_BANNER_RE.sub("", cleaned)
    cleaned = _LINE_NUM_RE.sub("line <N>", cleaned)
    cleaned = _SYM_ERR_RE.sub("<symbol_undefined>", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


_STAGE_STRATEGY_TIERS: Dict[str, Tuple[str, ...]] = {
    "patch_apply": (
        "Verify exact context lines, indentation, and unified diff headers against the current file before emitting a patch.",
        "Emit minimal single-responsibility edit blocks copying verbatim surrounding lines without line-number prefixes.",
        "Split multi-hunk edits into isolated, non-overlapping OLD/NEW blocks anchored on unique function signatures.",
    ),
    "compile": (
        "Check syntax validity, symbol imports, and caller/callee signatures before finalizing edits.",
        "Audit bracket/indentation balance and verify every referenced helper or constant is defined in scope.",
        "Preserve existing function parameter defaults and return types to maintain module import compatibility.",
    ),
    "unit_test_localizer": (
        "Trace failure symptoms to root-cause definitions and inspect boundary branches in related helpers.",
        "Cross-check caller-to-callee data flow across coupled functions and configuration loaders.",
        "Identify all co-dependent functions sharing state or invariants before narrowing edit lines.",
    ),
    "unit_test_default": (
        "Inspect boundary conditions, off-by-one/null/type edge cases, and general specification logic rather than overfitting to a single example.",
        "Trace intermediate state transformations step-by-step and verify invariants for empty, singleton, and multi-element inputs.",
        "Check coupled helper functions in the same or imported modules so state updates remain consistent end-to-end.",
    ),
    "regression_test": (
        "Check downstream callers and shared utilities to preserve existing behavior and avoid unintended side effects.",
        "Guard new conditional branches conservatively so legacy code paths keep identical outputs.",
        "Verify backward compatibility of return types, exception types, and default arguments across callers.",
    ),
    "timeout": (
        "Avoid unbounded loops or broad repository scans; keep searches and test execution scoped to relevant modules.",
        "Check loop termination conditions and recursion base cases, and keep generated explanations concise.",
        "Eliminate redundant repeated traversals and bound output strictly to the required edit blocks.",
    ),
    "other": (
        "Keep modifications minimal, cohesive, and aligned with repository conventions.",
        "Re-verify assumptions against surrounding code context and handle unexpected None or type mismatches.",
        "Prefer surgical fixes at the root cause over broad refactoring.",
    ),
}


def derive_general_guideline(role: AgentRole, evidence: Optional[FailureEvidence], tier: int = 0) -> str:
    """将单次失败阶段转化为跨任务可迁移的递进式通用排错准则（支持多轮演化递进，避免原地重复）"""
    stage = evidence.stage if evidence is not None else "other"
    if stage == "unit_test":
        key = "unit_test_localizer" if role == AgentRole.LOCALIZER else "unit_test_default"
    else:
        key = stage if stage in _STAGE_STRATEGY_TIERS else "other"
    tiers = _STAGE_STRATEGY_TIERS[key]
    return tiers[min(max(tier, 0), len(tiers) - 1)]


class PromptRewriter(Protocol):
    """可选的轻量 Meta-LLM 语义策略改写协议（计划书 5.2 节）。

    输入输出均须脱敏，返回 (跨任务通用修复策略单句, 本次消耗总 Token 数)。
    """

    def rewrite(
        self,
        base_prompt: str,
        role: AgentRole,
        sanitized_rationale: str,
        evidence: Optional[FailureEvidence],
        existing_feedback: str,
    ) -> Tuple[str, int]:
        ...


class LLMPromptRewriter:
    """基于轻量 LLMClient.chat(...) 的跨任务防泄漏语义提示词改写器。

    兼容任何提供 `chat(messages=[...], max_tokens=...) -> dict` 的客户端（含成员 B 的 LLMClient），
    在调用前后执行双重正则脱敏，严禁泄露单题文件路径、测试函数名或 Issue 编号。
    """

    def __init__(self, llm_client: Any, max_tokens: int = 128) -> None:
        self.llm_client = llm_client
        self.max_tokens = max_tokens

    def rewrite(
        self,
        base_prompt: str,
        role: AgentRole,
        sanitized_rationale: str,
        evidence: Optional[FailureEvidence],
        existing_feedback: str,
    ) -> Tuple[str, int]:
        stage = evidence.stage if evidence is not None else "other"
        category = evidence.category if evidence is not None else "unknown"
        meta_instruction = (
            "You optimize reusable role instructions for a multi-agent software bug-repair workflow.\n"
            f"Target agent role: {role.value}\n"
            f"Observed failure stage/category: {stage}/{category}\n"
            f"Sanitized failure summary: {sanitize_feedback_rationale(sanitized_rationale)}\n"
            + (
                f"Previously tried strategy (produce a DIFFERENT complementary angle): {existing_feedback.strip()[:240]}\n"
                if existing_feedback.strip()
                else ""
            )
            + "Write ONE concise, repository-agnostic debugging guideline sentence (<= 30 words). "
            "Do NOT mention specific file paths, test names, function names, or numbers. Output ONLY the sentence."
        )
        resp = self.llm_client.chat(
            messages=[{"role": "user", "content": meta_instruction}],
            max_tokens=self.max_tokens,
        )
        raw_text = str((resp or {}).get("content") or "").strip().splitlines()
        first_line = raw_text[0].strip(" -*\"'`") if raw_text else ""
        cleaned = sanitize_feedback_rationale(first_line)[:220].strip()
        used_tokens = int((resp or {}).get("input_tokens", 0) or 0) + int((resp or {}).get("output_tokens", 0) or 0)
        return cleaned, used_tokens


@dataclass
class MutationRecord:
    mutation_type: MutationType
    target: str
    detail: str


@dataclass
class MutationOutcome:
    workflow: WorkflowConfig
    applied: Optional[MutationRecord]
    skipped: List[str] = field(default_factory=list)  # 未能应用的候选及原因


class FeedbackMutator:
    """消费 MutationFeedback 的定向变异算子。

    按 feedback.mutation_type_candidates 的顺序 × target_candidates 的顺序依次尝试，
    应用第一个合法的变异。confidence 低于 exploration_threshold 时，以一定概率
    打乱候选顺序做探索，避免被低置信度建议锁死。支持可选的轻量 Meta-LLM 语义改写器。
    """

    def __init__(
        self,
        model_pool: Sequence[str] = ("Qwen3-8B", "DeepSeek-V4-Flash"),
        budget_factor: float = 1.5,
        min_tokens: int = 512,
        max_tokens: int = 32768,
        exploration_threshold: float = 0.3,
        rng: Optional[random.Random] = None,
        prompt_rewriter: Optional[PromptRewriter] = None,
    ) -> None:
        self.model_pool = list(model_pool)
        self.budget_factor = budget_factor
        self.min_tokens = min_tokens
        self.max_tokens = max_tokens
        self.exploration_threshold = exploration_threshold
        self.rng = rng or random.Random()
        self.prompt_rewriter = prompt_rewriter
        self.meta_tokens_used: int = 0

    # ---------------- 入口 ----------------
    def mutate(
        self,
        wf: WorkflowConfig,
        feedback: MutationFeedback,
        evidence: Optional[FailureEvidence] = None,
    ) -> MutationOutcome:
        skipped: List[str] = []
        if feedback.workflow_id != wf.workflow_id:
            skipped.append(f"反馈 workflow_id={feedback.workflow_id} 与工作流 {wf.workflow_id} 不匹配")
            return MutationOutcome(_copy(wf), None, skipped)

        node_ids = {n.agent_id for n in wf.nodes}
        targets = [t for t in feedback.target_candidates if t in node_ids]
        for t in feedback.target_candidates:
            if t not in node_ids:
                skipped.append(f"目标节点 {t} 不存在")

        mtypes: List[MutationType] = []
        for m in feedback.mutation_type_candidates:
            try:
                mtypes.append(MutationType(m))
            except ValueError:
                skipped.append(f"未知变异类型 {m}")

        if feedback.confidence < self.exploration_threshold:
            self.rng.shuffle(mtypes)
            self.rng.shuffle(targets)

        base_snapshot = wf.model_dump(mode="json", exclude={"workflow_id", "version", "description"})
        for mtype in mtypes:
            for target in targets:
                try:
                    new_wf, detail = self._apply(wf, mtype, target, feedback, evidence)
                except (OperatorError, ValidationError) as exc:
                    msg = "; ".join(_validation_reasons(exc)) if isinstance(exc, ValidationError) else str(exc)
                    skipped.append(f"{mtype.value}@{target}: {msg}")
                    continue
                new_snapshot = new_wf.model_dump(mode="json", exclude={"workflow_id", "version", "description"})
                if new_snapshot == base_snapshot:
                    skipped.append(f"{mtype.value}@{target}: 未产生实质结构或属性变更，自动顺延下一候选")
                    continue
                new_wf = new_wf.model_copy(update={"version": wf.version + 1})
                return MutationOutcome(new_wf, MutationRecord(mtype, target, detail), skipped)

        return MutationOutcome(_copy(wf), None, skipped)

    # ---------------- 分派 ----------------
    def _apply(self, wf, mtype, target, feedback, evidence) -> Tuple[WorkflowConfig, str]:
        handler = {
            MutationType.MODIFY_PROMPT: self._modify_prompt,
            MutationType.CHANGE_MODEL: self._change_model,
            MutationType.ADJUST_BUDGET: self._adjust_budget,
            MutationType.ADD_REVIEWER: self._add_reviewer,
            MutationType.ADD_TESTER: self._add_tester,
            MutationType.REMOVE_NODE: self._remove_node,
            MutationType.ADD_TEST_FEEDBACK_EDGE: self._route_test_feedback,
        }[mtype]
        return handler(wf, target, feedback, evidence)

    # ---------------- 节点属性变异 ----------------
    @staticmethod
    def _node(wf: WorkflowConfig, node_id: str) -> AgentNodeSpec:
        return next(n for n in wf.nodes if n.agent_id == node_id)

    def _modify_prompt(self, wf, target, feedback, evidence):
        new = _copy(wf)
        node = self._node(new, target)
        parts = node.prompt_template.split(FEEDBACK_MARKER, 1)
        base = parts[0]  # 只保留一段反馈，防止 Prompt 无限膨胀
        existing_fb = parts[1] if len(parts) > 1 else ""
        clean_rationale = sanitize_feedback_rationale(feedback.rationale)

        chosen_guideline: Optional[str] = None
        strategy_tag = ""
        if self.prompt_rewriter is not None:
            try:
                rewritten, used_tok = self.prompt_rewriter.rewrite(
                    base, node.role, clean_rationale, evidence, existing_fb
                )
                self.meta_tokens_used += max(0, int(used_tok))
                if rewritten and rewritten not in existing_fb:
                    chosen_guideline = rewritten
                    strategy_tag = "meta-llm"
            except Exception:
                chosen_guideline = None

        if chosen_guideline is None:
            # 若未启用或改写未产出新文本，严格单调递进三档通用策略（1 -> 2 -> 3）；用尽后顺延下一变异算子
            current_max_tier = -1
            for tier_idx in range(3):
                if derive_general_guideline(node.role, evidence, tier=tier_idx) in existing_fb:
                    current_max_tier = tier_idx
            next_tier_idx = current_max_tier + 1
            if next_tier_idx >= 3:
                raise OperatorError("该失败阶段的递进式 Prompt 策略档位已用尽")
            chosen_guideline = derive_general_guideline(node.role, evidence, tier=next_tier_idx)
            strategy_tag = f"tier {next_tier_idx + 1}"

        lines = [
            f"- Strategy: [{strategy_tag}] {chosen_guideline}",
            f"- Focus: {clean_rationale}",
        ]
        if evidence is not None:
            lines.append(f"- Failure pattern: {evidence.stage}/{evidence.category}")
        node.prompt_template = base + FEEDBACK_MARKER + "\n" + "\n".join(lines)
        return _build(new, new.nodes, new.edges, new.subgraphs), f"prompt 注入 [{strategy_tag}] 通用策略 ({feedback.trigger_evidence_id})"

    def _change_model(self, wf, target, feedback, evidence):
        new = _copy(wf)
        node = self._node(new, target)
        options = [m for m in self.model_pool if m != node.model_id]
        if not options:
            raise OperatorError("模型池中没有可替换的模型")
        old, node.model_id = node.model_id, self.rng.choice(options)
        return _build(new, new.nodes, new.edges, new.subgraphs), f"model {old} -> {node.model_id}"

    def _adjust_budget(self, wf, target, feedback, evidence):
        new = _copy(wf)
        node = self._node(new, target)
        # 超时/截断类失败 → 加预算；其他情况（多为过度消耗）→ 减预算
        increase = evidence is None or evidence.stage == "timeout" or "truncat" in evidence.category
        factor = self.budget_factor if increase else 1.0 / self.budget_factor
        old = node.max_tokens
        node.max_tokens = int(min(self.max_tokens, max(self.min_tokens, round(old * factor))))
        if node.max_tokens == old:
            raise OperatorError("预算已达上下限")
        return _build(new, new.nodes, new.edges, new.subgraphs), f"max_tokens {old} -> {node.max_tokens}"

    # ---------------- 结构变异 ----------------
    def _insert_after(self, wf: WorkflowConfig, target: str, new_node: AgentNodeSpec, data_key: str):
        """在 target 之后串接新节点：target -> new -> (target 原后继)，新节点并入 target 所在子图"""
        new = _copy(wf)
        taken = {n.agent_id for n in new.nodes}
        new_node.agent_id = _unique_id(new_node.agent_id, taken)
        edges: List[WorkflowEdge] = []
        for e in new.edges:
            if e.source == target:
                edges.append(e.model_copy(update={"source": new_node.agent_id}))
            else:
                edges.append(e)
        edges.append(WorkflowEdge(source=target, target=new_node.agent_id, data_key=data_key))
        for sg in new.subgraphs:
            if target in sg.node_ids:
                sg.node_ids.append(new_node.agent_id)
        return _build(new, new.nodes + [new_node], edges, new.subgraphs), new_node.agent_id

    def _add_reviewer(self, wf, target, feedback, evidence):
        ref = self._node(wf, target)
        node = AgentNodeSpec(
            agent_id=f"rev_{target}",
            role=AgentRole.REVIEWER,
            prompt_template=(
                f"Review the output of {target} for correctness and regression risks.\n"
                f"Strategy: {derive_general_guideline(AgentRole.REVIEWER, evidence)}\n"
                f"Focus: {sanitize_feedback_rationale(feedback.rationale)}"
            ),
            model_id=ref.model_id,
            tools=["read_file"],
            tool_permissions=[ToolPermission.READ_ONLY],
            max_tokens=min(ref.max_tokens, 4096),
        )
        new_wf, nid = self._insert_after(wf, target, node, data_key="review_input")
        return new_wf, f"在 {target} 后插入审查节点 {nid}"

    def _add_tester(self, wf, target, feedback, evidence):
        ref = self._node(wf, target)
        scope = (
            "Run targeted unit tests and related module regression suites"
            if evidence and evidence.stage == "regression_test"
            else "Run targeted unit tests covering modified functions and boundary cases"
        )
        node = AgentNodeSpec(
            agent_id=f"verify_{target}",
            role=AgentRole.TESTER,
            prompt_template=(
                f"{scope} to verify the output of {target}.\n"
                f"Focus: {sanitize_feedback_rationale(feedback.rationale)}"
            ),
            model_id=ref.model_id,
            tools=["run_pytest"],
            tool_permissions=[ToolPermission.EXEC_TEST],
            max_tokens=min(ref.max_tokens, 4096),
        )
        new_wf, nid = self._insert_after(wf, target, node, data_key="verification_input")
        return new_wf, f"在 {target} 后插入验证节点 {nid}"

    def _remove_node(self, wf, target, feedback, evidence):
        node = self._node(wf, target)
        if ToolPermission.WRITE_REPO in node.tool_permissions:
            raise OperatorError("禁止删除唯一持有 WRITE_REPO 的修复节点")
        if len(wf.nodes) <= 1:
            raise OperatorError("工作流至少保留一个节点")
        new = _copy(wf)
        preds = [e for e in new.edges if e.target == target]
        succs = [e for e in new.edges if e.source == target]
        edges = [e for e in new.edges if target not in (e.source, e.target)]
        pairs = {(e.source, e.target) for e in edges}
        for p in preds:            # 旁路：前驱直接连到后继
            for s in succs:
                if (p.source, s.target) not in pairs:
                    edges.append(s.model_copy(update={"source": p.source}))
                    pairs.add((p.source, s.target))
        nodes = [n for n in new.nodes if n.agent_id != target]
        for sg in new.subgraphs:
            sg.node_ids = [n for n in sg.node_ids if n != target]
        if not _is_weakly_connected([n.agent_id for n in nodes], edges):
            raise OperatorError("删除后工作流不再连通")
        return _build(new, nodes, edges, new.subgraphs), f"删除节点 {target} 并旁路连接"

    def _route_test_feedback(self, wf, target, feedback, evidence):
        """测试失败回流通过外层 FeedbackPolicy 实现，保持底层通信图 DAG"""
        new = _copy(wf)
        policy = new.feedback_policy
        target = self._node(new, target).role.value  # FeedbackPolicy 约定按角色路由（与默认值 "repair" 一致）
        changed = []
        stage = evidence.stage if evidence else "unit_test"
        if stage in ("compile", "patch_apply"):
            if policy.route_on_compile_fail != target:
                policy.route_on_compile_fail = target
                changed.append("compile")
        elif stage == "regression_test":
            if policy.route_on_regression_fail != target:
                policy.route_on_regression_fail = target
                changed.append("regression")
        else:
            if policy.route_on_unit_test_fail != target:
                policy.route_on_unit_test_fail = target
                changed.append("unit_test")
        if not changed:
            policy.max_outer_retries = min(policy.max_outer_retries + 1, 5)
            changed.append(f"max_outer_retries={policy.max_outer_retries}")
        return (
            _build(new, new.nodes, new.edges, new.subgraphs, feedback_policy=policy),
            f"测试反馈路由 {changed} -> {target}",
        )
