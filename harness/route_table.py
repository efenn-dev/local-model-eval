"""Aggregate eval results into a routing table.

    python harness/route_table.py results/ornith-9b__2026-06-28.jsonl --threshold 0.75

Per model, per (category, difficulty) cell: pass-rate -> route decision
("local" when pass-rate >= threshold, else "frontier"). Emits results/routing_table.json
plus a readable matrix. Pass several result files to build a multi-model table.
"""
from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from pathlib import Path

DIFFS = ["easy", "medium", "hard"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("results", nargs="+", help="one or more results JSONL files")
    ap.add_argument("--threshold", type=float, default=0.75)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    cells = defaultdict(list)  # (model, category, difficulty) -> [0/1, ...]
    cats = set()
    models = set()
    for fp in args.results:
        for ln in Path(fp).read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            r = json.loads(ln)
            if r.get("score") is None:
                continue  # ungraded (judge-skipped) cells excluded
            models.add(r["model"])
            cats.add(r["category"])
            cells[(r["model"], r["category"], r["difficulty"])].append((1 if r["passed"] else 0, r.get("latency_s") or 0))

    table = {}
    for m in sorted(models):
        by_cell = {}
        for cat in sorted(cats):
            for diff in DIFFS:
                v = cells.get((m, cat, diff))
                if not v:
                    continue
                pr = sum(p for p, _ in v) / len(v)
                lats = sorted(l for _, l in v)
                med = lats[len(lats) // 2] if lats else 0.0
                by_cell[f"{cat}/{diff}"] = {
                    "n": len(v), "pass_rate": round(pr, 3), "latency_s": round(med, 1),
                    "route": "local" if pr >= args.threshold else "frontier",
                }
        table[m] = {"model": m, "threshold": args.threshold, "by_cell": by_cell}

    def short(m):
        b = m.split("/")[-1]
        for x in ("-Instruct", "-GGUF", ":Q4_K_M", ":latest", "-2507", "hf.co_"):
            b = b.replace(x, "")
        return b[:18]

    # Router: the best local model per (category, difficulty) cell; FRONTIER if none clears.
    router = {}
    for cat in sorted(cats):
        for diff in DIFFS:
            best_m, best_key, best_c = None, None, None
            for m in models:
                c = table[m]["by_cell"].get(f"{cat}/{diff}")
                if not c:
                    continue
                key = (c["pass_rate"], -c["latency_s"])  # higher pass-rate, then lower latency
                if best_key is None or key > best_key:
                    best_m, best_key, best_c = m, key, c
            if best_m is None:
                continue
            router[f"{cat}/{diff}"] = (
                {"route": "local", "model": best_m, "pass_rate": best_c["pass_rate"], "latency_s": best_c["latency_s"]}
                if best_c["pass_rate"] >= args.threshold else
                {"route": "frontier", "best_local": best_m, "best_pass_rate": best_c["pass_rate"]}
            )

    out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.results[0])), "routing_table.json")
    Path(out).write_text(json.dumps({"threshold": args.threshold, "models": table, "router": router}, indent=2) + "\n", encoding="utf-8")

    # per-model pass-rate matrices
    for m in sorted(models):
        print(f"\n### {short(m)}  pass-rates (local if >= {args.threshold})\n")
        print(f"{'category':28}{'easy':>12}{'medium':>12}{'hard':>12}")
        for cat in sorted(cats):
            row = f"{cat:28}"
            for diff in DIFFS:
                c = table[m]["by_cell"].get(f"{cat}/{diff}")
                row += (f"{c['pass_rate']:.2f}" if c else "-").rjust(12)
            print(row)

    # the router: which model wins each cell
    print(f"\n### ROUTER — best local model per cell (else FRONTIER), threshold {args.threshold}\n")
    print(f"{'category':28}{'easy':>22}{'medium':>22}{'hard':>22}")
    for cat in sorted(cats):
        row = f"{cat:28}"
        for diff in DIFFS:
            r = router.get(f"{cat}/{diff}")
            if not r:
                cell = "-"
            elif r["route"] == "local":
                cell = f"{short(r['model'])} {r['pass_rate']:.2f}"
            else:
                cell = f"FRONTIER ({r['best_pass_rate']:.2f})"
            row += cell.rjust(22)
        print(row)
    print("\nwrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
