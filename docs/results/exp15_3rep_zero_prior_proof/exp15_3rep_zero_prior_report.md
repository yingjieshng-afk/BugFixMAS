# Exp 15：100% 零先验全栈端到端 3 独立重复终极验证报告（$M = 35 \times 3 = 315$ 题次）

> **生成时间**：2026-12-03T07:44:53Z  
> **契约校验**：`src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`（零改动）  
> **零先验协议**：`localization_mode="repo_search"`（零目标文件提示、零锚点提示、隐藏测试拒绝名单），3 独立重复 × `M = 35`。

---

## 一、三组零先验 3 独立重复主表（Mean ± Std，每组 `N = 105`）

| 实验组 | **Top-1 定位率 (Mean ± Std)** | **端到端盲修率 (Mean ± Std)** | 逐轮盲修明细 | `compile_fail` | `empty_patch` | 精确单题均价 | 单修复成本 (`$/fix`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Z0_GroupA_KeywordGrep** | **`20.0% ± 0.0%`** | **`17.1% ± 0.0%`** (`18/105`) | `17.1% / 17.1% / 17.1%` | `0` | `70` | `$0.00040` | `$0.00231` |
| **Z1_GroupH_ZeroPrior_Legacy2R** | **`98.1% ± 3.3%`** | **`46.7% ± 1.7%`** (`49/105`) | `45.7% / 48.6% / 45.7%` | `1` | `12` | `$0.00169` | `$0.00362` |
| **Z2_GroupH_ZeroPrior_GuardV2_3R** | **`97.1% ± 0.0%`** | **`39.1% ± 4.4%`** (`41/105`) | `42.9% / 34.3% / 40.0%` | `0` | `10` | `$0.00202` | `$0.00517` |

## 二、题级簇配对显著性检验（$M = 35$ 独立簇）

| 对照配对 | 指标 | 均差 | 题级 胜/平/负 | 簇级置换 $p$ (双尾) | 单侧 $p$ | BCa 95% CI |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `Z2_GroupH_ZeroPrior_GuardV2_3R_vs_Z0_GroupA_KeywordGrep__resolved` | `resolved` | **`+21.90 pp`** | `12/23/0` | **`0.0005`** | `0.0002` | **`[+13.33, +36.19]pp`** |
| `Z2_GroupH_ZeroPrior_GuardV2_3R_vs_Z0_GroupA_KeywordGrep__top1_hit` | `top1_hit` | **`+77.14 pp`** | `28/6/1` | **`0.0000`** | `0.0000` | **`[+60.00, +89.52]pp`** |
| `Z2_GroupH_ZeroPrior_GuardV2_3R_vs_Z1_GroupH_ZeroPrior_Legacy2R__resolved` | `resolved` | **`-7.62 pp`** | `2/26/7` | **`0.0977`** | `0.9863` | **`[-16.19, -0.95]pp`** |
| `Z2_GroupH_ZeroPrior_GuardV2_3R_vs_Z1_GroupH_ZeroPrior_Legacy2R__top1_hit` | `top1_hit` | **`-0.95 pp`** | `1/32/2` | **`1.0000`** | `0.8750` | **`[-3.81, +2.86]pp`** |
| `Z1_GroupH_ZeroPrior_Legacy2R_vs_Z0_GroupA_KeywordGrep__resolved` | `resolved` | **`+29.52 pp`** | `13/22/0` | **`0.0002`** | `0.0001` | **`[+18.10, +46.67]pp`** |
| `Z1_GroupH_ZeroPrior_Legacy2R_vs_Z0_GroupA_KeywordGrep__top1_hit` | `top1_hit` | **`+78.10 pp`** | `28/7/0` | **`0.0000`** | `0.0000` | **`[+61.90, +89.52]pp`** |
