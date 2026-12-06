# Rep capacity R4 — original public cloud evidence and independent review

Date: 2026-12-06. This is a durable hash/provenance *index*, not a replacement for the original short-retention GitHub Actions ZIP archives. No source merge, production rollout, model inference, private runner or CPE promotion.

## Workcell A — actual Pi request pre-dispatch structural guard

- Owner #306/#139, draft https://github.com/SemperSupra/model-spelunker/pull/485, exact tested head `0431c47238ce3594aad69f7004822c4f02feb186`, stacked on Pi R1 source `8c97012f779d137e3a45523f829bd75d118b15ce`.
- Executed public run https://github.com/SemperSupra/model-spelunker/actions/runs/47617688426, native job 145981464114, terminal SUCCESS; three race-checked Go test repetitions each launched actual Pi 1.6.0 with locked public npm artifact against Go httptest loopback server.
- Per repetition native Pi original final HTTP request admitted after pre-dispatch structural checks; 4 invalid/malformed/unsupported/oversize requests denied before backend, 2 busy requests 429, killing Pi client did not return synthetic backend credit until explicit test-only terminal, then next request accepted. Peak synthetic backend concurrency 1. Native tokenizer count UNKNOWN and actual backend terminal witness not established.
- Original artifact 15973598372, ZIP 750 bytes, SHA256 `ce3cf7b7ce80cb522fe1f8cc5c3b297f7795df193601acece5564a2fe4777813`; member `native-receiver.log` 1425 bytes SHA256 `b35c83a23732cd757261c72725e6c6f5ced36f05fdc64d24d2f595b63e8d599b`, `go-version.txt` SHA256 `97eb37827429914457db075130bd6d2b981b3772c909a8ad0017a19d4e48e513`.

## Workcell B — backend-terminal credit reference contract

- Owner #316, draft https://github.com/SemperSupra/model-spelunker/pull/484, exact tested head `9d674145c2dcefb7baf853b113e610f86b700436`, independent of Pi guard source.
- Executed public run https://github.com/SemperSupra/model-spelunker/actions/runs/47617591525, terminal SUCCESS. Three race-checked Go repetitions: each with 32 simultaneous claimants -> one credit admitted and 31 denied. Releasing credits after client disconnect, timeout, unresolved outcome, stale scope or epoch was rejected; idempotent terminal and explicit old-epoch reconciliation succeeded.
- The reference gate is TEST-ONLY, not another deployable scheduler, a trustworthy producer identity, or a tested installed llama.cpp/llama-swap server.
- Original artifact 15973573240, ZIP 601 bytes, SHA256 `6b47bf18c88f171d6e82e99e0cabc6a3b95c6953cc16d53a2892fa02361f3b22`; member `native-credit.log` 1305 bytes SHA256 `98a2ce4a1959dadec3c635a9a39d0b9961c468b08bb9c8cdf0e10dce67cd4995`, `version.txt` SHA256 `97eb37827429914457db075130bd6d2b981b3772c909a8ad0017a19d4e48e513`.

## Independent custody and remaining boundaries

Both original archive ZIP SHA256s, lengths and all member SHA256s were checked through a separate reviewer script from actual downloaded artifacts. All six native Pi test outcomes and six terminal-credit/concurrency outcomes were inspected from original Go logs. Independent review receipt `/mnt/data/rep-capacity-r4-independent-archive-review.json` SHA256 `573166e5e33212eec9366672352741807719d538caa8b19d35547c6fee2a8637` (local participant evidence, not automatically a GitHub archival copy).

Source-only next tokenizer donor: llama.cpp README at `ggml-org/llama.cpp@2ed8d0971bdc7b488dd58d21fd6ce1a0dc2b5737` Git blob `f43490ee25c81d1106d3268898b644d1960f3a23` documents `POST /apply-template` and `POST /tokenize`. This is a source contract lead, not proof it is available/configured with the exact installed BigMac model/template/tools/media, nor that it counts the final Chat Completion payload identically.

**No local model backed goodput has been measured.** Real native semantic tokenizer, full effective prompt token capacity, authenticated provider backend generation/terminal, source-current DLE effect reconciliation and physical KV/VRAM admission remain BLOCKED/UNKNOWN/NOT_RUN. Local HIL gate IaC #672 remains unchanged. Next: qualified tokenizer and exact engine epoch at the pre-dispatch enforcement point, then actual DLE read/write/accepted-effect readback and paired 2x2 goodput.
