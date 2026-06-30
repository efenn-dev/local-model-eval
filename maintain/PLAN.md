# Keeping the suite fresh — maintenance loop

The suite is a living asset: as models improve and your workloads shift, the routing
boundary moves. This is the plan for a **reviewer** (a local model + a deterministic
script) that keeps the suite honest. It always emits a **diff for human review** — it
never auto-commits.

## Two layers

### 1. Deterministic checks (`maintain/review.py`, no model needed)
Cheap, run on every change / nightly:
- **Schema validation** — every case parses, has required fields, `grader` is known,
  `answer` matches the grader's expected shape, ids are unique.
- **Grader sanity** — `regex` patterns compile; `json_schema.required` is a list;
  `code_exec.tests` parse as Python; `tool_call.name` is a real tool.
- **Coverage map** — count cases per `(category, difficulty)`; flag cells below a
  minimum (e.g. < 4) so thin cells get filled.
- **Near-duplicate detection** — embed prompts (local embedding model, e.g. the
  fastembed model already in the local stack) and flag pairs above a similarity threshold.

### 2. Model-assisted review (reviewer = a strong local model, fallback to a judge)
Run on demand / weekly:
- **Ambiguity audit** — for each case, ask the reviewer "is there a second reasonable
  answer that the grader would mark wrong?" Flag ambiguous cases.
- **Difficulty calibration** — ask the reviewer to predict the tier; flag mismatches
  with the labeled tier (a "hard" the reviewer finds trivial is mis-tiered).
- **Gap-filling** — for under-covered or boundary cells, have the reviewer *draft* new
  cases in the exact schema (deterministic grader required), output to
  `maintain/proposed/<category>.jsonl` for human review before merge.

## The flywheel
```
run_eval ──▶ routing_table ──▶ cells where local fails = "frontier"
    ▲                                   │
    │                                   ▼
 merge reviewed             reviewer drafts harder easy/medium cases to
 proposals                  sharpen the boundary + re-tests improved cells
```
When a model upgrade flips a cell from frontier→local (it now passes), the table updates
and you reclaim that traffic from the frontier. That delta is the whole point.

## Run (planned)
```bash
python maintain/review.py --check                 # deterministic checks -> report
python maintain/review.py --audit --model ornith-9b   # model-assisted, writes maintain/proposed/
# human reviews maintain/proposed/, merges good cases into tests/, re-runs run_eval
```

## Guardrails
- Reviewer output is a proposal, never an auto-merge.
- New cases must use a deterministic grader unless genuinely open-ended.
- Re-run the secret scan before any publish (cases stay scrubbed/publishable).
