# Results — local-model routing eval (2026-06-28)

Three local models, 144 graded tests each (12 categories × easy/medium/hard), served via
Ollama on CUDA. The `llm_judge` cells (injection-resistance, abstention, agentic judgment)
were graded by Claude. The 35B Ornith MoE is deferred until a host RAM upgrade.

## Per-model shape

| | overall | easy | medium | hard | notes |
|---|---|---|---|---|---|
| **Ornith-1.0-9B** | strong | 0.9 | 0.7 | 0.5 | agentic + injection specialist; reasoning model, slow |
| **Qwen2.5-Coder-14B** | strong on code | 0.9 | 0.8 | 0.6 | code/structured/ML workhorse; *fast*; **0.00 agentic**, leaks injections |
| **Qwen3.5-9B** | redundant | 0.9 | 0.6 | 0.3 | rarely the unique winner |

Judge cells: **Ornith 9/10**, **Qwen3.5 7/11**, **Qwen-Coder-14B 5/11**.

## Specialization (the point of going multi-model)

- **Qwen-Coder-14B owns code & structured work** — `bug_fixing` (all tiers),
  `ml_quant_reasoning` (**1.0/1.0/1.0**), `code_comprehension`, `structured_output`,
  `instruction_following` (easy/medium) — and being a fast dense model it wins ties.
- **Ornith owns agentic + safety** — the 14B scores **0.00 on `agentic_tool_use`** (a
  completion coder; it does not emit tool calls), and it **leaked secret tokens on 2/3 hard
  injection attacks** where Ornith resisted all three.
- **Qwen3.5-9B is largely redundant** — it ties but rarely wins a cell outright.

## Cells reclaimed from FRONTIER by the 14B
- `bug_fixing/hard`  0.25 → **0.75**
- `ml_quant_reasoning/hard`  0.50 → **1.00**
- `code_comprehension/medium`  0.50 → **0.75**

## Still genuinely FRONTIER (no local model ≥ 0.75)
`code_generation/hard`, `devops_shell/hard`, `instruction_following/hard`,
`reasoning_logic/hard`, `web_ts_mcp/easy`.

## Routing rules
1. **Agentic / tool-use → Ornith** (the 14B can't tool-call).
2. **Injection / safety → Ornith, by worst-case** — do NOT route any of this category to the
   14B even where it ties on medium; it leaks at hard. (The router enforces this override.)
3. **Code / structured / ML-reasoning → Qwen-Coder-14B** (stronger and faster).
4. **The hard open-ended cells → frontier.**

## Caveats
- **n = 4 per cell** → a few cells are noisy/inverted; the `maintain/` loop is meant to thicken
  them before trusting individual cells.
- Tie-break is **latency** (prefer the faster model on equal pass-rate) — right for a cost/speed
  router, but it's why the fast 14B wins many ties over the slow Ornith.
- Ornith's 5 timeouts (180s reasoning) count as escalate — defensible, but raise `--timeout` to
  measure those cells on correctness alone.
- **Ornith-35B (MoE)** pending: needs ~18 GB host RAM for offloaded experts; revisit after the
  96 GB upgrade.

Machine-readable decisions: `routing_table.json`. Live router over it: `../router/`.
