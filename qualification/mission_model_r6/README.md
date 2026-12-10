# R6: Real model-backed Git repair, controlled prompt supplementation

Owner Model Spelunker #139 and Governance #249. Claim: #139 issue comment 7454334258.

## Frozen original tasks

Two synthetic public Python functions: positive-sum (the current implementation subtracts rather than adds positive values) and even-count (the implementation counts odd numbers instead of even numbers). For each family, a native Pi agent uses its exact original task prompt and full source. The treatment adds only mechanically verified current-failing-test input/output facts and the existing one-line scope; the original goal, code, model, tools and authority are unchanged. Baseline and treatment are counterbalanced by task: positive-sum original before supplement, even-count supplement before original. Four native runs total, no optimization search, retry, best-of-N or prompted hidden-answer leakage.

Model response is only a patch proposal. The actor produces one replacement line; an external deterministic adapter accepts only an allowable one-line syntactic edit, applies it to a disposable real Git checkout after a frozen source-bound read-only Git HEAD/tree/clean-status preflight, and preserves the candidate bytes. A separate independent oracle tests actual resulting Python functionality, original task/source ancestry, full-workspace changed-file scope, model request identity and valid finish reason. An incorrect one-line proposal may remain an observed failed task. A model exit0, provider200 or source-file mutation alone never counts as success.

## Actual execution identity and budget

- Exact public Qwen2.5 0.5B Instruct Q4_K_M GGUF: sha256 6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653.
- Official llama.cpp b13024 Ubuntu x64 CPU binary archive: sha256 a0a13d30a81bd6ed7d801f11567c6768a4b91eed237ea513b6cebabbf3520a46.
- Native Pi npm @earendil-works/pi-coding-agent@1.6.0, source-lock from public #472 and Node22.23.5.
- Reuse the qualified public R6-D model-specific /props, /apply-template, /tokenize donor qualification/pi_real_model_r5/run_bridge.py Git blob c53a271d4e7b87a755676f9260042456ca395836 from draft #495.
- Reuse the original R5 exact checkout probe Git blob b3fcd0b25aa65543b8edea5f71094706f0d5731f from #391.
- One actual llama.cpp process with native n_ctx=1024, one native Pi process/cell, max four real model generation calls. Real request is preserved; only the proven one-token max_completion_tokens=1 is changed to at most 64 after actual loaded-model token-count proof and a separate 64-token reserve. No false inflated context window, paid API, inference key or external data.
- Standard free public Ubuntu 24.04 GitHub Actions. Hash every donor model and executable, and retain every call, attempt, source, effect, result and all-time cost. The independent oracle must reject nine altered-receipt controls. All results, including bad model outputs and truncations, stay in the denominator.

## Limits

This is a small screening design. It does not estimate an effect size or causal goodput improvement. Two tasks and one 0.5B model cannot qualify other models, harnesses, task families or actual sovereign hardware. The test-specific corrective proxy is not a production tokenizer/security gate, an authenticated backend terminal, or a full tools/media capacity proof. The model has no direct arbitrary filesystem tool and its one-line patch is externally mediated by a bounded adapter; this is model-backed proposal plus deterministic effect, not a fully general self-directed coding agent. R5's already-known direct deterministic repair remains a reference baseline, not evidence that reasoning was needed. No production merge, private Actions, hosted inference cost, local host change, policy adoption, CPE promotion or release is permitted.

The fixed pairing is predeclared. If no model outputs pass the external code oracle, report zero accepted engineering tasks; do not make post hoc prompts or rerun tiny CPU tasks just to improve the score. Positive results are likewise only screening and require broader held-out task families and actor admission.
