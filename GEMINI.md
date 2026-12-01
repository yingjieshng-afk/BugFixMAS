# BugFixMAS 双边协作与隔离运行规范（Project Rules）

> 本规则由本地 **Antigravity** 自动加载，对所有会话强制生效，用于约束本地主力与云端 **Gemini App** 之间的权限边界、目录隔离与单向交接流转。

---

## 1. 目录与同步隔离（防崩盘）

1. **独立交接目录**：项目根目录下的 `handoff/` 是唯一允许同步至 Google Drive 的交接层，**严禁将源码本体（`src/`、`scripts/`、`tests/` 等）放进网盘双向同步**。
2. **Git 忽略边界**：`.gitignore` 默认忽略 `handoff/` 下的全部临时交换文件与只读快照（`handoff/snapshots/`、`handoff/inbox/`、`handoff/outbox/`），仅放行 `handoff/README.md` 与定稿方案目录 `handoff/plans/` 按需入库。
3. **重型与敏感文件黑名单**：严禁将 `.git/`、`.env*` / API 密钥、虚拟环境（`.venv/`、`venv/`、`.lazy_envs/`）、`node_modules/`、缓存（`__pycache__/`、`.pytest_cache/`、`outputs/`）、数据集（`dataset/`、`backups/`、`*.tar.gz`、`*.zip`、`*.parquet`）及大模型权重（`*.pt`、`*.pth`、`*.bin`、`*.safetensors`、`*.gguf`）导出至 `handoff/` 或同步盘。

---

## 2. 双边角色分工（抓大放小，不重复干活）

- **思考者（Gemini App / 云端大脑）**：
  - 负责前期调研、任务拆解、架构方案设计、核心代码审查与风险排查。
  - 输出须果断，聚焦主干逻辑与设计取舍，不在云端对语法细节、本地环境兼容性或边缘情况反复空转自查。
- **实施者（Antigravity / 本地主力）**：
  - 负责从 `handoff/inbox/` 拉取云端方案，在源码本体改写代码、运行 `pytest` 单元测试与真实环境校验、排查报错兜底，以及执行 `handoff/` 清理与 Git 归档。

---

## 3. 读写权限与流转规范（防冲突）

1. **单边写权限铁律**：
   - **本地 Antigravity**：拥有全项目读写和删除权限（唯一源码写者）。
   - **云端 Gemini App**：仅限在 `handoff/` 内读取快照（`snapshots/`、`outbox/`）并在 `handoff/inbox/` 输出方案或评审文档，**绝不同时修改同一份源码文件**。
2. **单向推快照审查流转**：
   - 需要云端审查代码或设计方案时，**必须**通过 `./scripts/sync_handoff.sh <路径...>`（或 `--preset review`）将目标代码单向拷贝至 `handoff/snapshots/`，严禁手动全仓拷入或开启双向同步；
   - 本地 Antigravity 按云端方案改完源码并通过本地测试后，及时执行 `./scripts/sync_handoff.sh --clean` 清理临时交换快照；若云端方案已定稿需留存，移入 `handoff/plans/` 或 `docs/` 后入库。

---

## 4. 本项目固有工程红线（持续生效）

1. **接口契约零改动**：严禁修改 `src/interfaces/schema.py`（由 `tests/test_contract_integrity.py` 通过 SHA-256 哈希自动守卫）。
2. **评测缓存强隔离**：新增实验必须写入独立缓存 Profile，严禁污染历史基线缓存记录。
3. **密钥零提交**：任何 `git commit` 与 `handoff/` 导出均须确保无 `sk-` / `API_KEY=` 泄漏。
