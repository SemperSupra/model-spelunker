# Pi Terminal Permit Gate R3 — bounded native RDT&E

Owner Model Spelunker #139: https://github.com/SemperSupra/model-spelunker/issues/139. This is a new, disjoint experiment, not a change to previously qualified R2 PR #472 or native Pi.

## Hypothesis

Pi's input hook is optional; missing/throwing/malformed handlers may continue to a configured provider. A separately implemented final dispatch gate, located at the configured synthetic provider endpoint, can reject requests whose **actual user input** does not match a valid one-shot experimental permit. This tests where an effect can be gated, not whether a same-host file token is cryptographically trusted.

The experiment runs the real npm artifact @earendil-works/pi-coding-agent 1.6.0, locked by digest to public R2 source commit 8c97012f779d137e3a45523f829bd75d118b15ce under Node 22.23.5. No real model, external inference service or private data is involved.

Two repetitions of nine native conditions: valid, exact transform, missing extension, thrown handler error, malformed action, mismatched effective input, stale permit, duplicate permit and a second late input handler. Each invokes the real Pi CLI in an isolated temporary home and agent directory, and uses a synthetic loopback provider endpoint. Four separate positive/negative provider-gate controls bracket all native cases.

The Python parent gate observes each real HTTP request and independently reads the case-local permit. A valid permit has exactly the fields nonce and text. It must match the expected session nonce and the observed final user text. A match permits a fixed SYNTHETIC_ACK; otherwise it returns HTTP 403. The gate retains raw event time, effective user text, permitted/denied decision, reason and body hash. No end-to-end logical task was completed by this provider.

The verifier is an independently authored reader, separate from the event producer. It checks case identity, native handler observation, effect decision, exact transformed user input, timing and live sensor bracketing; it must also reject eight deliberately corrupted observation records. No self-reported zero-call count is accepted. Missing observation is an inconclusive/failed test, not successful enforcement.

## Limitations and next question

A case-local, same-host permit file is an experimental protocol fixture, not an authenticated or production fail-closed security boundary. Its write/read is not transactionally bound to a physical downstream backend and may have TOCTOU races. The provider-facing gate is the test response surface, not the commercial model service. A rejected request is not accepted work. A handler's error does not establish that it was invoked before a separately authorized production effect. The late-handler case measures the final observed request, not a universal ordering guarantee.

Outcomes qualify only the pinned runtime and exact synthetic test environment. Evidence is retained by public GitHub Actions logs; no credentials or hosted model inference are needed. Do not merge or deploy this research gate without separate source, admission and operational qualification. Next work, if warranted, is an authenticated transaction-scoped permit at the actual side-effect owner with bounded revocation and terminal completion evidence. Reuse existing #485 capacity/admission lane; do not make a new authority.

## R3 first native negative and corrective R4

Public run 47618269078 at source 2b7424f78c5521555bbff3b62c42455e9a4a9f1a: native Pi executed all 18 cases, with 4 valid permits reaching the synthetic permitted response. The independent critic intentionally failed two late-handler cases: both hooks executed but effective wire text stayed the original, not the rewritten text. This is a material upstream behavior discovery, not a successful final rewrite; retain original CI failure. Corrective hypothesis is narrower: detect the original effective wire and deny the deliberately mismatching permit. The updated experiment additionally requires used-permit replay denial, including before/after live sensor controls. A same-host permit remains an experimental fixture, not a cryptographic authorization.
