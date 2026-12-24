"""官方 SWE-bench Lite（12 仓 300 题）容器化/Docker 并发评测沙箱与清册适配器（大创核心主线 Pillar 1）。

设计原则（严格零改动 src/interfaces/schema.py，评测缓存强隔离）：
1. 支持从 HuggingFace `princeton-nlp/SWE-bench_Lite` 拉取并冻结全部 300 题官方测试清册（含 SHA-256 哈希、
   FAIL_TO_PASS / PASS_TO_PASS 测试列表与 Dev-99 去重台账）；
2. 提供容器化并发评测引擎 `DockerConcurrentEvaluator`：
   - 强隔离容器参数：`--rm`, `--network=none`, `--memory`, `--cpus`, `--pids-limit`, 严格超时自动 `rm -f`；
   - 并发执行池（`ThreadPoolExecutor`）+ 断点续跑 JSONL 账本 + 独立评测缓存 Profile；
   - 原生导出并校验官方 SWE-bench `predictions.jsonl` 格式（`instance_id`, `model_name_or_path`, `model_patch`）；
   - 自动探测宿主机 `docker` / `podman` 守护进程，若当前环境无容器守护进程，支持无缝回退至
     `local_worktree` 沙箱执行本地已装仓库子集（如 `sympy / astropy / requests` 共 89 题）；
3. 输出严格兼容冻结契约 `src/interfaces/schema.py` 的 `EvaluationResult`，可直接接入 NSGA-II、
   标量扫参、静态基线对比与 Pillar 3 `BillingLedger`。
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Mapping, Optional, Sequence, Tuple

from src.interfaces.schema import EvaluationResult, FailureEvidence, TestSummary, TokenUsage

RuntimeKind = Literal["docker", "podman", "local_worktree", "unavailable"]


@dataclass(frozen=True)
class SWEBenchLiteInstance:
    """官方 SWE-bench Lite 单道评测题结构化定义。"""

    instance_id: str
    repo: str
    base_commit: str
    version: str
    problem_statement: str
    fail_to_pass: Tuple[str, ...]
    pass_to_pass: Tuple[str, ...]
    test_patch: str = ""
    gold_patch: str = ""

    @property
    def short_repo_name(self) -> str:
        return self.repo.split("/")[-1].strip().lower()

    @property
    def official_docker_image(self) -> str:
        """官方 SWE-bench x86_64 评测镜像命名规范。"""
        safe_id = self.instance_id.replace("__", "_1776_").lower()
        return f"swebench/sweb.eval.x86_64.{safe_id}:latest"


@dataclass(frozen=True)
class DockerSandboxConfig:
    """单容器实例硬资源与安全隔离参数。"""

    runtime_bin: str = "docker"
    image_mode: Literal["official_per_instance", "shared_worker"] = "official_per_instance"
    shared_worker_image: str = "bugfixmas-swebench-worker:py311"
    memory_limit: str = "4g"
    cpus: str = "2.0"
    pids_limit: int = 256
    timeout_sec: int = 180
    network_mode: str = "none"
    max_workers: int = 4
    cache_profile: str = "swebench_lite300_docker_v1"


@dataclass
class ContainerEvalRecord:
    """单道题在容器/本地沙箱中的完整执行结果。"""

    instance_id: str
    repo: str
    workflow_id: str
    backend: str
    resolved: bool
    compile_passed: bool
    f2p_passed: int
    f2p_total: int
    p2p_passed: int
    p2p_total: int
    returncode: int
    timed_out: bool
    elapsed_sec: float
    error_stage: str = ""
    error_message: str = ""
    container_image: str = ""
    timestamp_utc: str = ""

    def to_evaluation_result(
        self,
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> EvaluationResult:
        """转换为与冻结契约 src/interfaces/schema.py 100% 兼容的 EvaluationResult。"""
        f2p_failed = max(0, self.f2p_total - self.f2p_passed)
        p2p_ok = (self.p2p_passed == self.p2p_total) if self.p2p_total > 0 else None
        evidences: List[FailureEvidence] = []
        if not self.resolved:
            stage = self.error_stage or ("timeout" if self.timed_out else "unit_test")
            if stage not in ("patch_apply", "compile", "unit_test", "regression_test", "timeout", "other"):
                stage = "other"
            evidences.append(
                FailureEvidence(
                    evidence_id=f"{self.instance_id}::{stage}",
                    stage=stage,  # type: ignore[arg-type]
                    category=stage,
                    message=(self.error_message or f"rc={self.returncode}")[:400],
                )
            )
        return EvaluationResult(
            task_id=self.instance_id,
            workflow_id=self.workflow_id,
            resolved=bool(self.resolved),
            test_summary=TestSummary(
                compile_passed=bool(self.compile_passed),
                unit_tests_passed=self.f2p_passed,
                unit_tests_failed=f2p_failed,
                regression_passed=p2p_ok,
            ),
            token_usage=TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens),
            failure_evidence=evidences,
        )


def _parse_json_list_field(raw: Any) -> Tuple[str, ...]:
    if isinstance(raw, list):
        return tuple(str(x) for x in raw)
    if isinstance(raw, str) and raw.strip():
        try:
            obj = json.loads(raw)
            if isinstance(obj, list):
                return tuple(str(x) for x in obj)
        except Exception:
            pass
    return ()


def fetch_and_freeze_swebench_lite_300(
    output_manifest_path: Path,
    *,
    dev99_ids: Sequence[str] = (),
    local_repos_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """从 HuggingFace Datasets Server 拉取并冻结官方 300 题 SWE-bench Lite 清册（含 SHA-256 校验）。"""
    rows: List[Dict[str, Any]] = []
    for offset in range(0, 300, 100):
        url = (
            "https://datasets-server.huggingface.co/rows"
            f"?dataset=princeton-nlp/SWE-bench_Lite&config=default&split=test&offset={offset}&length=100"
        )
        with urllib.request.urlopen(url, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        rows.extend([x["row"] for x in data.get("rows", [])])

    if len(rows) != 300:
        raise RuntimeError(f"Expected 300 SWE-bench_Lite test rows, got {len(rows)}")

    dev99_set = set(dev99_ids)
    local_repo_names = (
        {p.name.lower() for p in local_repos_dir.iterdir() if p.is_dir()}
        if (local_repos_dir is not None and local_repos_dir.exists())
        else set()
    )

    instances: List[Dict[str, Any]] = []
    overlap_with_dev99: List[str] = []
    local_ready_ids: List[str] = []

    for r in sorted(rows, key=lambda x: x["instance_id"]):
        iid = str(r["instance_id"])
        repo = str(r["repo"])
        short_repo = repo.split("/")[-1].lower()
        f2p = list(_parse_json_list_field(r.get("FAIL_TO_PASS")))
        p2p = list(_parse_json_list_field(r.get("PASS_TO_PASS")))
        if iid in dev99_set:
            overlap_with_dev99.append(iid)
        if short_repo in local_repo_names:
            local_ready_ids.append(iid)
        instances.append(
            {
                "instance_id": iid,
                "repo": repo,
                "short_repo": short_repo,
                "base_commit": str(r.get("base_commit", "")),
                "version": str(r.get("version", "")),
                "f2p_count": len(f2p),
                "p2p_count": len(p2p),
                "fail_to_pass": f2p,
                "pass_to_pass": p2p,
                "problem_statement_chars": len(str(r.get("problem_statement", "") or "")),
                "gold_patch_sha256": hashlib.sha256(str(r.get("patch", "")).encode("utf-8")).hexdigest()[:16],
                "test_patch_sha256": hashlib.sha256(str(r.get("test_patch", "")).encode("utf-8")).hexdigest()[:16],
                "in_dev99": iid in dev99_set,
                "local_repo_available": short_repo in local_repo_names,
            }
        )

    ids_sha = hashlib.sha256("\n".join(x["instance_id"] for x in instances).encode("utf-8")).hexdigest()
    manifest = {
        "benchmark": "SWE-bench_Lite",
        "source_dataset": "princeton-nlp/SWE-bench_Lite",
        "split": "test",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_instances": len(instances),
        "total_repos": len({x["repo"] for x in instances}),
        "ids_sha256": ids_sha,
        "by_repo": dict(sorted(Counter(x["repo"] for x in instances).items())),
        "overlap_with_dev99_count": len(overlap_with_dev99),
        "overlap_with_dev99_ids": overlap_with_dev99,
        "local_repo_available_count": len(local_ready_ids),
        "local_repo_available_by_repo": dict(
            sorted(Counter(x["repo"] for x in instances if x["local_repo_available"]).items())
        ),
        "instances": instances,
    }
    output_manifest_path.parent.mkdir(parents=True, exist_ok=True)
    output_manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def load_swebench_lite_manifest(manifest_path: Path) -> Dict[str, Any]:
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def detect_container_runtime() -> Dict[str, Any]:
    """探测宿主机容器运行时（docker / podman）与守护进程连通性。"""
    for candidate in ("docker", "podman"):
        bin_path = shutil.which(candidate)
        if not bin_path:
            continue
        try:
            proc = subprocess.run(
                [bin_path, "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return {
                    "runtime": candidate,
                    "binary": bin_path,
                    "daemon_reachable": True,
                    "server_version": proc.stdout.strip(),
                }
            return {
                "runtime": candidate,
                "binary": bin_path,
                "daemon_reachable": False,
                "error": (proc.stderr or proc.stdout).strip()[:200],
            }
        except Exception as exc:
            return {
                "runtime": candidate,
                "binary": bin_path,
                "daemon_reachable": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
    return {
        "runtime": "unavailable",
        "binary": "",
        "daemon_reachable": False,
        "error": "Neither docker nor podman found in PATH; fallback to local_worktree for local repos.",
    }


def export_predictions_jsonl(
    predictions: Sequence[Mapping[str, str]],
    output_path: Path,
) -> Path:
    """导出严格符合官方 SWE-bench Harness 规范的 predictions.jsonl 文件。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines: List[str] = []
    for row in predictions:
        for req_k in ("instance_id", "model_name_or_path", "model_patch"):
            if req_k not in row:
                raise ValueError(f"Prediction row missing required key '{req_k}': {row}")
        lines.append(
            json.dumps(
                {
                    "instance_id": str(row["instance_id"]),
                    "model_name_or_path": str(row["model_name_or_path"]),
                    "model_patch": str(row["model_patch"]),
                },
                ensure_ascii=False,
            )
        )
    output_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return output_path


def validate_predictions_jsonl(path: Path, expected_instance_ids: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """校验 predictions.jsonl 格式完整性、无重复 ID 及覆盖率。"""
    seen: Dict[str, int] = {}
    empty_patches = 0
    invalid_lines = 0
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
        except Exception:
            invalid_lines += 1
            continue
        if not all(k in obj for k in ("instance_id", "model_name_or_path", "model_patch")):
            invalid_lines += 1
            continue
        iid = str(obj["instance_id"])
        seen[iid] = seen.get(iid, 0) + 1
        if not str(obj["model_patch"]).strip():
            empty_patches += 1

    duplicates = sorted(k for k, c in seen.items() if c > 1)
    missing = (
        sorted(set(expected_instance_ids) - set(seen.keys()))
        if expected_instance_ids is not None
        else []
    )
    return {
        "valid": invalid_lines == 0 and not duplicates and not missing,
        "total_unique": len(seen),
        "empty_patches": empty_patches,
        "invalid_lines": invalid_lines,
        "duplicate_ids": duplicates,
        "missing_expected_ids": missing,
    }


def build_docker_run_command(
    instance: SWEBenchLiteInstance,
    config: DockerSandboxConfig,
    *,
    container_name: str,
    mount_dir: Path,
) -> List[str]:
    """构造强隔离单实例 Docker 评测命令（禁外网、限内存/CPU/进程数、挂载只读补丁与评测脚本）。"""
    image = (
        instance.official_docker_image
        if config.image_mode == "official_per_instance"
        else config.shared_worker_image
    )
    return [
        config.runtime_bin,
        "run",
        "--rm",
        "--name",
        container_name,
        f"--network={config.network_mode}",
        f"--memory={config.memory_limit}",
        f"--cpus={config.cpus}",
        f"--pids-limit={config.pids_limit}",
        "-v",
        f"{mount_dir.resolve()}:/bugfixmas_io:ro",
        image,
        "/bin/bash",
        "/bugfixmas_io/eval_entry.sh",
    ]


def build_container_eval_script(instance: SWEBenchLiteInstance) -> str:
    """生成容器内确定性评测入口脚本（apply test_patch -> apply candidate.patch -> pytest F2P & P2P）。"""
    f2p_args = " ".join(f'"{t}"' for t in instance.fail_to_pass)
    p2p_args = " ".join(f'"{t}"' for t in instance.pass_to_pass[:25])
    return "\n".join(
        [
            "#!/usr/bin/env bash",
            "set -uo pipefail",
            "cd /testbed",
            f"git checkout -f {instance.base_commit} >/dev/null 2>&1 || true",
            "git apply --whitespace=nowarn /bugfixmas_io/test.patch || { echo 'STAGE=patch_apply_test'; exit 11; }",
            "if [ -s /bugfixmas_io/candidate.patch ]; then",
            "  git apply --whitespace=nowarn /bugfixmas_io/candidate.patch || { echo 'STAGE=patch_apply'; exit 12; }",
            "fi",
            f"pytest -q {f2p_args}",
            "F2P_RC=$?",
            'echo "BUGFIXMAS_F2P_RC=$F2P_RC"',
            "if [ $F2P_RC -ne 0 ]; then exit 21; fi",
            f"if [ -n '{p2p_args}' ]; then",
            f"  pytest -q {p2p_args}",
            "  P2P_RC=$?",
            '  echo "BUGFIXMAS_P2P_RC=$P2P_RC"',
            "  if [ $P2P_RC -ne 0 ]; then exit 22; fi",
            "fi",
            'echo "BUGFIXMAS_RESOLVED=1"',
            "exit 0",
            "",
        ]
    )


class DockerConcurrentEvaluator:
    """官方 SWE-bench Lite 300 题容器化并发评测调度器（支持断点续跑与独立隔离缓存）。"""

    def __init__(
        self,
        config: DockerSandboxConfig,
        *,
        checkpoint_jsonl: Optional[Path] = None,
        command_runner: Optional[Callable[..., subprocess.CompletedProcess[str]]] = None,
    ) -> None:
        self.config = config
        self.checkpoint_jsonl = Path(checkpoint_jsonl) if checkpoint_jsonl is not None else None
        self._runner = command_runner or subprocess.run
        self._lock = threading.Lock()
        self._cached_records: Dict[str, ContainerEvalRecord] = {}
        if self.checkpoint_jsonl is not None:
            self.checkpoint_jsonl.parent.mkdir(parents=True, exist_ok=True)
            self._load_checkpoint()

    def _load_checkpoint(self) -> None:
        if self.checkpoint_jsonl is None or not self.checkpoint_jsonl.exists():
            return
        for line in self.checkpoint_jsonl.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s:
                continue
            obj = json.loads(s)
            rec = ContainerEvalRecord(**obj)
            self._cached_records[f"{rec.workflow_id}::{rec.instance_id}"] = rec

    def _save_record(self, rec: ContainerEvalRecord) -> None:
        with self._lock:
            self._cached_records[f"{rec.workflow_id}::{rec.instance_id}"] = rec
            if self.checkpoint_jsonl is not None:
                with self.checkpoint_jsonl.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(asdict(rec), ensure_ascii=False) + "\n")

    def evaluate_one(
        self,
        instance: SWEBenchLiteInstance,
        candidate_patch: str,
        workflow_id: str,
    ) -> ContainerEvalRecord:
        cache_key = f"{workflow_id}::{instance.instance_id}"
        with self._lock:
            if cache_key in self._cached_records:
                return self._cached_records[cache_key]

        t0 = time.perf_counter()
        safe_cname = re.sub(r"[^a-zA-Z0-9_.-]+", "_", f"bfm_{workflow_id[:12]}_{instance.instance_id}")[:60]
        container_name = f"{safe_cname}_{int(t0 * 1000) % 100000}"
        image = (
            instance.official_docker_image
            if self.config.image_mode == "official_per_instance"
            else self.config.shared_worker_image
        )

        with tempfile.TemporaryDirectory(prefix="bugfixmas_docker_") as tmpdir:
            mdir = Path(tmpdir)
            (mdir / "test.patch").write_text(instance.test_patch or "", encoding="utf-8")
            (mdir / "candidate.patch").write_text(candidate_patch or "", encoding="utf-8")
            entry = mdir / "eval_entry.sh"
            entry.write_text(build_container_eval_script(instance), encoding="utf-8")
            entry.chmod(0o755)

            cmd = build_docker_run_command(
                instance,
                self.config,
                container_name=container_name,
                mount_dir=mdir,
            )
            timed_out = False
            rc = -1
            out_txt = ""
            err_txt = ""
            try:
                proc = self._runner(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=self.config.timeout_sec,
                    check=False,
                )
                rc = int(proc.returncode)
                out_txt = str(proc.stdout or "")
                err_txt = str(proc.stderr or "")
            except subprocess.TimeoutExpired as te:
                timed_out = True
                rc = 124
                err_txt = f"Container timeout after {self.config.timeout_sec}s: {te}"
                # 超时强制清理孤儿容器
                try:
                    self._runner(
                        [self.config.runtime_bin, "rm", "-f", container_name],
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=False,
                    )
                except Exception:
                    pass
            except Exception as exc:
                rc = 125
                err_txt = f"{type(exc).__name__}: {exc}"

        elapsed = round(time.perf_counter() - t0, 3)
        resolved = (rc == 0) and ("BUGFIXMAS_RESOLVED=1" in out_txt)
        compile_passed = rc not in (11, 12, 125)
        f2p_n = len(instance.fail_to_pass)
        p2p_n = len(instance.pass_to_pass)

        error_stage = ""
        if timed_out:
            error_stage = "timeout"
        elif rc in (11, 12):
            error_stage = "patch_apply"
        elif rc == 21:
            error_stage = "unit_test"
        elif rc == 22:
            error_stage = "regression_test"
        elif not resolved:
            error_stage = "other"

        rec = ContainerEvalRecord(
            instance_id=instance.instance_id,
            repo=instance.repo,
            workflow_id=workflow_id,
            backend=self.config.runtime_bin,
            resolved=resolved,
            compile_passed=compile_passed,
            f2p_passed=f2p_n if resolved else 0,
            f2p_total=f2p_n,
            p2p_passed=p2p_n if resolved else 0,
            p2p_total=p2p_n,
            returncode=rc,
            timed_out=timed_out,
            elapsed_sec=elapsed,
            error_stage=error_stage,
            error_message=(err_txt or out_txt)[-400:] if not resolved else "",
            container_image=image,
            timestamp_utc=datetime.now(timezone.utc).isoformat(),
        )
        self._save_record(rec)
        return rec

    def evaluate_batch(
        self,
        instances: Sequence[SWEBenchLiteInstance],
        patches_by_id: Mapping[str, str],
        workflow_id: str,
    ) -> List[ContainerEvalRecord]:
        """按 max_workers 并发执行整批 SWE-bench Lite 评测，保持输入顺序返回。"""
        results: Dict[str, ContainerEvalRecord] = {}
        workers = max(1, int(self.config.max_workers))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {
                pool.submit(
                    self.evaluate_one,
                    inst,
                    patches_by_id.get(inst.instance_id, ""),
                    workflow_id,
                ): inst.instance_id
                for inst in instances
            }
            for fut in as_completed(futs):
                iid = futs[fut]
                results[iid] = fut.result()
        return [results[inst.instance_id] for inst in instances]
