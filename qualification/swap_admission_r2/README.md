# Serving credit R2 — source-pinned llama-swap coverage and native limiter

Owner: Model Spelunker #316, dependent on #306 R1 transport/backend lifetime evidence. This batch uses the existing upstream implementation as the experiment subject. It does **not** implement another scheduler, cache controller or inference gateway.

## Prospective claim

Exact upstream source `mostlygeek/llama-swap@6ba7258036089b82e62370b62534cad3069f8ad2` distinguishes the model-dispatched request chain from `/upstream/{...}` passthrough. Source comparison must confirm the global concurrency limiter is in the first chain and absent in the second; the upstream path still has its own inflight observability. The limiter acquires one semaphore credit with `TryAcquire`, rejects with 429 when full and releases after its downstream `ServeHTTP` completes. That **is not equivalent** to backend-terminal completion if a downstream transport can end early.

Run the exact upstream Go test `TestServer_ConcurrencyLimitMiddleware` three times for native limiter behavior. A separate stdlib source oracle checks the exact selected Git blobs, route composition, release semantics and three changed-source negative controls. One source observation plus three repetitions of a native unit test does not qualify every request path or runtime cancellation.

## Resource/authority

Public-safe upstream sources and synthetic native tests, one standard GitHub-hosted Ubuntu CPU job, Go version from the pinned upstream module, 10-minute maximum, no installed private endpoints/credentials or model weights. Inputs remain public. Evidence is not BigMac/TrueNAS physical proof.

## Decision boundary

- Model-dispatched path with configured `globalConcurrencyLimit`: supported by source and qualified native unit test if it actually executes.
- `/upstream` passthrough: outside this global limiter's chain in this source revision; do not silently treat it as centrally admitted.
- Client timeout, HTTP response closure or inflight tracker removal: not a trustworthy backend credit-release witness without runtime/backend reconciliation.
- Source/pin drift, tests that never execute, unexpected changed behavior: explicit HOLD/UNKNOWN.
- Do not extrapolate to llama-swap versions other than the pinned revision or to llama.cpp/Ollama runtime behavior.

## Reproduction

```bash
python3 qualification/swap_admission_r2/verify_upstream.py --source upstream --out /tmp/serving-credit-r2.json
(cd upstream && go test ./internal/server -run '^TestServer_ConcurrencyLimitMiddleware$' -count=3 -v)
```
