"""Stage 3 shared att0 snapshot contract and JSONL persistence helpers.

Strictly decoupled from ``src/interfaces/schema.py`` (zero edits to frozen schema).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

EXPECTED_SCHEMA_SHA256 = "bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2"

ATT0_STAGES: tuple[str, ...] = (
    "patch_apply",
    "empty_delta",
    "compile",
    "repro_fail",
    "regression_fail",
    "reviewer_reject",
    "internal_pass",
)

# Canonical USD per 1M tokens (input, output), aligned with src.evolution.engine.DEFAULT_MODEL_PRICING_USD_PER_1M.
DEFAULT_SNAPSHOT_PRICING_USD_PER_1M: dict[str, tuple[float, float]] = {
    "deepseek-v4.1-flash": (0.14, 0.28),
    "qwen-plus": (0.40, 1.20),
    "qwen-max": (1.60, 6.40),
    "Qwen3-8B": (0.14, 0.28),
    "DeepSeek-V4-Flash": (0.40, 1.20),
    "Qwen-Max": (1.60, 6.40),
}

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_CACHED_GIT_SHA: str | None = None
_CACHED_SCHEMA_SHA: str | None = None


def sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def make_snapshot_id(task_id: str, workflow_id: str, att0_model: str, sample_idx: int) -> str:
    raw = f"{task_id}|{workflow_id}|{att0_model}|{int(sample_idx)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_schema_sha256(repo_root: Path | None = None) -> str:
    global _CACHED_SCHEMA_SHA
    if repo_root is None and _CACHED_SCHEMA_SHA is not None:
        return _CACHED_SCHEMA_SHA
    root = Path(repo_root) if repo_root is not None else _PROJECT_ROOT
    schema_path = root / "src" / "interfaces" / "schema.py"
    if not schema_path.exists():
        return ""
    digest = hashlib.sha256(schema_path.read_bytes()).hexdigest()
    if repo_root is None:
        _CACHED_SCHEMA_SHA = digest
    return digest


def get_code_git_sha(repo_root: Path | None = None) -> str:
    global _CACHED_GIT_SHA
    if repo_root is None and _CACHED_GIT_SHA is not None:
        return _CACHED_GIT_SHA
    root = Path(repo_root) if repo_root is not None else _PROJECT_ROOT
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short=12", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        sha = proc.stdout.strip() if proc.returncode == 0 else "unknown"
    except Exception:
        sha = "unknown"
    if repo_root is None:
        _CACHED_GIT_SHA = sha
    return sha


def estimate_tokens_usd(
    tokens_by_model: Mapping[str, Mapping[str, int] | Sequence[int]],
    model_map: Mapping[str, str] | None = None,
    pricing: Mapping[str, tuple[float, float]] | None = None,
) -> float:
    table = dict(DEFAULT_SNAPSHOT_PRICING_USD_PER_1M)
    if pricing:
        table.update({str(k): (float(v[0]), float(v[1])) for k, v in pricing.items()})
    total = 0.0
    for mkey, counts in (tokens_by_model or {}).items():
        if isinstance(counts, Mapping):
            in_tok = int(counts.get("input", 0) or 0)
            out_tok = int(counts.get("output", 0) or 0)
        elif isinstance(counts, Sequence) and len(counts) >= 2:
            in_tok = int(counts[0] or 0)
            out_tok = int(counts[1] or 0)
        else:
            continue
        resolved = str(model_map.get(mkey, mkey)) if model_map else str(mkey)
        rates = table.get(resolved) or table.get(str(mkey)) or (0.14, 0.28)
        total += (in_tok * rates[0] + out_tok * rates[1]) / 1_000_000.0
    return round(total, 8)


@dataclass
class Att0Snapshot:
    """Frozen post-att0 state snapshot for paired counterfactual D1/D2 interventions."""

    # Identity
    snapshot_id: str
    task_id: str
    repo: str
    base_commit: str
    bug_patch_sha256: str
    workflow_id: str
    localization_mode: str
    att0_model: str
    sample_idx: int
    code_git_sha: str
    schema_sha256: str

    # att0 execution state
    loc_report: str = ""
    search_candidate_files: list[str] = field(default_factory=list)
    inspected_spans: list[dict[str, Any]] = field(default_factory=list)
    precheck_err: str = ""
    att0_patch: str = ""
    att0_apply_info: dict[str, Any] = field(default_factory=dict)
    att0_stage: str = "patch_apply"
    feedback_ctx: str = ""
    att0_failed: bool = True

    # Verifier state
    repro_script: str = ""
    repro_valid: bool = False
    repro_status_on_buggy: str = "not_run"
    repro_out_on_buggy: str = ""
    regression_degenerate: bool = False
    n_regression_files: int = 0

    # Cost & wall clock
    att0_tokens_by_model: dict[str, dict[str, int]] = field(default_factory=dict)
    att0_usd: float = 0.0
    att0_wall_s: float = 0.0

    # Exact replay fidelity fields (backward-compatible defaults)
    att0_in_tokens: int = 0
    att0_out_tokens: int = 0
    route_target: str = "repair"
    search_observations: list[str] = field(default_factory=list)
    search_seed_ctx: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Att0Snapshot":
        raw = dict(data)
        known = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in raw.items() if k in known}
        # Normalize token map values into {"input": int, "output": int}
        tbm = filtered.get("att0_tokens_by_model")
        if isinstance(tbm, Mapping):
            norm_tbm: dict[str, dict[str, int]] = {}
            for k, v in tbm.items():
                if isinstance(v, Mapping):
                    norm_tbm[str(k)] = {
                        "input": int(v.get("input", 0) or 0),
                        "output": int(v.get("output", 0) or 0),
                    }
                elif isinstance(v, (list, tuple)) and len(v) >= 2:
                    norm_tbm[str(k)] = {"input": int(v[0] or 0), "output": int(v[1] or 0)}
            filtered["att0_tokens_by_model"] = norm_tbm
        return cls(**filtered)

    def to_json_line(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json_line(cls, line: str) -> "Att0Snapshot":
        return cls.from_dict(json.loads(line))


def save_snapshots_jsonl(
    path: str | Path,
    snapshots: Sequence[Att0Snapshot],
    *,
    append: bool = False,
) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if append else "w"
    with p.open(mode, encoding="utf-8") as fh:
        for snap in snapshots:
            fh.write(snap.to_json_line() + "\n")
    return p


def load_snapshots_jsonl(path: str | Path) -> list[Att0Snapshot]:
    p = Path(path)
    out: list[Att0Snapshot] = []
    if not p.exists():
        return out
    with p.open("r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            out.append(Att0Snapshot.from_json_line(s))
    return out
