import pytest
from src.interfaces.schema import (
    AgentNodeSpec,
    AgentRole,
    EvaluationResult,
    FunctionalSubgraphSpec,
    MutationFeedback,
    SubgraphPortSpec,
    SubgraphType,
    ToolPermission,
    WorkflowConfig,
    WorkflowEdge,
)


def build_sample_workflow() -> WorkflowConfig:
    nodes = [
        AgentNodeSpec(
            agent_id="loc_1",
            role=AgentRole.LOCALIZER,
            prompt_template="Locate buggy files and functions for the issue.",
            model_id="Qwen3-8B",
            tools=["search_code", "read_file"],
            tool_permissions=[ToolPermission.READ_ONLY],
        ),
        AgentNodeSpec(
            agent_id="fix_1",
            role=AgentRole.REPAIR,
            prompt_template="Generate unified diff patch based on localization.",
            model_id="DeepSeek-V4-Flash",
            backend="sweagent",
            tools=["edit_file", "bash"],
            tool_permissions=[ToolPermission.WRITE_REPO],
        ),
        AgentNodeSpec(
            agent_id="rev_1",
            role=AgentRole.REVIEWER,
            prompt_template="Review patch for regression risks.",
            model_id="Qwen3-8B",
            tools=["read_file"],
            tool_permissions=[ToolPermission.READ_ONLY],
        ),
        AgentNodeSpec(
            agent_id="test_1",
            role=AgentRole.TESTER,
            prompt_template="Run pytest and collect failure logs.",
            model_id="Qwen3-8B",
            tools=["run_pytest"],
            tool_permissions=[ToolPermission.EXEC_TEST],
        ),
    ]
    edges = [
        WorkflowEdge(source="loc_1", target="fix_1", data_key="localization_report"),
        WorkflowEdge(source="fix_1", target="rev_1", data_key="candidate_patch"),
        WorkflowEdge(source="rev_1", target="test_1", data_key="reviewed_patch"),
    ]
    subgraphs = [
        FunctionalSubgraphSpec(
            subgraph_id="sg_loc",
            subgraph_type=SubgraphType.LOCALIZATION,
            node_ids=["loc_1"],
            internal_edges=[],
            input_interface=SubgraphPortSpec(port_name="issue_in", required_fields=["issue_text", "repo_path"]),
            output_interface=SubgraphPortSpec(port_name="loc_out", required_fields=["candidate_files", "evidence"]),
        ),
        FunctionalSubgraphSpec(
            subgraph_id="sg_fix",
            subgraph_type=SubgraphType.PATCH_GENERATION,
            node_ids=["fix_1"],
            internal_edges=[],
            input_interface=SubgraphPortSpec(port_name="loc_in", required_fields=["candidate_files", "evidence"]),
            output_interface=SubgraphPortSpec(port_name="patch_out", required_fields=["diff_patch"]),
        ),
    ]
    return WorkflowConfig(
        workflow_id="wf_repair_baseline",
        version=1,
        description="4-stage SWE-bench repair workflow",
        nodes=nodes,
        edges=edges,
        subgraphs=subgraphs,
    )


def test_valid_workflow_and_evomas_export(tmp_path):
    wf = build_sample_workflow()
    yaml_file = tmp_path / "wf.yaml"
    wf.save_yaml(yaml_file)
    reloaded = WorkflowConfig.load_yaml(yaml_file)
    assert reloaded.workflow_id == "wf_repair_baseline"

    evomas_cfg = reloaded.to_evomas_dict()
    assert evomas_cfg["topology"]["reports_to"]["loc_1"] == ["fix_1"]
    assert evomas_cfg["agents"]["fix_1"]["agent_type"] == "SWEAgent"


def test_cycle_detection_fails():
    wf = build_sample_workflow()
    with pytest.raises(ValueError, match="DAG"):
        WorkflowConfig(
            workflow_id="wf_cycle",
            nodes=wf.nodes,
            edges=wf.edges + [WorkflowEdge(source="test_1", target="loc_1")],
        )


def test_dual_write_permission_fails():
    wf = build_sample_workflow()
    wf.nodes[2].tool_permissions = [ToolPermission.WRITE_REPO]
    with pytest.raises(ValueError, match="WRITE_REPO"):
        WorkflowConfig(workflow_id="wf_conflict", nodes=wf.nodes, edges=wf.edges)


def test_partner_b_interfaces():
    eval_res = EvaluationResult.model_validate({
        "task_id": "astropy__astropy-12907",
        "workflow_id": "wf_repair_baseline",
        "resolved": False,
        "test_summary": {"compile_passed": True, "unit_tests_passed": 8, "unit_tests_failed": 1, "regression_passed": None},
        "token_usage": {"input_tokens": 3000, "output_tokens": 1200},
        "failure_evidence": [{
            "evidence_id": "ev_001",
            "stage": "unit_test",
            "category": "assertion_failure",
            "message": "AssertionError: expected 10, got 8",
            "test_name": "test_separability",
            "file_path": "astropy/modeling/separable.py",
        }],
    })
    assert eval_res.token_usage.total_tokens == 4200

    fb = MutationFeedback.model_validate({
        "workflow_id": "wf_repair_baseline",
        "trigger_evidence_id": "ev_001",
        "target_candidates": ["fix_1"],
        "mutation_type_candidates": ["modify_prompt", "add_test_feedback_edge"],
        "rationale": "单元测试断言失败，建议检查修复逻辑及测试反馈传递",
        "confidence": 0.65,
    })
    assert fb.confidence == 0.65
