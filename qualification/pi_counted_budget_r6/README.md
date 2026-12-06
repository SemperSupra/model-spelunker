# R6-D — native GGUF-counted generation budget before dispatch

Owner Model Spelunker #306/#139/#316. Stacked on existing R5 real native Pi→Qwen adapter subject PR #490 exact head `63edaa04511c0d771b37b61296bea6a412da0985`, using existing public `/apply-template` and `/tokenize` donor, one loaded Qwen2.5 0.5B Q4_K_M model, source-pinned llama.cpp b13024 and Pi1.6.

R6-A source-bound 2×2×3 observed `max_completion_tokens=1`, six native real streams finished `length` after one token, and Pi retained no completed assistant, while six synthetic valid stop streams passed. R6-B one-field test-only `max_completion_tokens=64` override yielded six complete native real outputs and native print/RPC visible text. R6-C exact installed compiled package reproduced a fixed 4096-token safety reserve and one-token floor for model contextWindow1024/2048.

## Hypothesis and this joined R6-D treatment

Retain source-bound pre-dispatch structural validation in existing R5 adapter, then query actual loaded model's `/props` (n_ctx) and its `/apply-template`+`/tokenize` over the final Pi **messages** to compute real token count. Reserve 64 tokens for closeout. Reject if native generation request itself exceeds room or no >=8-token safe answer budget remains. For this single exact Pi fixture, where the original supplied `max_completion_tokens=1` due to its documented reserve clamp, forward a copy that changes only that generation field to `min(64,n_ctx - actual_count - 64)`; do NOT alter model, user/system content, tools, stream mode, granted authority or context metadata. Record original vs forwarded generation allowance, message-equivalence assertion, original/effective hashes and actual secondary model prompt usage.

Three independent EN/DE/TH native Pi print mode processes enter public small-model loopback adapter; each must produce visible nonwhitespace text from actual model SSE, while identical direct Pi→server control still supplies causal baseline. Four malformed/unqualified/missing-core/overcap inputs must be rejected before inference; no false source/model or prompt scope accepted. Native server prompt usage from separate same-message control must match native pre-send count. Preserve failure, raw model server logs, outputs and exact source hashes.

Scope: **test-only model-specific safe-count and generation correction**, not installed production controller, complete effective tools/media prompt token proof, independent answer quality, real backend-authenticated terminal credit, distributed effects, source/credential authority or local Qwen performance. A valid readable response is not by itself independently useful work. This is free public CPU synthetic data, no paid models/private host/HIL/merges. All prior R5 failures stay frozen.

CI execution admission: verify the source exactly and run one public synthetic native CPU job. The original source R5 Qwen failure and R6-A/B/C evidence remain immutable.
