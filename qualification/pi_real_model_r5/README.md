# R5-D: native Pi → native model-specific pre-dispatch token gate → real GGUF completion

Owner Model Spelunker #306/#139/#316. This is a bounded **public, isolated, free-tier CPU** integration test on one exact model/engine/harness. It composes the prior native Pi structural guard (#485) with R5-A's source-pinned actual llama.cpp/tokenizer/usage results (#487). This adapter is test-only and must not become a new production scheduler or trust boundary.

## Exact pinned components

- `ggml-org/llama.cpp` official CPU Ubuntu x64 `b13024` release tar SHA256 `a0a13d30a81bd6ed7d801f11567c6768a4b91eed237ea513b6cebabbf3520a46`.
- Apache-2.0 `bartowski/SmolLM2-135M-Instruct-GGUF` revision `09816acd5d99df7be770d85ea30822623dab342c`, `Q4_K_M` GGUF SHA256 `2e8040ceae7815abe0dcb3540b9995eaa1fa0d2ca9e797d0a635ae4433c68c2d`.
- Existing Pi `@earendil-works/pi-coding-agent@1.6.0` npm package with integrity pinned in source PR #472 lockfile; exact source-proven package to upstream native Git correspondence remains separately unqualified.

## Predeclared test

Start one llama-server with one slot/context 1024 and alias `fixture`. Start a localhost-only test adapter that accepts actual Pi HTTP `/v1/chat/completions` payloads. Validate final raw bytes, exact model, governing core, native message shape, then invoke **this loaded native model's** `/apply-template` and `/tokenize` BEFORE forwarding the exact same Pi JSON to the native model server. Bound total token count plus native request generation allowance and a 64-token reconciliation reserve under `/props` context limit. Do not silently let a changed template, missing tokenizer or undercount through.

For three synthetic EN/DE/TH separate native Pi CLI processes, test actual output/exit and the native server's streaming response. A secondary nonstream same-message native model request yields `usage.prompt_tokens` for comparison with native pre-dispatch count; this is a separate model request and its usage must NOT be mislabeled as the original Pi streaming request's usage. All requests are public synthetic messages with no external credentials.

Negative controls against the same adapter: malformed request, unqualified model, missing controlling core and over-context user message. Require native pre-dispatch denial and no increase to forwarded model-call count. Preserve exact request SHA, model/engine identity, token count, secondary usage delta, denial status and full lifecycle. Any missing oracle/timeout/error remains fail/unknown, not success.

## Boundaries

Actual model-backed inference and native Pi integration will be tested if the job executes, but *task quality and independently accepted useful work* remain untested. This single small model/server has no representative behavior for installed BigMac/Qwen/Ollama/TrueNAS, tool schemas, multimodal content, user security grants, authenticated model backend termination, distributed exactly-once effect or physical KV/residency. The test-only adapter's HTTP response completion is not the authoritatively verified serving credit lifecycle from a production engine.

One standard public Ubuntu24.04 hosted CPU job, ≤12m, model download 105 MB and binary 24 MB SHA-verified, 1-day bounded log retention; no paid/private CI, sovereign hosts, new daemon deployment, or CPE promotion.
