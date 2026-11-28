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
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime as _datetime
from pathlib import Path
from typing import Any, Sequence

from src.dataset.f2p_patch_evaluator import F2PPatchEvaluator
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
                "temperature": 0.0,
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


def _apply_multi_edit_blocks(
    wt_dir: Path,
    relpaths: list[str],
    raw: str,
) -> tuple[bool, str]:
    """支持单文件多块（跨函数）及多文件多块（<<<FILE: relpath 可选）精准替换。"""
    txt = re.sub(r"^```[a-zA-Z0-9_-]*\n|\n```$", "", raw.replace("\r\n", "\n").strip(), flags=re.M)
    matches = list(_EDIT_BLOCK_RE.finditer(txt))
    if not matches:
        return False, "no_marker"

    wt_resolved = wt_dir.resolve()
    applied_modes: list[str] = []
    for m in matches:
        hint_file = (m.group(1) or "").strip().lstrip("./")
        old = _strip_numbered_block(m.group(2).strip("\n"))
        new = _strip_numbered_block(m.group(3).strip("\n"))

        candidate_rels: list[str] = []
        if hint_file:
            candidate_rels.append(hint_file)
        for rp in relpaths:
            if rp not in candidate_rels:
                candidate_rels.append(rp)

        block_applied = False
        last_mode = "not_found"
        for rel in candidate_rels:
            fp = (wt_dir / rel).resolve()
            if not fp.is_relative_to(wt_resolved) or not fp.exists():
                continue
            orig = fp.read_text(encoding="utf-8", errors="ignore").replace("\r\n", "\n")
            ok, updated, mode = _replace_in_text(orig, old, new)
            if ok:
                fp.write_text(updated, encoding="utf-8")
                applied_modes.append(f"{rel}:{mode}")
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


@dataclass
class MultiAgentDAGEvaluator:
    """按 WorkflowConfig DAG 拓扑执行的真实多智能体 F2P 评测器。

    核心修复：
    1. 在临时 git worktree 中先注入 spec.bug_patch 再切片，确保各节点看到真实带 bug 源码与真实 precheck 失败输出；
    2. 写补丁节点采用 <<<OLD...===...>>>NEW 块替换 + git diff 生成 100% 合法补丁（并保留 unified diff + git apply 兜底）；
    3. tester 节点在 worktree 内执行真实 py_compile + pytest，直接反馈真实报错驱动外层重试。
    """

    f2p_evaluator: F2PPatchEvaluator
    llm_client: LLMClient | None = None
    context_radius: int = 35
    max_rounds_cap: int = 3
    max_out_tokens: int = 4000
    model_map: dict[str, str] | None = None

    def _call_client(
        self,
        client: Any,
        prompt: str,
        task_id: str,
        workflow_id: str,
        node: Any,
        remaining_budget: int,
    ) -> tuple[str, int, int]:
        nid = _nid(node) or "node"
        node_cap = int(getattr(node, "max_tokens", 4096) or 4096)
        effective_max = max(256, min(node_cap, max(256, remaining_budget)))
        model_id = getattr(node, "model_id", None)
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
        except (TypeError, ValueError):
            pass

        try:
            resp = client.chat([{"role": "user", "content": prompt}], **kwargs)
        except TypeError:
            resp = client.chat([{"role": "user", "content": prompt}])
        content = str(resp.get("content", "") or "")
        in_tok = int(resp.get("input_tokens", 0) or 0)
        out_tok = int(resp.get("output_tokens", 0) or 0)
        return content, in_tok, out_tok

    def _run_worktree_check(self, wt_dir: Path, spec: Any) -> tuple[bool, str, str]:
        py_exec = getattr(spec, "python_executable", None) or sys.executable
        relpaths = _spec_relpaths(spec)
        comp = subprocess.run(
            [str(py_exec), "-m", "py_compile", *relpaths],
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
            test_files = [a for a in raw_args if str(a).endswith(".py")]
            if not test_files:
                return True, "resolved", ""
            effective_args = [*test_files[:1], "--maxfail=1", "-x"]
        else:
            effective_args = raw_args

        run_pytest = self.f2p_evaluator._run_pytest
        try:
            sig = inspect.signature(run_pytest)
            params = sig.parameters
            if "python_executable" in params and "repo_name" in params:
                rc, out = run_pytest(wt_dir, effective_args, spec.repo_name, python_executable=getattr(spec, "python_executable", None))
            elif "repo_name" in params:
                rc, out = run_pytest(wt_dir, effective_args, spec.repo_name)
            else:
                rc, out = run_pytest(wt_dir, effective_args)
        except TypeError:
            rc, out = run_pytest(wt_dir, effective_args)

        if rc == 0 or (has_hidden_test and rc == 5):
            return True, "resolved", ""
        return False, ("timeout" if rc == 124 else "unit_test"), out[-400:]

    def _restore_worktree_files(self, wt_dir: Path, snapshots: dict[str, str]) -> None:
        for rel, text in snapshots.items():
            (wt_dir / rel).write_text(text, encoding="utf-8")

    def _apply_candidate_to_worktree(
        self,
        wt_dir: Path,
        spec: Any,
        content: str,
        snapshots: dict[str, str],
    ) -> tuple[str, str]:
        relpaths = _spec_relpaths(spec)
        # 优先支持单/多文件及跨函数多块 <<<OLD ... === ... >>>NEW 替换再 git diff
        ok, mode = _apply_multi_edit_blocks(wt_dir, relpaths, content)
        if ok:
            diff = subprocess.run(
                ["git", "-C", str(wt_dir), "diff", "--", *relpaths],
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
        raw_diff = _extract_diff(content, default_relpath=spec.target_relpath)
        if raw_diff.strip():
            proc = subprocess.run(
                ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", "-"],
                input=raw_diff,
                capture_output=True,
                text=True,
            )
            if proc.returncode == 0:
                clean_diff = subprocess.run(
                    ["git", "-C", str(wt_dir), "diff", "--", *relpaths],
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout
                if clean_diff.strip():
                    return clean_diff, "unified_diff"
            self._restore_worktree_files(wt_dir, snapshots)
            return "", f"diff_apply_failed:{proc.stderr.strip()[-180:]}"

        return "", f"not_applied:{mode}"

    def _run_task_in_worktree(
        self,
        wf: WorkflowConfig,
        ordered_nodes: list[Any],
        spec: Any,
        client: Any,
    ) -> tuple[str, int, int, list[str], int]:
        repos_dir = Path(getattr(self.f2p_evaluator, "repos_dir", "dataset/repos")).resolve()
        repo_dir = repos_dir / spec.repo_name
        tmp_parent = Path(tempfile.mkdtemp(prefix="dag_llm_wt_"))
        wt_dir = tmp_parent / "wt"
        total_in = 0
        total_out = 0
        last_notes: list[str] = []
        last_valid_diff = ""
        last_attempt = 0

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

            relpaths = _spec_relpaths(spec)
            buggy_snapshots = {
                rel: (wt_dir / rel).read_text(encoding="utf-8", errors="ignore")
                for rel in relpaths
                if (wt_dir / rel).exists()
            }
            is_multifile = len(relpaths) > 1
            files_label = ", ".join(relpaths)
            has_hidden_test = bool((getattr(spec, "test_patch", "") or "").strip()) and not bool(
                (getattr(spec, "bug_patch", "") or "").strip()
            )

            precheck_err = ""
            if not has_hidden_test:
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
            prob = (getattr(spec, "problem_statement", "") or "").strip()

            loc_report = ""
            feedback_ctx = ""
            route_target = "repair"

            for attempt in range(rounds):
                last_attempt = attempt
                if total_out >= self.max_out_tokens:
                    break
                if attempt > 0:
                    self._restore_worktree_files(wt_dir, buggy_snapshots)

                notes: list[str] = []
                round_diff = ""
                round_applied = False
                tester_failed = False
                review_rejected = ""

                for node in ordered_nodes:
                    remaining = self.max_out_tokens - total_out
                    if remaining <= 0:
                        break
                    nid = _nid(node) or "node"
                    role = _role(node) or "agent"
                    tpl = (
                        (getattr(node, "prompt_template", "") or "Assist with {task_id}.")
                        .replace("{task_id}", str(spec.task_id))
                        .replace("{target_file}", str(spec.target_relpath))
                        .replace("{repo}", str(spec.repo_name))
                    )

                    if role in {"localizer", "planner"}:
                        if attempt > 0 and route_target != "localizer" and loc_report:
                            continue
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
                        content, in_t, out_t = self._call_client(client, prompt, spec.task_id, wf.workflow_id, node, remaining)
                        total_in += in_t
                        total_out += out_t
                        if content.strip():
                            loc_report = content.strip()[:700]
                        notes.append(f"[{nid} ({role})]: {content[:800]}")
                        continue

                    if _has_write_repo(node):
                        code_ctx = _build_multi_file_context(wt_dir, spec, radius=self.context_radius, loc_report=loc_report)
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
                            + f"Buggy code:\n{code_ctx}\n\n"
                            + block_fmt
                        )
                        content, in_t, out_t = self._call_client(client, prompt, spec.task_id, wf.workflow_id, node, remaining)
                        total_in += in_t
                        total_out += out_t
                        notes.append(f"[{nid} ({role})]: {content[:1200]}")

                        diff, apply_info = self._apply_candidate_to_worktree(wt_dir, spec, content, buggy_snapshots)
                        if not diff:
                            feedback_ctx = f"patch_apply:{apply_info}"
                            route_target = getattr(policy, "route_on_compile_fail", "repair") or "repair"
                            round_applied = False
                            break
                        round_diff = diff
                        last_valid_diff = diff
                        round_applied = True
                        continue

                    if role == "reviewer" and round_applied and round_diff:
                        prompt = (
                            f"Role ({nid}/{role}): {tpl[:400]}\n"
                            f"Task: {spec.task_id} | Files: {files_label}\n"
                            + (f"Failing test output:\n{precheck_err}\n" if precheck_err else "")
                            + f"Candidate git diff:\n{round_diff}\n\n"
                            + "If the patch is correct and minimal, reply ONLY `APPROVE`.\n"
                            + "Otherwise reply `REJECT: <reason>` or output corrected `<<<OLD\\n...\\n===\\n...\\n>>>NEW` block(s)."
                        )
                        content, in_t, out_t = self._call_client(client, prompt, spec.task_id, wf.workflow_id, node, remaining)
                        total_in += in_t
                        total_out += out_t
                        notes.append(f"[{nid} ({role})]: {content[:800]}")

                        if "<<<OLD" in content and ">>>NEW" in content:
                            cur_snaps = {
                                rel: (wt_dir / rel).read_text(encoding="utf-8", errors="ignore")
                                for rel in relpaths
                                if (wt_dir / rel).exists()
                            }
                            rev_diff, _ = self._apply_candidate_to_worktree(wt_dir, spec, content, cur_snaps)
                            if rev_diff:
                                round_diff = rev_diff
                                last_valid_diff = rev_diff
                        elif "REJECT" in content.upper() and "APPROVE" not in content.upper():
                            review_rejected = content.strip()[:300]
                        continue

                    if role == "tester" and round_applied and round_diff:
                        ok_test, stage, err_msg = self._run_worktree_check(wt_dir, spec)
                        notes.append(f"[{nid} ({role})]: ok={ok_test} stage={stage} {err_msg[:300]}")
                        if ok_test:
                            return round_diff, total_in, total_out, notes, attempt
                        tester_failed = True
                        feedback_ctx = f"{stage}:{err_msg}"
                        if stage == "compile":
                            route_target = getattr(policy, "route_on_compile_fail", "repair") or "repair"
                        else:
                            route_target = getattr(policy, "route_on_unit_test_fail", "repair") or "repair"
                        break

                last_notes = notes
                if round_applied and not tester_failed and not review_rejected:
                    break
                if review_rejected and not tester_failed:
                    feedback_ctx = f"reviewer_reject:{review_rejected}"
                    route_target = getattr(policy, "route_on_regression_fail", "repair") or "repair"

            return last_valid_diff, total_in, total_out, last_notes, last_attempt
        finally:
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
