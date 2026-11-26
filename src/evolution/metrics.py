"""多目标评价指标、实验开销审计与 Pareto 前沿可视化模块（支撑计划书第 6.2 / 8 / 9 节）

核心功能：
1. 精确二维超体积（Hypervolume, HV）计算（明确参考点与归一化口径）
2. Pareto 前沿分布指标（解数量、修复率跨度、Token 跨度）
3. 实验运行全口径审计（严格分离：Agent 任务执行 Token vs Meta 进化搜索 Token vs 系统总 Token + 算子贡献统计）
4. 零第三方依赖学术级 SVG 矢量图生成（支持多实验组 C/D/F/G/H 的 Pareto 包络线同图对比）
"""
from __future__ import annotations

from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from src.evolution.engine import EvolutionResult
from src.evolution.nsga2 import Individual, dominates


@dataclass
class FrontMetrics:
    num_solutions: int
    hypervolume: float
    best_resolved_rate: float
    min_avg_tokens: float
    rate_span: float
    token_span: float


def extract_2d_non_dominated(individuals: Sequence[Individual]) -> List[Individual]:
    """提取在纯二维 (resolved_rate ↑, avg_tokens ↓) 上互不支配并按 Token 升序排列的前沿点"""
    unique: List[Individual] = []
    for cand in individuals:
        if any(
            abs(cand.objectives.resolved_rate - u.objectives.resolved_rate) <= 1e-9
            and abs(cand.objectives.avg_tokens - u.objectives.avg_tokens) <= 1e-9
            for u in unique
        ):
            continue
        unique.append(cand)

    front: List[Individual] = []
    for i, a in enumerate(unique):
        is_dom = False
        for j, b in enumerate(unique):
            if i == j:
                continue
            better_or_eq = (
                b.objectives.resolved_rate >= a.objectives.resolved_rate
                and b.objectives.avg_tokens <= a.objectives.avg_tokens
            )
            strictly_better = (
                b.objectives.resolved_rate > a.objectives.resolved_rate
                or b.objectives.avg_tokens < a.objectives.avg_tokens
            )
            if better_or_eq and strictly_better:
                is_dom = True
                break
        if not is_dom:
            front.append(a)

    front.sort(key=lambda ind: (ind.objectives.avg_tokens, -ind.objectives.resolved_rate))
    return front


def compute_hypervolume_2d(
    individuals: Sequence[Individual],
    ref_resolved_rate: float = 0.0,
    ref_max_tokens: float = 50000.0,
    normalize: bool = True,
) -> float:
    """计算二维目标空间 (resolved_rate ↑, avg_tokens ↓) 相对于参考点 (ref_resolved_rate, ref_max_tokens) 的精确超体积。

    口径说明（对应计划书 6.2 节）：
    - 仅统计满足 resolved_rate >= ref_resolved_rate 且 avg_tokens <= ref_max_tokens 的有效解；
    - normalize=True 时除以最大理论矩形面积 (1.0 - ref_resolved_rate) * ref_max_tokens，返回值域 [0.0, 1.0]。
    """
    if ref_max_tokens <= 0.0 or ref_resolved_rate >= 1.0:
        raise ValueError("参考点设置非法：需满足 ref_resolved_rate < 1.0 且 ref_max_tokens > 0")

    valid = [
        ind for ind in individuals
        if ind.objectives.resolved_rate >= ref_resolved_rate
        and ind.objectives.avg_tokens <= ref_max_tokens
    ]
    if not valid:
        return 0.0

    front = extract_2d_non_dominated(valid)
    area = 0.0
    max_rate_so_far = ref_resolved_rate

    # 按 avg_tokens 从小到大扫描阶梯积分：每个新点在高度 (rate - max_rate_so_far) × 宽度 (ref_max_tokens - tokens) 上贡献新增支配面积
    for ind in front:
        rate = min(1.0, ind.objectives.resolved_rate)
        tok = max(0.0, ind.objectives.avg_tokens)
        if rate > max_rate_so_far:
            area += (rate - max_rate_so_far) * (ref_max_tokens - tok)
            max_rate_so_far = rate

    if not normalize:
        return round(area, 6)
    max_area = (1.0 - ref_resolved_rate) * ref_max_tokens
    return round(area / max_area, 6)


def evaluate_pareto_front(
    individuals: Sequence[Individual],
    ref_resolved_rate: float = 0.0,
    ref_max_tokens: float = 50000.0,
) -> FrontMetrics:
    front = extract_2d_non_dominated(individuals)
    if not front:
        return FrontMetrics(0, 0.0, 0.0, 0.0, 0.0, 0.0)
    rates = [m.objectives.resolved_rate for m in front]
    tokens = [m.objectives.avg_tokens for m in front]
    hv = compute_hypervolume_2d(
        front,
        ref_resolved_rate=ref_resolved_rate,
        ref_max_tokens=ref_max_tokens,
        normalize=True,
    )
    return FrontMetrics(
        num_solutions=len(front),
        hypervolume=hv,
        best_resolved_rate=max(rates),
        min_avg_tokens=min(tokens),
        rate_span=round(max(rates) - min(rates), 6),
        token_span=round(max(tokens) - min(tokens), 2),
    )


def summarize_evolution_run(
    result: EvolutionResult,
    meta_search_tokens: int = 0,
    ref_max_tokens: float = 50000.0,
) -> Dict[str, object]:
    """生成符合计划书第 9、11 节要求的实验审计摘要（严格区分任务执行 Token 与进化搜索 Token）"""
    task_exec_tokens = sum(
        r.token_usage.total_tokens
        for res_list in result.eval_cache.values()
        for r in res_list
    )
    total_task_runs = sum(len(res_list) for res_list in result.eval_cache.values())

    op_counts = {
        "seed": 0,
        "subgraph_crossover": 0,
        "attribute_crossover": 0,
        "guided_mutation": 0,
        "random_exploration": 0,
        "smoke_aborted": 0,
    }
    for origin in result.lineage.values():
        if "[smoke-aborted]" in origin:
            op_counts["smoke_aborted"] += 1
        if origin.startswith("seed:"):
            op_counts["seed"] += 1
        if "crossover('attr'" in origin or "attr_crossover" in origin:
            op_counts["attribute_crossover"] += 1
        elif "crossover(" in origin:
            op_counts["subgraph_crossover"] += 1
        if "mutate[" in origin:
            op_counts["guided_mutation"] += 1
        if "explore[" in origin:
            op_counts["random_exploration"] += 1

    front_metrics = evaluate_pareto_front(result.archive.members, ref_max_tokens=ref_max_tokens)
    return {
        "unique_workflows_evaluated": len(result.eval_cache),
        "total_task_evaluations": total_task_runs,
        "token_accounting": {
            "task_execution_tokens": task_exec_tokens,
            "meta_search_tokens": meta_search_tokens,
            "system_total_tokens": task_exec_tokens + meta_search_tokens,
        },
        "operator_breakdown": op_counts,
        "pareto_front": {
            "num_solutions": front_metrics.num_solutions,
            "hypervolume": front_metrics.hypervolume,
            "best_resolved_rate": front_metrics.best_resolved_rate,
            "min_avg_tokens": front_metrics.min_avg_tokens,
            "rate_span": front_metrics.rate_span,
            "token_span": front_metrics.token_span,
            "ref_point": [0.0, ref_max_tokens],
        },
    }


_PALETTE = [
    "#1D4ED8",  # Royal Blue
    "#0F766E",  # Teal
    "#D97706",  # Amber
    "#DC2626",  # Crimson
    "#7C3AED",  # Violet
    "#475569",  # Slate
]


def render_pareto_front_svg(
    fronts_by_group: Mapping[str, Sequence[Individual]],
    out_path: str | Path,
    title: str = "Accuracy-Token Pareto Frontier Comparison",
    ref_max_tokens: Optional[float] = None,
) -> Path:
    """绘制多实验组 Pareto 前沿对比矢量图（SVG），无需安装 matplotlib 即可在论文/报告中直接使用"""
    W, H = 860, 540
    pad_l, pad_r, pad_t, pad_b = 85, 40, 62, 70
    pw, ph = W - pad_l - pad_r, H - pad_t - pad_b

    all_inds = [ind for seq in fronts_by_group.values() for ind in seq]
    max_tok = ref_max_tokens or max((ind.objectives.avg_tokens for ind in all_inds), default=10000.0) * 1.15
    max_tok = max(max_tok, 1000.0)

    def x_px(tok: float) -> float:
        return pad_l + min(max(tok / max_tok, 0.0), 1.0) * pw

    def y_px(rate: float) -> float:
        return pad_t + (1.0 - min(max(rate, 0.0), 1.0)) * ph

    svg: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        '<rect width="100%" height="100%" fill="#FFFFFF"/>',
        f'<text x="{W / 2:.1f}" y="34" text-anchor="middle" font-family="Arial, sans-serif" font-size="18" font-weight="bold" fill="#0F172A">{escape(title)}</text>',
    ]

    # 网格线与坐标刻度
    for i in range(6):
        rate_v = i * 0.2
        yy = y_px(rate_v)
        svg.append(f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{W - pad_r}" y2="{yy:.1f}" stroke="#E2E8F0" stroke-width="1"/>')
        svg.append(f'<text x="{pad_l - 10}" y="{yy + 4:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="12" fill="#475569">{rate_v:.1f}</text>')

    for i in range(6):
        tok_v = max_tok * i / 5.0
        xx = x_px(tok_v)
        svg.append(f'<line x1="{xx:.1f}" y1="{pad_t}" x2="{xx:.1f}" y2="{H - pad_b}" stroke="#E2E8F0" stroke-width="1"/>')
        svg.append(f'<text x="{xx:.1f}" y="{H - pad_b + 22}" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#475569">{tok_v:,.0f}</text>')

    # 坐标轴边框与标题
    svg.append(f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" fill="none" stroke="#334155" stroke-width="1.5"/>')
    svg.append(f'<text x="{pad_l + pw / 2:.1f}" y="{H - 18}" text-anchor="middle" font-family="Arial, sans-serif" font-size="14" font-weight="bold" fill="#1E293B">Average Execution Tokens per Issue (Minimize ↓)</text>')
    svg.append(f'<text x="24" y="{pad_t + ph / 2:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="14" font-weight="bold" fill="#1E293B" transform="rotate(-90 24 {pad_t + ph / 2:.1f})">Resolved Rate (Maximize ↑)</text>')

    # 绘制各组阶梯前沿与散点
    legend_y = pad_t + 18
    legend_x = W - pad_r - 255
    svg.append(f'<rect x="{legend_x - 10}" y="{pad_t + 8}" width="255" height="{26 * max(len(fronts_by_group), 1) + 10}" rx="6" fill="#F8FAFC" stroke="#CBD5E1"/>')

    for idx, (label, inds) in enumerate(fronts_by_group.items()):
        color = _PALETTE[idx % len(_PALETTE)]
        front = extract_2d_non_dominated(inds)
        hv = compute_hypervolume_2d(front, ref_max_tokens=max_tok, normalize=True)
        if len(front) >= 2:
            pts: List[str] = []
            for k, pt in enumerate(front):
                px, py = x_px(pt.objectives.avg_tokens), y_px(pt.objectives.resolved_rate)
                if k > 0:
                    prev_py = y_px(front[k - 1].objectives.resolved_rate)
                    pts.append(f"{px:.1f},{prev_py:.1f}")
                pts.append(f"{px:.1f},{py:.1f}")
            svg.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="{" ".join(pts)}"/>')

        for pt in front:
            px, py = x_px(pt.objectives.avg_tokens), y_px(pt.objectives.resolved_rate)
            svg.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="{color}" stroke="#FFFFFF" stroke-width="1.5"/>')

        ly = legend_y + idx * 26
        svg.append(f'<line x1="{legend_x}" y1="{ly}" x2="{legend_x + 22}" y2="{ly}" stroke="{color}" stroke-width="3"/>')
        svg.append(f'<circle cx="{legend_x + 11}" cy="{ly}" r="4" fill="{color}"/>')
        svg.append(f'<text x="{legend_x + 30}" y="{ly + 4}" font-family="Arial, sans-serif" font-size="12" fill="#0F172A">{escape(label)} (HV={hv:.3f})</text>')

    svg.append("</svg>")
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(svg), encoding="utf-8")
    return target
