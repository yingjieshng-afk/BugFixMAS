# Route 2 备忘录：基于已积累真机轨迹的开源代码模型参数微调（SFT / DPO / RLVR）

> **状态**：**已保存归档，暂缓执行**（当前优先推进 Route 1 —— Agent Evolution v8「睁眼复盘 + 纠偏规则库 + 入库考试」）。待后续具备本地或云端 GPU 算力时可直接启用本方案。

---

## 一、本地已沉淀的高质量真机轨迹数据资产（零额外采集费）

仓库本地 `outputs/`（受 `.gitignore` 保护，未推送远端）已完整保存大量带**真实 `sympy` / `sqlfluff` 自动 F2P+P2P 隐藏测试标签**的多步交互修 Bug 轨迹：

| 数据源目录 | 轨迹规模（近似） | 核心价值 |
| :--- | :---: | :--- |
| `outputs/agent_evo_v7/` | `486` 条多步交互轨迹（G1 `54` + G2 `432`）+ `90` 次反思 | **同题三臂配对轨迹**（`RESET` / `OWN_JIT` / `STATIC_JIT`），天然包含同题成功 vs 失败 DPO 偏好对（例如 `13` 组 `RESET` 纯净修复而 `OWN_JIT` 失败、`18` 组 `STATIC_JIT` 纯净修复而 `OWN_JIT` 失败）与精确 `clean_resolved` / `base_broken` 双标签 |
| `outputs/agent_evo_v61/` & `outputs/agent_evo_v6/` | `96` 条零路径提示多步轨迹 | 纯净零提示定位—编辑—验证轨迹，含畸形 DSML 负样本 |
| `outputs/agent_evo_v51/` & `outputs/agent_evo_v5/` | `340` 条配对修复轨迹（`N=150` + `N=20`） | 含基线回归双剖析标签与事务宏调用轨迹 |
| `outputs/stage4_ontogeny/` & `outputs/stage4_hybrid_frontier/` | `> 500` 条多步交互轨迹 | 覆盖 `ALWAYS_CUR` 局部收敛行为正样本 |

---

## 二、后续启用时的三条低门槛微调路径（需开源权重 + GPU）

1. **Rejection-Sampled SFT（最稳起步，单卡 24GB LoRA 可跑）**：
   - 仅筛选 `clean_resolved == True` 且 `base_broken == False`、`parse_errors == 0`、`reparse_discrepancies == 0` 的纯净成功轨迹，对 `Qwen2.5-Coder-7B-Instruct` 或 `Qwen3-8B` 做工具调用格式 + 复现—编辑—回归验证完整链路的 LoRA SFT。
2. **Paired Trajectory DPO（直击 v7 暴露的补丁质量瓶颈）**：
   - 直接抽取同题上 `(chosen = clean_resolved 轨迹, rejected = edited_wrong_patch / base_broken / pingpong 轨迹)` 配对样本，强化“编辑后重跑复现脚本确认真修复 + 零回归”偏好。
3. **在线 RLVR（可验证奖励强化学习，需多卡环境）**：
   - 直接复用本项目已验证的 `F2PPatchEvaluator` + `grade_one_submission_base_regression` 沙箱作为确定性二元奖励函数：`R = +1.0 (clean_resolved) / -0.5 (base_broken) / 0.0 (other)`。

## 三、启动前提（防数据污染铁律）
- 若未来启动 Route 2，**严禁将任何已用作训练样本的历史 commit 放进评测集**；必须调用 `src/agent_evo_v6/curator.py`（开启 `f2p_precheck_repeats=2, reject_flaky_comment_hints=True`）并排除全部既有 `outputs/` 与 `docs/results/` 中已触碰 commit，构建全新零重叠终考集。
