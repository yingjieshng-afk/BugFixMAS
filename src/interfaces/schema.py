from __future__ import annotations

from collections import deque
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Set
import yaml
from pydantic import BaseModel, Field, model_validator


class AgentRole(str, Enum):
    LOCALIZER = "localizer"      # 缺陷定位
    REPAIR = "repair"            # 代码修复
    REVIEWER = "reviewer"        # 代码审查
    TESTER = "tester"            # 自动化测试
    AGGREGATOR = "aggregator"    # 结果聚合/仲裁
    PLANNER = "planner"          # 任务规划


class SubgraphType(str, Enum):
    LOCALIZATION = "localization"
    PATCH_GENERATION = "patch_generation"
    CODE_REVIEW = "code_review"
    TEST_FEEDBACK = "test_feedback"


class ToolPermission(str, Enum):
    READ_ONLY = "read_only"      # 仅允许读取代码/搜索
    WRITE_REPO = "write_repo"    # 允许修改仓库文件/生成补丁
    EXEC_TEST = "exec_test"      # 允许执行测试命令


class AgentNodeSpec(BaseModel):
    """工作流图中的单个 Agent 节点属性 A_i"""
    agent_id: str
    role: AgentRole
    prompt_template: str
    model_id: str
    backend: str = "smolagents"
    tools: List[str] = Field(default_factory=list)
    tool_permissions: List[ToolPermission] = Field(default_factory=lambda: [ToolPermission.READ_ONLY])
    max_tokens: int = 4096


class WorkflowEdge(BaseModel):
    """工作流有向依赖/通信边 e=(source, target)"""
    source: str
    target: str
    data_key: str = "default_context"
    condition: Optional[str] = None


class SubgraphPortSpec(BaseModel):
    """功能子图对外输入 I_S / 输出 O_S 接口契约"""
    port_name: str
    required_fields: List[str]
    data_format: str = "json"


class FunctionalSubgraphSpec(BaseModel):
    """功能子图 S = (V_S, E_S, I_S, O_S)"""
    subgraph_id: str
    subgraph_type: SubgraphType
    node_ids: List[str]                 # V_S: 内部节点集合
    internal_edges: List[WorkflowEdge]  # E_S: 内部连接边
    input_interface: SubgraphPortSpec   # I_S: 外部输入接口
    output_interface: SubgraphPortSpec  # O_S: 外部输出接口


class FeedbackPolicy(BaseModel):
    """外层调度器重试与反馈策略（避免底层 DAG 成环）"""
    max_outer_retries: int = 2
    route_on_compile_fail: Optional[str] = "repair"
    route_on_unit_test_fail: Optional[str] = "repair"
    route_on_regression_fail: Optional[str] = "reviewer"


class WorkflowConfig(BaseModel):
    """完整多智能体工作流配置 Schema v0.1"""
    schema_version: str = "0.1"
    workflow_id: str
    version: int = 1
    description: str = ""
    nodes: List[AgentNodeSpec]
    edges: List[WorkflowEdge]
    subgraphs: List[FunctionalSubgraphSpec] = Field(default_factory=list)
    feedback_policy: FeedbackPolicy = Field(default_factory=FeedbackPolicy)

    @model_validator(mode="after")
    def validate_graph_and_permissions(self) -> "WorkflowConfig":
        node_map = {n.agent_id: n for n in self.nodes}
        if len(node_map) != len(self.nodes):
            raise ValueError("存在重复的 agent_id")

        # 1. 校验边端点存在性及 DAG 无环性（Kahn 算法）
        in_degree: Dict[str, int] = {nid: 0 for nid in node_map}
        adj: Dict[str, List[str]] = {nid: [] for nid in node_map}
        for edge in self.edges:
            if edge.source not in node_map or edge.target not in node_map:
                raise ValueError(f"边 ({edge.source} -> {edge.target}) 引用了不存在的节点")
            if edge.source == edge.target:
                raise ValueError(f"禁止自环边: {edge.source}")
            adj[edge.source].append(edge.target)
            in_degree[edge.target] += 1

        queue = deque([nid for nid, deg in in_degree.items() if deg == 0])
        visited_count = 0
        while queue:
            curr = queue.popleft()
            visited_count += 1
            for nxt in adj[curr]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    queue.append(nxt)
        if visited_count != len(node_map):
            raise ValueError("工作流通信拓扑存在环路，违反 DAG 约束")

        # 2. 校验工具写权限隔离：最多允许一个修复节点持有 WRITE_REPO
        writers = [
            n.agent_id for n in self.nodes
            if ToolPermission.WRITE_REPO in n.tool_permissions
        ]
        if len(writers) > 1:
            raise ValueError(f"多个节点同时持有 WRITE_REPO 权限可能污染工作区: {writers}")

        # 3. 校验功能子图边界与节点归属
        assigned_nodes: Set[str] = set()
        for sg in self.subgraphs:
            if not sg.node_ids:
                raise ValueError(f"功能子图 {sg.subgraph_id} 不能为空")
            for nid in sg.node_ids:
                if nid not in node_map:
                    raise ValueError(f"子图 {sg.subgraph_id} 引用了不存在的节点 {nid}")
                if nid in assigned_nodes:
                    raise ValueError(f"节点 {nid} 被重复分配到多个功能子图")
                assigned_nodes.add(nid)
            sg_set = set(sg.node_ids)
            for e in sg.internal_edges:
                if e.source not in sg_set or e.target not in sg_set:
                    raise ValueError(f"子图 {sg.subgraph_id} 的内部边 ({e.source}->{e.target}) 越界")

        return self

    def to_evomas_dict(self) -> Dict[str, Any]:
        """转换为 EvoMAS 官方 MasRuntime 兼容的 YAML/Dict 格式"""
        reports_to: Dict[str, List[str]] = {n.agent_id: [] for n in self.nodes}
        for e in self.edges:
            reports_to[e.source].append(e.target)

        agents_dict = {}
        for n in self.nodes:
            agents_dict[n.agent_id] = {
                "role": n.role.value,
                "agent_type": "SWEAgent" if ToolPermission.WRITE_REPO in n.tool_permissions else "CodeAgent",
                "model_id": n.model_id,
                "prompt": n.prompt_template,
                "tools": n.tools,
                "max_tokens": n.max_tokens,
                "backend": n.backend,
            }

        return {
            "name": f"{self.workflow_id}_v{self.version}",
            "description": self.description,
            "agents": agents_dict,
            "topology": {"reports_to": reports_to},
            "execution": {
                "parallel_workers": False,
                "timeout": 1200,
                "max_retries": self.feedback_policy.max_outer_retries,
            },
        }

    def save_yaml(self, path: str | Path) -> None:
        Path(path).write_text(
            yaml.safe_dump(self.model_dump(mode="json"), sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )

    @classmethod
    def load_yaml(cls, path: str | Path) -> "WorkflowConfig":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return cls.model_validate(data)


# =====================================================================
# 成员 A 与成员 B 联调接口 Schema（第 6 节统一数据结构）
# =====================================================================

class TestSummary(BaseModel):
    compile_passed: bool
    unit_tests_passed: int = 0
    unit_tests_failed: int = 0
    regression_passed: Optional[bool] = None


class TokenUsage(BaseModel):
    input_tokens: int
    output_tokens: int

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class FailureEvidence(BaseModel):
    evidence_id: str
    stage: Literal["patch_apply", "compile", "unit_test", "regression_test", "timeout", "other"]
    category: str
    message: str
    test_name: Optional[str] = None
    file_path: Optional[str] = None


class EvaluationResult(BaseModel):
    """成员 B 产出的自动化测试评测 JSON Schema"""
    task_id: str
    workflow_id: str
    resolved: bool
    test_summary: TestSummary
    token_usage: TokenUsage
    failure_evidence: List[FailureEvidence] = Field(default_factory=list)


class MutationFeedback(BaseModel):
    """成员 B 产出的结构化反馈变异建议（供成员 A 的变异算子消费）"""
    workflow_id: str
    trigger_evidence_id: str
    target_candidates: List[str]
    mutation_type_candidates: List[str]
    rationale: str
    confidence: float = Field(ge=0.0, le=1.0)
