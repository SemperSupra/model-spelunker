# Native model tokenization R5 — public CPU, exact pinned donor

Owner Model Spelunker #306/#139/#316. This is a bounded empirical check that a **real loaded GGUF model** supplies `/apply-template`, `/tokenize` and `/v1/chat/completions` usage on a standard public CPU runner. It is not a local sovereign model or a task competence benchmark.

## Exact immutable inputs

- `ggml-org/llama.cpp` published Ubuntu x64 CPU release `b13024` at 2026-12-06 03:52:57 UTC, archive `llama-b13024-bin-ubuntu-x64.tar.gz`, 23818051 bytes, SHA256 `a0a13d30a81bd6ed7d801f11567c6768a4b91eed237ea513b6cebabbf3520a46`. Download directly from official release; verify digest before extracting.
- `bartowski/SmolLM2-135M-Instruct-GGUF` revision `09816acd5d99df7be770d85ea30822623dab342c`; `SmolLM2-135M-Instruct-Q4_K_M.gguf` (~105 MB), SHA256 `2e8040ceae7815abe0dcb3540b9995eaa1fa0d2ca9e797d0a635ae4433c68c2d` from displayed model file metadata. Model repo license Apache-2.0. Download exact revision and verify file digest.
- Model/backend is selected for tiny public mechanism experiments, NOT quality or suitability for actual local Qwen3 model. No paid inference API, private DLE/source, or sovereign traffic.

## Preregistered controls

1. Load actual GGUF into actual llama-server with one slot/context 1024 and selected alias. Confirm `/health` and reported `/props` context.
2. Apply actual server chat template and tokenize rendered native prompt with `add_special=false` and true, `parse_special=true`; repeat and require identical stable results. Three synthetic EN/DE/TH examples use the same governing core. Do not equate no-BOS or BOS count with `/v1/chat/completions` prompt usage before measuring the latter.
3. Actually run one max-4-token chat completion for each example, read `usage.prompt_tokens`; record differences to both native tokenization calls, including any mismatch. Count/usage mismatches are qualifying data, not a pass/fail based on assumed equality.
4. Change the final message after counting. Prompt digest MUST change; token count may stay equal, so reuse of the old source binding is prohibited even if count equal.
5. Use native template+tokenize on a deliberately oversized synthetic request. With a fixed 64-token reserve it must be rejected before inference; never submit that oversized content to model inference.
6. Preserve exact model SHA, server binary SHA, all counts, usage deltas, native capacity, process lifecycle and bounded original stdout logs. A missing input/model/health/response fails; no fake zero token count.

Acceptance proves only this exact small model and release can be counted under the chosen template/options. Complete effective OpenAI tool/media schemas, KV occupancy, serving credit and actual local installed tokenizer remain unqualified. To claim token-exact admission for real Qwen, model/backend/template/tool projection must be individually pinned and independently validated.

Resource: one standard public Ubuntu24.04 runner, no GPU, one small model, <=12 minute job, 1 day provider artifact retention. Model and released binary are downloaded at runtime to the temporary job, never committed into Git or exposed as private assets. Use source hashes to reject drift.
