# Bounded candidate/check/repair research profile

This is a small experiment policy adapter around `qualification/run_task.py`.
It has no model API, scheduler, registry, persistent memory service or production
admission function. The initial native envelope is public synthetic work on Linux
CPU. A deterministic candidate proves mechanics; it does not measure model quality.

## Procedure

1. Prepare and identify the original task package, candidate metadata and canonical
   runner. Include setup time in one monotonic whole-profile budget.
2. Invoke the existing canonical runner once, with its normal task workspace,
   candidate, development verifier, receipt and declared-output snapshot.
3. Treat the canonical verifier as **development feedback**. A clean semantic
   failure can permit one repair; success, execution errors, missing evidence,
   cancellation, timeout or unknown outcomes cannot permit another attempt.
4. For a repair, copy the original task package to an attempt-owned directory and
   overlay only declared previous output files into its fixture. Preserve the
   original instruction, allowed writes and tools, then append bounded development
   feedback. This is a repair of the prior artifact, rather than a second run from
   the original fixture. Original and derived task digests remain separate.
5. Match every declared output against the canonical snapshot manifest, then
   copy the selected artifact into `frozen/`, verify copied bytes, and write its
   canonical manifest outside that directory. Return `acceptance: NOT_EVALUATED`.
6. A separate evaluator validates the frozen manifest and evaluates the artifact.
   Its result is never passed back into the candidate/repair loop. Evaluation and
   final closeout must fit the remaining **campaign** budget.

The single-attempt control uses this same adapter with `max_attempts: 1`; the
repair treatment uses `max_attempts: 2`. This control is not a raw native-harness
baseline. The candidate/harness, task, original grants and declared budget must
otherwise match within a pair.

## Public interface

`run_profile(request, executor=None, clock=time.monotonic, cancelled=...)` accepts
one request object. An output directory must be new; existing results are never
overwritten. The injectable executor and clock are deterministic qualification
seams, not an alternate task runner.

Native request fields:

| Field | Meaning |
| --- | --- |
| `repo_root` | Checkout containing the exact canonical `qualification/run_task.py` |
| `task_dir` | Original task package with its development verifier |
| `candidate_metadata` | Existing configured-candidate metadata JSON |
| `candidate_command` | Candidate argv array, without shell interpolation |
| `repair_command` | Optional repair argv; defaults to the same candidate command |
| `source_commit` | Full lowercase commit SHA for the selected canonical checkout |
| `substrate_id` | Descriptive substrate identity, not an admission assertion |
| `budget_seconds` | Total declared profile plus remaining evaluation/closeout envelope |
| `closeout_reserve_seconds` | Capacity withheld from candidate attempt admission |
| `max_attempts` | Exactly one or two |
| `output_dir` | New run-owned output directory |

CLI: `python qualification/local_pro_r0/profile.py --request request.json`.
An optional `--output-dir` overrides the request's output location. CLI exit zero
means an artifact was frozen, **not** that independent acceptance passed.

Result fields include `status`, `development_status`, `acceptance`, raw `attempts`,
`artifact` and `budget`. Artifact fields name the frozen directory, external
manifest path and manifest SHA256. The manifest is
`{"schema_version":1,"files":{"relative/path":{"present":true,"sha256":"hex","size_bytes":0}}}`.
Its hash is over UTF-8 JSON with sorted keys, compact separators and
`ensure_ascii=False`; the hash is not a self-referential manifest member.

The caller must charge elapsed time between profile return and independent
evaluation to the same campaign. `budget.remaining_seconds` is an observation
immediately before profile receipt serialization, not a new budget or a
reservation that never expires. The caller must charge receipt writing and all
later work using its own monotonic deadline. Raw
canonical receipts retain their own execution times and observations; the
profile's monotonic clock includes preparation and checks around those calls.

## Source and qualification boundaries

Use the explicit-Python canonical runner from frozen commit
`4763567bdadf5a192b73f195e5a5d66185300de0` for this first native experiment. Main's
earlier producer can omit some engine error events; downstream receipt validation
cannot reconstruct missing evidence. The R37 owner retains canonical runner and
reducer corrections. This adapter does not modify or promote those components.

Native execution gives the canonical candidate a shorter inner deadline and
bounds the complete runner, including its otherwise unbounded verifier. On an
exceptional outer abort, observed Linux descendants and the runner group are
terminated; cleanup is explicitly `UNKNOWN`. `/proc` observation is not a
cgroup/namespace boundary and cannot prove retirement of adversarial detached or
reparented processes. No full workcell-retirement or Windows qualification is
claimed. Production/native admission requires the existing owner's containment
and lifecycle evidence.

The initial artifact projection requires every declared write path to be a
regular file. Canonical manifest presence, exact declared file set, hashes and
sizes are checked before repair and freeze. Symlinks, portable drive paths and
missing declared files fail closed. An executor exception retains the attempted
invocation, elapsed time and error instead of removing that work from accounting.
It does not yet
implement directory outputs or optional output declarations. Hash checks enforce
dataflow integrity for cooperative synthetic qualification; they do not isolate
mutually hostile processes under the same OS identity. Candidate/source grants
and independent reference custody remain substrate responsibilities.

Any failure or corrected candidate must retain its exact source identity and
receipts. Repeated deterministic tests are reproducibility observations, not
independent stochastic model-quality samples.
