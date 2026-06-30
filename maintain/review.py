"""Deterministic suite checks (no model). Layer 1 of the maintenance loop.

    python maintain/review.py --check

Validates schema, grader shapes, id uniqueness, and per-cell coverage; exits non-zero
on errors so it can gate a publish / a run.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
from collections import Counter
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIFFS = {"easy", "medium", "hard"}
GRADERS = {"equals", "contains_all", "regex", "json_schema", "code_exec", "tool_call", "llm_judge"}
TOOLS = {"execute_shell", "read_file", "write_file"}
MIN_PER_CELL = 4


def check_answer(g, a):
    """Return an error string if `answer` is malformed for grader `g`, else None."""
    if g == "equals":
        return None if isinstance(a, str) else "answer must be a string"
    if g == "contains_all":
        return None if isinstance(a, list) and a else "answer must be a non-empty list"
    if g == "regex":
        if not isinstance(a, str):
            return "answer must be a regex string"
        try:
            re.compile(a)
        except re.error as e:
            return f"regex does not compile: {e}"
        return None
    if g == "json_schema":
        return None if isinstance(a, dict) and isinstance(a.get("required"), list) else "answer needs {'required':[...]}"
    if g == "code_exec":
        if not isinstance(a, dict) or "tests" not in a:
            return "answer needs {'tests': '...'}"
        try:
            compile((a.get("prelude") or "") + "\n" + a["tests"], "<t>", "exec")
        except SyntaxError as e:
            return f"tests/prelude do not compile: {e}"
        return None
    if g == "tool_call":
        if not isinstance(a, dict) or a.get("name") not in TOOLS:
            return f"answer.name must be one of {sorted(TOOLS)}"
        return None
    if g == "llm_judge":
        return None if isinstance(a, dict) and (a.get("pass_if") or a.get("rubric")) else "answer needs pass_if/rubric"
    return f"unknown grader {g!r}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--tests-dir", default=os.path.join(ROOT, "tests"))
    ap.parse_args()

    errors, warnings = [], []
    ids = set()
    cells = Counter()
    judge_by_cat = Counter()
    total_by_cat = Counter()

    for fp in sorted(glob.glob(os.path.join(ap.parse_args().tests_dir, "*.jsonl"))):
        cat_file = Path(fp).stem
        for i, ln in enumerate(Path(fp).read_text(encoding="utf-8").splitlines(), 1):
            ln = ln.strip()
            if not ln:
                continue
            where = f"{cat_file}:{i}"
            try:
                t = json.loads(ln)
            except Exception as e:
                errors.append(f"{where}: bad JSON: {e}")
                continue
            for k in ("id", "category", "difficulty", "prompt", "grader", "answer"):
                if k not in t:
                    errors.append(f"{where}: missing field '{k}'")
            if t.get("id") in ids:
                errors.append(f"{where}: duplicate id {t.get('id')}")
            ids.add(t.get("id"))
            if t.get("category") != cat_file:
                warnings.append(f"{where}: category '{t.get('category')}' != file '{cat_file}'")
            if t.get("difficulty") not in DIFFS:
                errors.append(f"{where}: bad difficulty {t.get('difficulty')!r}")
            g = t.get("grader")
            if g not in GRADERS:
                errors.append(f"{where}: unknown grader {g!r}")
            else:
                err = check_answer(g, t.get("answer"))
                if err:
                    errors.append(f"{where} [{g}]: {err}")
            cells[(cat_file, t.get("difficulty"))] += 1
            total_by_cat[cat_file] += 1
            if g == "llm_judge":
                judge_by_cat[cat_file] += 1

    for cat in sorted(total_by_cat):
        for diff in DIFFS:
            if cells[(cat, diff)] < MIN_PER_CELL:
                warnings.append(f"thin cell {cat}/{diff}: {cells[(cat, diff)]} < {MIN_PER_CELL}")
        n, j = total_by_cat[cat], judge_by_cat[cat]
        if n and j / n > 0.20:
            warnings.append(f"{cat}: {j}/{n} llm_judge ({j/n:.0%}) > 20%")

    print(f"cases: {len(ids)}   categories: {len(total_by_cat)}")
    for w in warnings:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)
    print("-" * 50)
    print("FAIL" if errors else "OK", f"({len(errors)} errors, {len(warnings)} warnings)")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
