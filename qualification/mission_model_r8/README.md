# Harness crystallization R8 — prospective public native model task and syntax-gate DOE

**Owner:** [Spelunker #139 claim](https://github.com/SemperSupra/model-spelunker/issues/139#issuecomment-7505010379). This is separate from original R7/R7R/R7D drafts and their byte-verified negative and posthoc artifacts.

## Preregistered new tasks and treatments

New public synthetic Python function families, distinct from R7 median and sliding-triples:
- `ascending_pairs`: count strictly increasing adjacent pairs; current `range(len(values) - 2)` misses last adjacent pair; independent ground truth includes negative, duplicate and short lists.
- `nonnegative_count`: count zero plus positive values; current `if value > 0` omits zero; independent ground truth includes negative, zero and empty lists.

Use actual pinned native Pi1.6 on Node22.23.5 and public Qwen3:1.7b Ollama0.34.1 CPU, with one real model generation per task repetition, 2 × 2 = 4 max. Freeze original input, source and model identity; never supply the expected corrected source as model context. Both output treatments receive the SAME raw model response: strict single-line valid Python statement versus bounded optional **one-terminal-colon** syntax check, for an otherwise source-bound `for` or `if` replacement. No rewrite, search, unbounded function extraction, extra tools, inferred authority, or retries. Compiler parses final source; independent original-function and exact changed-path oracle judges both outputs, including syntactically valid but **wrong** code as a failure. Each arm writes only its own disposable Git worktree after exact source HEAD/tree/clean-status observation, never protected/real repositories.

Predeclared 28 offline controls include correct output, missing colon, wrong-but-valid algorithm with/without colon, unchanged source, unauthorized full function, code injection, text, fences, extra statements and wrong names. Source-only and real model jobs execute independently in standard public Ubuntu24.04 GitHub Actions. Original R7 source, independent reviewer and syntax protector remain unchanged as research donors, not product packages. R8 results do not retroactively alter R7 scores.

### Source, budget and acceptance

- Native Pi npm `@earendil-works/pi-coding-agent@1.6.0` and Node22.23.5, exact R2 donor commit `8c97012f779d137e3a45523f829bd75d118b15ce`.
- Qwen3:1.7b Ollama digest `8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7`.
- Ollama0.34.1 CPU archive SHA256 `f361dc3992ec07e4ad429f4bb2d10d4663ba2c295f9a9a688c7d52f4ba650034`.
- Git preflight donor PR391 at blob `b3fcd0b25aa65543b8edea5f71094706f0d5731f`.
- Raw provider request must preserve final task/system text, exact model and bounded tokens, and run no more than one call per cell. All original acceptance, mutation scope, negative observations, wall/setup costs and UNKNOWN token costs retained.
- Source-only structural 28/28 and reviewer 11/11 truly altered evidence controls are predeclared, plus unchanged positive control. A CI green without accepted original task is not model success. Positive performance cannot prove statistical significance with four task attempts.

No paid services, private source, local BigMac/TrueNAS actor, AD key/lease, experimental release, automatic merge, plugin installation, CPE ontology promotion, or privileged effect is authorized. Source candidate is a draft PR. If task results are ambiguous, report HOLD and preserve original failure, do not tune prompts after seeing outputs.