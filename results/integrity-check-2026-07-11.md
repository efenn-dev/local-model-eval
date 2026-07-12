# Integrity pre-check — corruption-suspect models (2026-07-11)

Context: on this box (RTX 5070 Ti / Blackwell), earlier Ollama versions produced corrupted
output from gemma-family, deepseek-family, and qwen3-coder:30b models, while
llama3.2 / qwen3.5:9b / Ornith were clean. This is a re-verification on the current
Ollama version before admitting any of these models to the eval sweep.

**Setup:** Ollama v0.30.8, `POST http://127.0.0.1:11434/v1/chat/completions`,
5 short varied prompts per model (counting, 5-line code, factual, JSON-format,
one-paragraph summary), `temperature=0.2`, `max_tokens=400`, run sequentially —
one model fully finished before the next.

## Verdicts

| model | verdict | evidence (5/5 prompts unless noted) |
|---|---|---|
| gemma3:12b | **CORRUPT** | mixed-script mojibake + runaway token repetition on all 5 prompts |
| gemma4:e4b | **CORRUPT** | emits only the literal `<unused50>` reserved token, repeated, on all 5 prompts |
| deepseek-r1:8b | **CORRUPT** | off-language nonsense with heavy token repetition on 3/5; 2/5 returned HTTP 500 (`llama-server chat error ... Failed to parse input at pos 0`) |
| qwen3-coder:30b | **CORRUPT** | pure punctuation/digit noise on all 5 prompts |

## Example snippets

gemma3:12b — counting prompt ("Count from 1 to 20"):

```
 In Inलr J in and and and and and and and and and and and and and and ...
```

gemma4:e4b — every prompt, identical shape:

```
<unused50><unused50><unused50><unused50><unused50><unused50><unused50>...
```

deepseek-r1:8b — counting prompt:

```
翻译 translation/transˈistrator这个词词词字名词 noun这个词名词 noun这个词中文翻译翻译翻译noun...
```

deepseek-r1:8b — factual prompt (server-side failure, the corrupt text appears inside
the error message itself):

```
HTTP 500: llama-server chat error: Failed to parse input at pos 0: 的答案文本格式格式要求要求要求限定限限限制限制限定限定...
```

qwen3-coder:30b — counting prompt:

```
%)1$3#$$0$&#$3!4).-2#$.3,+-!0%$3*(+1,1)2-.**&-/+*&,*43&.*/,0+&$)$'+/$3(!/%./$%"$2"0...
```

## Conclusion

All four suspects still corrupt on Ollama v0.30.8 — the historical Blackwell corruption
finding stands unchanged. **Exclude gemma3:12b, gemma4:e4b, deepseek-r1:8b, and
qwen3-coder:30b from the eval candidate roster.** Previously-clean models
(llama3.2, qwen3.5:9b, Ornith) were not re-checked here; they remain in the roster.

## gpt-oss:20b pull

`ollama pull gpt-oss:20b` succeeded (13 GB, registry tag exists, sha256 verified).
It is available as candidate `gpt-oss:20b` for the next sweep; its eval-time id equals
its Ollama serving alias, so no serving-alias mapping is needed.
