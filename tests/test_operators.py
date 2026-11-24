import random

import pytest

from src.evolution.operators import (
    FEEDBACK_MARKER,
    FeedbackMutator,
    MutationType,
    OperatorError,
    check_port_compatibility,
    check_subgraph_interface,
    check_subgraph_replacement,
    find_swappable_pairs,
    replace_subgraph,
    subgraph_crossover,
)
from src.interfaces.schema import (
    AgentNodeSpec,
    AgentRole,
    FailureEvidence,
    FunctionalSubgraphSpec,
    MutationFeedback,
    SubgraphPortSpec,
    SubgraphType,
    ToolPermission,
    WorkflowConfig,
    WorkflowEdge,
)
from tests.test_schema import build_sample_workflow


def _port(name, fields, fmt="json"):
    return SubgraphPortSpec(port_name=name, required_fields=fields, data_format=fmt)


def build_variant_workflow() -> WorkflowConfig:
    """父代 2：定位子图为 2 节点链，修复子图为 修复+自审 两节点"""
    ro = [ToolPermission.READ_ONLY]
    nodes = [
        AgentNodeSpec(agent_id="plan_a", role=AgentRole.PLANNER, prompt_template="Plan search.", model_id="Qwen3-8B", tool_permissions=ro),
        AgentNodeSpec(agent_id="loc_a", role=AgentRole.LOCALIZER, prompt_template="Locate.", model_id="Qwen3-8B", tool_permissions=ro),
        AgentNodeSpec(agent_id="fix_1", role=AgentRole.REPAIR, prompt_template="Fix v2.", model_id="DeepSeek-V4-Flash",
                      tool_permissions=[ToolPermission.WRITE_REPO]),
        AgentNodeSpec(agent_id="selfrev", role=AgentRole.REVIEWER, prompt_template="Self review.", model_id="Qwen3-8B", tool_permissions=ro),
        AgentNodeSpec(agent_id="test_a", role=AgentRole.TESTER, prompt_template="Run tests.", model_id="Qwen3-8B",
                      tool_permissions=[ToolPermission.EXEC_TEST]),
    ]
    edges = [
        WorkflowEdge(source="plan_a", target="loc_a"),
        WorkflowEdge(source="loc_a", target="fix_1"),
        WorkflowEdge(source="fix_1", target="selfrev"),
        WorkflowEdge(source="selfrev", target="test_a"),
    ]
    subgraphs = [
        FunctionalSubgraphSpec(
            subgraph_id="sg_loc2", subgraph_type=SubgraphType.LOCALIZATION, node_ids=["plan_a", "loc_a"],
            internal_edges=[WorkflowEdge(source="plan_a", target="loc_a")],
            input_interface=_port("issue_in", ["issue_text"]),
            output_interface=_port("loc_out", ["candidate_files", "evidence", "line_ranges"]),
        ),
        FunctionalSubgraphSpec(
            subgraph_id="sg_fix2", subgraph_type=SubgraphType.PATCH_GENERATION, node_ids=["fix_1", "selfrev"],
            internal_edges=[WorkflowEdge(source="fix_1", target="selfrev")],
            input_interface=_port("loc_in", ["candidate_files", "evidence"]),
            output_interface=_port("patch_out", ["diff_patch"]),
        ),
    ]
    return WorkflowConfig(workflow_id="wf_variant", nodes=nodes, edges=edges, subgraphs=subgraphs)


# ------------------------------------------------------------------
# 接口兼容性检查
# ------------------------------------------------------------------

def test_port_contract_contravariant_input_covariant_output():
    host_in, host_out = _port("i", ["a", "b"]), _port("o", ["x"])
    assert check_port_compatibility(host_in, host_out, _port("i", ["a"]), _port("o", ["x", "y"]))
    rep = check_port_compatibility(host_in, host_out, _port("i", ["a", "c"]), _port("o", ["y"]))
    assert not rep
    assert any("上游" in r for r in rep.reasons) and any("下游" in r for r in rep.reasons)
    assert not check_port_compatibility(host_in, host_out, _port("i", ["a"], "text"), _port("o", ["x"]))


def test_subgraph_type_mismatch_rejected():
    wf = build_sample_workflow()
    rep = check_subgraph_interface(wf.subgraphs[0], wf.subgraphs[1])
    assert not rep and any("类型" in r for r in rep.reasons)


def test_replace_subgraph_rewires_and_keeps_dag():
    host, donor = build_sample_workflow(), build_variant_workflow()
    child = replace_subgraph(host, "sg_loc", donor, "sg_loc2")
    ids = {n.agent_id for n in child.nodes}
    assert {"plan_a", "loc_a", "fix_1", "rev_1", "test_1"} == ids
    pairs = {(e.source, e.target) for e in child.edges}
    assert ("plan_a", "loc_a") in pairs and ("loc_a", "fix_1") in pairs
    sg = next(s for s in child.subgraphs if s.subgraph_id == "sg_loc")
    assert sg.node_ids == ["plan_a", "loc_a"] and len(sg.internal_edges) == 1
    # 原工作流未被修改
    assert {n.agent_id for n in host.nodes} == {"loc_1", "fix_1", "rev_1", "test_1"}


def test_replacement_rejects_incompatible_input():
    host, donor = build_sample_workflow(), build_variant_workflow()
    # donor 的定位子图只需 issue_text，可移入 host；反向则 host 子图需要 repo_path，donor 上游不提供
    assert check_subgraph_replacement(host, "sg_loc", donor, "sg_loc2")
    rep = check_subgraph_replacement(donor, "sg_loc2", host, "sg_loc")
    assert not rep and any("repo_path" in r for r in rep.reasons)


def test_write_permission_conflict_detected():
    host, donor = build_sample_workflow(), build_variant_workflow()
    # 把 host 定位节点也改成写节点之外的场景：将 donor 修复子图移入 host 的定位槽位 → 会出现两个写者
    donor.subgraphs[1].subgraph_type = SubgraphType.LOCALIZATION
    donor.subgraphs[1].input_interface = _port("i", ["issue_text"])
    donor.subgraphs[1].output_interface = _port("o", ["candidate_files", "evidence"])
    with pytest.raises(OperatorError, match="WRITE_REPO"):
        replace_subgraph(host, "sg_loc", donor, "sg_fix2")


def test_node_id_collision_renamed():
    host, donor = build_sample_workflow(), build_variant_workflow()
    child = replace_subgraph(host, "sg_fix", donor, "sg_fix2")
    ids = [n.agent_id for n in child.nodes]
    assert len(ids) == len(set(ids)) and "selfrev" in ids
    assert ("fix_1", "selfrev") in {(e.source, e.target) for e in child.edges}
    assert ("selfrev", "rev_1") in {(e.source, e.target) for e in child.edges}


# ------------------------------------------------------------------
# 功能子图交叉
# ------------------------------------------------------------------

def test_crossover_produces_valid_children():
    p1, p2 = build_sample_workflow(), build_variant_workflow()
    pairs = find_swappable_pairs(p1, p2)
    assert ("sg_fix", "sg_fix2") in pairs
    assert ("sg_loc", "sg_loc2") not in pairs  # 单向兼容不足以双向交换
    res = subgraph_crossover(p1, p2, rng=random.Random(0))
    assert res.swapped == ("sg_fix", "sg_fix2")
    for child in (res.child1, res.child2):
        WorkflowConfig.model_validate(child.model_dump())  # 再次校验合法
        writers = [n for n in child.nodes if ToolPermission.WRITE_REPO in n.tool_permissions]
        assert len(writers) == 1
    assert "selfrev" in {n.agent_id for n in res.child1.nodes}
    assert "selfrev" not in {n.agent_id for n in res.child2.nodes}


def test_crossover_without_pairs_returns_copies():
    p1 = build_sample_workflow()
    p2 = build_sample_workflow().model_copy(update={"subgraphs": []})
    res = subgraph_crossover(p1, p2, rng=random.Random(0))
    assert res.swapped is None and res.rejected
    assert res.child1 is not p1 and res.child1.model_dump() == p1.model_dump()


# ------------------------------------------------------------------
# 结构化反馈定向变异（模拟 B6/B7 输出）
# ------------------------------------------------------------------

def _feedback(types, targets, confidence=0.8, wf_id="wf_repair_baseline"):
    return MutationFeedback(
        workflow_id=wf_id, trigger_evidence_id="ev_001", target_candidates=targets,
        mutation_type_candidates=types, rationale="assertion failure in separable", confidence=confidence,
    )


EVIDENCE = FailureEvidence(
    evidence_id="ev_001", stage="unit_test", category="assertion_failure",
    message="AssertionError: expected 10, got 8", test_name="test_separability",
    file_path="astropy/modeling/separable.py",
)


def test_modify_prompt_is_idempotent_and_prevents_task_leakage():
    wf = build_sample_workflow()
    m = FeedbackMutator(rng=random.Random(0))
    leaky_fb = _feedback(["modify_prompt"], ["fix_1"]).model_copy(
        update={"rationale": "failed test_separability in astropy/modeling/separable.py on astropy__astropy-12907"}
    )
    out = m.mutate(wf, leaky_fb, EVIDENCE)
    assert out.applied.mutation_type == MutationType.MODIFY_PROMPT
    prompt = next(n for n in out.workflow.nodes if n.agent_id == "fix_1").prompt_template
    assert out.workflow.version == wf.version + 1
    assert "Strategy:" in prompt and "<test_case>" in prompt and "<target_file>" in prompt
    # 防过拟合校验：工作流级模板严禁混入单题具体测试名、文件路径或断言数值
    assert "test_separability" not in prompt
    assert "astropy/modeling/separable.py" not in prompt
    assert "expected 10, got 8" not in prompt

    out2 = m.mutate(out.workflow, leaky_fb, EVIDENCE)
    prompt2 = next(n for n in out2.workflow.nodes if n.agent_id == "fix_1").prompt_template
    assert prompt2.count(FEEDBACK_MARKER) == 1


def test_change_model_and_budget():
    wf = build_sample_workflow()
    m = FeedbackMutator(model_pool=["Qwen3-8B", "GLM-4"], rng=random.Random(0))
    out = m.mutate(wf, _feedback(["change_model"], ["loc_1"]))
    assert next(n for n in out.workflow.nodes if n.agent_id == "loc_1").model_id == "GLM-4"

    timeout_ev = EVIDENCE.model_copy(update={"stage": "timeout", "category": "timeout"})
    out = m.mutate(wf, _feedback(["adjust_budget"], ["fix_1"]), timeout_ev)
    assert next(n for n in out.workflow.nodes if n.agent_id == "fix_1").max_tokens == 6144
    out = m.mutate(wf, _feedback(["adjust_budget"], ["fix_1"]), EVIDENCE)
    assert next(n for n in out.workflow.nodes if n.agent_id == "fix_1").max_tokens < 4096


def test_add_reviewer_splices_inside_subgraph():
    wf = build_sample_workflow()
    out = FeedbackMutator().mutate(wf, _feedback(["add_reviewer"], ["fix_1"]))
    new_id = "rev_fix_1"
    pairs = {(e.source, e.target) for e in out.workflow.edges}
    assert ("fix_1", new_id) in pairs and (new_id, "rev_1") in pairs and ("fix_1", "rev_1") not in pairs
    sg_fix = next(s for s in out.workflow.subgraphs if s.subgraph_id == "sg_fix")
    assert new_id in sg_fix.node_ids and len(sg_fix.internal_edges) == 1


def test_add_tester_uses_stage_without_leaking_test_name():
    out = FeedbackMutator().mutate(build_sample_workflow(), _feedback(["add_tester"], ["rev_1"]), EVIDENCE)
    node = next(n for n in out.workflow.nodes if n.agent_id == "verify_rev_1")
    assert node.role == AgentRole.TESTER
    assert "boundary cases" in node.prompt_template
    assert "test_separability" not in node.prompt_template


def test_remove_node_bypasses_and_protects_writer():
    wf = build_sample_workflow()
    out = FeedbackMutator().mutate(wf, _feedback(["remove_node"], ["fix_1", "rev_1"]))
    assert out.applied.target == "rev_1"  # fix_1 受保护被跳过
    assert any("WRITE_REPO" in s for s in out.skipped)
    assert ("fix_1", "test_1") in {(e.source, e.target) for e in out.workflow.edges}


def test_test_feedback_edge_maps_to_policy_and_keeps_dag():
    wf = build_sample_workflow()
    out = FeedbackMutator().mutate(wf, _feedback(["add_test_feedback_edge"], ["rev_1"]), EVIDENCE)
    assert out.workflow.feedback_policy.route_on_unit_test_fail == "reviewer"
    assert len(out.workflow.edges) == len(wf.edges)


def test_unknown_inputs_are_skipped_not_crashing():
    wf = build_sample_workflow()
    out = FeedbackMutator().mutate(wf, _feedback(["teleport", "modify_prompt"], ["ghost", "loc_1"]))
    assert out.applied.target == "loc_1"
    assert any("teleport" in s for s in out.skipped) and any("ghost" in s for s in out.skipped)

    out = FeedbackMutator().mutate(wf, _feedback(["modify_prompt"], ["loc_1"], wf_id="other"))
    assert out.applied is None and out.workflow.model_dump() == wf.model_dump()
