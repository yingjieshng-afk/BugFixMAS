# BugFixMAS 双边交接隔离目录（`handoff/`）

> **定位**：本目录是本地 **Antigravity（实施者）** 与云端 **Gemini App（思考者）** 之间唯一的隔离交接层。**仅将本目录（`handoff/`）同步至 Google Drive，严禁同步项目源码本体、`.git`、虚拟环境、缓存、密钥或大文件。**

---

## 目录分区与权限边界

| 子目录 | 用途 | 写权限 | Git 跟踪 |
| :--- | :--- | :--- | :---: |
| `snapshots/` | 本地通过 `scripts/sync_handoff.sh` 单向导出的源码/文档只读快照 | 仅本地 Antigravity | ❌ 已忽略 |
| `outbox/` | 本地导出给云端审阅的实验报告摘要/日志节选 | 仅本地 Antigravity | ❌ 已忽略 |
| `inbox/` | 云端 Gemini App 输出的架构方案、任务拆解与代码评审意见 | 仅云端 Gemini App | ❌ 已忽略（临时） |
| `plans/` | 经本地采纳定稿的核心方案文档（按需入库归档） | 本地 Antigravity | ✅ 可入库 |

---

## 标准流转闭环

1. **单向推送快照（本地 → 云端）**：
   ```bash
   ./scripts/sync_handoff.sh src/evolution/ docs/two_stage_execution_plan_v2.md
   # 或一键导出核心审查快照：
   ./scripts/sync_handoff.sh --preset review
   ```
2. **云端思考与评审（Gemini App）**：
   - 仅在 `handoff/` 内读取 `snapshots/` / `outbox/`；
   - 将架构方案或代码评审文档输出至 `handoff/inbox/`（抓大放小、定主干逻辑，不直接修改源码本体）。
3. **本地实施与清理（Antigravity）**：
   - 拉取 `handoff/inbox/` 方案，在源码本体修改代码、运行 `pytest` 与真机校验兜底；
   - 完成后清理临时快照：`./scripts/sync_handoff.sh --clean`。
