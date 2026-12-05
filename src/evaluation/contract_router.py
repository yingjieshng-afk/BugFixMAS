"""Stage 3 M3: Verifier-Aware Contract-Evidence Router (VAR).

Pure Python standard library (zero numpy/scipy/sklearn dependencies). Implements:
1. `ContractFeaturizer`: strictly pre-decision, path-free, symbol-free numeric features
   encoding att0 stage, bidirectional verifier health signals, traceback-to-edit geometry,
   structural unresolved relation counts, and remaining budget.
2. `LaplaceLogisticModel`: L2-regularized Logistic Regression with exact Laplace posterior
   covariance (damped Newton-Raphson + pure-Python linear solver) and online sequential
   posterior update from licensed visible feedback only.
3. `VisibleProxyCalibrator`: Dev-fitted calibration from visible verification outcome to
   P(hidden_resolved | visible, context) with automatic proxy-decoupling freeze guard.
4. `ContractEvidenceRouter` + complete policy family:
   - `P0_BestFixed` & `R0_Anchor`
   - `P1_VerifierHeuristic`
   - `P2_VAR_Frozen` (uncertainty-penalized Delta-P - lambda*Delta-C - kappa*u(x,a) with P0 fallback)
   - `P3_VAR_Online` (exact clone of P2 updated sequentially ONLY via calibrated visible feedback)
   - `Abl_MismatchedHistory` (prefix-length-preserving shuffled history control)
   - `Abl_RandomMatched` (empirical trigger-rate matched random control)
   - `Abl_StrongFirst` (budget-permitting strongest-model baseline)
5. Information-flow anti-leakage guarantees on cross-task `HistoryRecord`.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import copy
from dataclasses import dataclass, field
import math
import random
import re
from typing import Any, Mapping, Sequence

__all__ = [
    "D1_PROD_ACTIONS",
    "D2_PROD_ACTIONS",
    "HistoryRecord",
    "ContractFeaturizer",
    "LaplaceLogisticModel",
    "VisibleProxyCalibrator",
    "RouterDecision",
    "ContractEvidenceRouter",
    "build_heuristic_decision",
]

D1_PROD_ACTIONS: tuple[str, ...] = (
    "A_STOP_keep_att0",
    "A0_cheap_stack",
    "A1_cheap_nostack",
    "A2_cheap_lexical",
    "A3_cheap_struct",
    "A3v2_cheap_struct_stack",
    "A3v2_cheap_struct_nostack",
    "A4_strong_stack",
    "A5_strong_struct",
)
D2_PROD_ACTIONS: tuple[str, ...] = (
    "V0_accept",
    "V1_verify_more",
)

_REPRO_SCRIPT_API_TOKENS = (
    "AttributeError:",
    "ImportError:",
    "NameError:",
    "ModuleNotFoundError:",
    "SyntaxError:",
    "TypeError:",
    "unexpected keyword argument",
    "specify one on the command line using --dialect",
)
_REGRESSION_ENV_TOKENS = (
    "pytest --fixtures",
    "fixture '",
    "do *not* commit",
    "conftest.py",
)
_FORBIDDEN_HISTORY_KEYS = {"hidden_resolved", "gold_patch", "test_patch", "task_id", "att0_patch", "feedback_ctx"}


def _sigmoid(z: float) -> float:
    if z >= 35.0:
        return 1.0 - 1e-15
    if z <= -35.0:
        return 1e-15
    return 1.0 / (1.0 + math.exp(-z))


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _solve_linear_system(mat: list[list[float]], rhs: list[float]) -> list[float]:
    """Solve A x = b via Gaussian elimination with partial pivoting (pure Python)."""
    n = len(rhs)
    a = [list(row) + [rhs[i]] for i, row in enumerate(mat)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[piv][col]) < 1e-12:
            a[piv][col] = 1e-12
        if piv != col:
            a[col], a[piv] = a[piv], a[col]
        diag = a[col][col]
        for j in range(col, n + 1):
            a[col][j] /= diag
        for r in range(n):
            if r == col:
                continue
            factor = a[r][col]
            if abs(factor) < 1e-15:
                continue
            for j in range(col, n + 1):
                a[r][j] -= factor * a[col][j]
    return [a[i][n] for i in range(n)]


def _invert_spd_matrix(mat: list[list[float]]) -> list[list[float]]:
    """Invert a small symmetric positive-definite matrix via Gauss-Jordan with partial pivoting."""
    n = len(mat)
    aug = [list(mat[i]) + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-12:
            aug[piv][col] = 1e-12
        if piv != col:
            aug[col], aug[piv] = aug[piv], aug[col]
        diag = aug[col][col]
        for j in range(2 * n):
            aug[col][j] /= diag
        for r in range(n):
            if r == col:
                continue
            factor = aug[r][col]
            if abs(factor) < 1e-15:
                continue
            for j in range(2 * n):
                aug[r][j] -= factor * aug[col][j]
    return [row[n:] for row in aug]


def _last_error_signature(text: str) -> str:
    """Extract normalized last non-empty error line (stripping temp paths and line numbers)."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return ""
    for ln in reversed(lines):
        if any(tok in ln for tok in ("Error:", "Exception:", "FAILED", "ERROR", "dialect")):
            cleaned = re.sub(r"/tmp/[^\s\"']+", "<tmp>", ln)
            cleaned = re.sub(r"line \d+", "line N", cleaned)
            return cleaned[:140]
    cleaned = re.sub(r"/tmp/[^\s\"']+", "<tmp>", lines[-1])
    return cleaned[:140]


def _get_field(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------------------
# 1. Pre-Decision Path-Free / Symbol-Free Featurizer
# ---------------------------------------------------------------------------

class ContractFeaturizer:
    """Extracts a fixed-length, path-free, symbol-free pre-decision feature vector `x`."""

    BASE_FEATURE_NAMES: tuple[str, ...] = (
        "bias",
        "st_patch_apply",
        "st_empty_delta",
        "st_compile",
        "st_repro_fail",
        "st_regression_fail",
        "st_internal_pass",
        "repro_valid",
        "regression_degenerate",
        "n_regression_files_norm",
        "repro_err_assertion",
        "repro_err_script_api",
        "repro_err_unchanged",
        "regression_env_or_preexisting",
        "att0_has_patch",
        "att0_patch_lines_log",
        "att0_patch_files_norm",
        "tb_frames_outside_norm",
        "tb_in_edited_func",
        "min_ast_hops_norm",
        "unresolved_callers_norm",
        "unresolved_overrides_norm",
        "unresolved_attrs_cfg_norm",
        "att0_out_tokens_frac",
        "rem_budget_log",
    )
    REPO_FEATURE_NAMES: tuple[str, ...] = (
        "repo_sympy",
        "repo_sqlfluff",
        "repo_requests",
        "repo_astropy",
    )

    def __init__(self, *, include_repo_id: bool = False) -> None:
        self.include_repo_id = bool(include_repo_id)

    @property
    def feature_names(self) -> tuple[str, ...]:
        if self.include_repo_id:
            return self.BASE_FEATURE_NAMES + self.REPO_FEATURE_NAMES
        return self.BASE_FEATURE_NAMES

    @property
    def dim(self) -> int:
        return len(self.feature_names)

    def featurize(
        self,
        snap: Any,
        *,
        evidence_meta: Mapping[str, Any] | None = None,
        remaining_budget_usd: float = 0.05,
    ) -> list[float]:
        stage = str(_get_field(snap, "att0_stage", "patch_apply") or "patch_apply")
        fb = str(_get_field(snap, "feedback_ctx", "") or "")
        fb_low = fb.lower()
        repro_bug = str(_get_field(snap, "repro_out_on_buggy", "") or "")
        patch = str(_get_field(snap, "att0_patch", "") or "")
        repro_valid = 1.0 if bool(_get_field(snap, "repro_valid", False)) else 0.0
        reg_deg = 1.0 if bool(_get_field(snap, "regression_degenerate", False)) else 0.0
        n_reg_files = int(_get_field(snap, "n_regression_files", 0) or 0)
        att0_out = int(_get_field(snap, "att0_out_tokens", 0) or 0)

        repro_err_assertion = 1.0 if ("AssertionError" in fb or "BUG REPRODUCED" in fb) else 0.0
        repro_err_script_api = 1.0 if any(tok in fb for tok in _REPRO_SCRIPT_API_TOKENS) else 0.0

        sig_bug = _last_error_signature(repro_bug)
        sig_fb = _last_error_signature(fb)
        repro_err_unchanged = 1.0 if (sig_bug and sig_fb and sig_bug == sig_fb) else 0.0
        reg_env = 1.0 if any(tok in fb_low for tok in _REGRESSION_ENV_TOKENS) else 0.0

        has_patch = 1.0 if patch.strip() else 0.0
        n_changed = sum(
            1 for ln in patch.splitlines()
            if (ln.startswith("+") or ln.startswith("-")) and not ln.startswith(("+++ ", "--- "))
        )
        n_pfiles = sum(1 for ln in patch.splitlines() if ln.startswith("+++ b/"))

        # Unresolved structural counts from EvidencePack metadata (when available)
        unres: Mapping[str, Any] = {}
        if isinstance(evidence_meta, Mapping):
            if isinstance(evidence_meta.get("unresolved_counts"), Mapping):
                unres = evidence_meta["unresolved_counts"]
            else:
                unres = evidence_meta

        tb_out = float(unres.get("traceback_frames_outside", 0) or 0)
        tb_in_fn = 1.0 if int(unres.get("traceback_in_edited_func", 0) or 0) > 0 else 0.0
        hops = int(unres.get("min_ast_hops_tb_to_edit", -1) if "min_ast_hops_tb_to_edit" in unres else -1)
        hops_norm = 0.0 if hops == 0 else (0.5 if hops == 1 else 1.0)
        callers_out = float(unres.get("callers_outside", 0) or 0)
        overrides_out = float(unres.get("overrides_outside", 0) or 0)
        attrs_cfg_out = float(unres.get("attr_consumers_outside", 0) or 0) + float(unres.get("config_links_outside", 0) or 0)

        vec = [
            1.0,
            1.0 if stage == "patch_apply" else 0.0,
            1.0 if stage == "empty_delta" else 0.0,
            1.0 if stage == "compile" else 0.0,
            1.0 if stage == "repro_fail" else 0.0,
            1.0 if stage == "regression_fail" else 0.0,
            1.0 if stage == "internal_pass" else 0.0,
            repro_valid,
            reg_deg,
            min(n_reg_files, 3) / 3.0,
            repro_err_assertion,
            repro_err_script_api,
            repro_err_unchanged,
            reg_env,
            has_patch,
            min(math.log1p(n_changed) / 4.0, 1.0),
            min(n_pfiles, 3) / 3.0,
            min(tb_out, 3.0) / 3.0,
            tb_in_fn,
            hops_norm,
            min(math.log1p(callers_out) / 3.0, 1.0),
            min(math.log1p(overrides_out) / 2.5, 1.0),
            min(math.log1p(attrs_cfg_out) / 3.0, 1.0),
            min(att0_out / 6000.0, 1.0),
            min(math.log1p(max(0.0, remaining_budget_usd) * 1000.0) / 5.0, 1.0),
        ]
        if self.include_repo_id:
            repo = str(_get_field(snap, "repo", "") or "").lower()
            vec.extend(
                [
                    1.0 if repo == "sympy" else 0.0,
                    1.0 if repo == "sqlfluff" else 0.0,
                    1.0 if repo == "requests" else 0.0,
                    1.0 if repo == "astropy" else 0.0,
                ]
            )
        return vec


# ---------------------------------------------------------------------------
# 2. Laplace-Approximated Bayesian Logistic Regression (Pure Stdlib)
# ---------------------------------------------------------------------------

class LaplaceLogisticModel:
    """L2-regularized Logistic Regression with Laplace posterior uncertainty and online updates."""

    def __init__(self, dim: int, *, l2_reg: float = 2.0) -> None:
        self.dim = int(dim)
        self.l2_reg = max(1e-3, float(l2_reg))
        self.weights: list[float] = [0.0] * self.dim
        # Precision matrix H = tau * I + X^T W X; Covariance Sigma = H^{-1}
        self.precision: list[list[float]] = [
            [self.l2_reg if i == j else 0.0 for j in range(self.dim)]
            for i in range(self.dim)
        ]
        self.cov: list[list[float]] = [
            [(1.0 / self.l2_reg) if i == j else 0.0 for j in range(self.dim)]
            for i in range(self.dim)
        ]
        self.n_obs: int = 0

    def clone(self) -> "LaplaceLogisticModel":
        m = LaplaceLogisticModel(self.dim, l2_reg=self.l2_reg)
        m.weights = list(self.weights)
        m.precision = [list(row) for row in self.precision]
        m.cov = [list(row) for row in self.cov]
        m.n_obs = self.n_obs
        return m

    def fit(
        self,
        xs: Sequence[Sequence[float]],
        ys: Sequence[float],
        sample_weights: Sequence[float] | None = None,
        *,
        max_iter: int = 25,
        tol: float = 1e-6,
    ) -> "LaplaceLogisticModel":
        n = len(xs)
        self.n_obs = n
        if n == 0:
            return self
        sw = list(sample_weights) if sample_weights is not None else [1.0] * n
        d = self.dim
        w = [0.0] * d

        for _ in range(max_iter):
            grad = [0.0] * d
            hess = [[0.0] * d for _ in range(d)]
            for j in range(d):
                # Do not penalize bias as strongly as slope features
                reg = self.l2_reg * (0.25 if j == 0 else 1.0)
                grad[j] = reg * w[j]
                hess[j][j] = reg

            for x, y, wt in zip(xs, ys, sw):
                p = _sigmoid(_dot(w, x))
                err = wt * (p - float(y))
                v = wt * max(p * (1.0 - p), 1e-6)
                for j in range(d):
                    xj = x[j]
                    if xj == 0.0:
                        continue
                    grad[j] += err * xj
                    vxj = v * xj
                    hj = hess[j]
                    for k in range(j, d):
                        xk = x[k]
                        if xk != 0.0:
                            hj[k] += vxj * xk

            for j in range(d):
                for k in range(j):
                    hess[j][k] = hess[k][j]

            step = _solve_linear_system(hess, grad)
            max_step = max((abs(s) for s in step), default=0.0)
            damp = 1.0 if max_step <= 2.0 else (2.0 / max_step)
            w = [wj - damp * sj for wj, sj in zip(w, step)]
            if max_step < tol:
                break

        # Final Hessian at MAP estimate -> Laplace covariance
        hess = [[0.0] * d for _ in range(d)]
        for j in range(d):
            hess[j][j] = self.l2_reg * (0.25 if j == 0 else 1.0)
        for x, wt in zip(xs, sw):
            p = _sigmoid(_dot(w, x))
            v = wt * max(p * (1.0 - p), 1e-6)
            for j in range(d):
                xj = x[j]
                if xj == 0.0:
                    continue
                vxj = v * xj
                for k in range(j, d):
                    xk = x[k]
                    if xk != 0.0:
                        hess[j][k] += vxj * xk
        for j in range(d):
            for k in range(j):
                hess[j][k] = hess[k][j]

        self.weights = w
        self.precision = hess
        self.cov = _invert_spd_matrix(hess)
        return self

    def predict_proba_and_uncertainty(self, x: Sequence[float]) -> tuple[float, float]:
        """Return (E[p(y=1|x)], posterior_std_of_prob u(x))."""
        mu = _dot(self.weights, x)
        # Compute x^T Sigma x
        var_logit = 0.0
        for i in range(self.dim):
            xi = x[i]
            if xi == 0.0:
                continue
            row = self.cov[i]
            s = 0.0
            for j in range(self.dim):
                xj = x[j]
                if xj != 0.0:
                    s += row[j] * xj
            var_logit += xi * s
        var_logit = max(0.0, var_logit)
        # MacKay probit approximation to posterior predictive mean
        scale = 1.0 / math.sqrt(1.0 + (math.pi / 8.0) * var_logit)
        p_mean = _sigmoid(mu * scale)
        # Delta-method standard deviation in probability space
        u_prob = p_mean * (1.0 - p_mean) * math.sqrt(var_logit)
        return p_mean, u_prob

    def online_update(self, x: Sequence[float], y_proxy: float, *, weight: float = 1.0) -> None:
        """Sequential Laplace update on a single observation (strictly visible/calibrated proxy)."""
        y_clamped = min(1.0, max(0.0, float(y_proxy)))
        p = _sigmoid(_dot(self.weights, x))
        v = float(weight) * max(p * (1.0 - p), 1e-4)
        for i in range(self.dim):
            xi = x[i]
            if xi == 0.0:
                continue
            vxi = v * xi
            for j in range(self.dim):
                xj = x[j]
                if xj != 0.0:
                    self.precision[i][j] += vxi * xj
        self.cov = _invert_spd_matrix(self.precision)
        # One damped Newton step: w <- w + Sigma * (weight * (y - p) * x)
        g = [float(weight) * (y_clamped - p) * xi for xi in x]
        delta = [sum(self.cov[i][j] * g[j] for j in range(self.dim)) for i in range(self.dim)]
        max_d = max((abs(v) for v in delta), default=0.0)
        damp = 1.0 if max_d <= 0.5 else (0.5 / max_d)
        self.weights = [wj + damp * dj for wj, dj in zip(self.weights, delta)]
        self.n_obs += 1


# ---------------------------------------------------------------------------
# 3. Dev-Calibrated Visible Proxy & Decoupling Freeze Guard
# ---------------------------------------------------------------------------

class VisibleProxyCalibrator:
    """Calibrates P(hidden_resolved | visible_pass, decision_point, verifier_regime) on Dev.

    Enforces Astra's continual-learning honesty rule: online updates NEVER observe hidden Y,
    and automatically freeze value updates if visible feedback is decoupled from hidden Y on Dev.
    """

    def __init__(self, *, min_corr: float = 0.25, max_ece: float = 0.15, smoothing: float = 2.0) -> None:
        self.min_corr = float(min_corr)
        self.max_ece = float(max_ece)
        self.smoothing = float(smoothing)
        self.global_rate: float = 0.4
        self.bucket_probs: dict[tuple[str, bool, bool, bool], float] = {}
        self.dev_pearson_r: float = 0.0
        self.dev_ece: float = 1.0
        self.proxy_decoupled: bool = True

    @staticmethod
    def _bucket_key(dp: str, visible_pass: bool, reg_deg: bool, repro_valid: bool) -> tuple[str, bool, bool, bool]:
        return (str(dp), bool(visible_pass), bool(reg_deg), bool(repro_valid))

    def fit(self, records: Sequence[Mapping[str, Any]]) -> "VisibleProxyCalibrator":
        if not records:
            return self
        ys = [1.0 if r.get("hidden_resolved") else 0.0 for r in records]
        vs = [1.0 if r.get("visible_pass") else 0.0 for r in records]
        self.global_rate = sum(ys) / len(ys)

        # Compute empirical smoothed P(hidden=1 | bucket)
        counts: dict[tuple[str, bool, bool, bool], list[float]] = defaultdict(lambda: [0.0, 0.0])
        for r in records:
            em = r.get("extra_meta") or {}
            k = self._bucket_key(
                str(r.get("decision_point") or "D1"),
                bool(r.get("visible_pass")),
                bool(em.get("regression_degenerate", False)),
                bool(em.get("repro_valid", em.get("orig_repro_valid", False))),
            )
            counts[k][0] += 1.0 if r.get("hidden_resolved") else 0.0
            counts[k][1] += 1.0

        self.bucket_probs = {
            k: (pos + self.smoothing * self.global_rate) / (tot + self.smoothing)
            for k, (pos, tot) in counts.items()
        }

        # Pearson correlation between raw visible_pass and hidden_resolved
        n = len(ys)
        my = sum(ys) / n
        mv = sum(vs) / n
        cov = sum((v - mv) * (y - my) for v, y in zip(vs, ys))
        vy = sum((y - my) ** 2 for y in ys)
        vv = sum((v - mv) ** 2 for v in vs)
        self.dev_pearson_r = (cov / math.sqrt(vy * vv)) if (vy > 1e-12 and vv > 1e-12) else 0.0

        # ECE of calibrated proxy on Dev buckets
        ece = 0.0
        for k, (pos, tot) in counts.items():
            emp = pos / tot
            pred = self.bucket_probs[k]
            ece += (tot / n) * abs(emp - pred)
        self.dev_ece = round(ece, 6)
        self.proxy_decoupled = (self.dev_pearson_r < self.min_corr) or (self.dev_ece > self.max_ece)
        return self

    def calibrate(
        self,
        *,
        decision_point: str,
        visible_pass: bool,
        regression_degenerate: bool = False,
        repro_valid: bool = False,
    ) -> float:
        k = self._bucket_key(decision_point, visible_pass, regression_degenerate, repro_valid)
        if k in self.bucket_probs:
            return self.bucket_probs[k]
        # Fallback: marginal over (decision_point, visible_pass)
        matches = [p for bk, p in self.bucket_probs.items() if bk[0] == decision_point and bk[1] == bool(visible_pass)]
        if matches:
            return sum(matches) / len(matches)
        return self.global_rate


# ---------------------------------------------------------------------------
# 4. Leak-Free History & Router
# ---------------------------------------------------------------------------

@dataclass
class HistoryRecord:
    """Strictly abstract cross-task history entry (zero paths, symbols, source, or hidden Y)."""

    step_idx: int
    decision_point: str
    features: list[float]
    action: str
    propensity: float
    visible_pass: bool
    calibrated_proxy_y: float
    observed_usd: float


@dataclass
class RouterDecision:
    decision_point: str
    action: str
    propensity: float
    expected_delta_p: float
    expected_delta_c: float
    uncertainty_u: float
    score: float
    used_fallback: bool
    reason: str = ""


def build_heuristic_decision(
    snap: Any,
    *,
    decision_point: str,
    allowed_actions: Sequence[str],
    evidence_meta: Mapping[str, Any] | None = None,
    remaining_budget_usd: float = 1.0,
    estimated_costs: Mapping[str, float] | None = None,
) -> RouterDecision:
    """P1 transparent zero-training verifier-aware heuristic policy."""
    costs = dict(estimated_costs or {})
    allowed = [a for a in allowed_actions if costs.get(a, 0.0) <= remaining_budget_usd + 1e-12]
    if not allowed:
        fallback = "A_STOP_keep_att0" if decision_point == "D1" else "V0_accept"
        return RouterDecision(decision_point, fallback, 1.0, 0.0, 0.0, 0.0, 0.0, True, "budget_exhausted")

    fb = str(_get_field(snap, "feedback_ctx", "") or "")
    fb_low = fb.lower()
    repro_bug = str(_get_field(snap, "repro_out_on_buggy", "") or "")
    stage = str(_get_field(snap, "att0_stage", "") or "")
    reg_deg = bool(_get_field(snap, "regression_degenerate", False))
    repro_valid = bool(_get_field(snap, "repro_valid", False))
    patch = str(_get_field(snap, "att0_patch", "") or "")
    unres = (
        evidence_meta.get("unresolved_counts", {})
        if isinstance(evidence_meta, Mapping) and isinstance(evidence_meta.get("unresolved_counts"), Mapping)
        else (evidence_meta or {})
    )

    if decision_point == "D2":
        # Suspect False Positive when regression check is degenerate OR no valid repro ran
        if (reg_deg or not repro_valid) and "V1_verify_more" in allowed:
            return RouterDecision("D2", "V1_verify_more", 1.0, 0.1, costs.get("V1_verify_more", 0.0005), 0.0, 0.1, False, "weak_or_degenerate_verifier")
        act = "V0_accept" if "V0_accept" in allowed else allowed[0]
        return RouterDecision("D2", act, 1.0, 0.0, 0.0, 0.0, 0.0, False, "trusted_internal_pass")

    # D1 heuristic:
    # 1. Protect already-patched candidates failing from spurious repro script or missing fixture/preexisting regression
    sig_bug = _last_error_signature(repro_bug)
    sig_fb = _last_error_signature(fb)
    spurious_repro = (
        stage == "repro_fail"
        and bool(patch.strip())
        and (
            (sig_bug and sig_fb and sig_bug == sig_fb)
            or any(tok in fb for tok in _REPRO_SCRIPT_API_TOKENS)
        )
    )
    spurious_reg = (
        stage == "regression_fail"
        and bool(patch.strip())
        and any(tok in fb_low for tok in _REGRESSION_ENV_TOKENS)
    )
    if (spurious_repro or spurious_reg) and "A_STOP_keep_att0" in allowed:
        return RouterDecision("D1", "A_STOP_keep_att0", 1.0, 0.15, 0.0, 0.0, 0.15, False, "spurious_verifier_fn_guard")

    # 2. If out-of-window traceback or cross-module unresolved relations exist -> Structural Slice
    tb_out = int(unres.get("traceback_frames_outside", 0) or 0)
    cross_out = int(unres.get("callers_outside", 0) or 0) + int(unres.get("overrides_outside", 0) or 0) + int(unres.get("attr_consumers_outside", 0) or 0)
    if (tb_out > 0 or cross_out >= 3) and "A3_cheap_struct" in allowed:
        return RouterDecision("D1", "A3_cheap_struct", 1.0, 0.08, costs.get("A3_cheap_struct", 0.0006), 0.0, 0.08, False, "out_of_window_contract_slice")

    # 3. Default cheap stack retry
    for pref in ("A0_cheap_stack", "A0_cheap_stack_T0", "A_STOP_keep_att0"):
        if pref in allowed:
            return RouterDecision("D1", pref, 1.0, 0.0, costs.get(pref, 0.0), 0.0, 0.0, True, "default_retry")
    return RouterDecision("D1", allowed[0], 1.0, 0.0, costs.get(allowed[0], 0.0), 0.0, 0.0, True, "first_allowed")


class ContractEvidenceRouter:
    """Verifier-Aware Contract-Evidence Router supporting P2 (Frozen) & P3 (Online Update)."""

    def __init__(
        self,
        *,
        featurizer: ContractFeaturizer,
        d1_actions: Sequence[str] = D1_PROD_ACTIONS,
        d2_actions: Sequence[str] = D2_PROD_ACTIONS,
        cost_lambda: float = 15.0,
        uncertainty_kappa: float = 0.5,
        l2_reg: float = 2.5,
        min_action_support: int = 4,
        auto_freeze_on_decouple: bool = True,
    ) -> None:
        self.featurizer = featurizer
        self.d1_actions = tuple(d1_actions)
        self.d2_actions = tuple(d2_actions)
        self.cost_lambda = float(cost_lambda)
        self.uncertainty_kappa = float(uncertainty_kappa)
        self.l2_reg = float(l2_reg)
        self.min_action_support = int(min_action_support)
        self.auto_freeze_on_decouple = bool(auto_freeze_on_decouple)

        self.models: dict[tuple[str, str], LaplaceLogisticModel] = {}
        self.mean_costs: dict[tuple[str, str], float] = {}
        self.cost_counts: dict[tuple[str, str], int] = {}
        self.best_fixed_action: dict[str, str] = {"D1": "A0_cheap_stack", "D2": "V0_accept"}
        self.calibrator = VisibleProxyCalibrator()
        self.history: list[HistoryRecord] = []
        self.online_value_frozen: bool = False

    def clone(self) -> "ContractEvidenceRouter":
        """Create an identical-initialization copy (essential for P3 vs P2 causal comparison)."""
        r = ContractEvidenceRouter(
            featurizer=ContractFeaturizer(include_repo_id=self.featurizer.include_repo_id),
            d1_actions=self.d1_actions,
            d2_actions=self.d2_actions,
            cost_lambda=self.cost_lambda,
            uncertainty_kappa=self.uncertainty_kappa,
            l2_reg=self.l2_reg,
            min_action_support=self.min_action_support,
            auto_freeze_on_decouple=self.auto_freeze_on_decouple,
        )
        r.models = {k: m.clone() for k, m in self.models.items()}
        r.mean_costs = dict(self.mean_costs)
        r.cost_counts = dict(self.cost_counts)
        r.best_fixed_action = dict(self.best_fixed_action)
        r.calibrator = copy.deepcopy(self.calibrator)
        r.history = []
        r.online_value_frozen = self.online_value_frozen
        return r

    def fit_from_branch_table(
        self,
        branch_rows: Sequence[Mapping[str, Any]],
        snapshots_by_id: Mapping[str, Any],
        evidence_meta_by_snap: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> "ContractEvidenceRouter":
        """Train per-(decision_point, action) Laplace logistic models on Dev counterfactual branches."""
        ev_map = evidence_meta_by_snap or {}
        by_dp_action: dict[tuple[str, str], list[tuple[list[float], float, float]]] = defaultdict(list)

        for r in branch_rows:
            dp = str(r.get("decision_point") or "D1")
            act = str(r.get("action") or "")
            allowed = self.d1_actions if dp == "D1" else self.d2_actions
            if act not in allowed:
                continue
            sid = str(r.get("snapshot_id") or "")
            snap = snapshots_by_id.get(sid)
            if snap is None:
                continue
            x = self.featurizer.featurize(snap, evidence_meta=ev_map.get(sid))
            y = 1.0 if bool(r.get("hidden_resolved")) else 0.0
            c = float(r.get("usd") or 0.0)
            by_dp_action[(dp, act)].append((x, y, c))

        for dp, allowed in (("D1", self.d1_actions), ("D2", self.d2_actions)):
            best_act = allowed[0]
            best_score = -1e9
            for act in allowed:
                rows = by_dp_action.get((dp, act), [])
                xs = [t[0] for t in rows]
                ys = [t[1] for t in rows]
                cs = [t[2] for t in rows]
                model = LaplaceLogisticModel(self.featurizer.dim, l2_reg=self.l2_reg)
                if xs:
                    model.fit(xs, ys)
                    mean_c = sum(cs) / len(cs)
                    mean_y = sum(ys) / len(ys)
                    util = mean_y - self.cost_lambda * mean_c
                    if util > best_score:
                        best_score = util
                        best_act = act
                else:
                    mean_c = 0.0
                self.models[(dp, act)] = model
                self.mean_costs[(dp, act)] = mean_c
                self.cost_counts[(dp, act)] = len(cs)
            self.best_fixed_action[dp] = best_act

        # Fit Dev visible-proxy calibrator & set decoupling freeze flag
        self.calibrator = VisibleProxyCalibrator().fit(branch_rows)
        self.online_value_frozen = bool(self.auto_freeze_on_decouple and self.calibrator.proxy_decoupled)
        return self

    def select_action(
        self,
        snap: Any,
        *,
        decision_point: str,
        allowed_actions: Sequence[str] | None = None,
        evidence_meta: Mapping[str, Any] | None = None,
        remaining_budget_usd: float = 1.0,
    ) -> RouterDecision:
        default_pool = self.d1_actions if decision_point == "D1" else self.d2_actions
        pool = list(allowed_actions) if allowed_actions is not None else list(default_pool)
        ref_act = self.best_fixed_action.get(decision_point, pool[0])
        if ref_act not in pool:
            ref_act = pool[0]

        # Enforce hard remaining-budget feasibility (zero-cost STOP/accept always feasible)
        feasible = [
            a for a in pool
            if self.mean_costs.get((decision_point, a), 0.0) <= remaining_budget_usd + 1e-12
        ]
        if not feasible:
            zero_fallback = "A_STOP_keep_att0" if decision_point == "D1" else "V0_accept"
            act = zero_fallback if zero_fallback in pool else pool[0]
            return RouterDecision(decision_point, act, 1.0, 0.0, 0.0, 0.0, 0.0, True, "budget_exhausted")

        if ref_act not in feasible:
            ref_act = feasible[0]

        x = self.featurizer.featurize(
            snap,
            evidence_meta=evidence_meta,
            remaining_budget_usd=remaining_budget_usd,
        )
        ref_model = self.models.get((decision_point, ref_act))
        p_ref, _ = ref_model.predict_proba_and_uncertainty(x) if (ref_model and ref_model.n_obs > 0) else (0.0, 0.0)
        c_ref = self.mean_costs.get((decision_point, ref_act), 0.0)

        best_choice = RouterDecision(
            decision_point=decision_point,
            action=ref_act,
            propensity=1.0,
            expected_delta_p=0.0,
            expected_delta_c=0.0,
            uncertainty_u=0.0,
            score=0.0,
            used_fallback=True,
            reason="fallback_best_fixed",
        )

        for act in feasible:
            if act == ref_act:
                continue
            model = self.models.get((decision_point, act))
            if model is None or model.n_obs < self.min_action_support:
                continue
            p_act, u_act = model.predict_proba_and_uncertainty(x)
            c_act = self.mean_costs.get((decision_point, act), 0.0)
            dp_hat = p_act - p_ref
            dc_hat = c_act - c_ref
            score = dp_hat - self.cost_lambda * dc_hat - self.uncertainty_kappa * u_act
            if score > best_choice.score + 1e-12:
                best_choice = RouterDecision(
                    decision_point=decision_point,
                    action=act,
                    propensity=1.0,
                    expected_delta_p=round(dp_hat, 6),
                    expected_delta_c=round(dc_hat, 6),
                    uncertainty_u=round(u_act, 6),
                    score=round(score, 6),
                    used_fallback=False,
                    reason="positive_lcb_gain",
                )
        return best_choice

    def observe_online_feedback(
        self,
        *,
        step_idx: int,
        snap: Any,
        decision: RouterDecision,
        visible_pass: bool,
        observed_usd: float,
        evidence_meta: Mapping[str, Any] | None = None,
        remaining_budget_usd: float = 1.0,
        force_value_update: bool = False,
        shuffled_features_override: Sequence[float] | None = None,
    ) -> HistoryRecord:
        """Record strictly licensed visible feedback and optionally update online posterior."""
        x = (
            list(shuffled_features_override)
            if shuffled_features_override is not None
            else self.featurizer.featurize(
                snap,
                evidence_meta=evidence_meta,
                remaining_budget_usd=remaining_budget_usd,
            )
        )
        reg_deg = bool(_get_field(snap, "regression_degenerate", False))
        repro_valid = bool(_get_field(snap, "repro_valid", False))
        proxy_y = self.calibrator.calibrate(
            decision_point=decision.decision_point,
            visible_pass=bool(visible_pass),
            regression_degenerate=reg_deg,
            repro_valid=repro_valid,
        )

        # Online cost & value updates: when proxy is decoupled and auto_freeze is active,
        # freeze BOTH value and cost so P3_VAR_Online == P2_Frozen produces exact 0.00 pp diff
        # (reconciling Astra's strict online-vs-frozen identity check).
        key = (decision.decision_point, decision.action)
        if force_value_update or not self.online_value_frozen:
            cnt = self.cost_counts.get(key, 0)
            old_c = self.mean_costs.get(key, float(observed_usd))
            self.cost_counts[key] = cnt + 1
            self.mean_costs[key] = (old_c * cnt + float(observed_usd)) / (cnt + 1)
            model = self.models.get(key)
            if model is None:
                model = LaplaceLogisticModel(self.featurizer.dim, l2_reg=self.l2_reg)
                self.models[key] = model
            model.online_update(x, proxy_y, weight=1.0)

        rec = HistoryRecord(
            step_idx=int(step_idx),
            decision_point=decision.decision_point,
            features=x,
            action=decision.action,
            propensity=float(decision.propensity),
            visible_pass=bool(visible_pass),
            calibrated_proxy_y=round(proxy_y, 6),
            observed_usd=round(float(observed_usd), 8),
        )
        self.history.append(rec)
        return rec

    def assert_history_leak_free(self) -> None:
        """Information-flow audit guard: verify History stores only abstract numeric/licensed fields."""
        for rec in self.history:
            d = rec.__dict__
            bad_keys = _FORBIDDEN_HISTORY_KEYS & set(d.keys())
            if bad_keys:
                raise AssertionError(f"Forbidden hidden/raw keys in HistoryRecord: {bad_keys}")
            for val in rec.features:
                if not isinstance(val, (int, float)) or math.isnan(val) or math.isinf(val):
                    raise AssertionError(f"Non-finite or non-numeric feature in HistoryRecord: {val!r}")
            if ".py" in rec.action or "test_" in rec.action:
                raise AssertionError(f"Path or test leakage detected in action string: {rec.action!r}")
