# R7-B actual native llama.cpp read-only slot observation

Owner Model Spelunker #316, cross-checking prior R3 native llama-swap early transport-return counterexample and R4 test-only terminal credit oracle. This is native llama.cpp **source-reported slot activity** on a free public Ubuntu CPU, not authenticated production credit or local BigMac HIL.

Exact model: public Apache2 Qwen2.5 0.5B Q4_K_M GGUF at SHA256 `6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653`; llama.cpp official b13024 CPU archive SHA256 `a0a13d30a81bd6ed7d801f11567c6768a4b91eed237ea513b6cebabbf3520a46`. `/slots` is an upstream native read-only observation API, default enabled; response includes `id_task`, `n_ctx`, and `is_processing`. The published schema alone does not authenticate task identity or cross-host generation.

Four sequential synthetic model requests: two complete SSE responses, two client-cancelled SSE responses. Poll `/slots` at ~8ms during live request; record actual `is_processing` true, server-reported `id_task`, and subsequent idle after backend state clears. Do NOT equate client close with backend terminal. An idle observation is a native serving sensor result, not a fully trustworthy release permit: process restart, reusing task IDs, multi-tenant identity, token budget, tool effects, physical KV, route coverage, auth and current grant are not covered. The same 1-slot server runs all four arms; retain original raw polling traces and fault evidence.

One standard public GitHub-hosted Ubuntu24.04 CPU job under 11 minutes, one small public model; no actual local sovereign resources, paid model endpoints, private hosted CI, production configuration, new scheduler or merge.
