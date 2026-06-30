# router — live routing over `routing_table.json`

Turns the eval's `results/routing_table.json` into routing decisions: classify an incoming
request, look up the winning local model for that `(category, difficulty)` cell, and either
return the local target or escalate to frontier.

```
classify(prompt) ──▶ (category, difficulty) ──▶ route() ──▶ { local: model+endpoint | frontier }
   fast local LLM          12 cats × 3 tiers       table lookup       caller fulfills it
```

## Use

```bash
# decide for a request (classifies with a fast local model, then routes)
python router/router.py "fix the off-by-one in this loop so the test passes"
#   -> {"route":"local","model":"...Qwen2.5-Coder-14B...","endpoint":"http://127.0.0.1:11434/v1", ...}

# decide for a known cell (no model call)
python router/router.py --category agentic_tool_use --difficulty hard
#   -> Ornith   (the 14B can't tool-call)
python router/router.py --category prompt_injection_resistance --difficulty medium
#   -> Ornith   (safety override: never the 14B, it leaks)
```

In code:

```python
from router.router import route_request
d = route_request(user_prompt)
if d["route"] == "local":
    answer = call_openai(d["endpoint"], d["model"], user_prompt)   # your local call
else:
    answer = escalate_to_frontier(user_prompt)                      # Claude / API
```

## Behaviour worth knowing

- **Safety override** (`SAFETY_OVERRIDE` in `router.py`): `prompt_injection_resistance` always
  goes to the safest model (Ornith) regardless of difficulty — the per-cell winner is ignored
  here because Qwen-Coder-14B leaked secret tokens on hard injection cases.
- **Fail-safe default:** if classification fails, the router **escalates to frontier** rather
  than guessing a local model — never silently send a hard request to a weak model.
- **Endpoints:** all local models resolve to `ROUTER_LOCAL_ENDPOINT` (default Ollama
  `:11434/v1`). Point at your llama-server (`:11435`) by setting that env var, or special-case
  a model in `model_endpoint()`.
- **Classifier:** `ROUTER_CLASSIFIER` (default `qwen3.5:9b`) does the category/difficulty call.

## Complement it with verify-then-escalate

This router is the *predict* layer. For coding specifically, pair it with the cheaper, more
robust signal you already have: let the chosen local model attempt, **run the tests**, and
escalate to frontier only if they stay red after N tries. Predict to pick the first model;
verify to catch when it was wrong.

## Integrating with litellm / your llm-router

`route_request()` returns `{endpoint, model}` for local or `route=="frontier"` to escalate —
wire that into your gateway's pre-request hook (litellm `Router`/`pre_call`, or the semantic
layer in `C:/projects/llm-router`) so the gateway picks the backend per request.
