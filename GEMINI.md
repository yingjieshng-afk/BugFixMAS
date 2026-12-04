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
  - **思考强度强约束**：云端 Gemini App 使用 Neon 模型时，思考强度固定为 **High**。**每完成一轮任务后，下一次发往云端的请求（包括写入 `handoff/outbox/` 的任务简报以及提供给用户粘贴给云端的触发指令）首行必须显式附带「请将思考强度调至 High」提示**，避免云端切新对话后回落默认档位。
  - 输出须果断，聚焦主干逻辑与设计取舍，不在云端对语法细节、本地环境兼容性或边缘情况反复空转自查。
- **实施者（Antigravity / 本地主力：`[账号A]` 与 `[账号B]`）**：
  - 负责从 `handoff/inbox/` 拉取方案，在源码本体改写代码、运行 `pytest` 单元测试与真实环境校验、排查报错兜底，以及执行 `handoff/` 清理与 Git 归档。
- **外部 GPT 顾问分级咨询路由（双账号共享，优先直连 API，零浏览器依赖）**：
  - **高难架构与方法学决策（`gpt-6.2-astra`）**：涉及核心架构思路、实验设计取舍、统计口径终审或顶会论文框架等高难问题时，优先通过 `python3 scripts/ask_gpt_advisor.py --tier astra ...` 咨询 **`gpt-6.2-astra`**。
  - **一般工程与日常问题（以本地 `[账号A]` / `[账号B]` 为主，按需辅以 `gpt-6.2-sol`）**：常规编码、排障、脚本迭代与数据整理主要由本地 `[账号A]` 与 `[账号B]` 直接解决，必要时可通过 `--tier sol` 咨询 **`gpt-6.2-sol`** 做辅助交叉核对。
  - **密钥、实验通道与核心知识产权强隔离红线**：
    - API 地址与密钥仅保存在已忽略的共享 `/home/eternity/swe_bench_b/.env`（`BugFixMAS/.env` 软链指向同文件，变量名：`GPT_ADVISOR_BASE_URL`、`GPT_ADVISOR_API_KEY`、`GPT_ADVISOR_ASTRA_MODEL`、`GPT_ADVISOR_SOL_MODEL`），严禁与实验主力 `OPENAI_API_KEY` 混用，严禁写入源码、`GEMINI.md`、`CHAT.md`、`handoff/` 或任何 Git 提交。
    - **严禁将 GPT API 用于任何实验评测**：所有基准实验与消融评测必须**仅使用实验主力 `OPENAI_API_KEY`（DashScope Qwen 通道）**，严禁使用 `GPT_ADVISOR_API_KEY` 跑实验测试；GPT API 仅限顾问咨询用途。
    - **严禁向第三方 API 中转（`gpt-6.2-astra` / `gpt-6.2-sol`）泄露核心代码与核心思路**：提问前必须彻底脱敏抽象，仅可发送通用的统计学、实验方法学或匿名抽象架构问题，**严禁粘贴或上传项目核心源码（`src/`）、核心进化算子、护栏完整设计细节、私有提示词或未公开核心创新思路**。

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
