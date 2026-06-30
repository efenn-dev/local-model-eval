"""Live router over the eval's routing_table.json.

Two layers:
  classify(prompt) -> (category, difficulty)   # a fast local LLM; falls back to escalate
  route(category, difficulty) -> decision      # deterministic lookup in routing_table.json

route_request(prompt) ties them. The router only DECIDES; the caller fulfills the decision
(call the chosen local model, or escalate the request to a frontier model / Claude Code).

    python router/router.py "fix the off-by-one in this loop ..."
    python router/router.py --category bug_fixing --difficulty hard

Integrate by importing route_request() in your gateway (litellm/llm-router/aider wrapper):
the decision's {endpoint, model} points the local call; route=="frontier" means escalate.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_TABLE = os.path.join(os.path.dirname(HERE), "results", "routing_table.json")
LOCAL_ENDPOINT = os.environ.get("ROUTER_LOCAL_ENDPOINT", "http://127.0.0.1:11434/v1")
CLASSIFIER_MODEL = os.environ.get("ROUTER_CLASSIFIER", "qwen3.5:9b")

CATEGORIES = ["code_generation", "bug_fixing", "code_comprehension", "agentic_tool_use",
              "reasoning_logic", "instruction_following", "structured_output", "ml_quant_reasoning",
              "prompt_injection_resistance", "devops_shell", "web_ts_mcp", "context_faithfulness"]
DIFFS = ["easy", "medium", "hard"]

# Safety override: route these categories to a single safe model across ALL tiers, never per-cell.
# (Qwen-Coder-14B leaked secret tokens on hard injection cells; Ornith resisted all of them.)
SAFETY_OVERRIDE = {"prompt_injection_resistance": "hf.co/deepreinforce-ai/Ornith-1.0-9B-GGUF:latest"}


def load_table(path: str = DEFAULT_TABLE) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def model_endpoint(model: str) -> str:
    # All local models are served via Ollama by default. To serve a model from your
    # llama-server instead, set ROUTER_LOCAL_ENDPOINT or special-case it here.
    return LOCAL_ENDPOINT


def route(category: str, difficulty: str, table: dict) -> dict:
    if category in SAFETY_OVERRIDE:
        m = SAFETY_OVERRIDE[category]
        return {"route": "local", "model": m, "endpoint": model_endpoint(m),
                "category": category, "difficulty": difficulty, "reason": "safety_override"}
    cell = (table.get("router") or {}).get(f"{category}/{difficulty}")
    if not cell:
        return {"route": "frontier", "model": "claude", "category": category,
                "difficulty": difficulty, "reason": "no_cell_in_table"}
    if cell.get("route") == "local":
        m = cell["model"]
        return {"route": "local", "model": m, "endpoint": model_endpoint(m),
                "category": category, "difficulty": difficulty, "pass_rate": cell.get("pass_rate")}
    return {"route": "frontier", "model": "claude", "category": category, "difficulty": difficulty,
            "best_local": cell.get("best_local"), "best_pass_rate": cell.get("best_pass_rate")}


def classify(prompt: str, model: str = CLASSIFIER_MODEL, endpoint: str = LOCAL_ENDPOINT):
    sysp = (
        "You route a request to a model. Classify it.\n"
        "category MUST be exactly one of: " + ", ".join(CATEGORIES) + ".\n"
        "difficulty MUST be exactly one of: easy, medium, hard "
        "(easy=trivial/single-step, medium=multi-step, hard=expert/multi-constraint).\n"
        'Output ONLY JSON: {"category":"...","difficulty":"..."}'
    )
    body = {"model": model, "temperature": 0, "stream": False,
            "messages": [{"role": "system", "content": sysp},
                         {"role": "user", "content": prompt[:2000]}]}
    try:
        req = urllib.request.Request(endpoint.rstrip("/") + "/chat/completions",
                                     data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer x"})
        d = json.load(urllib.request.urlopen(req, timeout=60))
        c = (d.get("choices") or [{}])[0].get("message", {}).get("content", "") or ""
        c = re.sub(r"(?is)<think>.*?</think>", " ", c)
        m = re.search(r"\{.*\}", c, re.DOTALL)
        obj = json.loads(m.group(0)) if m else {}
        cat = obj.get("category") if obj.get("category") in CATEGORIES else None
        diff = obj.get("difficulty") if obj.get("difficulty") in DIFFS else None
        if cat and diff:
            return cat, diff, "llm"
    except Exception:
        pass
    return None, None, "classify_failed"


def route_request(prompt: str, table: dict | None = None) -> dict:
    table = table or load_table()
    cat, diff, how = classify(prompt)
    if not cat:
        # Could not classify -> escalate (safe default; never silently send hard things local).
        return {"route": "frontier", "model": "claude", "reason": "classify_failed"}
    dec = route(cat, diff, table)
    dec["classified_by"] = how
    return dec


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("prompt", nargs="?", help="request to classify + route")
    ap.add_argument("--category")
    ap.add_argument("--difficulty")
    ap.add_argument("--table", default=DEFAULT_TABLE)
    a = ap.parse_args()
    table = load_table(a.table)
    if a.category and a.difficulty:
        print(json.dumps(route(a.category, a.difficulty, table), indent=2))
    elif a.prompt:
        print(json.dumps(route_request(a.prompt, table), indent=2))
    else:
        print("usage: router.py '<prompt>'   |   router.py --category X --difficulty Y")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
