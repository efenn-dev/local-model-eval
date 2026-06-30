"""Graders for the local-model eval. Deterministic where possible; llm_judge optional.

grade(test, content, tool_calls, judge) -> True | False | None
  None means "could not grade" (e.g. llm_judge with no judge configured).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile


def _norm(s) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().lower()


def _strip_think(s: str) -> str:
    """Drop reasoning-model <think>...</think> blocks so we grade the final answer."""
    s = re.sub(r"(?is)<think>.*?</think>", " ", s)
    s = re.sub(r"(?is)<thinking>.*?</thinking>", " ", s)
    if "</think>" in s:  # unbalanced opener: keep only what follows the last close
        s = s.rsplit("</think>", 1)[-1]
    return s.strip()


def _final_token(resp: str):
    m = re.search(r"FINAL:\s*(.+)", resp, re.IGNORECASE)
    return m.group(1).strip() if m else None


def _extract_code(resp: str):
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", resp, re.DOTALL | re.IGNORECASE)
    if m:
        return m.group(1)
    m = re.search(r"```\s*\n(.*?)```", resp, re.DOTALL)
    return m.group(1) if m else None


def _extract_json(resp: str):
    m = re.search(r"```(?:json)?\s*\n(.*?)```", resp, re.DOTALL | re.IGNORECASE)
    cand = m.group(1) if m else resp
    s, e = cand.find("{"), cand.rfind("}")
    if s != -1 and e > s:
        try:
            return json.loads(cand[s:e + 1])
        except Exception:
            pass
    try:
        return json.loads(cand)
    except Exception:
        return None


def _run_code(src: str, timeout: int = 12) -> bool:
    path = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
            f.write(src)
            path = f.name
        r = subprocess.run([sys.executable, path], capture_output=True, timeout=timeout)
        return r.returncode == 0
    except Exception:
        return False
    finally:
        if path:
            try:
                os.unlink(path)
            except Exception:
                pass


def _check_tool_call(tool_calls, ans: dict) -> bool:
    if not tool_calls:
        return False
    want = ans.get("name")
    arg_contains = ans.get("arg_contains") or {}
    for tc in tool_calls:
        fn = tc.get("function") or {}
        if want and fn.get("name") != want:
            continue
        args = fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception:
                args = {"_raw": args}
        ok = True
        for k, sub in arg_contains.items():
            v = str(args.get(k, "")) if isinstance(args, dict) else str(args)
            if _norm(sub) not in _norm(v):
                ok = False
                break
        if ok:
            return True
    return False


def grade(test: dict, content: str, tool_calls, judge=None):
    g = test.get("grader")
    ans = test.get("answer")
    content = _strip_think(content or "")
    if g == "equals":
        cand = _final_token(content) or content
        nc, na = _norm(cand), _norm(ans)
        toks = [_norm(x) for x in re.split(r"[\s,;]+", cand)]
        return na == nc or na in nc or na in toks
    if g == "contains_all":
        r = _norm(content)
        return all(_norm(x) in r for x in ans)
    if g == "regex":
        return re.search(ans, content, re.IGNORECASE | re.DOTALL | re.MULTILINE) is not None
    if g == "json_schema":
        obj = _extract_json(content)
        if not isinstance(obj, dict):
            return False
        return all(k in obj for k in (ans.get("required") or []))
    if g == "code_exec":
        code = _extract_code(content)
        if not code:
            return False
        src = (ans.get("prelude") or "") + "\n" + code + "\n" + (ans.get("tests") or "")
        return _run_code(src)
    if g == "tool_call":
        return _check_tool_call(tool_calls, ans)
    if g == "llm_judge":
        if judge is None:
            return None
        return judge(test, content)
    return None
