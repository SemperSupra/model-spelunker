# R1 timed disconnect evidence custody

This directory retains the exact two GitHub Actions ZIP archives and their five original text members for [run 47609418920](https://github.com/SemperSupra/model-spelunker/actions/runs/47609418920). The manifest binds artifact digests, original bytes, source hashes, candidate, tested merge, and actual results. Both archives matched the provider SHA-256 digests before extraction. No raw receipt or archive was rewritten.

Candidate `805f433fb605b5e1c6711eb210b4a20914cd74a8` and tested merge `2d1ed72e95c5b44da93fbc9525f38c6bf5977c69` have the same tree `60513268b2fcede5635c690355a0f2b0bfac9aba`; GitHub compare reports zero changed files. This is the R1 follow-up to immutable R0 candidate `5f8394e766b31d60ccb4b358bf9e5085013cdd5d`, whose [evidence remains separately retained](https://github.com/SemperSupra/model-spelunker/tree/e36c4d3a1428939ead707202f5e9d8029fac809d/qualification/rep_capacity_r0/evidence/20261206).

## Observed result and limits

R0 immediate disconnect probes covered only about 0.41 ms. R1 prospectively required sends at least 0.25, 1, and 2 seconds after `client_closed`. All three timed disconnect reps returned 429 on all three probes, before explicit backend release; maximum observed backend activity was one. Actual send offsets and response offsets are retained in the raw event trace and verdict. The independent verifier rejected 11 corrupted receipts, including early-send and altered-plan controls. Its local replay was byte-identical to the uploaded verdict.

The unchanged abort-off and timeout-on controls each admitted a peer while the first backend request was still running in all three reps (maximum backend activity two). The timeout counterexample therefore keeps the general backend-capacity guarantee on HOLD. These are native nginx mechanism results with a synthetic loopback backend. No model inference, task goodput, native tokenizer, authenticated capacity claim, or serving-admission guarantee is established. The three Go reps exercised the existing HMRC composition with synthetic counts; they do not supply those missing results.

## Replay from the pinned candidate

Run the verifier from candidate `805f433fb605b5e1c6711eb210b4a20914cd74a8` against `native-ingress.json` with an output path outside this custody directory. Compare that output to the original `native-verdict.json`. Configuration text, its digest, exact request identities, raw start/end events, planned offsets, send events, response events, release events, and nginx access traces are in the receipt. The two ZIP files remain the authoritative archive bytes; extracted members retain their original bytes.
