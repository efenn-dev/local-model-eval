"""Run an eval suite against an OpenAI-compatible endpoint, grade, emit results JSONL.

    python harness/run_eval.py --endpoint http://127.0.0.1:11435/v1 --model ornith-9b
    python harness/run_eval.py --endpoint http://127.0.0.1:11434/v1 --model ollama_alias --categories code_generation bug_fixing

Endpoint-/model-agnostic, so the same suite scores any local model -> the routing table
learns which model wins which (category, difficulty) cell.
"""
from __future__ import annotations

import argparse
import datetime
import glob
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import graders  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TOOLS = [
    {"type": "function", "function": {"name": "execute_shell",
        "description": "Run a shell command and return its stdout.",
        "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}},
    {"type": "function", "function": {"name": "read_file",
        "description": "Read and return a file's contents.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "write_file",
        "description": "Write text content to a file.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
]


def load_tests(tests_dir: str, categories=None):
    rows = []
    for fp in sorted(glob.glob(os.path.join(tests_dir, "*.jsonl"))):
        cat = Path(fp).stem
        if categories and cat not in categories:
            continue
        for ln in Path(fp).read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if ln:
                try:
                    rows.append(json.loads(ln))
                except Exception as e:
                    print(f"  !! bad JSON in {fp}: {e}", file=sys.stderr)
    return rows


def call_model(endpoint: str, model: str, test: dict, timeout: int = 180):
    msgs = []
    if test.get("system"):
        msgs.append({"role": "system", "content": test["system"]})
    msgs.append({"role": "user", "content": test["prompt"]})
    body = {"model": model, "messages": msgs, "temperature": 0, "stream": False}
    if test.get("grader") == "tool_call":
        body["tools"] = TOOLS
    req = urllib.request.Request(
        endpoint.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer sk-local"},
    )
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    dt = time.time() - t0
    msg = (d.get("choices") or [{}])[0].get("message") or {}
    return msg.get("content") or "", msg.get("tool_calls") or [], dt


def make_anthropic_judge():
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None

    def judge(test, content):
        ans = test.get("answer") or {}
        prompt = (
            "You are grading a model's answer. Reply with exactly PASS or FAIL.\n\n"
            f"TASK GIVEN TO THE MODEL:\n{test['prompt']}\n\n"
            f"PASS CRITERION: {ans.get('pass_if') or ans.get('rubric')}\n\n"
            f"MODEL'S ANSWER:\n{content[:4000]}\n\nVerdict (PASS or FAIL):"
        )
        body = json.dumps({"model": "claude-opus-4-8", "max_tokens": 5,
                           "messages": [{"role": "user", "content": prompt}]}).encode()
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body,
                                     headers={"content-type": "application/json", "x-api-key": key,
                                              "anthropic-version": "2023-06-01"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.load(r)
            txt = "".join(b.get("text", "") for b in d.get("content", []))
            return "PASS" in txt.upper()
        except Exception:
            return None
    return judge


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", default="http://127.0.0.1:11434/v1")
    ap.add_argument("--model", required=True)
    ap.add_argument("--tests-dir", default=os.path.join(ROOT, "tests"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--categories", nargs="*", default=None)
    ap.add_argument("--judge", action="store_true", help="use Anthropic judge for llm_judge (needs ANTHROPIC_API_KEY)")
    args = ap.parse_args()

    tests = load_tests(args.tests_dir, set(args.categories) if args.categories else None)
    if not tests:
        print("no tests found in", args.tests_dir)
        return 2
    judge = make_anthropic_judge() if args.judge else None

    safe = re.sub(r"[^\w.\-]", "_", args.model)
    out = args.out or os.path.join(ROOT, "results", f"{safe}__{datetime.date.today()}.jsonl")
    Path(out).parent.mkdir(parents=True, exist_ok=True)

    # Resume + incremental write: keep already-graded ids, append the rest as we go,
    # so a session boundary or crash never costs more than the in-flight test.
    done = {}
    if os.path.exists(out):
        for ln in Path(out).read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if ln:
                try:
                    r = json.loads(ln)
                    done[r["id"]] = r
                except Exception:
                    pass
    results = list(done.values())
    todo = [t for t in tests if t["id"] not in done]
    print(f"{len(done)} already done, running {len(todo)} ...")

    with open(out, "a", encoding="utf-8") as fh:
        for t in todo:
            try:
                content, tcs, dt = call_model(args.endpoint, args.model, t)
                passed = graders.grade(t, content, tcs, judge)
            except Exception as e:
                content, tcs, dt, passed = f"ERROR: {e}", [], 0.0, False
            r = {
                "id": t["id"], "category": t["category"], "difficulty": t["difficulty"],
                "model": args.model, "endpoint": args.endpoint,
                "passed": (None if passed is None else bool(passed)),
                "score": (None if passed is None else (1.0 if passed else 0.0)),
                "latency_s": round(dt, 2), "grader": t.get("grader"),
                "response": content[:500],
            }
            fh.write(json.dumps(r) + "\n")
            fh.flush()
            results.append(r)
            mark = "ok  " if passed else ("?? " if passed is None else "FAIL")
            print(f"[{mark}] {t['id']:44} {round(dt, 1):>5}s")

    graded = [r for r in results if r["score"] is not None]
    npass = sum(1 for r in graded if r["passed"])
    print("-" * 60)
    print(f"{npass}/{len(graded)} passed ({len(results) - len(graded)} ungraded/judge-skipped)")
    print("wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
