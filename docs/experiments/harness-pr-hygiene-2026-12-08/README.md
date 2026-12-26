# Harness PR hygiene and source dependency snapshot — 8 December 2026

This is a **read-only remote-source reconciliation**, not a merge plan. [Spelunker #139 claim](https://github.com/SemperSupra/model-spelunker/issues/139#issuecomment-7505010379) owns this child record. GitHub main source `077bf8f4d8ba66a77b73b74b6f10741df7531dc1`.

| Draft | Frozen source | Source/authority disposition |
|---|---|---|
| [#494](https://github.com/SemperSupra/model-spelunker/pull/494) | `c16786d4e950` | known-deterministic-task-donor: research-only; no production auth |
| [#500](https://github.com/SemperSupra/model-spelunker/pull/500) | `59dd6e1e6ccc` | model-task-original-0-of-4: research-negative; preserve original acceptance |
| [#502](https://github.com/SemperSupra/model-spelunker/pull/502) | `ce21f2ebfc97` | posthoc-one-of-four: no retrospective original task credit |
| [#503](https://github.com/SemperSupra/model-spelunker/pull/503) | `f0a7577e7417` | prospective-r7-two-of-four: original native CI failed; separate reviewer needed |
| [#504](https://github.com/SemperSupra/model-spelunker/pull/504) | `250298e93a3f` | frozen-evidence-independent-review: review only; no original CI rewrite |
| [#505](https://github.com/SemperSupra/model-spelunker/pull/505) | `bcaee9203d02` | r7d-posthoc-colon-repair: needs independent prospective R8 |
| [#495](https://github.com/SemperSupra/model-spelunker/pull/495) | `dd73f06c9b45` | stacked-model-token-donor: non-main base; separate owner rebase qualification |
| [#478](https://github.com/SemperSupra/model-spelunker/pull/478) | `7868f51a57a1` | protected-model-inference-actor: AD quota+credentials+trusted owner HOLD; no public secret run |

**Selected PRs:** 8, all draft/unmerged. **Bases:** 7 main and 1 stacked. **Exact changed filename conflicts among these:** 0; this is not semantic compatibility. The machine-readable JSON has all exact observed file paths.

**Preserve negative evidence.** R7 #503's native job FAILED its original no-op adversarial witness, despite observed original task strict2/4. R7R #504 separately qualified the frozen reviewer, not the original CI result. R7D #505's missing-colon recovery is posthoc and not prospective R7 task credit. The future R8 task must be a new independent heldout experiment.

**Hold protected effects.** #478's key/quota/trusted runner route needs Agent Dispatch owner admission. #495 is stacked on `rdte/pi-real-qwen-r5-20261206`; it should not be retargeted or merged as if based on main. Research PRs are not production adoption or user-authorized merges.

**Unobserved:** local worktrees, local pending changes, and unpushed branches. Do not claim cleanup of those. No merge, close, ref update, release, credential, policy or canonical CPE changes were made by the audit.

**Next:** complete separately admitted R8 free public source/model CI, independently read raw outputs and negative controls, reconcile owner #139 and only material program dependency to Governance #261 / goodput #249.
