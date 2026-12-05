from __future__ import annotations

import inspect
import logging as _logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time as _time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime as _datetime
from pathlib import Path
from typing import Any, Callable, Literal, Sequence

from src.dataset.f2p_patch_evaluator import F2PPatchEvaluator
from src.evaluation.att0_snapshot import (
    Att0Snapshot,
    compute_schema_sha256,
    estimate_tokens_usd,
    get_code_git_sha,
    make_snapshot_id,
    sha256_text,
)
from src.evaluation.repo_search_tools import (
    RepoSearchError,
    execute_tool_call,
    extract_ast_enclosing_spans,
    extract_issue_keywords,
    extract_line_hints_from_observations,
    extract_symbol_hints_from_text,
    hidden_test_names_from_patch,
    is_test_path,
    keyword_seed_snippets,
    list_repo_files,
    parse_tool_calls,
    rank_files_from_observations,
    read_file_span,
    safe_repo_path,
)
from src.interfaces.schema import EvaluationResult, FailureEvidence, TestSummary, TokenUsage, WorkflowConfig

try:
    from src.utils.llm_client import LLMClient  # type: ignore
except ImportError:
    import json
    import urllib.error
    import urllib.request

    class LLMClient:  # type: ignore
        def __init__(
            self,
            api_key: str | None = None,
            base_url: str | None = None,
            default_model: str | None = None,
            model_map: dict[str, str] | None = None,
        ):
            dashscope_key = os.getenv("DASHSCOPE_API_KEY") or ""
            self.api_key = (
                api_key
                or os.getenv("DEEPSEEK_API_KEY")
                or os.getenv("OPENAI_API_KEY")
                or dashscope_key
                or ""
            )
            default_endpoint = (
                "https://dashscope.aliyuncs.com/compatible-mode/v1"
                if (dashscope_key and not os.getenv("DEEPSEEK_API_KEY") and not os.getenv("OPENAI_API_KEY"))
                else "https://api.deepseek.com"
            )
            fallback_model = "qwen-plus" if "dashscope.aliyuncs.com" in default_endpoint else "deepseek-chat"
            self.base_url = (
                base_url
                or os.getenv("OPENAI_BASE_URL")
                or os.getenv("LLM_BASE_URL")
                or os.getenv("DASHSCOPE_BASE_URL")
                or default_endpoint
            ).rstrip("/")
            self.default_model = (
                default_model
                or os.getenv("MODEL_NAME")
                or os.getenv("LLM_MODEL")
                or fallback_model
            )
            default_map: dict[str, str] = {}
            if "dashscope.aliyuncs.com" in self.base_url:
                default_map = {
                    "Qwen3-8B": "deepseek-v4.1-flash",
                    "DeepSeek-V4-Flash": "qwen-plus",
                    "Qwen-Max": "qwen-max",
                }
            elif "api.deepseek.com" in self.base_url:
                default_map = {
                    "Qwen3-8B": "deepseek-chat",
                    "DeepSeek-V4-Flash": "deepseek-chat",
                    "Qwen-Max": "deepseek-reasoner",
                }
            raw_env_map = (os.getenv("MODEL_MAP_JSON") or "").strip()
            if raw_env_map:
                try:
                    parsed = json.loads(raw_env_map)
                    if isinstance(parsed, dict):
                        default_map.update({str(k): str(v) for k, v in parsed.items() if k and v})
                except Exception:
                    pass
            if model_map:
                default_map.update({str(k): str(v) for k, v in model_map.items() if k and v})
            self.model_map = default_map

        def _resolve_model(self, requested: str | None) -> str:
            if not requested or not str(requested).strip():
                return self.default_model
            req = str(requested).strip()
            if req in self.model_map:
                return self.model_map[req]
            return self.default_model

        def chat(
            self,
            messages: list[dict],
            model: str | None = None,
            max_tokens: int | None = None,
            **kwargs,
        ) -> dict:
            if not self.api_key:
                raise RuntimeError("No LLMClient module found and no DEEPSEEK_API_KEY / OPENAI_API_KEY set.")
            target_model = self._resolve_model(model)
            payload: dict[str, Any] = {
                "model": target_model,
                "messages": messages,
                "temperature": float(kwargs.get("temperature", 0.0)),
            }
            if max_tokens is not None and int(max_tokens) > 0:
                payload["max_tokens"] = int(max_tokens)
            else:
                max_tokens_env = os.getenv("MAX_TOKENS")
                if max_tokens_env and max_tokens_env.isdigit():
                    payload["max_tokens"] = int(max_tokens_env)
            if os.getenv("DISABLE_THINKING", "1").strip().lower() in ("1", "true", "yes", "on"):
                payload["enable_thinking"] = False

            endpoint = f"{self.base_url if self.base_url.endswith('/v1') else self.base_url + '/v1'}/chat/completions"
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            }
            req_timeout = float(os.getenv("LLM_TIMEOUT", "45"))

            def _send(body_dict: dict[str, Any]) -> dict[str, Any]:
                import time as _t
                last_err: Exception | None = None
                for attempt_idx in range(3):
                    req = urllib.request.Request(
                        endpoint,
                        data=json.dumps(body_dict).encode("utf-8"),
                        headers=headers,
                        method="POST",
                    )
                    try:
                        with urllib.request.urlopen(req, timeout=req_timeout) as resp:
                            return json.loads(resp.read().decode("utf-8"))
                    except urllib.error.HTTPError as he:
                        last_err = he
                        if he.code in {408, 429, 500, 502, 503, 504} and attempt_idx < 2:
                            _t.sleep(1.5 * (attempt_idx + 1))
                            continue
                        raise
                    except Exception as exc:
                        last_err = exc
                        if attempt_idx < 2:
                            _t.sleep(1.5 * (attempt_idx + 1))
                            continue
                assert last_err is not None
                raise last_err

            try:
                data = _send(payload)
            except urllib.error.HTTPError as he:
                if "enable_thinking" in payload:
                    payload.pop("enable_thinking", None)
                    try:
                        data = _send(payload)
                    except urllib.error.HTTPError as he2:
                        if he2.code in {400, 404} and payload.get("model") != self.default_model:
                            payload["model"] = self.default_model
                            data = _send(payload)
                        else:
                            raise
                elif he.code in {400, 404} and payload.get("model") != self.default_model:
                    payload["model"] = self.default_model
                    data = _send(payload)
                else:
                    raise

            msg = ((data.get("choices") or [{}])[0]).get("message") or {}
            raw_content = msg.get("content") or ""
            if not str(raw_content).strip() and msg.get("reasoning_content"):
                raw_content = str(msg.get("reasoning_content") or "")
            usage = data.get("usage") or {}
            return {
                "content": raw_content,
                "input_tokens": int(usage.get("prompt_tokens", 0) or 0),
                "output_tokens": int(usage.get("completion_tokens", 0) or 0),
            }


_LINE_HINT_RE = re.compile(r"\bline\s*[:#]?\s*(\d+)\b", re.IGNORECASE)
_K_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_NUMBERED_PREFIX_RE = re.compile(r"^\s*\d+:\s?")

_LOG_DIR = Path(os.getenv("BUGFIX_LOG_DIR", "outputs/logs"))
_LOG_DIR.mkdir(parents=True, exist_ok=True)
_LOG_FILE = _LOG_DIR / f"eval_{_datetime.now().strftime('%Y%m%d')}.log"

logger = _logging.getLogger("bugfixmas.evaluator")
if not logger.handlers:
    logger.setLevel(_logging.INFO)
    _fmt = _logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    _fh = _logging.FileHandler(_LOG_FILE, encoding="utf-8")
    _fh.setFormatter(_fmt)
    _sh = _logging.StreamHandler()
    _sh.setFormatter(_fmt)
    logger.addHandler(_fh)
    logger.addHandler(_sh)


def _nid(node: Any) -> str:
    return str(
        getattr(node, "agent_id", None)
        or getattr(node, "node_id", None)
        or getattr(node, "id", None)
        or ""
    ).strip()


_SYNTHETIC_PATH_PREFIX_RE = re.compile(
    r"^Native historical bug fix in `[^`]+` \(`[^`]+`\):\s*"
)


def strip_synthetic_path_prefix(problem_statement: str) -> tuple[str, bool]:
    """仅剥离 EXT20 构造期精确匹配的人工前缀 `Native historical bug fix in `<repo>` (`<relpath>`): `。

    设计红线（Round 5 审稿契约）：
    - 严禁读取金标 `spec.target_relpath` 对自然 issue 文本做全文替换；
    - 仅撤销已知模板构造错误，保证 ORIG15 逐字节不变、EXT20 剩余文本逐字节等于原始标题。
    """
    raw = (problem_statement or "").strip()
    cleaned, count = _SYNTHETIC_PATH_PREFIX_RE.subn("", raw, count=1)
    return (cleaned.strip() if count > 0 else raw), bool(count > 0)


def _role(node: Any) -> str:
    raw = getattr(node, "role", "")
    val = getattr(raw, "value", raw)
    s = str(val or "").strip().lower()
    return s.rsplit(".", 1)[-1] if "." in s else s


def _has_write_repo(node: Any) -> bool:
    for attr in ("tool_permissions", "permissions", "write_permissions", "allowed_actions", "tools"):
        items = getattr(node, attr, None) or []
        for p in items:
            v = str(getattr(p, "value", p) or "").upper()
            if "WRITE_REPO" in v or "APPLY_PATCH" in v:
                return True
    return _role(node) in {"repair", "fixer", "patcher"}


def _topo_nodes(workflow: WorkflowConfig) -> list[Any]:
    nodes = list(getattr(workflow, "nodes", None) or [])
    edges = list(getattr(workflow, "edges", None) or [])
    index_map = {_nid(n): i for i, n in enumerate(nodes) if _nid(n)}
    node_map = {_nid(n): n for n in nodes if _nid(n)}
    in_deg = {k: 0 for k in node_map}
    adj: dict[str, list[str]] = defaultdict(list)

    for e in edges:
        src = str(
            getattr(e, "source", None)
            or getattr(e, "from_node", None)
            or getattr(e, "src", None)
            or ""
        ).strip()
        dst = str(
            getattr(e, "target", None)
            or getattr(e, "to_node", None)
            or getattr(e, "dst", None)
            or ""
        ).strip()
        if src in node_map and dst in node_map:
            adj[src].append(dst)
            in_deg[dst] += 1

    ready = sorted((k for k, d in in_deg.items() if d == 0), key=lambda k: index_map[k])
    q = deque(ready)
    ordered: list[Any] = []
    while q:
        k = q.popleft()
        ordered.append(node_map[k])
        newly_ready: list[str] = []
        for nxt in adj[k]:
            in_deg[nxt] -= 1
            if in_deg[nxt] == 0:
                newly_ready.append(nxt)
        for nk in sorted(newly_ready, key=lambda x: index_map[x]):
            q.append(nk)

    if len(ordered) < len(node_map):
        seen = {_nid(n) for n in ordered}
        for n in nodes:
            if _nid(n) not in seen:
                ordered.append(n)
    return ordered


def _anchor_candidates(spec: Any) -> list[str]:
    cands: list[str] = []
    hint = getattr(spec, "anchor_hint", None)
    if hint and str(hint).strip():
        cands.append(str(hint).strip())

    pytest_args = list(getattr(spec, "pytest_args", None) or [])
    for idx, arg in enumerate(pytest_args):
        if arg == "-k" and idx + 1 < len(pytest_args):
            expr = str(pytest_args[idx + 1])
            for tok in _K_TOKEN_RE.findall(expr):
                if tok.lower() in {"and", "or", "not"}:
                    continue
                cands.append(tok)
                if tok.startswith("test_") and len(tok) > 5:
                    cands.append(tok[5:])
        elif "::" in str(arg):
            tail = str(arg).rsplit("::", 1)[-1]
            cands.append(tail)
            if tail.startswith("test_") and len(tail) > 5:
                cands.append(tail[5:])

    task_tail = str(getattr(spec, "task_id", "")).split("__", 1)[-1]
    for prefix in ("f2p_", "bug_", "fix_"):
        if task_tail.startswith(prefix):
            task_tail = task_tail[len(prefix):]
    if task_tail:
        cands.append(task_tail)

    stem = str(getattr(spec, "target_relpath", "")).rsplit("/", 1)[-1].rsplit(".", 1)[0]
    if stem:
        cands.append(stem)
    return list(dict.fromkeys(c for c in cands if c))


def _find_anchor_line(spec: Any, lines: list[str], loc_report: str = "") -> int:
    if not lines:
        return 0
    if loc_report:
        m = _LINE_HINT_RE.search(loc_report)
        if m:
            line_no = int(m.group(1))
            if 1 <= line_no <= len(lines):
                return line_no - 1

    explicit_hint = str(getattr(spec, "anchor_hint", None) or "").strip()
    if explicit_hint:
        for i, line in enumerate(lines):
            if line.lstrip().startswith((f"def {explicit_hint}", f"class {explicit_hint}")):
                return i
        for i, line in enumerate(lines):
            if explicit_hint in line:
                return i

    cands = _anchor_candidates(spec)
    for cand in cands:
        for i, line in enumerate(lines):
            if line.lstrip().startswith((f"def {cand}", f"class {cand}")):
                return i
    for cand in cands:
        for i, line in enumerate(lines):
            if cand in line:
                return i
    return 0


def _slice_lines(lines: list[str], center: int, radius: int, forward_bias: bool = False) -> tuple[str, int, int]:
    if forward_bias:
        lo = max(0, center - max(10, radius // 4))
        hi = min(len(lines), center + radius)
    else:
        lo = max(0, center - radius)
        hi = min(len(lines), center + radius)
    numbered = "\n".join(f"{i + 1}: {lines[i]}" for i in range(lo, hi))
    return numbered, lo + 1, hi


def _strip_numbered_block(block: str) -> str:
    b_lines = block.split("\n")
    if b_lines and all(_NUMBERED_PREFIX_RE.match(x) for x in b_lines if x.strip()):
        return "\n".join(_NUMBERED_PREFIX_RE.sub("", x, count=1) for x in b_lines)
    return block


_EDIT_BLOCK_RE = re.compile(
    r"(?:<<<FILE:\s*([^\n]+?)\s*\n)?<<<OLD\s*\n(.*?)\n===\s*\n(.*?)\n>>>NEW",
    re.S,
)


def _spec_relpaths(spec: Any) -> list[str]:
    extra = list(getattr(spec, "extra_relpaths", ()) or ())
    return list(dict.fromkeys([spec.target_relpath, *extra]))


def _build_multi_file_context(
    wt_dir: Path,
    spec: Any,
    radius: int,
    loc_report: str = "",
    forward_bias: bool = False,
) -> str:
    relpaths = _spec_relpaths(spec)
    sections: list[str] = []
    for idx, rel in enumerate(relpaths):
        fp = wt_dir / rel
        if not fp.exists():
            continue
        lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
        if idx == 0:
            center = _find_anchor_line(spec, lines, loc_report=loc_report)
            snippet, s_ln, e_ln = _slice_lines(lines, center, radius, forward_bias=forward_bias and not loc_report)
        elif len(lines) <= radius * 2 + 20:
            snippet, s_ln, e_ln = _slice_lines(lines, len(lines) // 2, len(lines))
        else:
            center = _find_anchor_line(spec, lines)
            snippet, s_ln, e_ln = _slice_lines(lines, center, max(25, radius), forward_bias=forward_bias)
        sections.append(f"=== FILE: {rel} (lines {s_ln}-{e_ln}) ===\n{snippet}")
    return "\n\n".join(sections)


def _replace_in_text(orig: str, old: str, new: str) -> tuple[bool, str, str]:
    if not old or old == new:
        return False, orig, "empty_or_same"
    if old in orig:
        return True, orig.replace(old, new, 1), "exact"
    ol, nl, rl = orig.split("\n"), old.split("\n"), new.split("\n")
    for i in range(len(ol) - len(nl) + 1):
        if [x.rstrip() for x in ol[i : i + len(nl)]] == [x.rstrip() for x in nl]:
            return True, "\n".join(ol[:i] + rl + ol[i + len(nl) :]), "rstrip"

    # 缩进对齐匹配兜底：当模型漏写外层统一前导空格且剥离公共缩进后在文件中唯一匹配时，自动补齐原缩进
    ded_old_lines = [x.rstrip() for x in textwrap.dedent(old).split("\n")]
    if any(x.strip() for x in ded_old_lines):
        hits: list[tuple[int, str]] = []
        for i in range(len(ol) - len(ded_old_lines) + 1):
            window = ol[i : i + len(ded_old_lines)]
            ded_win = [x.rstrip() for x in textwrap.dedent("\n".join(window)).split("\n")]
            if ded_win == ded_old_lines:
                first_non_empty_orig = next((w for w in window if w.strip()), "")
                first_non_empty_ded = next((w for w in ded_win if w.strip()), "")
                pad_len = max(0, len(first_non_empty_orig) - len(first_non_empty_orig.lstrip())) - max(
                    0, len(first_non_empty_ded) - len(first_non_empty_ded.lstrip())
                )
                pad = " " * max(0, pad_len)
                hits.append((i, pad))
        if len(hits) == 1:
            idx_hit, pad = hits[0]
            ded_new_lines = textwrap.dedent(new).split("\n")
            reindented = [(pad + ln if ln.strip() else "") for ln in ded_new_lines]
            return True, "\n".join(ol[:idx_hit] + reindented + ol[idx_hit + len(ded_old_lines) :]), "reindent"

    return False, orig, "not_found"


def _apply_old_new_block(target_file: Path, raw: str) -> tuple[bool, str | None, str]:
    txt = re.sub(r"^```[a-zA-Z0-9_-]*\n|\n```$", "", raw.replace("\r\n", "\n").strip(), flags=re.M)
    m = re.search(r"<<<OLD\s*\n(.*?)\n===\s*\n(.*?)\n>>>NEW", txt, re.S)
    if not m:
        return False, None, "no_marker"
    old = _strip_numbered_block(m.group(1).strip("\n"))
    new = _strip_numbered_block(m.group(2).strip("\n"))
    orig = target_file.read_text(encoding="utf-8", errors="ignore").replace("\r\n", "\n")
    ok, updated, mode = _replace_in_text(orig, old, new)
    if ok:
        target_file.write_text(updated, encoding="utf-8")
        return True, orig, mode
    return False, None, mode


def validate_subgraph_port_payload(port_spec: Any, payload: dict[str, Any]) -> tuple[bool, list[str]]:
    """校验 SubgraphPortSpec.required_fields 是否在 payload 中全部存在且非空。"""
    missing: list[str] = []
    for req in getattr(port_spec, "required_fields", None) or ():
        val = payload.get(req)
        if val is None or (isinstance(val, (str, list, tuple, dict, set)) and len(val) == 0):
            missing.append(str(req))
    return len(missing) == 0, missing


def _extract_python_script(raw: str) -> str:
    """从 tester 复现合成输出中提取独立可运行的 Python 脚本源码。"""
    text = (raw or "").replace("\r\n", "\n").strip()
    if not text:
        return ""
    fenced = re.findall(r"```(?:python|py)?\s*\n([\s\S]*?)```", text, flags=re.IGNORECASE)
    if fenced:
        return fenced[0].strip()
    m_inline = re.search(r"python(?:3)?\s+-c\s+(['\"])([\s\S]+?)\1", text)
    if m_inline:
        return m_inline.group(2).strip()
    cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*|\s*```$", "", text).strip()
    return cleaned


def _extract_candidate_files_from_text(wt_dir: Path, text: str) -> list[str]:
    """从定位报告文本中提取存在于 wt_dir 内的非测试 .py 相对路径（CANDIDATE_FILE 优先）。"""
    out: list[str] = []
    patterns = (
        re.findall(r"CANDIDATE_FILE\s*:\s*([\w./-]+\.py)", text or "", flags=re.IGNORECASE),
        re.findall(r"\b([\w./-]+\.py)\b", text or ""),
    )
    for group in patterns:
        for cand in group:
            rel = cand.strip().lstrip("./")
            if not rel or is_test_path(rel):
                continue
            try:
                fp = safe_repo_path(wt_dir, rel, must_exist=True)
            except RepoSearchError:
                continue
            if fp.is_file():
                norm = fp.relative_to(wt_dir.resolve()).as_posix()
                if norm not in out:
                    out.append(norm)
    return out


def _build_repo_search_context(
    wt_dir: Path,
    candidate_files: Sequence[str],
    radius: int,
    loc_report: str = "",
    problem_statement: str = "",
    max_files: int = 2,
    search_observations: Sequence[str] = (),
    inspected_spans: dict[str, list[tuple[int, int]]] | None = None,
) -> str:
    """仅基于 repo_search 锁定的候选文件与观测构造 AST 函数级精准切片（绝不读取 spec.target_relpath / anchor_hint）。"""
    sections: list[str] = []
    loc_syms = extract_symbol_hints_from_text(loc_report, max_terms=8)
    issue_kws = extract_issue_keywords(problem_statement, max_terms=6)
    symbol_hints: list[str] = []
    for sym in (*loc_syms, *issue_kws):
        if sym not in symbol_hints:
            symbol_hints.append(sym)

    loc_lines_generic: list[int] = []
    if loc_report:
        for m in _LINE_HINT_RE.finditer(loc_report):
            ln = int(m.group(1))
            if ln not in loc_lines_generic:
                loc_lines_generic.append(ln)
        for m in re.finditer(r"\blines?\s+(\d+)(?:\s*[-–]\s*(\d+))?", loc_report, flags=re.IGNORECASE):
            ln1 = int(m.group(1))
            if ln1 not in loc_lines_generic:
                loc_lines_generic.append(ln1)

    for idx, rel in enumerate(list(candidate_files)[:max_files]):
        try:
            fp = safe_repo_path(wt_dir, rel, must_exist=True)
        except RepoSearchError:
            continue
        if not fp.is_file() or is_test_path(rel):
            continue
        lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
        if not lines:
            continue

        target_lines: list[int] = []
        for m_fl in re.finditer(rf"{re.escape(rel)}\s*:\s*(\d+)", loc_report or ""):
            ln = int(m_fl.group(1))
            if 1 <= ln <= len(lines) and ln not in target_lines:
                target_lines.append(ln)
        if idx == 0:
            for ln in loc_lines_generic:
                if 1 <= ln <= len(lines) and ln not in target_lines:
                    target_lines.append(ln)
        for ln in extract_line_hints_from_observations(search_observations, rel):
            if 1 <= ln <= len(lines) and ln not in target_lines:
                target_lines.append(ln)

        file_inspected = list((inspected_spans or {}).get(rel, ()))
        spans = extract_ast_enclosing_spans(
            wt_dir,
            rel,
            target_lines=target_lines,
            symbol_hints=symbol_hints,
            inspected_spans=file_inspected,
            max_total_lines=(185 if idx == 0 else 95),
            max_func_lines=130,
            fallback_radius=max(35, radius),
        )
        for s_ln, e_ln, lbl in spans:
            body = "\n".join(f"{i}: {lines[i - 1]}" for i in range(s_ln, min(e_ln, len(lines)) + 1))
            sections.append(f"=== FILE: {rel} (lines {s_ln}-{e_ln}, {lbl}) ===\n{body}")
    return "\n\n".join(sections)


_ALT_EDIT_BLOCK_RE = re.compile(
    r"(?:<<<FILE:\s*([^\n]+?)\s*\n)?<<<OLD\s*\n(.*?)\n(?:>>>NEW|<<<NEW|===NEW)\s*\n(.*?)(?:\n(?:>>>NEW|>>>END|<<<END|>>>)\s*(?=\n|$)|(?=\n<<<FILE:|\n<<<OLD|\Z))",
    re.S,
)


def _parse_edit_blocks(txt: str) -> list[tuple[str, str, str]]:
    """解析标准 <<<OLD...===...>>>NEW 以及模型常见变体 <<<OLD...>>>NEW...(>>>NEW|>>>|EOF)。"""
    blocks: list[tuple[str, str, str]] = [
        ((m.group(1) or "").strip().lstrip("./"), m.group(2), m.group(3))
        for m in _EDIT_BLOCK_RE.finditer(txt)
    ]
    if blocks:
        return blocks
    return [
        ((m.group(1) or "").strip().lstrip("./"), m.group(2), m.group(3))
        for m in _ALT_EDIT_BLOCK_RE.finditer(txt)
    ]


def _apply_multi_edit_blocks(
    wt_dir: Path,
    relpaths: list[str],
    raw: str,
    *,
    disallow_test_edits: bool = False,
    snapshot_sink: dict[str, str] | None = None,
) -> tuple[bool, str]:
    """支持单文件多块（跨函数）及多文件多块（<<<FILE: relpath 可选）精准替换。"""
    txt = re.sub(r"^```[a-zA-Z0-9_-]*\n|\n```$", "", raw.replace("\r\n", "\n").strip(), flags=re.M)
    parsed_blocks = _parse_edit_blocks(txt)
    if not parsed_blocks:
        return False, "no_marker"

    wt_resolved = wt_dir.resolve()
    applied_modes: list[str] = []
    effective_blocks = [
        (hf, _strip_numbered_block(ro.strip("\n")), _strip_numbered_block(rn.strip("\n")))
        for hf, ro, rn in parsed_blocks
    ]
    non_noop_blocks = [(hf, o, n) for hf, o, n in effective_blocks if o != n]
    if not non_noop_blocks:
        return False, "empty_delta_diff"
    for hint_file, old, new in non_noop_blocks:

        candidate_rels: list[str] = []
        if hint_file:
            candidate_rels.append(hint_file)
        for rp in relpaths:
            if rp not in candidate_rels:
                candidate_rels.append(rp)

        block_applied = False
        last_mode = "not_found"
        for rel in candidate_rels:
            if disallow_test_edits and is_test_path(rel):
                last_mode = "test_file_blocked"
                continue
            fp = (wt_dir / rel).resolve()
            if not fp.is_relative_to(wt_resolved) or not fp.exists() or not fp.is_file():
                continue
            rel_norm = fp.relative_to(wt_resolved).as_posix()
            if disallow_test_edits and is_test_path(rel_norm):
                last_mode = "test_file_blocked"
                continue
            raw_orig = fp.read_text(encoding="utf-8", errors="ignore")
            orig = raw_orig.replace("\r\n", "\n")
            ok, updated, mode = _replace_in_text(orig, old, new)
            if ok:
                if snapshot_sink is not None and rel_norm not in snapshot_sink:
                    snapshot_sink[rel_norm] = raw_orig
                fp.write_text(updated, encoding="utf-8")
                applied_modes.append(f"{rel_norm}:{mode}")
                block_applied = True
                break
            last_mode = mode
        if not block_applied:
            return False, f"block_failed:{last_mode}"

    return True, ",".join(applied_modes)


def _normalize_unified_diff(diff_str: str) -> str:
    if not diff_str.strip():
        return ""
    cleaned = [ln for ln in diff_str.splitlines() if ln.strip() != "```"]
    return "\n".join(cleaned) + ("\n" if cleaned else "")


def _recount_hunk_headers(diff_text: str, default_relpath: str = "src/requests/utils.py") -> str:
    if not diff_text.strip():
        return ""
    hunk_hdr = re.compile(r"^@@\s*-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s*@@(.*)$")
    raw_lines = diff_text.splitlines()
    headers: list[str] = []
    parsed_hunks: list[tuple[int, int, str, int, int, list[str]]] = []
    i = 0
    while i < len(raw_lines):
        ln = raw_lines[i]
        if ln.startswith(("--- ", "+++ ", "diff --git ")):
            if not parsed_hunks and ln.startswith(("--- ", "+++ ")) and len(headers) < 2:
                headers.append(ln)
            i += 1
            continue
        m = hunk_hdr.match(ln)
        if not m:
            i += 1
            continue
        old_start = int(m.group(1))
        new_start = int(m.group(3))
        suffix = m.group(5) or ""
        i += 1
        raw_body: list[str] = []
        while i < len(raw_lines):
            cur = raw_lines[i]
            if cur.startswith(("@@ ", "diff --git ", "--- ", "+++ ")) or hunk_hdr.match(cur):
                break
            if cur.startswith(("+", "-", " ", "\\")) or cur == "":
                raw_body.append(" " if cur == "" else cur)
            else:
                break
            i += 1
        filtered_body: list[str] = []
        has_change = False
        idx_b = 0
        while idx_b < len(raw_body):
            cur_b = raw_body[idx_b]
            if idx_b + 1 < len(raw_body) and cur_b.startswith("-") and raw_body[idx_b + 1].startswith("+"):
                if cur_b[1:] == raw_body[idx_b + 1][1:]:
                    filtered_body.append(" " + cur_b[1:])
                    idx_b += 2
                    continue
            if cur_b.startswith(("+", "-")):
                has_change = True
            filtered_body.append(cur_b)
            idx_b += 1
        if not has_change:
            continue
        old_cnt = sum(1 for x in filtered_body if x.startswith(("-", " ")))
        new_cnt = sum(1 for x in filtered_body if x.startswith(("+", " ")))
        if old_cnt > 0 or new_cnt > 0:
            parsed_hunks.append((old_start, new_start, suffix, old_cnt, new_cnt, filtered_body))

    accepted: list[tuple[int, int, str, int, int, list[str]]] = []
    last_old_end = -1
    for h in parsed_hunks:
        o_start, _, _, o_cnt, _, _ = h
        if o_start <= last_old_end:
            continue
        accepted.append(h)
        last_old_end = o_start + max(o_cnt, 1) - 1
    if not accepted:
        return ""
    file_hdr = headers if len(headers) >= 2 else [f"--- a/{default_relpath}", f"+++ b/{default_relpath}"]
    out: list[str] = list(file_hdr[:2])
    for o_start, n_start, suffix, o_cnt, n_cnt, f_body in accepted:
        out.append(f"@@ -{o_start},{o_cnt} +{n_start},{n_cnt} @@{suffix}")
        out.extend(f_body)
    return "\n".join(out) + "\n"


def _extract_diff(text: str, default_relpath: str = "src/requests/utils.py") -> str:
    if not text:
        return ""
    candidates: list[str] = []
    for m in re.finditer(r"```(?:diff|patch)?\s*([\s\S]*?)```", text):
        candidates.append(m.group(1).strip())
    for m in re.finditer(r"(?:diff --git[\s\S]*|^--- a/[\s\S]*)", text, re.MULTILINE):
        candidates.append(m.group(0).strip())

    hunk_re = re.compile(r"^@@\s*-\d+(?:,\d+)?\s+\+\d+(?:,\d+)?\s*@@", re.MULTILINE)
    for cand in candidates:
        if not hunk_re.search(cand):
            continue
        lines = cand.splitlines()
        cleaned: list[str] = []
        started = False
        for ln in lines:
            if ln.startswith(("diff --git ", "--- ", "+++ ", "@@ ")) or (
                started and (ln.startswith(("+", "-", " ", "\\")) or ln == "")
            ):
                if ln.startswith(("diff --git ", "--- ")):
                    started = True
                cleaned.append(ln)
            elif started and not ln.startswith(("+", "-", " ", "@@")):
                break
        out = "\n".join(cleaned).strip()
        if "--- " in out and "+++ " in out and hunk_re.search(out):
            return _recount_hunk_headers(_normalize_unified_diff(out), default_relpath=default_relpath)
    return ""


def _dump_patch_debug(wf_id: str, task_id: str, attempt: int, patch_text: str, raw_notes: list[str], evidence: list) -> None:
    dump_dir = _LOG_DIR / "patch_traces"
    dump_dir.mkdir(parents=True, exist_ok=True)
    ts = _datetime.now().strftime("%H%M%S_%f")
    fname = dump_dir / f"{wf_id}__{task_id}__att{attempt}__{ts}.txt"
    numbered_patch = "\n".join(f"{idx:3d}: {ln}" for idx, ln in enumerate(patch_text.splitlines(), 1))
    content = (
        f"=== METADATA ===\nworkflow_id: {wf_id}\ntask_id: {task_id}\nattempt: {attempt}\n"
        f"evidence: {evidence}\n\n"
        f"=== NUMBERED PATCH (lines={len(patch_text.splitlines())}) ===\n{numbered_patch or '(EMPTY)'}\n\n"
        f"=== NODE NOTES ===\n" + "\n---\n".join(raw_notes)
    )
    fname.write_text(content, encoding="utf-8")
    logger.warning(f"Patch trace dumped to {fname}")


def score_patch_verification_tier(
    *,
    compile_ok: bool,
    regression_ok: bool,
    repro_checked: bool,
    repro_ok: bool,
) -> int:
    """Exp 11 非破坏性复现守卫：按确定性零泄漏验证等级对候选补丁分层打分（0..4）。

    - 4: compile_ok + regression_ok + repro_checked + repro_ok（全绿通过）
    - 3: compile_ok + regression_ok + 无有效复现脚本
    - 2: compile_ok + regression_ok + 合成复现未通过（回归洁净回退档）
    - 1: compile_ok + regression 未通过
    - 0: 编译失败（绝不允许覆写任何 >= 1 档的已验证补丁）
    """
    if not compile_ok:
        return 0
    if not regression_ok:
        return 1
    if not repro_checked:
        return 3
    return 4 if repro_ok else 2


def should_replace_guarded_patch(
    *,
    cur_tier: int,
    best_tier: int,
    tier1_unlock: bool = False,
) -> bool:
    """Exp 11/Guard v2：判定新候选补丁是否替换当前受保护最佳补丁。

    - Guard v1 (`tier1_unlock=False`): 严格单调 `cur_tier > best_tier`。
    - Guard v2 (`tier1_unlock=True`): 仅对 `best_tier >= 2`（已过原模块回归）锁死底牌；
      当 `best_tier <= 1`（尚未通过原模块回归）时允许同档新重试覆盖旧失败补丁。
    """
    if cur_tier > best_tier:
        return True
    if tier1_unlock and best_tier <= 1 and cur_tier == best_tier and cur_tier >= 0:
        return True
    return False


@dataclass
class MultiAgentDAGEvaluator:
    """按 WorkflowConfig DAG 拓扑执行的真实多智能体 F2P 评测器。

    核心能力（含 Phase 9 三大运行时突破）：
    1. 临时 git worktree 确定性隔离 + B-7 跨环境解释器自动存在性回退；
    2. 单写者契约收口（strict_single_writer=True 时 reviewer 严格只读，REJECT 回流 repair）+ context_bus 端口校验；
    3. 零泄漏复现测试合成（enable_repro_test=True 时在隐藏测试集上合成并经原始 Buggy 状态防幻觉门禁校验 _bugfixmas_repro.py）；
    4. 零先验全仓多跳检索（localization_mode="repo_search" 时完全屏蔽 target_relpath / anchor_hint，经只读工具定位）。
    """

    f2p_evaluator: F2PPatchEvaluator
    llm_client: LLMClient | None = None
    context_radius: int = 35
    max_rounds_cap: int = 3
    max_out_tokens: int = 6000
    model_map: dict[str, str] | None = None
    strict_single_writer: bool = True
    enable_repro_test: bool = False
    localization_mode: Literal["oracle_window", "repo_search"] = "oracle_window"
    localization_memory: Any = None  # 第二段 v1 可选增量跨题定位记忆管理器（默认 None 零开销）
    repair_memory: Any = None        # 第二段 v2 可选失败门控 Repair 记忆管理器（默认 None 零开销）
    retry_escalation_model_id: str | None = None  # Exp 10 可选失败门控重试升阶模型（仅 attempt>=1 生效，默认 None）
    retry_escalation_schedule: tuple[str, ...] | None = None  # Exp 13 可选多阶渐进升阶阶梯（att1->[0], att2->[1], 默认 None）
    non_destructive_repro_guard: bool = False     # Exp 11 可选非破坏性复现守卫（分档严格单调替换 + 预算防截断回退，默认关闭）
    repro_guard_v2: bool = False                  # Guard v2（云端协同评审优化）：仅锁定 Tier>=2 + Tier4 短路剥夺 reviewer 否决 + ImportError/NameError 脏脚本拦截
    repro_guard_min_remaining_tokens: int = 900   # Exp 11 预算守卫阈值：剩余输出预算不足时中止注定截断的重试并返回最佳已验证补丁
    strip_synthetic_path_prefix: bool = False     # Exp 18 可选零先验盲测清洗开关：仅剥离 EXT20 构造期人工路径模板前缀（默认关闭，保持历史兼容）
    # Stage 3 可选共享 att0 快照与配对干预钩子（默认全部关闭，保持现行为字节级不变）
    att0_snapshot_sink: Callable[[Att0Snapshot], None] | None = None
    stop_after_att0: bool = False
    replay_snapshot: Att0Snapshot | None = None
    retry_feedback_mode: Literal["full", "withheld"] = "full"
    retry_evidence_provider: Callable[..., Any] | None = None
    retry_evidence_token_cap: int = 1200
    retry_temperature: float | None = None
    snapshot_sample_idx: int = 0
    last_context_bus: dict[str, dict[str, Any]] = field(default_factory=dict, init=False, repr=False)
    repro_telemetry: dict[str, dict[str, Any]] = field(default_factory=dict, init=False, repr=False)
    localization_telemetry: dict[str, dict[str, Any]] = field(default_factory=dict, init=False, repr=False)
    repair_telemetry: dict[str, dict[str, Any]] = field(default_factory=dict, init=False, repr=False)
    _cur_token_ledger: dict[str, list[int]] | None = field(default=None, init=False, repr=False)

    def _call_client(
        self,
        client: Any,
        prompt: str,
        task_id: str,
        workflow_id: str,
        node: Any,
        remaining_budget: int,
        model_override: str | None = None,
        temperature: float | None = None,
    ) -> tuple[str, int, int]:
        nid = _nid(node) or "node"
        node_cap = int(getattr(node, "max_tokens", 4096) or 4096)
        effective_max = max(256, min(node_cap, max(256, remaining_budget)))
        model_id = model_override or getattr(node, "model_id", None)
        kwargs: dict[str, Any] = {
            "task_id": task_id,
            "workflow_id": workflow_id,
            "node_id": nid,
        }
        try:
            sig = inspect.signature(client.chat)
            if "model" in sig.parameters and model_id:
                kwargs["model"] = model_id
            if "max_tokens" in sig.parameters:
                kwargs["max_tokens"] = effective_max
            if temperature is not None:
                has_var_kw = any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                )
                if "temperature" in sig.parameters or has_var_kw:
                    kwargs["temperature"] = float(temperature)
        except (TypeError, ValueError):
            pass

        try:
            resp = client.chat([{"role": "user", "content": prompt}], **kwargs)
        except TypeError:
            resp = client.chat([{"role": "user", "content": prompt}])
        content = str(resp.get("content", "") or "")
        in_tok = int(resp.get("input_tokens", 0) or 0)
        out_tok = int(resp.get("output_tokens", 0) or 0)
        if self._cur_token_ledger is not None:
            mkey = str(model_id or "default")
            pair = self._cur_token_ledger.setdefault(mkey, [0, 0])
            pair[0] += in_tok
            pair[1] += out_tok
        return content, in_tok, out_tok

    def _resolve_worktree_python(self, wt_dir: Path, spec: Any) -> str:
        """B-7 跨环境解释器解析：当 spec.python_executable 为空或不存在时自动回退。"""
        raw_py = getattr(spec, "python_executable", None)
        valid_spec_py = str(raw_py) if (raw_py and Path(str(raw_py)).exists()) else None
        resolver = getattr(self.f2p_evaluator, "_resolve_python_executable", None)
        if callable(resolver):
            try:
                return str(resolver(wt_dir, getattr(spec, "repo_name", "requests"), valid_spec_py))
            except Exception:
                pass
        return valid_spec_py or sys.executable

    def _run_worktree_check(
        self,
        wt_dir: Path,
        spec: Any,
        extra_compile_relpaths: Sequence[str] = (),
    ) -> tuple[bool, str, str]:
        py_exec = self._resolve_worktree_python(wt_dir, spec)
        base_rels = [r for r in _spec_relpaths(spec) if (wt_dir / r).exists()]
        extra_rels = [r for r in extra_compile_relpaths if r.endswith(".py") and (wt_dir / r).exists()]
        compile_relpaths = list(dict.fromkeys([*base_rels, *extra_rels]))
        if compile_relpaths:
            comp = subprocess.run(
                [str(py_exec), "-m", "py_compile", *compile_relpaths],
                cwd=wt_dir,
                capture_output=True,
                text=True,
                timeout=15,
            )
            if comp.returncode != 0:
                return False, "compile", (comp.stderr or comp.stdout or "compile failed").strip()[-350:]

        # 若任务使用外部隐藏 test_patch（如官方 SWE-bench 历史任务），worktree 内不注入 test_patch，
        # 此时去掉尚未存在的隐藏 -k 测试函数名，仅跑原测试文件已有基础回归断言（防 exit code 5 与测试泄漏）
        has_hidden_test = bool((getattr(spec, "test_patch", "") or "").strip()) and not bool(
            (getattr(spec, "bug_patch", "") or "").strip()
        )
        raw_args = list(getattr(spec, "pytest_args", None) or [])
        if has_hidden_test:
            preserved_flags: list[str] = []
            idx_a = 0
            while idx_a < len(raw_args):
                arg_s = str(raw_args[idx_a])
                if arg_s == "-c" and idx_a + 1 < len(raw_args):
                    preserved_flags.extend([arg_s, str(raw_args[idx_a + 1])])
                    idx_a += 2
                    continue
                if arg_s in {"--noconftest"}:
                    preserved_flags.append(arg_s)
                idx_a += 1
            test_files = [
                str(a)
                for a in raw_args
                if str(a).endswith(".py") and (wt_dir / str(a)).exists()
            ]
            if not test_files:
                return True, "resolved", ""
            effective_args = [*preserved_flags, *test_files[:1], "--maxfail=1", "-x"]
        else:
            effective_args = raw_args

        run_pytest = self.f2p_evaluator._run_pytest
        try:
            try:
                sig = inspect.signature(run_pytest)
                params = sig.parameters
                if "python_executable" in params and "repo_name" in params:
                    rc, out = run_pytest(wt_dir, effective_args, spec.repo_name, python_executable=py_exec)
                elif "repo_name" in params:
                    rc, out = run_pytest(wt_dir, effective_args, spec.repo_name)
                else:
                    rc, out = run_pytest(wt_dir, effective_args)
            except TypeError:
                rc, out = run_pytest(wt_dir, effective_args)
        except RuntimeError as exc:
            return False, "compile", f"import_guard_failed: {str(exc)[-350:]}"

        if rc == 0 or (has_hidden_test and rc == 5):
            return True, "resolved", ""
        if (
            has_hidden_test
            and " failed" not in out
            and (("fixture '" in out and "' not found" in out) or "file or directory not found" in out)
        ):
            return True, "resolved", ""
        return False, ("timeout" if rc == 124 else "unit_test"), out[-400:]

    def _run_repro_script(
        self,
        wt_dir: Path,
        spec: Any,
        script_code: str,
        timeout_sec: float = 10.0,
    ) -> tuple[int, str, str]:
        """在 wt_dir 内执行合成的最小复现脚本并在 finally 中强制删除临时文件，绝不污染 git diff。

        返回 (returncode, combined_output, status_tag)，其中 status_tag ∈
        {"passed", "failed", "syntax_error", "module_not_found", "timeout", "empty_script"}。
        """
        code = (script_code or "").strip()
        if not code:
            return 0, "", "empty_script"
        try:
            compile(code, "_bugfixmas_repro.py", "exec")
        except SyntaxError as exc:
            return 2, f"SyntaxError: {exc}", "syntax_error"

        py_exec = self._resolve_worktree_python(wt_dir, spec)
        env_fn = getattr(self.f2p_evaluator, "_worktree_env", None)
        if callable(env_fn):
            env = dict(env_fn(wt_dir))
        else:
            env = os.environ.copy()
            src_dir = wt_dir / "src"
            env["PYTHONPATH"] = str(src_dir if src_dir.exists() else wt_dir)

        repro_path = wt_dir / "_bugfixmas_repro.py"
        try:
            repro_path.write_text(code + "\n", encoding="utf-8")
            proc = subprocess.run(
                [str(py_exec), str(repro_path)],
                cwd=wt_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
            combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            if proc.returncode == 0:
                return 0, combined, "passed"
            if any(err in combined for err in ("SyntaxError:", "IndentationError:", "TabError:")):
                return proc.returncode, combined, "syntax_error"
            if "ModuleNotFoundError:" in combined:
                return proc.returncode, combined, "module_not_found"
            if self.repro_guard_v2 and any(err in combined for err in ("ImportError:", "NameError:")):
                return proc.returncode, combined, "script_import_or_name_error"
            return proc.returncode, combined, "failed"
        except subprocess.TimeoutExpired as exc:
            return 124, f"repro script timeout after {timeout_sec}s: {exc}", "timeout"
        finally:
            repro_path.unlink(missing_ok=True)

    def _restore_worktree_files(self, wt_dir: Path, snapshots: dict[str, str]) -> None:
        for rel, text in snapshots.items():
            target = wt_dir / rel
            if target.parent.exists():
                target.write_text(text, encoding="utf-8")
        (wt_dir / "_bugfixmas_repro.py").unlink(missing_ok=True)

    def _apply_candidate_to_worktree(
        self,
        wt_dir: Path,
        spec: Any,
        content: str,
        snapshots: dict[str, str],
        *,
        candidate_relpaths: list[str] | None = None,
        zero_oracle: bool = False,
    ) -> tuple[str, str]:
        relpaths = list(candidate_relpaths) if zero_oracle else _spec_relpaths(spec)
        diff_cmd = ["git", "-C", str(wt_dir), "diff"] if zero_oracle else ["git", "-C", str(wt_dir), "diff", "--", *relpaths]

        # 优先支持单/多文件及跨函数多块 <<<OLD ... === ... >>>NEW 替换再 git diff
        ok, mode = _apply_multi_edit_blocks(
            wt_dir,
            relpaths,
            content,
            disallow_test_edits=zero_oracle,
            snapshot_sink=snapshots,
        )
        if ok:
            diff = subprocess.run(
                diff_cmd,
                check=True,
                capture_output=True,
                text=True,
            ).stdout
            if diff.strip():
                return diff, f"old_new:{mode}"
            self._restore_worktree_files(wt_dir, snapshots)
            return "", "empty_delta_diff"
        self._restore_worktree_files(wt_dir, snapshots)

        # 兜底：若模型输出了 unified diff，则规整后在 worktree 中用 git apply 实测校验
        fallback_rel = (relpaths[0] if relpaths else "unknown.py") if zero_oracle else spec.target_relpath
        raw_diff = _extract_diff(content, default_relpath=fallback_rel)
        if raw_diff.strip():
            touched_in_diff = [
                m.group(1).strip()
                for m in re.finditer(r"^\+\+\+\s+b/([^\n]+)$", raw_diff, flags=re.M)
            ]
            if zero_oracle and any(is_test_path(p) for p in touched_in_diff):
                return "", "diff_apply_failed:test_file_blocked"
            for p in touched_in_diff:
                try:
                    fp = safe_repo_path(wt_dir, p, must_exist=True)
                    norm = fp.relative_to(wt_dir.resolve()).as_posix()
                    if norm not in snapshots:
                        snapshots[norm] = fp.read_text(encoding="utf-8", errors="ignore")
                except RepoSearchError:
                    pass
            proc = subprocess.run(
                ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", "-"],
                input=raw_diff,
                capture_output=True,
                text=True,
            )
            if proc.returncode == 0:
                clean_diff = subprocess.run(
                    diff_cmd,
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout
                if clean_diff.strip():
                    return clean_diff, "unified_diff"
            self._restore_worktree_files(wt_dir, snapshots)
            return "", f"diff_apply_failed:{proc.stderr.strip()[-180:]}"

        return "", f"not_applied:{mode}"

    @staticmethod
    def _publish_to_context_bus(
        context_bus: dict[str, dict[str, Any]],
        wf: WorkflowConfig,
        source_nid: str,
        canonical_key: str,
        payload: dict[str, Any],
    ) -> None:
        context_bus[canonical_key] = dict(payload)
        for e in getattr(wf, "edges", None) or ():
            if str(getattr(e, "source", "")).strip() == source_nid:
                dk = str(getattr(e, "data_key", "") or "default_context").strip()
                context_bus[dk] = dict(payload)

    @staticmethod
    def _validate_node_subgraph_ports(
        context_bus: dict[str, dict[str, Any]],
        wf: WorkflowConfig,
        nid: str,
        direction: Literal["in", "out"],
        payload: dict[str, Any] | None = None,
    ) -> None:
        checks = context_bus.setdefault("_port_checks", {"passed": [], "violations": []})
        for sg in getattr(wf, "subgraphs", None) or ():
            sg_nodes = list(getattr(sg, "node_ids", None) or ())
            if nid not in sg_nodes:
                continue
            internal = list(getattr(sg, "internal_edges", None) or ())
            if direction == "in":
                has_internal_in = any(e.target == nid for e in internal)
                if has_internal_in:
                    continue
                merged: dict[str, Any] = {}
                for base_k in ("issue_in", "default_context", "localization_report", "candidate_patch"):
                    if isinstance(context_bus.get(base_k), dict):
                        merged.update(context_bus[base_k])
                for e in getattr(wf, "edges", None) or ():
                    if e.target in sg_nodes and e.source not in sg_nodes:
                        dk = str(getattr(e, "data_key", "") or "default_context")
                        if isinstance(context_bus.get(dk), dict):
                            merged.update(context_bus[dk])
                ok, missing = validate_subgraph_port_payload(sg.input_interface, merged)
                rec = f"{sg.subgraph_id}:in:{sg.input_interface.port_name}"
            else:
                has_internal_out = any(e.source == nid for e in internal)
                if has_internal_out:
                    continue
                ok, missing = validate_subgraph_port_payload(sg.output_interface, payload or {})
                rec = f"{sg.subgraph_id}:out:{sg.output_interface.port_name}"
            if ok:
                checks["passed"].append(rec)
            else:
                checks["violations"].append({"port": rec, "missing": missing})

    def _run_task_in_worktree(
        self,
        wf: WorkflowConfig,
        ordered_nodes: list[Any],
        spec: Any,
        client: Any,
    ) -> tuple[str, int, int, list[str], int]:
        repos_dir = Path(getattr(self.f2p_evaluator, "repos_dir", "dataset/repos")).resolve()
        repo_dir = repos_dir / spec.repo_name
        wt_prefix = os.getenv("BUGFIX_WT_PREFIX") or "dag_llm_wt_"
        tmp_parent = Path(tempfile.mkdtemp(prefix=wt_prefix))
        wt_dir = tmp_parent / "wt"
        task_t0 = _time.perf_counter()
        total_in = 0
        total_out = 0
        att0_out_offset = 0
        loc_in_tokens = 0
        loc_out_tokens = 0
        loc_react_steps = 0
        first_step_hit = False
        triggered_rule_ids: list[str] = []
        att0_failed = False
        att0_failure_reason = ""
        att0_stage_tag = ""
        att0_apply_info_dict: dict[str, Any] = {}
        att0_patch_diff = ""
        att0_reg_degenerate = False
        att0_n_reg_files = 0
        att0_snapshot_emitted = False
        last_evidence_meta: dict[str, Any] | None = None
        retry_injected = False
        triggered_repair_rule_ids: list[str] = []
        escalated_on_retry = False
        last_escalation_model: str | None = None
        token_ledger: dict[str, list[int]] = {}
        self._cur_token_ledger = token_ledger
        last_notes: list[str] = []
        last_valid_diff = ""
        last_attempt = 0
        best_guarded_diff = ""
        best_guarded_tier = -1
        best_guarded_attempt = -1
        budget_early_stopped = False
        zero_oracle = self.localization_mode == "repo_search"
        tel_key = f"{wf.workflow_id}::{spec.task_id}"

        try:
            base_ref = getattr(spec, "base_commit", None) or "HEAD"
            subprocess.run(
                ["git", "-C", str(repo_dir), "worktree", "add", "--detach", str(wt_dir), base_ref],
                check=True,
                capture_output=True,
                text=True,
            )
            if (spec.bug_patch or "").strip():
                subprocess.run(
                    ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", "-"],
                    input=spec.bug_patch,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                subprocess.run(
                    ["git", "-C", str(wt_dir), "add", "-A"],
                    check=True,
                    capture_output=True,
                    text=True,
                )

            oracle_relpaths = _spec_relpaths(spec)
            buggy_snapshots: dict[str, str] = {
                rel: (wt_dir / rel).read_text(encoding="utf-8", errors="ignore")
                for rel in oracle_relpaths
                if (wt_dir / rel).exists()
            }
            has_hidden_test = bool((getattr(spec, "test_patch", "") or "").strip()) and not bool(
                (getattr(spec, "bug_patch", "") or "").strip()
            )
            blocked_terms = hidden_test_names_from_patch(getattr(spec, "test_patch", "") or "")
            prob = (getattr(spec, "problem_statement", "") or "").strip()
            if self.strip_synthetic_path_prefix:
                prob, _ = strip_synthetic_path_prefix(prob)

            precheck_err = ""
            if self.replay_snapshot is None and not has_hidden_test and not zero_oracle:
                try:
                    ok_pre, _, pre_msg = self._run_worktree_check(wt_dir, spec)
                    if not ok_pre:
                        precheck_err = pre_msg
                except Exception as exc:
                    precheck_err = str(exc)[:300]

            policy = getattr(wf, "feedback_policy", None)
            max_retries = int(getattr(policy, "max_outer_retries", 1) or 0)
            rounds = max(1, min(self.max_rounds_cap, 1 + max_retries))
            raw_pytest_args = list(getattr(spec, "pytest_args", None) or [])
            if has_hidden_test:
                pytest_hint = " ".join(a for a in raw_pytest_args if str(a).endswith(".py"))
            else:
                pytest_hint = " ".join(raw_pytest_args)

            has_loc_stage = any(_role(n) in {"localizer", "planner"} for n in ordered_nodes)
            has_tester_stage = any(_role(n) == "tester" for n in ordered_nodes)
            use_repro = bool(self.enable_repro_test and has_hidden_test and has_tester_stage)

            # I-2 复现脚本缓存（单题首轮合成 1 次，跨重试轮次复用）
            repro_synthesized = False
            repro_valid = False
            repro_script = ""
            repro_out_on_buggy = ""
            if use_repro:
                self.repro_telemetry[tel_key] = {
                    "task_id": spec.task_id,
                    "workflow_id": wf.workflow_id,
                    "attempted": False,
                    "valid_repro": False,
                    "status_on_buggy": "not_run",
                    "exit_on_buggy": None,
                    "caught_false_positive": False,
                    "rescued_by_repro": False,
                    "final_resolved": False,
                }

            # I-4 零先验全仓检索状态
            search_candidate_files: list[str] = []
            search_seed_ctx = ""
            search_observations: list[str] = []
            inspected_files: list[str] = []
            inspected_spans: dict[str, list[tuple[int, int]]] = defaultdict(list)
            tool_call_log: list[str] = []
            if zero_oracle and not has_loc_stage:
                # 无专门定位子图（如 Group A 单智能体）时提供一次关键词 git grep Top-3 片段
                search_candidate_files, search_seed_ctx = keyword_seed_snippets(
                    wt_dir,
                    prob or str(spec.task_id),
                    top_k=3,
                    radius=self.context_radius,
                    blocked_terms=blocked_terms,
                )

            loc_report = ""
            feedback_ctx = ""
            route_target = "repair"
            start_attempt = 0

            def _resolve_att0_model_label() -> str:
                raw_mid = ""
                for _n in ordered_nodes:
                    if _has_write_repo(_n):
                        raw_mid = str(getattr(_n, "model_id", "") or "")
                        break
                if not raw_mid and ordered_nodes:
                    raw_mid = str(getattr(ordered_nodes[0], "model_id", "") or "")
                if self.model_map and raw_mid in self.model_map:
                    return str(self.model_map[raw_mid])
                return raw_mid or "default"

            def _build_att0_snapshot(stage_override: str, failed_flag: bool) -> Att0Snapshot:
                att0_model_label = _resolve_att0_model_label()
                spans_serialized = [
                    {"file": rel, "start": int(s), "end": int(e)}
                    for rel, spans in sorted(inspected_spans.items())
                    for (s, e) in spans
                ]
                tokens_by_model_dict = {
                    str(k): {"input": int(v[0]), "output": int(v[1])}
                    for k, v in token_ledger.items()
                }
                rtel_cur = self.repro_telemetry.get(tel_key) or {}
                repro_status = str(rtel_cur.get("status_on_buggy", "not_run") or "not_run")
                return Att0Snapshot(
                    snapshot_id=make_snapshot_id(
                        str(spec.task_id),
                        str(wf.workflow_id),
                        att0_model_label,
                        int(self.snapshot_sample_idx),
                    ),
                    task_id=str(spec.task_id),
                    repo=str(spec.repo_name),
                    base_commit=str(base_ref),
                    bug_patch_sha256=sha256_text(str(getattr(spec, "bug_patch", "") or "")),
                    workflow_id=str(wf.workflow_id),
                    localization_mode=str(self.localization_mode),
                    att0_model=att0_model_label,
                    sample_idx=int(self.snapshot_sample_idx),
                    code_git_sha=get_code_git_sha(),
                    schema_sha256=compute_schema_sha256(),
                    loc_report=loc_report,
                    search_candidate_files=list(search_candidate_files),
                    inspected_spans=spans_serialized,
                    precheck_err=precheck_err,
                    att0_patch=att0_patch_diff or last_valid_diff,
                    att0_apply_info=dict(att0_apply_info_dict),
                    att0_stage=stage_override,
                    feedback_ctx=feedback_ctx,
                    att0_failed=bool(failed_flag),
                    repro_script=repro_script,
                    repro_valid=bool(repro_valid),
                    repro_status_on_buggy=repro_status,
                    repro_out_on_buggy=repro_out_on_buggy,
                    regression_degenerate=bool(att0_reg_degenerate),
                    n_regression_files=int(att0_n_reg_files),
                    att0_tokens_by_model=tokens_by_model_dict,
                    att0_usd=estimate_tokens_usd(tokens_by_model_dict, model_map=self.model_map),
                    att0_wall_s=round(max(0.0, _time.perf_counter() - task_t0), 4),
                    att0_in_tokens=int(total_in),
                    att0_out_tokens=int(total_out),
                    route_target=str(route_target or "repair"),
                    search_observations=list(search_observations),
                    search_seed_ctx=search_seed_ctx,
                )

            def _emit_att0_snapshot(stage_override: str, failed_flag: bool) -> None:
                nonlocal att0_snapshot_emitted
                if att0_snapshot_emitted or self.att0_snapshot_sink is None:
                    return
                att0_snapshot_emitted = True
                self.att0_snapshot_sink(_build_att0_snapshot(stage_override, failed_flag))

            if self.replay_snapshot is not None:
                snap = self.replay_snapshot
                if str(snap.task_id) != str(spec.task_id):
                    raise ValueError(
                        f"replay_snapshot task_id mismatch: snapshot={snap.task_id!r} vs spec={spec.task_id!r}"
                    )
                loc_report = str(snap.loc_report or "")
                precheck_err = str(snap.precheck_err or "")
                search_candidate_files = list(snap.search_candidate_files or [])
                search_observations = list(snap.search_observations or [])
                search_seed_ctx = str(snap.search_seed_ctx or "")
                inspected_spans = defaultdict(list)
                for sp_item in snap.inspected_spans or []:
                    if isinstance(sp_item, dict) and sp_item.get("file"):
                        inspected_spans[str(sp_item["file"])].append(
                            (int(sp_item.get("start", 1)), int(sp_item.get("end", 1)))
                        )
                repro_synthesized = bool(
                    snap.repro_script or (snap.repro_status_on_buggy and snap.repro_status_on_buggy != "not_run")
                )
                repro_valid = bool(snap.repro_valid)
                repro_script = str(snap.repro_script or "")
                repro_out_on_buggy = str(snap.repro_out_on_buggy or "")
                if tel_key in self.repro_telemetry:
                    self.repro_telemetry[tel_key]["attempted"] = repro_synthesized
                    self.repro_telemetry[tel_key]["valid_repro"] = repro_valid
                    self.repro_telemetry[tel_key]["status_on_buggy"] = str(
                        snap.repro_status_on_buggy or "not_run"
                    )
                att0_failed = bool(snap.att0_failed)
                att0_failure_reason = str(snap.feedback_ctx or "")[:360]
                att0_patch_diff = str(snap.att0_patch or "")
                last_valid_diff = att0_patch_diff
                route_target = str(snap.route_target or "repair")
                if self.retry_feedback_mode == "withheld":
                    feedback_ctx = "verification_failed: previous candidate did not pass verification."
                else:
                    feedback_ctx = str(snap.feedback_ctx or "")
                att0_out_offset = int(snap.att0_out_tokens or 0)
                start_attempt = 1
                rounds = max(2, rounds)
                att0_snapshot_emitted = True

            for attempt in range(start_attempt, rounds):
                last_attempt = attempt
                if (att0_out_offset + total_out) >= self.max_out_tokens:
                    break
                if attempt > 0:
                    self._restore_worktree_files(wt_dir, buggy_snapshots)

                active_files = list(search_candidate_files) if zero_oracle else list(oracle_relpaths)
                context_bus: dict[str, dict[str, Any]] = {
                    "issue_in": {
                        "issue_text": prob or str(spec.task_id),
                        "repo_path": str(spec.repo_name),
                    },
                    "default_context": {
                        "issue_text": prob or str(spec.task_id),
                        "repo_path": str(spec.repo_name),
                        "candidate_files": list(active_files) or ["<pending_search>"],
                        "evidence": loc_report or prob or str(spec.task_id),
                    },
                }
                if loc_report:
                    context_bus["localization_report"] = {
                        "candidate_files": list(active_files) or ["<pending_search>"],
                        "evidence": loc_report,
                    }

                notes: list[str] = []
                round_diff = ""
                round_applied = False
                tester_failed = False
                review_rejected = ""
                modified_rels_in_round: list[str] = []

                for node in ordered_nodes:
                    remaining = self.max_out_tokens - (att0_out_offset + total_out)
                    if remaining <= 0:
                        break
                    nid = _nid(node) or "node"
                    role = _role(node) or "agent"
                    target_placeholder = "<discover_via_repo_search>" if zero_oracle else str(spec.target_relpath)
                    tpl = (
                        (getattr(node, "prompt_template", "") or "Assist with {task_id}.")
                        .replace("{task_id}", str(spec.task_id))
                        .replace("{target_file}", target_placeholder)
                        .replace("{repo}", str(spec.repo_name))
                    )

                    if role in {"localizer", "planner"}:
                        if attempt > 0 and route_target != "localizer" and loc_report:
                            continue
                        self._validate_node_subgraph_ports(context_bus, wf, nid, "in")

                        if zero_oracle:
                            try:
                                top_entries = "\n".join(list_repo_files(wt_dir, "", max_entries=40))
                            except RepoSearchError:
                                top_entries = "(repo listing unavailable)"
                            for react_step in range(3):
                                step_rem = self.max_out_tokens - (att0_out_offset + total_out)
                                if step_rem <= 0:
                                    break
                                obs_block = "\n\n".join(search_observations[-6:])
                                mem_hint = ""
                                if self.localization_memory is not None:
                                    mem_hint, step_trig = self.localization_memory.build_prompt_hint(
                                        repo=str(spec.repo_name),
                                        problem_statement=prob,
                                        react_step=react_step,
                                        search_observations=search_observations,
                                        tool_call_log=tool_call_log,
                                    )
                                    for rid in step_trig:
                                        if rid not in triggered_rule_ids:
                                            triggered_rule_ids.append(rid)
                                prompt = (
                                    f"Role ({nid}/{role}): {tpl[:400]}\n"
                                    f"Task: {spec.task_id} | Repo: {spec.repo_name}\n"
                                    + (f"Problem: {prob}\n" if prob else "")
                                    + (f"Cross-task localization memory:\n{mem_hint}\n\n" if mem_hint else "")
                                    + (f"Upstream notes:\n{loc_report}\n" if loc_report else "")
                                    + (f"Previous feedback:\n{feedback_ctx}\n" if feedback_ctx else "")
                                    + f"Repository top-level source tree:\n{top_entries}\n\n"
                                    + (f"Search observations so far:\n{obs_block}\n\n" if obs_block else "")
                                    + "Available READ-ONLY tools (emit up to 3 lines per step):\n"
                                    + '  TOOL: list_repo_files("subdir")\n'
                                    + '  TOOL: search_code("symbol_or_keyword")\n'
                                    + '  TOOL: outline_python_file("relative/path.py")\n'
                                    + '  TOOL: read_file_span("relative/path.py", start_line, end_line)\n'
                                    + "When ready (or on step 3), output `FINAL_LOCALIZATION:` with up to 2 "
                                    + "`CANDIDATE_FILE: <relative_path>`, `SYMBOL: <function_or_method_name>`, "
                                    + "`LINE: <exact line number>`, and root-cause summary."
                                )
                                content, in_t, out_t = self._call_client(
                                    client,
                                    prompt,
                                    spec.task_id,
                                    wf.workflow_id,
                                    node,
                                    step_rem,
                                    temperature=(self.retry_temperature if attempt >= 1 else None),
                                )
                                total_in += in_t
                                total_out += out_t
                                loc_in_tokens += in_t
                                loc_out_tokens += out_t
                                loc_react_steps += 1
                                notes.append(f"[{nid} ({role}#s{react_step + 1})]: {content[:800]}")
                                calls = parse_tool_calls(content, max_calls=3)
                                step_obs_start = len(search_observations)
                                if calls:
                                    for t_name, t_args in calls:
                                        obs = execute_tool_call(
                                            wt_dir, t_name, t_args, blocked_terms=blocked_terms
                                        )
                                        call_sig = f"{t_name}({', '.join(repr(a) for a in t_args)})"
                                        tool_call_log.append(f"{call_sig} -> {obs.splitlines()[0] if obs else ''}")
                                        search_observations.append(f"[{call_sig}]\n{obs}")
                                        if (
                                            t_name in {"outline_python_file", "read_file_span"}
                                            and t_args
                                            and not obs.startswith("ERROR:")
                                        ):
                                            try:
                                                fp = safe_repo_path(wt_dir, str(t_args[0]), must_exist=True)
                                                rel_ok = fp.relative_to(wt_dir.resolve()).as_posix()
                                                if fp.is_file() and not is_test_path(rel_ok):
                                                    if rel_ok not in inspected_files:
                                                        inspected_files.append(rel_ok)
                                                    if t_name == "read_file_span" and len(t_args) >= 3:
                                                        try:
                                                            sp = (int(t_args[1]), int(t_args[2]))
                                                            if sp not in inspected_spans[rel_ok]:
                                                                inspected_spans[rel_ok].append(sp)
                                                        except (TypeError, ValueError):
                                                            pass
                                            except RepoSearchError:
                                                pass
                                if react_step == 0 and not first_step_hit:
                                    step0_files = _extract_candidate_files_from_text(wt_dir, content) + rank_files_from_observations(
                                        search_observations[step_obs_start:]
                                    )
                                    if any(f in oracle_relpaths for f in step0_files[:3]):
                                        first_step_hit = True
                                if not calls or "FINAL_LOCALIZATION" in content.upper() or react_step == 2:
                                    if content.strip():
                                        loc_report = content.strip()[:900]
                                    break

                            explicit_files = _extract_candidate_files_from_text(wt_dir, loc_report)
                            obs_ranked = rank_files_from_observations(search_observations)
                            merged_files: list[str] = []
                            for seq in (explicit_files, inspected_files, obs_ranked):
                                for f_rel in seq:
                                    if f_rel not in merged_files and not is_test_path(f_rel):
                                        merged_files.append(f_rel)
                            if not merged_files:
                                merged_files, _ = keyword_seed_snippets(
                                    wt_dir,
                                    prob or str(spec.task_id),
                                    top_k=2,
                                    radius=self.context_radius,
                                    blocked_terms=blocked_terms,
                                )
                            search_candidate_files = merged_files
                        else:
                            is_multifile = len(oracle_relpaths) > 1
                            files_label = ", ".join(oracle_relpaths)
                            code_ctx = _build_multi_file_context(
                                wt_dir,
                                spec,
                                radius=(self.context_radius * 2 if is_multifile else self.context_radius * 4),
                                forward_bias=True,
                            )
                            prompt = (
                                f"Role ({nid}/{role}): {tpl[:400]}\n"
                                f"Task: {spec.task_id} | Files: {files_label} | Pytest: {pytest_hint}\n"
                                + (f"Problem: {prob}\n" if prob else "")
                                + (f"Failing test output:\n{precheck_err}\n" if precheck_err else "")
                                + (f"Previous feedback:\n{feedback_ctx}\n" if feedback_ctx else "")
                                + f"Buggy code:\n{code_ctx}\n\n"
                                + "Output a concise root-cause note (<= 8 lines) including exact file(s) and `LINE: <exact line number>`."
                            )
                            content, in_t, out_t = self._call_client(
                                client,
                                prompt,
                                spec.task_id,
                                wf.workflow_id,
                                node,
                                remaining,
                                temperature=(self.retry_temperature if attempt >= 1 else None),
                            )
                            total_in += in_t
                            total_out += out_t
                            if content.strip():
                                loc_report = content.strip()[:700]
                            notes.append(f"[{nid} ({role})]: {content[:800]}")

                        active_files = list(search_candidate_files) if zero_oracle else list(oracle_relpaths)
                        loc_payload = {
                            "candidate_files": list(active_files) or ["<unlocalized>"],
                            "evidence": loc_report or "(empty)",
                        }
                        self._publish_to_context_bus(context_bus, wf, nid, "localization_report", loc_payload)
                        self._validate_node_subgraph_ports(context_bus, wf, nid, "out", loc_payload)
                        continue

                    if _has_write_repo(node):
                        self._validate_node_subgraph_ports(context_bus, wf, nid, "in")
                        repair_mem_hint = ""
                        retry_evidence_text = ""
                        if attempt >= 1:
                            if not att0_failed:
                                att0_failed = True
                                att0_failure_reason = (feedback_ctx or "")[:360]
                            if self.repair_memory is not None:
                                repair_mem_hint, rep_trigs = self.repair_memory.build_retry_hint(
                                    repo=str(spec.repo_name),
                                    attempt=attempt,
                                    feedback_ctx=feedback_ctx,
                                    problem_statement=prob,
                                )
                                if repair_mem_hint:
                                    retry_injected = True
                                for rrid in rep_trigs:
                                    if rrid not in triggered_repair_rule_ids:
                                        triggered_repair_rule_ids.append(rrid)
                            if self.retry_evidence_provider is not None:
                                ev_snap = (
                                    self.replay_snapshot
                                    if self.replay_snapshot is not None
                                    else _build_att0_snapshot(att0_stage_tag or "patch_apply", True)
                                )
                                ev_out = self.retry_evidence_provider(
                                    wt_dir,
                                    ev_snap,
                                    token_cap=int(self.retry_evidence_token_cap),
                                    blocked_terms=blocked_terms,
                                )
                                if isinstance(ev_out, str):
                                    retry_evidence_text = ev_out.strip()
                                    last_evidence_meta = {"est_tokens": max(0, len(retry_evidence_text) // 4)}
                                elif ev_out is not None:
                                    retry_evidence_text = str(getattr(ev_out, "text", "") or "").strip()
                                    last_evidence_meta = {
                                        "est_tokens": int(getattr(ev_out, "est_tokens", 0) or 0),
                                        "n_unknown": int(getattr(ev_out, "n_unknown", 0) or 0),
                                        "n_ambiguous": int(getattr(ev_out, "n_ambiguous", 0) or 0),
                                        "n_items": len(getattr(ev_out, "items", None) or ()),
                                        "unresolved_counts": dict(getattr(ev_out, "unresolved_counts", None) or {}),
                                    }
                        if zero_oracle:
                            if has_loc_stage:
                                code_ctx = _build_repo_search_context(
                                    wt_dir,
                                    search_candidate_files,
                                    radius=self.context_radius,
                                    loc_report=loc_report,
                                    problem_statement=prob,
                                    max_files=2,
                                    search_observations=search_observations,
                                    inspected_spans=inspected_spans,
                                )
                            else:
                                code_ctx = search_seed_ctx
                            block_fmt = (
                                "Return ONLY concise edit block(s) with explicit relative file path (NO markdown fences, NO prose, NO line numbers).\n"
                                "Keep each <<<OLD block short (3-15 exact contiguous lines copied verbatim from the retrieved code above — DO NOT copy whole long functions), "
                                "and ensure >>>NEW strictly modifies the buggy lines (never emit identical OLD and NEW):\n"
                                "<<<FILE: <relative_path>\n<<<OLD\n<3-15 exact buggy lines>\n===\n<minimal fixed lines>\n>>>NEW"
                            )
                            prompt = (
                                f"Role ({nid}/{role}): {tpl[:500]}\n"
                                f"Task: {spec.task_id} | Repo: {spec.repo_name}\n"
                                + (f"Problem: {prob}\n" if prob else "")
                                + (f"Localization:\n{loc_report}\n" if loc_report else "")
                                + (f"Previous feedback:\n{feedback_ctx}\n" if feedback_ctx else "")
                                + (f"Failure-gated repair guidance:\n{repair_mem_hint}\n" if repair_mem_hint else "")
                                + (
                                    f"Structural evidence (current repo):\n{retry_evidence_text}\n"
                                    if retry_evidence_text
                                    else ""
                                )
                                + f"Retrieved repository code:\n{code_ctx or '(no code snippets retrieved)'}\n\n"
                                + block_fmt
                            )
                        else:
                            is_multifile = len(oracle_relpaths) > 1
                            files_label = ", ".join(oracle_relpaths)
                            code_ctx = _build_multi_file_context(
                                wt_dir, spec, radius=self.context_radius, loc_report=loc_report
                            )
                            block_fmt = (
                                "Return ONLY edit block(s). For multi-file or multi-function edits, emit one block per edit with `<<<FILE: <relative_path>`:\n"
                                "<<<FILE: <relative_path>\n<<<OLD\n<exact buggy lines>\n===\n<minimal fixed lines>\n>>>NEW"
                                if is_multifile
                                else "Return ONLY edit block(s) starting with <<<OLD and ending with >>>NEW (multiple blocks allowed for cross-function fixes).\n"
                                "Copy exact code lines WITHOUT line numbers, NO markdown fences, NO prose:\n"
                                "<<<OLD\n<exact buggy lines>\n===\n<minimal fixed lines>\n>>>NEW"
                            )
                            prompt = (
                                f"Role ({nid}/{role}): {tpl[:500]}\n"
                                f"Task: {spec.task_id} | Files: {files_label} | Pytest: {pytest_hint}\n"
                                + (f"Problem: {prob}\n" if prob else "")
                                + (f"Failing test output:\n{precheck_err}\n" if precheck_err else "")
                                + (f"Localization:\n{loc_report}\n" if loc_report else "")
                                + (f"Previous feedback:\n{feedback_ctx}\n" if feedback_ctx else "")
                                + (f"Failure-gated repair guidance:\n{repair_mem_hint}\n" if repair_mem_hint else "")
                                + (
                                    f"Structural evidence (current repo):\n{retry_evidence_text}\n"
                                    if retry_evidence_text
                                    else ""
                                )
                                + f"Buggy code:\n{code_ctx}\n\n"
                                + block_fmt
                            )

                        esc_model: str | None = None
                        if attempt >= 1:
                            if self.retry_escalation_schedule:
                                esc_idx = min(attempt - 1, len(self.retry_escalation_schedule) - 1)
                                esc_model = self.retry_escalation_schedule[esc_idx]
                            elif self.retry_escalation_model_id:
                                esc_model = self.retry_escalation_model_id
                        if esc_model:
                            escalated_on_retry = True
                            last_escalation_model = esc_model
                        content, in_t, out_t = self._call_client(
                            client,
                            prompt,
                            spec.task_id,
                            wf.workflow_id,
                            node,
                            remaining,
                            model_override=esc_model,
                            temperature=(self.retry_temperature if attempt >= 1 else None),
                        )
                        total_in += in_t
                        total_out += out_t
                        notes.append(f"[{nid} ({role})]: {content[:1200]}")

                        diff, apply_info = self._apply_candidate_to_worktree(
                            wt_dir,
                            spec,
                            content,
                            buggy_snapshots,
                            candidate_relpaths=search_candidate_files[:2] if has_loc_stage else search_candidate_files[:3],
                            zero_oracle=zero_oracle,
                        )
                        if not diff:
                            patch_payload = {"diff_patch": ""}
                            self._publish_to_context_bus(context_bus, wf, nid, "candidate_patch", patch_payload)
                            self._validate_node_subgraph_ports(context_bus, wf, nid, "out", patch_payload)
                            if zero_oracle and "empty_delta_diff" in apply_info:
                                feedback_ctx = (
                                    f"patch_apply:{apply_info} — Your previous <<<OLD and >>>NEW blocks were IDENTICAL "
                                    "(0 lines changed). You MUST actually fix the buggy logic so >>>NEW differs from <<<OLD, "
                                    "keeping <<<OLD concise (3-15 exact lines)."
                                )
                            elif zero_oracle and "block_failed" in apply_info:
                                feedback_ctx = (
                                    f"patch_apply:{apply_info} — Your <<<OLD block did not match the file verbatim or was truncated. "
                                    "Copy only 3-12 exact contiguous lines directly from the retrieved code above (without line numbers)."
                                )
                            else:
                                feedback_ctx = f"patch_apply:{apply_info}"
                            route_target = getattr(policy, "route_on_compile_fail", "repair") or "repair"
                            if attempt == 0:
                                att0_apply_info_dict = {"info": str(apply_info), "applied": False}
                                att0_stage_tag = (
                                    "empty_delta" if "empty_delta_diff" in str(apply_info) else "patch_apply"
                                )
                                if not att0_failed:
                                    att0_failed = True
                                    att0_failure_reason = (feedback_ctx or "")[:360]
                            round_applied = False
                            break
                        round_diff = diff
                        last_valid_diff = diff
                        round_applied = True
                        modified_rels_in_round = [
                            m.group(1).strip()
                            for m in re.finditer(r"^\+\+\+\s+b/([^\n]+)$", round_diff, flags=re.M)
                        ]
                        if attempt == 0:
                            att0_patch_diff = round_diff
                            att0_apply_info_dict = {
                                "info": str(apply_info),
                                "applied": True,
                                "modified_files": list(modified_rels_in_round),
                            }
                        patch_payload = {
                            "diff_patch": round_diff,
                            "candidate_files": modified_rels_in_round or active_files,
                        }
                        self._publish_to_context_bus(context_bus, wf, nid, "candidate_patch", patch_payload)
                        self._validate_node_subgraph_ports(context_bus, wf, nid, "out", patch_payload)
                        continue

                    if role == "reviewer" and round_applied and round_diff:
                        self._validate_node_subgraph_ports(context_bus, wf, nid, "in")
                        header_ctx = (
                            f"Task: {spec.task_id} | Repo: {spec.repo_name}\n"
                            if zero_oracle
                            else f"Task: {spec.task_id} | Files: {', '.join(oracle_relpaths)}\n"
                        )
                        if self.strict_single_writer:
                            rev_instr = (
                                "You are a strictly READ-ONLY code reviewer (single-writer isolation enforced; you CANNOT edit files).\n"
                                "If the candidate patch is correct, complete, and minimal, reply ONLY `APPROVE`.\n"
                                "Otherwise reply `REJECT: <specific defect and concrete fix guidance for the repair agent>`."
                            )
                        else:
                            rev_instr = (
                                "If the patch is correct and minimal, reply ONLY `APPROVE`.\n"
                                "Otherwise reply `REJECT: <reason>` or output corrected `<<<OLD\\n...\\n===\\n...\\n>>>NEW` block(s)."
                            )
                        prompt = (
                            f"Role ({nid}/{role}): {tpl[:400]}\n"
                            + header_ctx
                            + (f"Problem: {prob}\n" if prob else "")
                            + (f"Failing test output:\n{precheck_err}\n" if precheck_err else "")
                            + f"Candidate git diff:\n{round_diff}\n\n"
                            + rev_instr
                        )
                        content, in_t, out_t = self._call_client(
                            client,
                            prompt,
                            spec.task_id,
                            wf.workflow_id,
                            node,
                            remaining,
                            temperature=(self.retry_temperature if attempt >= 1 else None),
                        )
                        total_in += in_t
                        total_out += out_t
                        notes.append(f"[{nid} ({role})]: {content[:800]}")

                        if self.strict_single_writer:
                            upper = content.upper()
                            has_edit_attempt = bool(_parse_edit_blocks(content)) or ("--- a/" in content and "+++ b/" in content)
                            if has_edit_attempt and "APPROVE" not in upper.splitlines()[:1]:
                                review_rejected = (
                                    "Reviewer attempted direct patch edit under strict_single_writer; routing guidance to repair: "
                                    + content.strip()[:320]
                                )
                            elif "REJECT" in upper and "APPROVE" not in upper:
                                review_rejected = content.strip()[:350]
                        else:
                            if "<<<OLD" in content and ">>>NEW" in content:
                                cur_snaps = {
                                    rel: (wt_dir / rel).read_text(encoding="utf-8", errors="ignore")
                                    for rel in buggy_snapshots
                                    if (wt_dir / rel).exists()
                                }
                                rev_diff, _ = self._apply_candidate_to_worktree(
                                    wt_dir,
                                    spec,
                                    content,
                                    cur_snaps,
                                    candidate_relpaths=search_candidate_files,
                                    zero_oracle=zero_oracle,
                                )
                                if rev_diff:
                                    round_diff = rev_diff
                                    last_valid_diff = rev_diff
                            elif "REJECT" in content.upper() and "APPROVE" not in content.upper():
                                review_rejected = content.strip()[:300]

                        rev_payload = {
                            "verdict": "REJECT" if review_rejected else "APPROVE",
                            "diff_patch": round_diff,
                            "comments": review_rejected or "APPROVE",
                        }
                        self._publish_to_context_bus(context_bus, wf, nid, "reviewed_patch", rev_payload)
                        self._validate_node_subgraph_ports(context_bus, wf, nid, "out", rev_payload)
                        continue

                    if role == "tester" and round_applied and round_diff:
                        self._validate_node_subgraph_ports(context_bus, wf, nid, "in")

                        # Step A (I-2): 首轮合成零泄漏最小复现断言脚本并在原始 Buggy 状态执行防幻觉门禁
                        if use_repro and not repro_synthesized:
                            repro_synthesized = True
                            patched_snaps = {
                                rel: (wt_dir / rel).read_text(encoding="utf-8", errors="ignore")
                                for rel in buggy_snapshots
                                if (wt_dir / rel).exists()
                            }
                            self._restore_worktree_files(wt_dir, buggy_snapshots)
                            try:
                                if zero_oracle:
                                    buggy_repro_ctx = (
                                        _build_repo_search_context(
                                            wt_dir,
                                            search_candidate_files,
                                            radius=self.context_radius,
                                            loc_report=loc_report,
                                            problem_statement=prob,
                                            max_files=2,
                                            search_observations=search_observations,
                                            inspected_spans=inspected_spans,
                                        )
                                        if has_loc_stage
                                        else search_seed_ctx
                                    )
                                else:
                                    buggy_repro_ctx = _build_multi_file_context(
                                        wt_dir, spec, radius=self.context_radius, loc_report=loc_report
                                    )
                                repro_rem = max(384, self.max_out_tokens - (att0_out_offset + total_out))
                                repro_prompt = (
                                    f"Role ({nid}/repro_tester): Synthesize a minimal zero-leakage bug reproduction script.\n"
                                    f"Task: {spec.task_id} | Repo: {spec.repo_name}\n"
                                    + (f"Problem: {prob}\n" if prob else "")
                                    + (f"Localization:\n{loc_report}\n" if loc_report else "")
                                    + f"Unpatched buggy code:\n{buggy_repro_ctx}\n\n"
                                    + "Output ONLY a standalone Python script (inside ```python ... ```) that:\n"
                                    + "1. Imports only from the repository and Python standard library;\n"
                                    + "2. Triggers the described bug and raises AssertionError (or the bug's exception, exit != 0) on the unpatched code;\n"
                                    + "3. Finishes cleanly with exit code 0 once the bug is properly fixed."
                                )
                                repro_raw, in_r, out_r = self._call_client(
                                    client, repro_prompt, spec.task_id, wf.workflow_id, node, repro_rem
                                )
                                total_in += in_r
                                total_out += out_r
                                cand_script = _extract_python_script(repro_raw)
                                rc_bug, out_bug, status_bug = self._run_repro_script(
                                    wt_dir, spec, cand_script, timeout_sec=10.0
                                )
                                repro_out_on_buggy = (out_bug or "")[-400:]
                                rtel = self.repro_telemetry[tel_key]
                                rtel["attempted"] = True
                                rtel["exit_on_buggy"] = rc_bug
                                rtel["status_on_buggy"] = status_bug
                                if status_bug == "failed" and rc_bug != 0:
                                    repro_valid = True
                                    repro_script = cand_script
                                    rtel["valid_repro"] = True
                                notes.append(
                                    f"[{nid} (repro_synth)]: valid={repro_valid} status={status_bug} rc={rc_bug} {out_bug[:200]}"
                                )
                            finally:
                                self._restore_worktree_files(wt_dir, patched_snaps)

                        # Step B (I-2 + 原回归测试 + Exp 11 非破坏性守卫): 先校验 py_compile -> 有效复现脚本 -> 原有模块回归测试
                        py_exec_chk = self._resolve_worktree_python(wt_dir, spec)
                        comp_rels = list(
                            dict.fromkeys(
                                [r for r in [*_spec_relpaths(spec), *modified_rels_in_round] if r.endswith(".py") and (wt_dir / r).exists()]
                            )
                        )
                        ok_test = True
                        stage = "resolved"
                        err_msg = ""
                        compile_ok = True
                        if comp_rels:
                            comp_b = subprocess.run(
                                [str(py_exec_chk), "-m", "py_compile", *comp_rels],
                                cwd=wt_dir,
                                capture_output=True,
                                text=True,
                                timeout=15,
                            )
                            if comp_b.returncode != 0:
                                ok_test = False
                                compile_ok = False
                                stage = "compile"
                                err_msg = (comp_b.stderr or comp_b.stdout or "compile failed").strip()[-350:]

                        repro_checked = bool(compile_ok and repro_valid and repro_script)
                        repro_ok = True
                        if repro_checked:
                            rc_fix, out_fix, status_fix = self._run_repro_script(
                                wt_dir, spec, repro_script, timeout_sec=10.0
                            )
                            if rc_fix != 0:
                                ok_test = False
                                repro_ok = False
                                stage = "timeout" if status_fix == "timeout" else "unit_test"
                                err_msg = f"repro_test_failed (exit={rc_fix}): {out_fix[-340:]}"
                                if tel_key in self.repro_telemetry:
                                    self.repro_telemetry[tel_key]["caught_false_positive"] = True

                        reg_ok = False
                        if ok_test:
                            ok_test, stage, err_msg = self._run_worktree_check(
                                wt_dir, spec, extra_compile_relpaths=modified_rels_in_round
                            )
                            reg_ok = bool(ok_test)
                        elif self.non_destructive_repro_guard and compile_ok:
                            # Exp 11：即使合成复现脚本失败，仍校验原模块回归测试以判定是否属于 Tier 2 回归洁净回退候选
                            reg_ok, _, _ = self._run_worktree_check(
                                wt_dir, spec, extra_compile_relpaths=modified_rels_in_round
                            )

                        cur_tier = -1
                        if self.non_destructive_repro_guard and round_diff:
                            cur_tier = score_patch_verification_tier(
                                compile_ok=compile_ok,
                                regression_ok=reg_ok,
                                repro_checked=repro_checked,
                                repro_ok=repro_ok,
                            )
                            if should_replace_guarded_patch(
                                cur_tier=cur_tier,
                                best_tier=best_guarded_tier,
                                tier1_unlock=bool(self.repro_guard_v2),
                            ):
                                best_guarded_tier = cur_tier
                                best_guarded_diff = round_diff
                                best_guarded_attempt = attempt

                        notes.append(f"[{nid} ({role})]: ok={ok_test} stage={stage} {err_msg[:300]}")
                        test_payload = {
                            "compile_passed": stage != "compile",
                            "test_passed": ok_test,
                            "stage": stage,
                            "failure_log": err_msg or "ok",
                            "diff_patch": round_diff,
                        }
                        self._publish_to_context_bus(context_bus, wf, nid, "test_report", test_payload)
                        self._validate_node_subgraph_ports(context_bus, wf, nid, "out", test_payload)

                        if attempt == 0:
                            if has_hidden_test:
                                _reg_files = [
                                    str(a)
                                    for a in raw_pytest_args
                                    if str(a).endswith(".py") and (wt_dir / str(a)).exists()
                                ]
                                att0_n_reg_files = len(_reg_files)
                                att0_reg_degenerate = att0_n_reg_files == 0
                            else:
                                att0_n_reg_files = len(
                                    [a for a in raw_pytest_args if str(a).endswith(".py")]
                                )
                                att0_reg_degenerate = False
                            if not compile_ok or stage == "compile":
                                att0_stage_tag = "compile"
                            elif repro_checked and not repro_ok:
                                att0_stage_tag = "repro_fail"
                            elif not ok_test:
                                att0_stage_tag = "regression_fail"
                            elif review_rejected and not (
                                self.non_destructive_repro_guard and self.repro_guard_v2 and cur_tier == 4
                            ):
                                att0_stage_tag = "reviewer_reject"
                            else:
                                att0_stage_tag = "internal_pass"

                        if ok_test and (not review_rejected or (self.non_destructive_repro_guard and self.repro_guard_v2 and cur_tier == 4)):
                            if attempt == 0:
                                _emit_att0_snapshot("internal_pass", False)
                            self.last_context_bus = context_bus
                            return round_diff, total_in, total_out, notes, attempt
                        if not ok_test:
                            tester_failed = True
                            if review_rejected:
                                feedback_ctx = f"{stage}:{err_msg}\nreviewer_reject:{review_rejected}"
                            else:
                                feedback_ctx = f"{stage}:{err_msg}"
                            if attempt == 0 and not att0_failed:
                                att0_failed = True
                                att0_failure_reason = (feedback_ctx or "")[:360]
                            if stage == "compile":
                                route_target = getattr(policy, "route_on_compile_fail", "repair") or "repair"
                            else:
                                route_target = getattr(policy, "route_on_unit_test_fail", "repair") or "repair"
                            break

                self.last_context_bus = context_bus
                last_notes = notes
                if round_applied and not tester_failed and not review_rejected:
                    if attempt == 0:
                        _emit_att0_snapshot("internal_pass", False)
                    break
                if review_rejected and not tester_failed:
                    feedback_ctx = f"reviewer_reject:{review_rejected}"
                    reg_route = getattr(policy, "route_on_regression_fail", "repair") or "repair"
                    route_target = "localizer" if reg_route == "localizer" else "repair"
                    if attempt == 0:
                        att0_stage_tag = "reviewer_reject"
                if attempt == 0:
                    _emit_att0_snapshot(att0_stage_tag or "patch_apply", True)
                    if self.stop_after_att0:
                        if not att0_failed:
                            att0_failed = True
                            att0_failure_reason = (feedback_ctx or "")[:360]
                        break
                if (
                    self.non_destructive_repro_guard
                    and best_guarded_diff
                    and best_guarded_tier >= 2
                    and (self.max_out_tokens - (att0_out_offset + total_out)) < self.repro_guard_min_remaining_tokens
                ):
                    budget_early_stopped = True
                    break

            final_diff = (
                best_guarded_diff
                if (self.non_destructive_repro_guard and best_guarded_diff)
                else last_valid_diff
            )
            return final_diff, total_in, total_out, last_notes, last_attempt
        finally:
            self._cur_token_ledger = None
            repro_guard_rollback = bool(
                self.non_destructive_repro_guard
                and best_guarded_diff
                and best_guarded_attempt >= 0
                and best_guarded_attempt < last_attempt
            )
            if tel_key in self.repro_telemetry:
                self.repro_telemetry[tel_key]["repro_guard_enabled"] = bool(self.non_destructive_repro_guard)
                self.repro_telemetry[tel_key]["repro_guard_rollback"] = repro_guard_rollback
                self.repro_telemetry[tel_key]["best_patch_tier"] = int(best_guarded_tier)
                self.repro_telemetry[tel_key]["best_patch_attempt"] = int(best_guarded_attempt)
                self.repro_telemetry[tel_key]["budget_early_stopped"] = bool(budget_early_stopped)
            self.repair_telemetry[tel_key] = {
                "task_id": spec.task_id,
                "workflow_id": wf.workflow_id,
                "att0_failed": bool(att0_failed),
                "att0_failure_reason": att0_failure_reason,
                "retry_triggered": bool(last_attempt >= 1 or att0_failed),
                "retry_injected": bool(retry_injected),
                "triggered_repair_rule_ids": list(triggered_repair_rule_ids),
                "escalated_on_retry": bool(escalated_on_retry),
                "escalation_model_id": last_escalation_model if escalated_on_retry else None,
                "token_by_model": {k: [int(v[0]), int(v[1])] for k, v in token_ledger.items()},
                "repro_guard_rollback": repro_guard_rollback,
                "best_patch_tier": int(best_guarded_tier),
                "best_patch_attempt": int(best_guarded_attempt),
                "budget_early_stopped": bool(budget_early_stopped),
                "attempts_used": int(last_attempt + 1),
                "replay_mode": bool(self.replay_snapshot is not None),
                "retry_feedback_mode": str(self.retry_feedback_mode),
                "evidence_meta": last_evidence_meta,
                "final_resolved": False,
                "rescued_on_retry": False,
            }
            if zero_oracle:
                preds = list(search_candidate_files)
                self.localization_telemetry[tel_key] = {
                    "task_id": spec.task_id,
                    "workflow_id": wf.workflow_id,
                    "predicted_files": preds[:5],
                    "oracle_files": list(oracle_relpaths),
                    "top1_hit": bool(preds and preds[0] in oracle_relpaths),
                    "top2_hit": bool(set(preds[:2]) & set(oracle_relpaths)),
                    "first_step_hit": bool(first_step_hit),
                    "loc_react_steps": int(loc_react_steps),
                    "loc_in_tokens": int(loc_in_tokens),
                    "loc_out_tokens": int(loc_out_tokens),
                    "tool_calls": list(tool_call_log),
                    "triggered_rule_ids": list(triggered_rule_ids),
                    "final_resolved": False,
                }
            subprocess.run(
                ["git", "-C", str(repo_dir), "worktree", "remove", "--force", str(wt_dir)],
                capture_output=True,
                text=True,
            )
            shutil.rmtree(tmp_parent, ignore_errors=True)

    def evaluate(self, wf: WorkflowConfig, task_ids: Sequence[str]) -> list[EvaluationResult]:
        if self.llm_client is not None:
            client = self.llm_client
        else:
            try:
                client = LLMClient(model_map=self.model_map) if self.model_map else LLMClient()
            except TypeError:
                client = LLMClient()
        ordered_nodes = _topo_nodes(wf)
        out: list[EvaluationResult] = []

        for tid in task_ids:
            spec = self.f2p_evaluator.tasks[tid]
            tel_key = f"{wf.workflow_id}::{tid}"
            try:
                patch_text, total_in, total_out, notes, attempt = self._run_task_in_worktree(
                    wf, ordered_nodes, spec, client
                )
                res, _ = self.f2p_evaluator.evaluate_patch(
                    task_id=tid,
                    candidate_patch=patch_text,
                    workflow_id=wf.workflow_id,
                    input_tokens=total_in,
                    output_tokens=total_out,
                )
                res.token_usage = TokenUsage(input_tokens=total_in, output_tokens=total_out)
                if tel_key in self.repro_telemetry:
                    rtel = self.repro_telemetry[tel_key]
                    rtel["final_resolved"] = bool(res.resolved)
                    rtel["rescued_by_repro"] = bool(rtel.get("caught_false_positive") and res.resolved)
                if tel_key in self.localization_telemetry:
                    self.localization_telemetry[tel_key]["final_resolved"] = bool(res.resolved)
                if tel_key in self.repair_telemetry:
                    rep_t = self.repair_telemetry[tel_key]
                    rep_t["final_resolved"] = bool(res.resolved)
                    rep_t["rescued_on_retry"] = bool(rep_t.get("att0_failed") and res.resolved)
                logger.info(
                    f"[EVAL] wf={wf.workflow_id} task={tid} att={attempt} resolved={res.resolved} "
                    f"tokens={total_in}+{total_out} patch_lines={len(patch_text.splitlines())} "
                    f"evidence={[getattr(e, 'category', str(e)) for e in (res.failure_evidence or [])]}"
                )
                if not res.resolved:
                    _dump_patch_debug(wf.workflow_id, tid, attempt, patch_text, notes, res.failure_evidence or [])
                out.append(res)
            except Exception as exc:
                logger.exception(f"[EVAL] wf={wf.workflow_id} task={tid} exception: {exc}")
                out.append(
                    EvaluationResult(
                        task_id=tid,
                        workflow_id=wf.workflow_id,
                        resolved=False,
                        test_summary=TestSummary(
                            compile_passed=False,
                            unit_tests_passed=0,
                            unit_tests_failed=1,
                            regression_passed=False,
                        ),
                        token_usage=TokenUsage(input_tokens=0, output_tokens=0),
                        failure_evidence=[
                            FailureEvidence(
                                evidence_id=f"ev_{tid}_error",
                                stage="other",
                                category="error",
                                message=str(exc)[:300],
                            )
                        ],
                    )
                )

        return out
