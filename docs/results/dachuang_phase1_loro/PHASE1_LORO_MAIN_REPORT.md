# 大创 Phase 1 核心主结果报告：12 仓库严格 LORO 自适应工作流路由（Clean-255 主分析）

- **生成时间 (UTC)**：`2026-12-21T17:01:03.834865+00:00`
- **预注册文件**：`docs/plans/DACHUANG_PREREGISTRATION_V1.json`
- **接口契约 SHA-256**：`bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`（零改动）
- **主分析子集**：`Clean-255`（12 仓全覆盖，剔除 Dev-99 15 题与 HardBone-2 30 题，SHA-256 = `b6c358dae899e86475f76f71287ddd5096fd7c027eb022853c6b7174148d78ba`）
- **研究口径诚实声明**：本阶段基于同一模型（`deepseek-v4.1-flash`）、官方 Docker 判卷、`repeat_id=1` 单种子冻结运行语料的**回顾性二次分析（Retrospective Secondary Analysis）**；跨仓泛化独立单位为 **12 个仓库**（非 255 个独立样本），所有置信区间均为 12 仓聚类 Bootstrap 95% CI。
- **成本双口径声明**：主成本指标为 **Cache-Aware API Billing Cost (`billed_usd`)**（DashScope 实付含缓存账单），并列报告 **无缓存原价 (`raw_usd`)**；Mode B 采用严格离线两阶段独立组合（升级时成本累加 `c1+c2`，假设零跨运行缓存共享，最终结果仅取 Stage 2 补丁）。

## 一、主结果表（Primary `Clean-255`，12 仓 LORO，统一模型 `deepseek-v4.1-flash`）

| 方法 / 策略 | 类别 | 修复数 (N=255) | 微平均修复率 (12仓聚类95% CI) | 12仓宏平均 | 回归率 | 单题实付 `billed` | 每修复实付 | 单题原价 `raw` | `C_search` | 升级率 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Group_A_SingleAgent` | fixed_internal | `33/255` | **`12.94%`** [2.4%, 19.0%] | `5.39%` | `9.80%` | `$0.00031` | `$0.00240` | `$0.00031` | `$0.0000` | — |
| `Group_B4_Standard4Stage` | fixed_internal | `63/255` | **`24.71%`** [10.4%, 32.6%] | `18.95%` | `11.76%` | `$0.00144` | `$0.00584` | `$0.00144` | `$0.0000` | — |
| `NSGA2_Hybrid_Build2_CUR` | fixed_internal | `127/255` | **`49.80%`** [32.7%, 57.6%] | `37.53%` | `8.63%` | `$0.00551` | `$0.01107` | `$0.01768` | `$0.5016` | — |
| `Build2_Vanilla_Ablation` | fixed_internal | `129/255` | **`50.59%`** [33.8%, 58.1%] | `38.30%` | `6.27%` | `$0.00524` | `$0.01036` | `$0.01686` | `$0.0000` | — |
| `External_Agentless` | reference_external | `102/255` | **`40.00%`** [26.7%, 46.7%] | `35.34%` | `18.04%` | `$0.00468` | `$0.01171` | `$0.00642` | `$0.0000` | — |
| `External_SWE-agent` | reference_external | `110/255` | **`43.14%`** [24.7%, 51.5%] | `33.47%` | `12.94%` | `$0.01336` | `$0.03097` | `$0.05137` | `$0.0000` | — |
| `StaticBest_Fold` | loro_baseline | `129/255` | **`50.59%`** [33.8%, 58.1%] | `38.30%` | `6.27%` | `$0.00524` | `$0.01036` | `$0.01686` | `$0.0000` | — |
| `Heuristic_v1` | rule_router | `129/255` | **`50.59%`** [33.8%, 58.1%] | `38.30%` | `6.27%` | `$0.00522` | `$0.01031` | `$0.01675` | `$0.0000` | — |
| `ModeA_PreExec_Internal4` | routed_mode_a | `124/255` | **`48.63%`** [30.0%, 58.6%] | `34.29%` | `9.02%` | `$0.00516` | `$0.01061` | `$0.01635` | `$0.5016` | — |
| `ModeA_PreExec_Ablation_PlusS1` | ablation_s1 | `121/255` | **`47.45%`** [27.4%, 57.6%] | `32.96%` | `8.24%` | `$0.00500` | `$0.01053` | `$0.01582` | `$0.5016` | — |
| `ModeB_Internal4_Cascade_PRIMARY` | routed_mode_b_primary | `133/255` | **`52.16%`** [35.0%, 59.9%] | `39.21%` | `7.84%` | `$0.00618` | `$0.01185` | `$0.01990` | `$0.5016` | 14.9% |
| `ModeB_Internal4_Ablation_PlusS1` | ablation_s1 | `134/255` | **`52.55%`** [35.9%, 60.3%] | `41.29%` | `7.84%` | `$0.00646` | `$0.01229` | `$0.02080` | `$0.5016` | 19.2% |
| `ModeB_CostSave_CheapFirst` | routed_mode_b_costsave | `127/255` | **`49.80%`** [32.0%, 57.9%] | `37.52%` | `6.27%` | `$0.00650` | `$0.01305` | `$0.01771` | `$0.0000` | 96.1% |
| `ModeB_Ext6_Cascade` | routed_mode_b_ext6 | `130/255` | **`50.98%`** [35.0%, 58.2%] | `38.99%` | `8.63%` | `$0.00609` | `$0.01195` | `$0.01912` | `$0.5016` | 13.7% |
| `Oracle_Internal4_DIAGNOSTIC` | diagnostic_oracle | `148/255` | **`58.04%`** [38.9%, 67.1%] | `46.77%` | `4.71%` | `$0.00193` | `$0.00332` | `$0.00537` | `$0.0000` | — |
| `Oracle_All6_DIAGNOSTIC` | diagnostic_oracle | `159/255` | **`62.35%`** [45.6%, 70.2%] | `53.92%` | `4.31%` | `$0.00232` | `$0.00372` | `$0.00624` | `$0.0000` | — |

## 二、预注册主终点（PE1）与 Secondary Holm-Bonferroni（m=4）统计检验（vs `StaticBest_Fold`）

| 检验项 | 净增益 `Δ` (微平均) | 12仓聚类 95% CI | 12仓宏平均 `Δ` | 精确 McNemar (`n10:n01`, `p`) | Holm 校正 `p` | 单题 `billed` 变化 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **PE1 (PRIMARY): `ModeB_Internal4_Cascade`** | **`+1.57 pp`** | `[-1.37, +3.88] pp` | `+0.91 pp` | `6:2` (`p=0.289062`) | Primary (`α=0.05`) | `+17.9%` (`$+0.00094`) |
| SE1: `ModeA_PreExec_Internal4` (TOST NI `-2.0pp`: `False`) | `-1.96 pp` | `[-14.29, +3.12] pp` | `-4.01 pp` | `9:14` (`p=0.404873`) | `1.000000` | `-1.6%` (`$-0.00009`) |
| SE2: `ModeB_CostSave_CheapFirst` | `-0.78 pp` | `[-2.48, +0.00] pp` | `-0.78 pp` | `0:2` (`p=0.500000`) | `1.000000` | `+23.9%` (`$+0.00126`) |
| SE3: `ModeB_Ext6_Cascade` (+Agentless MV10) | `+0.39 pp` | `[-1.44, +3.39] pp` | `+0.69 pp` | `3:2` (`p=1.000000`) | `1.000000` | `+16.2%` (`$+0.00085`) |
| SE4: `No-Django 11-Repo` (`N=141`) | `+0.00 pp` | `[-2.60, +1.96] pp` | `-1.74 pp` | `1:1` (`p=1.000000`) | `1.000000` | `+19.5%` (`$+0.00107`) |

## 三、敏感性队列对照（`Unseen-270` & `Full-300`，回顾性对照）

- **Unseen-270** (`N=270`): `StaticBest_Fold` = `139/270 (51.48%)` → `ModeB_Internal4` = **`142/270 (52.59%)`** (`+1.11 pp`, McNemar `p=0.507812`, billed `$0.00627`) | `ModeB_Ext6` = **`139/270 (51.48%)`** (`+0.00 pp`, McNemar `p=1.000000`, billed `$0.00616`)
- **Full-300** (`N=300`): `StaticBest_Fold` = `153/300 (51.00%)` → `ModeB_Internal4` = **`160/300 (53.33%)`** (`+2.33 pp`, McNemar `p=0.092285`, billed `$0.00642`) | `ModeB_Ext6` = **`160/300 (53.33%)`** (`+2.33 pp`, McNemar `p=0.092285`, billed `$0.00642`)

## 四、离线搜索开销（`C_search`）与盈亏平衡分账

- `NSGA2_Hybrid_Build2_CUR` Stage-1 一次性搜索费 `C_search = $0.5016`；Router v4 12 仓 LORO 拟合 API 费用 `$0.0000`（本地 CPU 耗时 `55.758s`）。
- 严格遵守成本回本适用条件：仅当质量非劣且 `c_base > c_ours` 时计算 `N_break_even`；当修复率显著提升时同步对照 `Cost/Fix` 及相对重型固定基线 `External_SWE-agent`（`$0.0137/题`）的回本题数：
  - `ModeA_PreExec_Internal4`: `mean_billed=$0.00516`, `cost/fix=$0.01061`, `N*_vs_StaticBest=5838`, `N*_vs_SWEagent=62`
  - `ModeB_CostSave_CheapFirst`: `mean_billed=$0.00650`, `cost/fix=$0.01305`, `N*_vs_StaticBest=None`, `N*_vs_SWEagent=0`
  - `ModeB_Internal4_Cascade_PRIMARY`: `mean_billed=$0.00618`, `cost/fix=$0.01185`, `N*_vs_StaticBest=None`, `N*_vs_SWEagent=70`
  - `ModeB_Ext6_Cascade`: `mean_billed=$0.00609`, `cost/fix=$0.01195`, `N*_vs_StaticBest=None`, `N*_vs_SWEagent=70`

## 五、探索性零参数机制诊断（Strictly Exploratory — 不替代预注册 PE1）

- 目的：检验当不拟合任何权重、仅依据 Stage 1 可观测非收敛信号触发离线独立级联（`Build2 -> NSGA2`）时的无过拟合下界：
  - `exploratory_empty_patch_to_nsga2`: **`134/255 (52.55%)`**, 升级 `24` 题 (`9.4%`), McNemar `n10:n01 = 5:0` (`Δ=+1.96 pp`, `p=0.06250`), `billed=$0.00585`, `raw=$0.01883`
  - `exploratory_non_finish_to_nsga2`: **`136/255 (53.33%)`**, 升级 `103` 题 (`40.4%`), McNemar `n10:n01 = 12:5` (`Δ=+2.75 pp`, `p=0.14346`), `billed=$0.00783`, `raw=$0.02525`

## 六、G1 独立自动化审计结论：**`PASS`**

- 详细机审报告：`docs/results/dachuang_phase1_loro/G1_AUDIT_REPORT.json`
- 主结果冻结 CSV：`docs/results/dachuang_phase1_loro/phase1_main_result_table_clean255.csv`
