# R7 prospective model-backed held-out Git repair

DLE owner: Model Spelunker #139. Claim harness-crystallization-r7-heldout-qwen17-20261206 in that issue. This is a new bounded R7 source experiment, not a change to the prior R6/R6B PR500/PR502 or to a production actor.

## Scientific question

R6 observed actual native Pi/Qwen2.5 0.5B responses to two small Python repair tasks, with 0/4 independently accepted one-line outputs. A post-hoc normalizer recovered one valid candidate from already-seen output, without new model calls; that was research-only, not held-out success. Here the exact strict normalization algorithm and new task set are declared before any new actual model output is obtained.

New task families:

- median_three: a function meant to return the middle of three values incorrectly returns the first sorted value.
- positive_triples: a function counting consecutive 3-element positive-sum windows misses the last window due an incorrect loop bound.

Only the original, defective source and natural-language requirement are provided to the model. The acceptance oracle/expected fixed bytes live separately and are never passed to Pi. All files are public and synthetic. No hidden private test corpus or personal data.

## Exact configured experimental actor

Use actual native @earendil-works/pi-coding-agent@1.6.0 npm artifact from publicly qualified R2 locked donor commit 8c97012f779d137e3a45523f829bd75d118b15ce on Node 22.23.5. Model is Qwen3:1.7b at Ollama digest 8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7; Ollama Linux CPU 0.34.1 archive SHA256 f361dc3992ec07e4ad429f4bb2d10d4663ba2c295f9a9a688c7d52f4ba650034, reused from actual earlier public Qwen3 1.7B native qualification PR475. A source-pinned existing read-only Git HEAD/tree/clean-status donor comes from PR391 Git blob b3fcd0b25aa65543b8edea5f71094706f0d5731f.

The provider is a test-only local proxy that observes native Pi's exact outgoing request and checks the final effective user input, model name, system core, allowed generation tokens and maximum one model request per task cell. It forwards unmodified request bytes to real local Ollama OpenAI-compatible endpoint. No secret, paid API, private runner, external credential, real host or production side effect.

## Frozen comparison and independent acceptance

Two task families × two repetitions, counterbalanced order: four genuine model calls maximum. For each frozen raw native model output, compare two interpretations of the same output (so no extra model cost): (1) strict original requirement, exactly one replacement line; (2) normalized mode, additionally accepting a bare/fenced full function only if it preserves every original source line except one exact authorized line, with the original indentation and AST structure preserved. Neither may add tools, files, authority, arguments or unrelated edits; malformed or incomplete output is HOLD.

Both arms attempt the permitted repair in separate disposable real Git repositories after exact read-only Git checkout preflight. A separate independent oracle (does not import the normalizer/driver) assesses source ancestry, changed-file scope, actual bytes, held-out functional test cases and original task success. An ill-formed response is not a completion even if Pi exits zero. Original and normalized task outcomes and costs are distinct; if the same model answer can be interpreted under both, credit only one unique original task objective, not two independent successes.

An independent public CI job tests 26 authored structural positive/negative controls while a separate public CPU job downloads/runs the pinned real model and validates source plus 11 altered-evidence controls. All input, model request, output, effect and failure receipts are preserved in bounded compressed job logs, then reconciled into DLE. No fuzzy extraction, post-hoc prompt changes, hidden model retries or accepted-work credit for mere tool activity.

## Limitations and promotion gate

This is prospective relative to R6 output and tasks, but only two newly authored task families and one fixed model/harness configuration. It is an exploratory screen, not independently sealed task secrecy, general agent qualification, demonstrated production admission, statistical goodput gain or a complete safety boundary. The 1.7B model is a more capable candidate than the R6 0.5B model, not an already qualified operational actor on these new tasks. Direct known-answer deterministic repair is an oracle-assisted cost reference only, never evidence of model reasoning.

The existing protected OpenRouter/Agent Dispatch managed actor still requires its separate authority/credential/quota admission and is not launched. No merge, credential management, policy, canonical CPE concept promotion, local TrueNAS/BigMac HIL, sovereign-source copy or production release.
