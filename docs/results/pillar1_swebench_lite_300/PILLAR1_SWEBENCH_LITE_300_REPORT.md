# Pillar 1 工程交付报告：官方 SWE-bench Lite（12 仓 300 题）冻结清册与 Docker 并发评测底座

- **生成时间**：`2026-12-08T10:17:21.202338+00:00`
- **契约校验**：`src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`（零改动）
- **核心实现**：`src/evaluation/swebench_docker_harness.py` + `docker/Dockerfile.swebench_worker` + `scripts/run_swebench_lite_300.py`

---

## 一、官方 SWE-bench Lite 300 题冻结清册（SHA-256 锁定）

- **数据来源**：`princeton-nlp/SWE-bench_Lite` (`test` split，共 **`300` 题 / `12` 仓库**)
- **清册 SHA-256**：`3cc742abe707ad233b5a1664f339376890c467a29f3bf33afb36314308d647db`
- **与既有 Dev-99 交集核验**：`15` 题重叠（已显式标记 `in_dev99=true`，确保评测时可透明汇报全量 300 题与严格未见去重子集双口径）

| 官方仓库 | SWE-bench Lite 题数 | 本地是否已有源码仓 | 本地 Git 对象库基线可达数 |
| :--- | :---: | :---: | :---: |
| `astropy/astropy` | `6` | 是 | `5` |
| `django/django` | `114` | 需容器/镜像 | `0` |
| `matplotlib/matplotlib` | `23` | 需容器/镜像 | `0` |
| `mwaskom/seaborn` | `4` | 需容器/镜像 | `0` |
| `pallets/flask` | `3` | 需容器/镜像 | `0` |
| `psf/requests` | `6` | 是 | `0` |
| `pydata/xarray` | `5` | 需容器/镜像 | `0` |
| `pylint-dev/pylint` | `6` | 需容器/镜像 | `0` |
| `pytest-dev/pytest` | `17` | 需容器/镜像 | `0` |
| `scikit-learn/scikit-learn` | `23` | 需容器/镜像 | `0` |
| `sphinx-doc/sphinx` | `16` | 需容器/镜像 | `0` |
| `sympy/sympy` | `77` | 是 | `76` |

---

## 二、容器化并发评测底座架构与当前宿主机预检

- **宿主机容器运行时探测**：`runtime=unavailable`，`daemon_reachable=False`（说明：`Neither docker nor podman found in PATH; fallback to local_worktree for local repos.`）
- **本地仓基线可达性**：本地已装 3 仓共覆盖官方 Lite **`89/300`（`29.7%`）** 题，其中 **`81`** 题的 `base_commit` 已在本地 git 历史中直接可达（无需拉取额外历史即可用于本地验证）。
- **强隔离容器并发引擎验收**（`tests/test_pillar1_swebench_harness.py` 全绿）：
  1. 每实例硬隔离参数：`--rm --network=none --memory=4g --cpus=2.0 --pids-limit=256`，超时自动 `rm -f` 销毁孤儿容器；
  2. `ThreadPoolExecutor(max_workers=...)` 并发执行 + JSONL 断点续跑账本 + 独立隔离 Profile（`swebench_lite300_docker_v1`）；
  3. 官方 `predictions.jsonl` 导出器与完整性校验器 + 与冻结 `src/interfaces/schema.py` `EvaluationResult` 100% 兼容适配器。

## 三、在具备 Docker 的 Linux / WSL-Docker / 云主机上一键启动全量 300 题评测

```bash
# 1. 构建共享 Python Worker 镜像（或直接拉取官方 swebench/sweb.eval.x86_64.* 镜像）
docker build -t bugfixmas-swebench-worker:py311 -f docker/Dockerfile.swebench_worker .

# 2. 对任意演化工作流导出的 predictions.jsonl 执行 300 题并发隔离评测
python3 scripts/run_swebench_lite_300.py --eval-docker \
  --predictions outputs/swebench_lite_300/predictions.jsonl \
  --max-workers 4 --timeout-sec 180
```
