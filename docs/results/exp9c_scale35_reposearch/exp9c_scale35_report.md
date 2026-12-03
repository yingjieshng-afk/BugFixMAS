# Exp 9C-Scale35：零先验全仓多跳检索与端到端盲修扩容报告（Unseen Native-Holdout-35, $M = 35$）

> **生成时间**：2026-12-03T00:16:00Z  
> **契约校验**：`src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`（零改动）  
> **零先验模式**：`localization_mode="repo_search"`（完全屏蔽 `target_relpath` 与 `anchor_hint`，强制隐藏测试拒绝名单）

---

## 一、三组零先验盲测全景对比（$M = 35$）

| 实验组 | Workflow ID | Top-1 定位率 | Top-2 定位率 | **端到端盲修率** (↑) | `empty_patch` 率 (↓) | 精确单题均价 (USD) | 精确单修复成本 (`$/fix`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Group_A_KeywordGrep** | `wf_single_agent` | **`7/35 (20.0%)`** | `9/35 (25.7%)` | **`6/35 (17.1%)`** | `25/35 (71.4%)` | `$0.00041` | `$0.00238` |
| **Group_B2_Minimal2Stage** | `wf_minimal_2stage` | **`33/35 (94.3%)`** | `33/35 (94.3%)` | **`10/35 (28.6%)`** | `5/35 (14.3%)` | `$0.00227` | `$0.00793` |
| **Group_H_Evolved_ReAct_Repro** | `wf_minimal_2stage__g0021` | **`35/35 (100.0%)`** | `35/35 (100.0%)` | **`12/35 (34.3%)`** | `5/35 (14.3%)` | `$0.00168` | `$0.00490` |

## 二、配对簇级显著性检验（$M = 35$ 独立任务）

| 对照配对 | 指标 | 均差 | `n10:n01` | 簇级置换 $p$ (双尾) | BCa 95% CI |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `Group_H_Evolved_ReAct_Repro_vs_Group_A_KeywordGrep__resolved` | `resolved` | **`+17.1 pp`** | `6:0` | **`0.0312`** | `[+5.7, +31.4]pp` |
| `Group_H_Evolved_ReAct_Repro_vs_Group_A_KeywordGrep__top1_hit` | `top1_hit` | **`+80.0 pp`** | `28:0` | **`0.0000`** | `[+62.9, +91.4]pp` |
| `Group_H_Evolved_ReAct_Repro_vs_Group_B2_Minimal2Stage__resolved` | `resolved` | **`+5.7 pp`** | `3:1` | **`0.6250`** | `[-2.9, +17.1]pp` |
| `Group_H_Evolved_ReAct_Repro_vs_Group_B2_Minimal2Stage__top1_hit` | `top1_hit` | **`+5.7 pp`** | `2:0` | **`0.5000`** | `[+0.0, +17.1]pp` |
| `Group_B2_Minimal2Stage_vs_Group_A_KeywordGrep__resolved` | `resolved` | **`+11.4 pp`** | `5:1` | **`0.2188`** | `[+0.0, +25.7]pp` |
| `Group_B2_Minimal2Stage_vs_Group_A_KeywordGrep__top1_hit` | `top1_hit` | **`+74.3 pp`** | `27:1` | **`0.0000`** | `[+54.3, +88.6]pp` |
