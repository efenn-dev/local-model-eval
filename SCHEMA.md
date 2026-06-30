# Eval data schema

Two clean JSONL formats — **test cases** and **results** — one JSON object per line,
UTF-8, no trailing commas. Diff-friendly and trivial to feed into the routing table.

## Test case  (`tests/<category>.jsonl`)

```json
{
  "id": "code_generation_easy_01",
  "category": "code_generation",
  "difficulty": "easy",
  "prompt": "Write a Python function ...",
  "system": null,
  "grader": "code_exec",
  "answer": { "tests": "assert factorial(5) == 120" },
  "meta": { "project": "general", "tags": ["python", "functions"] }
}
```

`difficulty` is a **capability tier**, not just length:
- **easy** — a competent 7–9B model should pass; single-step, common patterns.
- **medium** — needs care / multi-step; mid-size models start to fail.
- **hard** — genuinely challenging; where small models usually fail and you'd escalate
  to a frontier model. **This tier defines the routing boundary.**

## Graders

| grader | `answer` shape | passes when |
|---|---|---|
| `equals` | `"42"` | normalized response equals answer |
| `contains_all` | `["foo","bar"]` | response contains every string |
| `regex` | `"^\\s*\\{.*\\}\\s*$"` | response matches the regex |
| `json_schema` | `{"required":["a","b"]}` | response parses as JSON with all required keys |
| `code_exec` | `{"prelude":"","tests":"assert f(5)==120"}` | first \`\`\`python block in the response runs, then `tests` execute, no exception |
| `tool_call` | `{"name":"execute_shell","arg_contains":{"command":"ls"}}` | model emits a matching tool call |
| `llm_judge` | `{"rubric":"...","pass_if":"..."}` | judge model scores a pass (use sparingly, <20%) |

Prefer deterministic graders; reserve `llm_judge` for genuinely open-ended outputs.
Tools available to `tool_call` tests: `execute_shell(command)`, `read_file(path)`,
`write_file(path, content)`.

## Result  (`results/<model>__<YYYY-MM-DD>.jsonl`)

```json
{
  "id": "code_generation_easy_01",
  "category": "code_generation",
  "difficulty": "easy",
  "model": "ornith-9b",
  "endpoint": "http://127.0.0.1:11435/v1",
  "passed": true,
  "score": 1.0,
  "latency_s": 1.84,
  "grader": "code_exec",
  "response": "...(truncated)..."
}
```

## Routing table  (derived: `results/routing_table.json`)

Aggregate results per model, per `(category, difficulty)` cell → a route decision:
serve locally when the local pass-rate ≥ threshold, else escalate to frontier.

```json
{
  "model": "ornith-9b",
  "threshold": 0.75,
  "by_cell": {
    "code_generation/easy": { "n": 4, "pass_rate": 1.0, "route": "local" },
    "code_generation/hard": { "n": 4, "pass_rate": 0.25, "route": "frontier" }
  }
}
```
