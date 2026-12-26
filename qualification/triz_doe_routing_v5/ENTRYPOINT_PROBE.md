# Explicit deterministic entrypoint probe

This bounded public experiment adds an outer entrypoint to the existing R5
verified host-result operations. It starts no Qwen process or other agent
harness. It does not exercise a native Qwen hook or establish a production
adapter. No model, provider credentials, private input, or mutable external
resource is required.

## Reused source

Hydrate these unchanged files from public commit
`a534ea4a0f09832ce08722a2da35145af4b15945` of
`SemperSupra/model-spelunker` before running the probe:

| File | Expected Git blob SHA-1 |
| --- | --- |
| `qualification/triz_doe_routing_v5/hostroute.py` | `17f557b2d2b64aa9f15fe02994d7b265a06c88fa` |
| `qualification/triz_doe_tools_v4/tasks.py` | `2ada385279a8d1950d661d3a45edfc4f7c78a0e8` |
| `qualification/triz_doe_tools_v4/ops.py` | `5c8fee49afb64312c230aae095d317edaee0d95f` |
| `qualification/triz_doe_tools_v4/oracle.py` | `ce61b8cb4b3e056d11f7c23c7aa510ba5bcb5d80` |

The host-result envelope retains the original operation source identity
`cf366486a3bda94397f46ba5e9cf440b7fcb24f8`. The surrounding run must also bind the
entrypoint source and the actual donor-file bytes. No existing source or receipt
is rewritten.

## Invocation and contract

Run `python3 -S qualification/triz_doe_routing_v5/entrypoint_probe.py`, supplying
one UTF-8 JSON request on standard input, for example:

```json
{"task_id":"circle","call":{"function":{"name":"solve_closure","arguments":{"task_id":"circle"}}}}
```

The other existing pairs are `graph` / `find_separator` and `schedule` /
`fit_schedule`. The caller selects an explicit known operation. The probe does
not classify natural-language intent or select a tool through reasoning.

The request contains exactly `task_id` and `call`; `call` contains exactly
`function`; `function` contains exactly `name` and `arguments`. The reused
operation checks the exact task-bound arguments. Duplicate JSON keys,
non-finite constants, extra structure, unknown/cross-task operations, and inputs
larger than 16,384 bytes are rejected. The request SHA-256 is computed from
`json.dumps(request, sort_keys=True, separators=(',', ':'), allow_nan=False)`
encoded as UTF-8.

On success, exit zero and `status=RESULT` accompany the unchanged verified
envelope and its result. On a rejected request, exit two and `status=REJECTED`
provide the bounded failure reason. `model_final_verdict=NOT_RUN` keeps this
result separate from a model's answer. The operation is executed by the existing
mint function and recomputed by the existing consume verification; these are
pure synthetic operations, not duplicated external effects.

## Independent observation

The candidate does not report a model-call count. Its `harness_started=false`
field describes the intended route and must be corroborated by the observer.
A separate evaluator should bind source and request identities, validate the
result without importing the producer, trace the candidate and descendants,
and exercise live positive controls for its network/process sensors. Missing
or incomplete observation remains unknown, not zero. The observation scope is
this bounded direct entrypoint, not arbitrary future plugins or delegated
processes.

No inference cost comparison, semantic prompt-equivalence result, actor
admission, or generalized security claim follows from these deterministic reps.

The observed invocation uses Python `-S` to skip automatic `site` initialization.
The first public run, without that flag under a sparse environment, returned
correct results but made four unsuccessful local name-service socket calls per
case. That run remains a strict network-gate failure. The following candidate
changes the invocation, preserving the all-network-syscall observer and gate.
