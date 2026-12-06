# Rep capacity R0: final-request binding and native ingress failure frontier

Owner: Model Spelunker #306, serving experiment #316. Public synthetic inputs,
standard public CPU runners, no models, provider keys, private source or local hosts.

This increment has two separate evidence claims:

1. **Real existing HMRC composition.** A thin adapter binds the supplied final
   request/count/configuration/context generation to a fresh native-API-shaped
   capacity observation before calling the existing HMRC policy. The tests use
   the actual existing telemetry parser, source-custody checkpoint, intent journal
   and reconstruction adapter. They reject late body/template/model changes,
   count mismatch, stale/unknown runtime observations, unresolved effects,
   conflicting/retired writers and superseded source. A real filesystem
   checkpoint is closed and reopened before successor data is checked.
2. **Native nginx transport versus backend lifetime.** Actual nginx `limit_conn`
   capacity is exercised against a synchronized loopback synthetic HTTP backend.
   No custom admission scheduler is introduced. Backend begin/end events are
   recorded independently of client and proxy transport completion.

## Prospective experiment

Freeze these expectations before the run. Execute each arm three times in a
rotating order; these are repeated mechanism observations, not nine independent
task samples or a performance estimate.

| Arm | Native configuration/event | Expected peer status while first backend works | Expected maximum backend activity |
| --- | --- | --- | --- |
| client_abort_off | ignore-client-abort off; client closes; proxy terminal observed | 200 | 2 |
| client_abort_on | ignore-client-abort on; client closes; upstream remains within timeout | 429 for three peer probes | 1 |
| upstream_timeout_on | ignore-client-abort on; 1-second proxy read timeout; backend remains working | 200 after 504 | 2 |

The off and timeout arms are prospective **negative controls for a general
backend-capacity guarantee**. Successfully observing them is an experiment
execution PASS and a candidate-capability failure frontier. The on arm qualifies
only the bounded client-disconnect case while its upstream timeout has not
expired. It must not be promoted into a blanket cancellation/permit guarantee.
A transport timeout, cancellation request or lease expiry does not establish
backend termination. An actual serving integration still needs trustworthy
backend terminal/reconciliation signals, or an appropriately conservative
runtime-owned allocation mechanism.

Two health preflights deliberately show that readiness observations do not
reserve capacity; they are not free-slot telemetry. The first request is held
until the driver explicitly releases it. Native nginx config, binary hash,
version/build information, full small access/error logs and monotonic backend
events are retained. The independent verifier imports no experiment driver code,
reconstructs concurrent activity from begin/end events, checks every expected
arm/rep, checks causal ordering and exact backend work identities, and must reject nine altered-copy controls. Preserve original receipts.

## Commands

From `qualification/rep_capacity_r0`:

```sh
go vet ./...
go test -race -v -count=1 ./...
python3 native_ingress.py --out native-ingress.json
python3 verify_ingress.py native-ingress.json --out native-verdict.json
```

The workflow executes the Go mechanism in three separate test invocations and the
native ingress comparison in three reps/arm. The native nginx package comes from
the runner's Ubuntu package repository; the exact installed version and binary
digest are observed in the receipt. This is not a source-pinned nginx build or
cross-version qualification. The workflow retains small evidence for one day;
durable source and issue receipts retain the evaluated identities/results.

## Trust and scope limits

- Count fixtures are authored synthetic values. Payload hashing proves binding,
  not correct tokenization. A real final serializer/tokenizer count and its
  authenticated source are still integration work.
- Runtime generation and count provenance are trusted caller inputs here;
  their strings are not production authentication.
- The existing telemetry parser reads `/props` from a loopback controlled server.
  KV pressure and cache hit rate remain UNKNOWN. No actual model server is probed.
- The adapter returns a semantic policy proposal, never a serving permit.
- The existing single-host leases and synthetic journal do not prove distributed
  fencing, external exactly-once effects or current authorization.
- No Pi/Qwen process, native model inference, task goodput or physical GPU/Metal
  behavior is claimed. Native harness integration remains the next work cell.
- Ordinary repository acceptance/release and local host gates are unchanged.

