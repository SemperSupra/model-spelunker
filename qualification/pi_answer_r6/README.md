# R6 — Native Pi print/RPC × known-good versus real-model response-lifecycle qualification

Owner Model Spelunker #306/#139 with R5-D/E negative evidence from PR489/490. This R6 increment does NOT fix source or introduce a production gateway. It diagnoses whether a failed answer originates in the native model response content, OpenAI streaming framing, native Pi event retention, or native final print projection.

## Exact pinned experimental unit

- Pi `@earendil-works/pi-coding-agent@1.6.0`, npm integrity from native Pi R1 source PR472; Node22.23.5. Native Pi CLI uses no tools, MCP, extensions, skills, prompt templates, context files or persisted session.
- Official llama.cpp `b13024` Ubuntu x64 CPU binary archive SHA256 `a0a13d30a81bd6ed7d801f11567c6768a4b91eed237ea513b6cebabbf3520a46`.
- Apache2 Qwen2.5-0.5B-Instruct Q4_K_M public GGUF from immutable HF revision `41ba88dbac95fed2528c92514c131d73eb5a174b`, file SHA256 `6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653`.
- One public synthetic English prompt and controlling instruction; 3 repetitions of four factor cells. Model generation quality and cross-language performance are NOT studied in this R6 protocol. R5 already tested EN/DE/TH and showed no Pi final output.

## Predeclared 2×2 factorial and negative controls

| Response provider | Native Pi print (`-p`) | Native Pi RPC (`--mode rpc`) |
| --- | --- | --- |
| Known-good OpenAI-format synthetic SSE with exact `SYNTHETIC_ANSWER_42` | Must emit visible marker in stdout | Must preserve exact marker in native `get_messages` assistant text; record message_update/agent_end/agent_settled/get_state |
| Actual pinned Qwen GGUF with native llama.cpp SSE | Record model-generated text and Pi visible stdout | Record model-generated text, stream deltas, native get_messages, state and events |

Three paired runs rotate order once. Same actual package, model alias, CLI flags, input/system prompt, and local test provider transport across all cells. Each native Pi run must produce one observable actual HTTP POST. Preserve raw SSE bytes as Base64, SHA, parsed chunk deltas, `finish_reason`, `[DONE]`, request digest, complete bounded native stdout/stderr and RPC lifecycle messages. A native RPC prompt response, event `agent_end`, HTTP200, or process exit0 alone is NOT accepted work; independent oracle scores visible answer separately.

**Independently verify** exactly 12 original case/provider pairs and valid source/matching mode/phase; 8 altered-copy receipt controls must be rejected. If synthetic positive control fails, experiment is inconclusive rather than proof of a real-model bug. If real model sends text but Pi loses it, report separately for print versus retained native RPC assistant messages; if the model emits no meaningful content, classify generation/content frontier rather than assume a parser defect. Whitespace-only text is NOT a useful answer. A diagnostic status may PASS even when `usable_real_answer_qualified=false`, but must explicitly preserve that negative outcome.

## Resource/authority

One standard public GitHub Actions Ubuntu24.04 CPU job, ≤13 minutes, model and binary downloaded at runtime with digest checks, no paid inference, private prompts, credentials, repository-source export, installed hardware or production service modification. Original cloud evidence retained one day plus durable exact hash/source/index DLE. No new scheduler/registry; all source PRs draft. Local system HIL remains IaC #672 BLOCKED_HIL. Next decisions belong to #139 Pi owner and #306/#316 engine owners. Independent TASK oracle and goodput remain NOT_RUN.

## Reproduce

Run `python3 qualification/pi_answer_r6/matrix.py --pi <locked-pi> --server <binary> --model <pinned-gguf> --out <observations.json>`, then `python3 qualification/pi_answer_r6/verify_matrix.py --receipt <observations.json> --out <verdict.json>` with exact input identity validated before execution.
