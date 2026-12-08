# Agent Evolution v7 → v8 架构衔接与接口联动规范（`v7_to_v8_bridge_spec`）

> **定位**：在不改动任何已冻结 v7 实验结论、哈希封存与审计口径的前提下，把 v7 已验证靠谱的 **Soft JIT 即时软提醒执行桥接**、**100% N/N 独立回放审计**与 **Gate 0 选池基础设施** 抽离为清晰、可插拔、零代码重复的公共接口，直接衔接下一代 **v8（睁眼复盘 + 纠偏规则库 + 入库考试）**。

---

## 一、v7 实证留给 v8 的四条数据落地先验（来自 [`v7_forensic_handoff_for_v8.json`](../results/agent_evo_v7/v7_forensic_handoff_for_v8.json)）

> 以下均为基于 v7 Gate 2 封存轨迹（`120` 道配对题 / 臂）的**描述性/假说生成诊断**，而非确认性显著性检验。

| v7 实证观察 | 关键数字（`RESET` / `OWN_JIT` / `STATIC_JIT`） | 对 v8 设计的直接指导 |
| :--- | :--- | :--- |
| **1. Soft JIT 执行通道 100% 靠谱** | `6/6`（G1）+ `24/24`（G2）全正；`OWN 60.4%`, `STATIC 75.5%` vs `RESET 13.1%`；`7,228/7,228` 零回放偏差 | v8 **直接复用** `run_v7_task_session()` 的 Soft JIT 投递通道与严格 `+1` 回放审计器，通过 `rule_evaluator_factory` 注入新版规则引擎即可 |
| **2. 盲目催动手与大文件读写拉锯是头号负优化来源** | `AFTER_LARGE_FILE_READ -> SEARCH_IN_FILE` 触发 `162×`（顺从 `64.2%`），伴 `26` 次 ping-pong、描述差 `−15.0 pp`；`READS_NO_EXEC -> APPLY_FIRST_EDIT`（`8` 本，`−15.0 pp`）；`PYTHON_NO_EDIT -> APPLY_FIRST_EDIT`（`18` 本，`−10.0 pp`） | v8 候选规则空间应**剪除或严控**盲目 `APPLY_FIRST_EDIT` 与无冷却大文件读写互催；给非一次性规则增加单题触发上限 / 防 ping-pong 保护 |
| **3. 「改完只跑旧 pytest 就误以为修好了」暴增** | `edited_finish_after_pytest_wrong_logic` 由 `RESET 16` 暴增至 `OWN_JIT 29` / `STATIC_JIT 24`；同时 `STATIC_JIT` 将 `zero_edit_parse_or_repeat_abort` 由 `14` 压至 `1`、将 `pingpong` 由 `29.2%` 压至 `15.0%` | v8 新规则空间应从“催节奏”转向**真实防翻车/纠偏**：① 保留 `AFTER_REPEATED_TOOL_ACTION -> SWITCH_TOOL_STRATEGY`；② 编辑后优先要求**重跑复现脚本验证 Bug 真正消失**（而非仅跑既有 `pytest`）；③ `get_diff` / 测试失败后强制审视回滚；④ 未验证前阻止过早 `finish` |
| **4. 偶发不稳定基线测试需在 Gate 0 拦截** | Block-1 出现 `1/72` 无效习得评分（`precheck_not_failing`，上游测试注释标明 `nondeterministic`）；Block-2 `360/360` 全绿 | v8 选池开启 `curator.py` 新增的 `f2p_precheck_repeats=2` 与 `reject_flaky_comment_hints=True`，在 Gate 0 阶段过滤非确定性 F2P 测试 |

---

## 二、v7 已就绪的 5 大联动组件（`src/agent_evo_v7/` & `src/agent_evo_v6/curator.py`）

| 模块 / 接口 | 职责 | 对 v7 的兼容性 | v8 调用方式 |
| :--- | :--- | :--- | :--- |
| `src/agent_evo_v7/bridge.py`<br>`RuntimeRuleEvaluatorProtocol` | 统一确定性在线/回放评估器协议 `{rules, step_and_select(...)}` | 默认仍实例化 `V7RuleEvaluator`（零行为变更） | v8 实现 `V8CorrectiveRuleEvaluator` 并通过 `run_v7_task_session(..., rule_evaluator_factory=...)` 零拷贝复用沙箱/DSML/USD 上限底座 |
| `src/agent_evo_v7/bridge.py`<br>`GroundedOutcomeFeedback` + `derive_grounded_outcome_feedback` + `format_grounded_outcome_feedback` | **睁眼复盘（Grounded Reflection）**：把训练集真机验证结果压缩为粗粒度标签与摘要，并经正则强制拦截隐藏测试名/补丁/路径泄露 | v7 `outcome_feedback=None`（保持原无真值提示） | v8 在独立训练题评完分后，传入 `run_v7_consolidation_turn(..., outcome_feedback=fb)`，让总结轮基于真实错因提炼规则 |
| `src/agent_evo_v7/bridge.py`<br>`QualificationGateConfig` + `evaluate_qualification_gate` + `build_single_rule_ablation_candidates` | **入库考试（Outcome-Grounded Rule Retention）**：在独立资格集上与等预算 `RESET` 配对验货；要求审计全绿、纯净修复净增量达标、零新增基线破坏、预算受控；否则自动回退空规则本 `[]`（兜底等于 `RESET`） | 纯新增函数，不影响 v7 | v8 先逐条或整本跑资格考题，调用 `evaluate_qualification_gate(...)` 生成带 `decision_sha256` 的入库台账，仅放行考过的规则进入终考 |
| `src/agent_evo_v7/bridge.py`<br>`partition_three_way_splits` + `assert_disjoint_three_way_pools` | **严格三池隔离**：保证 `Train（训练反思） ∩ Qualification（入库考试） ∩ Blind Eval（终考盲测） == ∅`，支持资格集与终考集文件级互斥 | 纯新增函数，不影响 v7 | v8 Gate 0 一次性切分并哈希锁死三池，杜绝选规则过拟合到终考集 |
| `src/agent_evo_v7/stats.py`<br>`independent_v7_audit_and_replay`（作用域增强） & `src/agent_evo_v6/curator.py`（双次 F2P 预检） | 审计器在不改原有 `audit_clean` 语义下，新增 `acq_grading_infra_errors`、`deploy_grading_infra_errors`、`deploy_audit_clean` 与结构化错误清单；`curator.py` 新增 `f2p_precheck_repeats` 和 `reject_flaky_comment_hints` | 原键与默认参数 100% 保持不变 | v8 Gate 0 传 `f2p_precheck_repeats=2, reject_flaky_comment_hints=True`；审计直接区分训练期/资格期/终考期完整性 |

---

## 三、v8 最小闭环数据流草图（待后续送 Astra 评审后冻结）

```mermaid
flowchart LR
    G0["Gate 0 选池<br/>(f2p_precheck_repeats=2,<br/>防 flaky 注释过滤)"] --> SPLIT["三池互斥切分<br/>(partition_three_way_splits)"]
    SPLIT --> TR["Train 训练池<br/>(有结果反馈的睁眼复盘)"]
    SPLIT --> QU["Qualification 入库考试池<br/>(与盲测池文件互斥)"]
    SPLIT --> EV["Blind Eval 终考盲测池<br/>(选规则期间严格封盲)"]

    TR -->|"derive_grounded_outcome_feedback<br/>+ run_v7_consolidation_turn"| CAND["候选纠偏规则本<br/>(可拆分为单条逐一验货)"]
    CAND -->|"run_v7_task_session<br/>(注入 V8 纠偏评估器)"| EXAM["入库考试对比<br/>Candidate vs 等预算 RESET"]
    QU --> EXAM
    EXAM -->|"evaluate_qualification_gate"| GATE{"clean 净升 &<br/>0 新增回归 &<br/>预算达标?"}
    GATE -->|"ADMIT"| KEEP["留存通过考试的规则本<br/>(带 decision_sha256)"]
    GATE -->|"REJECT"| FALLBACK["安全回退空规则本 []<br/>(兜底 = RESET)"]
    KEEP --> FINAL["终考盲测对比<br/>(v8 留存本 vs RESET vs 静态基线)"]
    FALLBACK --> FINAL
    EV --> FINAL
```

---

## 四、直接复现与联动自检命令（全离线、零 API 消耗）

```bash
# 1. 重新生成 v7 -> v8 离线取证先验 JSON（全离线读取封存轨迹）
python3 scripts/analyze_v7_for_v8_priors.py

# 2. 运行全库单元测试（含 v7 冻结测试 + v7->v8 桥接/入库考试/防泄露/三池隔离单测 + schema.py 契约守卫）
pytest -q tests/
```
