# Pi native R3 — posthoc final-byte consistency with existing HMRC policy

Owner Model Spelunker #306/#139. Stacked on existing native Pi R2 #479 exact head 5df40be067d74f1822fb5be3deb4b3f76f56f886 and imports unchanged existing HMRC `rep_capacity_r0` from R1 #470 exact 805f433fb605b5e1c6711eb210b4a20914cd74a8; selected binding.go source Git blob is verified.

## Hypothesis and experiment

Pi's configured synthetic localhost provider captures the exact *original outbound HTTP request bytes* (not just parsed JSON), byte digest and model/configured provider message array. This extends the prior R2 native-paired 3 continue/3 renewed session requests, retains six native Pi instances and 12 real HTTP model-request envelopes. An independent native session verifier must still pass.

New Go bridge uses the unchanged existing `capacity.Evaluate` and existing `telemetry.Probe` against a separate synthetic /props HTTP server for each actual outbound payload. The test deliberately constructs a synthetically-authored policy-unit count (840) and context capacity (1000), because this mock provider has **no qualified native tokenizer**. A correct count/payload/config/generation witness yields the expected existing HMRC compact proposal. For each of 12 real observed requests, reject 8 mutation/uncertainty cases: late body change, template change, wrong count, stale context generation, runtime generation restart, stale runtime telemetry, unknown context capacity, unresolved transaction. Three independent `go test -race -count=1` invocations are proposed.

## Scope distinctions

- Pi actually serialized and sent bytes to the mock provider. Their exact observed hash and Base64 bytes are retained. The test compares received raw bytes with the parsed observer envelope.
- The HMRC policy **runs after observation**, not as a real pre-send gate; a later R4 integration must enforce it at the actual provider request boundary before side effects.
- The synthetic token count is **not** native tokenizer output or authentication; the accepted 840 is an authored fixture. Thus native context headroom, safe KV occupancy and inferred local model memory remain UNKNOWN.
- `capacity.Evaluate` returns a proposed compaction decision and grants no serving permit. The supplied synthetic `/props` is not actual llama.cpp.
- Three repetitions of fixed examples do not establish independent model quality or useful work/hour. Runtime-host permission under IaC #672 remains unchanged.

## Reproduce after checking out both pinned source candidates

Copy `qualification/rep_capacity_r0` from exact R1 candidate #470 into the working qualification directory, then run `python3 qualification/pi_rep_renew_r0/run_native.py --pi <pinned-pi> --out <observations.json> --reps 3` followed by the independent native verifier. Set `PI_R3_WIRE_RECEIPT` to the actual observations path, `cd qualification/pi_wire_hmrc_r3`, then run `go vet ./...` and `go test -race -v -count=3 ./...`.

## CI admission

The initial source branch ended with a `[skip ci]` documentation commit, so no workflow was launched. This revision explicitly requests the scoped public CPU experiment; a skipped workflow is NOT_RUN, not PASS. Preserve the skipped head and record the eventual actual job outcome.
