# Pi context-reserve clipping — exact installed npm R6-C

Owner Model Spelunker #306/#139. Disjoint public source-qualification workcell from R6-A real SSE and R6-B max_completion_tokens 64 experiment.

Observed native R6-A Pi1.6.0 with configured model `contextWindow=2048,maxTokens=128` sent `max_completion_tokens=1` to an actual pinned public llama.cpp/Qwen2.5 backend, ended with `finish_reason=length`, and Pi suppressed an incomplete assistant message. R6-B changing exactly this one generated field to64 made native complete streams and real Pi print/RPC output appear in six/six cases. The source explanation is a **hypothesis** until the installed exact npm package is read and its function executed.

Current public upstream Pi `packages/ai/src/api/simple-options.ts` contains `CONTEXT_SAFETY_TOKENS=4096` with a floor `MIN_MAX_TOKENS=1`. For a model advertising only 2048 tokens, a fixed reserve of 4096 cannot fit at all. Upstream Git source and exact installed npm 1.6.0 are distinct evidence subjects.

Native test on standard public Ubuntu24.04 runner installs existing source-pinned Pi R1 package-lock with `npm ci`; verifies exact `@earendil-works/pi-ai@1.6.0` npm integrity `sha512-9hL+eygFDEiFp//cydeUfmFsKmEqpmvsNPb10Y1W8+m5K9O+sx1hMStfu6nukrBD5sl6mP4RykCYBBNEgsVLfw==`. Read and SHA256 the ACTUAL installed compiled `dist/api/simple-options.js` (or provider compatible entry), verify exact fixed reserve and floor, import its actual clamp function and run context-window cases 2048,4096,6144,8192 at same mock input and maxTokens128. Preserve small typed receipt plus negative source mutations. This **does not modify** the installed code or declare a safe replacement margin.

Expected exact source diagnosis: 2048 and4096 return1 while8192 returns128. If actual package is different, retain FAIL/UNKNOWN and do not assume current upstream code is packaged. If confirmed, next engineering proposal is a thin model/tokenizer-bound safe output reservation or a carefully qualified native harness patch, with independent context-overflow tests and no fabricated larger context. Native actual model capacity admission must be enforced at the server, not trusted from a model declaration alone.

No model inference, production source alteration, private data/hosts, paid inference, CPE promotion or release. One bounded public CPU job with original source integrity and test evidence preserved.
