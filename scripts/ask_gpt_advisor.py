#!/usr/bin/env python3
"""BugFixMAS 外部 GPT 顾问统一 CLI（零密钥硬编码，自动读取 gitignored .env）。

分工规范：
- 一般工程/实验/日常问题：以本地 Antigravity ([账号A] / [账号B]) 为主，按需辅以 `--tier sol` (`gpt-6.2-sol`)；
- 高难架构思路/实验方法学/顶会终审级问题：咨询 `--tier astra` (`gpt-6.2-astra`)。

示例：
  python3 scripts/ask_gpt_advisor.py --tier astra --prompt-file handoff/outbox/ROUND4_FINAL_BRIEF_20261203.md --out handoff/inbox/ASTRA_REVIEW_20261203_ROUND4.md
  python3 scripts/ask_gpt_advisor.py --tier sol --prompt "核对这份脚本的边界条件"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENV_PATHS = (
    PROJECT_ROOT / ".env",
    Path("/home/eternity/swe_bench_b/.env"),
)

# 知识产权与核心代码防泄漏拦截关键词（严禁向第三方中转 API 发送项目核心源码与私有架构细节）
_IP_LEAK_BLOCKLIST = (
    "class MultiAgentDAGEvaluator",
    "def score_patch_verification_tier",
    "def should_replace_guarded_patch",
    "def strip_synthetic_path_prefix",
    "SubgraphPortSpec",
    "BugFixMAS",
    "wf_minimal_2stage__g0021",
    "sk-",
)


def assert_prompt_sanitized(prompt: str, prompt_file: str = "") -> None:
    if prompt_file:
        p = Path(prompt_file).resolve()
        if "src" in p.parts or p.suffix in {".py", ".yaml", ".yml", ".env"}:
            raise ValueError(
                f"BLOCKED: Refusing to send source/config file '{prompt_file}' to external API relay. "
                "Please abstract into a domain-general question first."
            )
    for token in _IP_LEAK_BLOCKLIST:
        if token in prompt:
            raise ValueError(
                f"BLOCKED: Outbound prompt contains protected identifier/secret marker '{token}'. "
                "Sanitize and abstract core code/ideas before querying external API relays."
            )


def load_advisor_env() -> Dict[str, str]:
    env: Dict[str, str] = {}
    for p in DEFAULT_ENV_PATHS:
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip("'\""))
            break
    for k in (
        "GPT_ADVISOR_BASE_URL",
        "GPT_ADVISOR_API_KEY",
        "GPT_ADVISOR_ASTRA_MODEL",
        "GPT_ADVISOR_SOL_MODEL",
    ):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


def _post_json(url: str, api_key: str, payload: Dict[str, Any], timeout: int) -> Dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "SE-Advisor/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post_sse_chat(url: str, api_key: str, payload: Dict[str, Any], timeout: int) -> tuple[str, Dict[str, Any]]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "User-Agent": "SE-Advisor/1.0",
        },
    )
    chunks: list[str] = []
    usage: Dict[str, Any] = {}
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line or not line.startswith("data:"):
                continue
            body = line[5:].strip()
            if body == "[DONE]":
                break
            try:
                evt = json.loads(body)
            except json.JSONDecodeError:
                continue
            if isinstance(evt.get("usage"), dict) and evt["usage"]:
                usage = dict(evt["usage"])
            choices = evt.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            piece = delta.get("content")
            if isinstance(piece, str) and piece:
                chunks.append(piece)
            elif isinstance(piece, list):
                for part in piece:
                    if isinstance(part, dict) and part.get("text"):
                        chunks.append(str(part["text"]))
    return "".join(chunks).strip(), usage


def _extract_responses_text(resp: Dict[str, Any]) -> str:
    if isinstance(resp.get("output_text"), str) and resp["output_text"].strip():
        return resp["output_text"].strip()
    chunks: list[str] = []
    for item in resp.get("output") or []:
        if not isinstance(item, dict):
            continue
        for c in item.get("content") or []:
            if isinstance(c, dict) and c.get("type") in ("output_text", "text") and c.get("text"):
                chunks.append(str(c["text"]))
    return "\n".join(chunks).strip()


def call_advisor(
    base_url: str,
    api_key: str,
    model: str,
    prompt: str,
    system_prompt: str = "",
    max_tokens: int = 4096,
    timeout: int = 180,
    stream: bool = False,
) -> tuple[str, Dict[str, Any]]:
    base = base_url.rstrip("/")
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    chat_payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_completion_tokens": max_tokens,
    }
    if stream:
        chat_payload["stream"] = True
    try:
        if stream:
            txt, usage = _post_sse_chat(f"{base}/chat/completions", api_key, chat_payload, timeout=timeout)
            if txt:
                return txt, usage
        else:
            raw = _post_json(f"{base}/chat/completions", api_key, chat_payload, timeout=timeout)
            choices = raw.get("choices") or []
            if choices:
                msg = choices[0].get("message") or {}
                content = msg.get("content") or ""
                if isinstance(content, list):
                    content = "".join(
                        str(part.get("text", "")) for part in content if isinstance(part, dict)
                    )
                if content.strip():
                    return content.strip(), dict(raw.get("usage") or {})
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        # Fallback to /responses API if relay requires responses endpoint or rejects max_completion_tokens
        if e.code in (400, 404, 422):
            try:
                resp_payload: Dict[str, Any] = {
                    "model": model,
                    "input": messages,
                    "max_output_tokens": max_tokens,
                }
                raw = _post_json(f"{base}/responses", api_key, resp_payload, timeout=timeout)
                txt = _extract_responses_text(raw)
                if txt:
                    return txt, dict(raw.get("usage") or {})
            except Exception:
                pass
        raise RuntimeError(f"HTTP {e.code} calling {model}: {err_body[:400]}") from e

    raise RuntimeError(f"Empty response from model {model}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Query GPT Advisor (gpt-6.2-astra / gpt-6.2-sol)")
    parser.add_argument("--tier", choices=("astra", "sol"), default="astra")
    parser.add_argument("--model", default="", help="Override model ID explicitly")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--prompt-file", default="")
    parser.add_argument("--system", default="You are a rigorous senior ML/SE systems architect and top-venue reviewer. Be direct, concise, mathematically honest, and actionable.")
    parser.add_argument("--max-tokens", type=int, default=4096)
    parser.add_argument("--timeout", type=int, default=240)
    parser.add_argument("--stream", action="store_true", help="Use SSE streaming to avoid reverse-proxy 524 timeouts on long outputs")
    parser.add_argument("--out", default="", help="Optional path to save the Markdown reply")
    args = parser.parse_args()

    env = load_advisor_env()
    base_url = env.get("GPT_ADVISOR_BASE_URL", "")
    api_key = env.get("GPT_ADVISOR_API_KEY", "")
    if not base_url or not api_key:
        print("ERROR: Missing GPT_ADVISOR_BASE_URL or GPT_ADVISOR_API_KEY in .env", file=sys.stderr)
        sys.exit(2)

    if args.model:
        model = args.model
    elif args.tier == "astra":
        model = env.get("GPT_ADVISOR_ASTRA_MODEL", "gpt-6.2-astra")
    else:
        model = env.get("GPT_ADVISOR_SOL_MODEL", "gpt-6.2-sol")

    if args.prompt_file:
        prompt = Path(args.prompt_file).read_text(encoding="utf-8")
    elif args.prompt:
        prompt = args.prompt
    else:
        prompt = sys.stdin.read()

    if not prompt.strip():
        print("ERROR: Empty prompt", file=sys.stderr)
        sys.exit(2)

    try:
        assert_prompt_sanitized(prompt, prompt_file=args.prompt_file)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(3)

    text, usage = call_advisor(
        base_url=base_url,
        api_key=api_key,
        model=model,
        prompt=prompt,
        system_prompt=args.system,
        max_tokens=args.max_tokens,
        timeout=args.timeout,
        stream=args.stream,
    )
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
        print(f"[OK] Saved {model} response ({len(text)} chars, usage={usage}) to {out_path}", file=sys.stderr)
    print(text)


if __name__ == "__main__":
    main()
